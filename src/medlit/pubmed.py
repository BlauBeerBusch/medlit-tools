"""PubMed access via NCBI E-utilities (esearch + efetch) and PubMed XML parsing.

Uses only the Python standard library. Respects the NCBI rate limits:
3 requests/second without an API key, 10 requests/second with one.
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from typing import Callable

from . import __version__
from .records import Record, normalize_doi

EUTILS_BASE = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
DEFAULT_TOOL = "medlit"
EFETCH_BATCH = 200
ESEARCH_PAGE = 9999  # esearch can return at most 10,000 ids via retstart/retmax


class PubMedError(RuntimeError):
    """Raised when NCBI returns an error or an unreadable response."""


# ------------------------------------------------------------------ parsing


def _text(el: ET.Element | None) -> str:
    """All text inside an element (including inline markup like <i>, <sup>), whitespace collapsed."""
    if el is None:
        return ""
    return re.sub(r"\s+", " ", "".join(el.itertext())).strip()


def _authors(author_list: ET.Element | None) -> list[str]:
    authors: list[str] = []
    if author_list is None:
        return authors
    for a in author_list.findall("Author"):
        collective = _text(a.find("CollectiveName"))
        if collective:
            authors.append(collective)
            continue
        last = _text(a.find("LastName"))
        initials = _text(a.find("Initials"))
        if not initials:
            fore = _text(a.find("ForeName"))
            initials = "".join(part[0] for part in re.split(r"[\s\-]+", fore) if part)
        name = f"{last} {initials}".strip()
        if name:
            authors.append(name)
    return authors


def _abstract(container: ET.Element) -> str:
    parts: list[str] = []
    for ab in container.findall("Abstract/AbstractText"):
        txt = _text(ab)
        if not txt:
            continue
        label = ab.get("Label")
        parts.append(f"{label}: {txt}" if label else txt)
    return "\n".join(parts)


def _doi(ids_container: ET.Element | None, article: ET.Element | None) -> str:
    if ids_container is not None:
        for aid in ids_container.findall("ArticleId"):
            if aid.get("IdType") == "doi" and _text(aid):
                return normalize_doi(_text(aid))
    if article is not None:
        for eloc in article.findall("ELocationID"):
            if eloc.get("EIdType") == "doi" and _text(eloc):
                return normalize_doi(_text(eloc))
    return ""


def _year(pubdate: ET.Element | None) -> str:
    if pubdate is None:
        return ""
    year = _text(pubdate.find("Year"))
    if year:
        return year
    m = re.search(r"\b(\d{4})\b", _text(pubdate.find("MedlineDate")))
    return m.group(1) if m else ""


def _parse_article(pa: ET.Element) -> Record:
    mc = pa.find("MedlineCitation")
    art = mc.find("Article") if mc is not None else None
    if mc is None or art is None:
        raise PubMedError("PubmedArticle without MedlineCitation/Article")
    journal = art.find("Journal")
    ji = journal.find("JournalIssue") if journal is not None else None
    journal_name = ""
    if journal is not None:
        journal_name = _text(journal.find("ISOAbbreviation")) or _text(journal.find("Title"))
    return Record(
        pmid=_text(mc.find("PMID")),
        doi=_doi(pa.find("PubmedData/ArticleIdList"), art),
        title=_text(art.find("ArticleTitle")),
        authors=_authors(art.find("AuthorList")),
        journal=journal_name,
        year=_year(ji.find("PubDate") if ji is not None else None),
        volume=_text(ji.find("Volume")) if ji is not None else "",
        issue=_text(ji.find("Issue")) if ji is not None else "",
        pages=_text(art.find("Pagination/MedlinePgn")),
        abstract=_abstract(art),
    )


def _parse_book_article(pba: ET.Element) -> Record:
    bd = pba.find("BookDocument")
    if bd is None:
        raise PubMedError("PubmedBookArticle without BookDocument")
    book = bd.find("Book")
    return Record(
        pmid=_text(bd.find("PMID")),
        doi=_doi(bd.find("ArticleIdList"), bd),
        title=_text(bd.find("ArticleTitle")) or (_text(book.find("BookTitle")) if book is not None else ""),
        authors=_authors(bd.find("AuthorList")),
        journal=_text(book.find("BookTitle")) if book is not None else "",
        year=_year(book.find("PubDate")) if book is not None else "",
        abstract=_abstract(bd),
    )


def parse_pubmed_xml(xml_data: bytes | str) -> list[Record]:
    """Parse an efetch PubMed XML document into records (journal and book records)."""
    try:
        root = ET.fromstring(xml_data)
    except ET.ParseError as exc:
        raise PubMedError(f"could not parse PubMed XML: {exc}") from exc
    records: list[Record] = []
    for child in root:
        if child.tag == "PubmedArticle":
            records.append(_parse_article(child))
        elif child.tag == "PubmedBookArticle":
            records.append(_parse_book_article(child))
    return records


# ------------------------------------------------------------------ client

Transport = Callable[[str, dict[str, str]], bytes]


def _urllib_transport(url: str, params: dict[str, str]) -> bytes:
    data = urllib.parse.urlencode(params).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        method="POST",
        headers={"User-Agent": f"{DEFAULT_TOOL}/{__version__} (Python urllib)"},
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        body: bytes = resp.read()
        return body


class RateLimiter:
    """Simple spacing limiter: at most ``per_second`` calls per second."""

    def __init__(self, per_second: float, clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep) -> None:
        self.interval = 1.0 / per_second
        self._clock = clock
        self._sleep = sleep
        self._last: float | None = None

    def wait(self) -> None:
        now = self._clock()
        if self._last is not None:
            remaining = self.interval - (now - self._last)
            if remaining > 0:
                self._sleep(remaining)
                now = self._clock()
        self._last = now


@dataclass
class SearchResult:
    query: str
    identified: int  # total number of hits in PubMed
    pmids: list[str]


class PubMedClient:
    """Thin E-utilities client with rate limiting and retries."""

    def __init__(
        self,
        api_key: str | None = None,
        email: str | None = None,
        tool: str = DEFAULT_TOOL,
        transport: Transport | None = None,
        max_retries: int = 3,
        limiter: RateLimiter | None = None,
    ) -> None:
        self.api_key = api_key if api_key is not None else os.environ.get("NCBI_API_KEY") or None
        self.email = email if email is not None else os.environ.get("NCBI_EMAIL") or None
        self.tool = tool
        self.transport = transport or _urllib_transport
        self.max_retries = max_retries
        self.limiter = limiter or RateLimiter(10 if self.api_key else 3)

    def _params(self, **extra: str) -> dict[str, str]:
        params = {"db": "pubmed", "tool": self.tool}
        if self.email:
            params["email"] = self.email
        if self.api_key:
            params["api_key"] = self.api_key
        params.update({k: v for k, v in extra.items() if v is not None})
        return params

    def _request(self, endpoint: str, params: dict[str, str]) -> bytes:
        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            self.limiter.wait()
            try:
                return self.transport(EUTILS_BASE + endpoint, params)
            except urllib.error.HTTPError as exc:
                last_error = exc
                if exc.code not in (429, 500, 502, 503, 504):
                    break
            except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
                last_error = exc
            if attempt < self.max_retries:
                time.sleep(2**attempt)
        raise PubMedError(f"NCBI request to {endpoint} failed: {last_error}")

    def search(
        self,
        query: str,
        max_results: int = 20,
        since: str | None = None,
        until: str | None = None,
        datetype: str = "pdat",
    ) -> SearchResult:
        """Run esearch and return matching PMIDs (most recent first) plus the total hit count."""
        if not query.strip():
            raise ValueError("query must not be empty")
        if max_results < 0:
            raise ValueError("max_results must be >= 0")
        if max_results == 0:
            return self._count_only(query, since, until, datetype)
        date_params: dict[str, str] = {}
        if since or until:
            date_params = {
                "datetype": datetype,
                "mindate": normalize_date(since) if since else "1800/01/01",
                "maxdate": normalize_date(until) if until else "3000/12/31",
            }
        pmids: list[str] = []
        identified = 0
        retstart = 0
        while True:
            want = min(max_results - len(pmids), ESEARCH_PAGE)
            params = self._params(
                term=query,
                retmode="json",
                retmax=str(max(want, 0)),
                retstart=str(retstart),
                sort="pub_date",
                **date_params,
            )
            raw = self._request("esearch.fcgi", params)
            try:
                result = json.loads(raw)["esearchresult"]
            except (ValueError, KeyError) as exc:
                raise PubMedError("unexpected esearch response") from exc
            if "ERROR" in result:
                raise PubMedError(f"esearch error: {result['ERROR']}")
            identified = int(result.get("count", 0))
            ids = [str(i) for i in result.get("idlist", [])]
            pmids.extend(ids)
            retstart += len(ids)
            if len(pmids) >= max_results or not ids or retstart >= identified or retstart >= 10000:
                break
        return SearchResult(query=query, identified=identified, pmids=pmids[:max_results])

    def _count_only(
        self, query: str, since: str | None, until: str | None, datetype: str
    ) -> SearchResult:
        date_params: dict[str, str] = {}
        if since or until:
            date_params = {
                "datetype": datetype,
                "mindate": normalize_date(since) if since else "1800/01/01",
                "maxdate": normalize_date(until) if until else "3000/12/31",
            }
        raw = self._request("esearch.fcgi", self._params(term=query, retmode="json", retmax="0", **date_params))
        result = json.loads(raw)["esearchresult"]
        return SearchResult(query=query, identified=int(result.get("count", 0)), pmids=[])

    def fetch(self, pmids: list[str]) -> list[Record]:
        """Fetch full records for PMIDs via efetch (batched), preserving the PMID order."""
        by_pmid: dict[str, Record] = {}
        for start in range(0, len(pmids), EFETCH_BATCH):
            batch = pmids[start : start + EFETCH_BATCH]
            raw = self._request(
                "efetch.fcgi", self._params(id=",".join(batch), retmode="xml", rettype="abstract")
            )
            for rec in parse_pubmed_xml(raw):
                by_pmid[rec.pmid] = rec
        return [by_pmid[p] for p in pmids if p in by_pmid]


_DATE_RE = re.compile(r"^(\d{4})(?:[/-](\d{1,2})(?:[/-](\d{1,2}))?)?$")


def normalize_date(value: str) -> str:
    """Accept YYYY, YYYY/MM or YYYY/MM/DD (also with '-') and return YYYY/MM/DD-style for NCBI."""
    m = _DATE_RE.match(value.strip())
    if not m:
        raise ValueError(f"invalid date {value!r}; use YYYY, YYYY/MM or YYYY/MM/DD")
    parts = [m.group(1)]
    if m.group(2):
        parts.append(f"{int(m.group(2)):02d}")
    if m.group(3):
        parts.append(f"{int(m.group(3)):02d}")
    return "/".join(parts)
