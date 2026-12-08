"""Reference lists in Vancouver/ICMJE style (Markdown or plain text) and BibTeX export."""

from __future__ import annotations

import re
import unicodedata

from .records import Record

MAX_AUTHORS = 6


def _end_with_period(text: str) -> str:
    text = text.strip()
    if not text:
        return ""
    return text if text[-1] in ".?!" else text + "."


def format_authors(authors: list[str], max_authors: int = MAX_AUTHORS) -> str:
    """Vancouver: list all authors if <= 6, otherwise the first 6 followed by 'et al.'."""
    if not authors:
        return ""
    if len(authors) > max_authors:
        return ", ".join(authors[:max_authors]) + ", et al."
    return ", ".join(authors)


def format_vancouver(rec: Record, markdown: bool = False) -> str:
    """Render one reference without the leading number.

    Pattern: Authors. Title. Journal. Year;Volume(Issue):Pages. doi:XX. PMID: YY.
    """
    parts: list[str] = []
    authors = format_authors(rec.authors)
    if authors:
        parts.append(_end_with_period(authors))
    if rec.title:
        parts.append(_end_with_period(rec.title))
    source = ""
    if rec.journal:
        journal = f"*{rec.journal}*" if markdown else rec.journal
        source = journal + "."
    locator = rec.year
    if rec.volume or rec.issue:
        locator += f";{rec.volume}"
        if rec.issue:
            locator += f"({rec.issue})"
    if rec.pages:
        locator += f":{rec.pages}"
    if locator:
        source = f"{source} {locator}." if source else f"{locator}."
    if source:
        parts.append(source.strip())
    if rec.doi:
        parts.append(f"doi:{rec.doi}.")
    if rec.pmid:
        parts.append(f"PMID: {rec.pmid}.")
    return " ".join(parts)


def render_reference_list(records: list[Record], style: str = "markdown") -> str:
    """Numbered reference list. style: 'markdown', 'text' or 'bibtex'."""
    if style == "bibtex":
        return render_bibtex(records)
    if style not in ("markdown", "text"):
        raise ValueError(f"unknown reference style: {style}")
    markdown = style == "markdown"
    lines = [f"{i}. {format_vancouver(r, markdown=markdown)}" for i, r in enumerate(records, 1)]
    return "\n".join(lines) + ("\n" if lines else "")


# ------------------------------------------------------------------ BibTeX

_BIBTEX_ESCAPE = {
    "&": r"\&",
    "%": r"\%",
    "$": r"\$",
    "#": r"\#",
    "_": r"\_",
}


def _bib_escape(text: str) -> str:
    text = text.replace("{", "(").replace("}", ")")
    return "".join(_BIBTEX_ESCAPE.get(ch, ch) for ch in text)


def _ascii(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in text if not unicodedata.combining(ch) and ch.isascii())


def _cite_keys(records: list[Record]) -> list[str]:
    keys: list[str] = []
    used: dict[str, int] = {}
    for r in records:
        first = r.authors[0].split()[0] if r.authors else ""
        base = re.sub(r"[^A-Za-z0-9]", "", _ascii(first)).lower()
        if not base:
            base = f"pmid{r.pmid}" if r.pmid else "ref"
        key = f"{base}{r.year}" if r.year and not base.startswith("pmid") else base
        if key in used:
            used[key] += 1
            key = f"{key}{chr(ord('a') + used[key] - 1)}" if used[key] <= 26 else f"{key}{used[key]}"
        else:
            used[key] = 0
        keys.append(key)
    return keys


def render_bibtex(records: list[Record]) -> str:
    entries: list[str] = []
    for key, r in zip(_cite_keys(records), records):
        fields: list[tuple[str, str]] = []
        if r.authors:
            fields.append(("author", " and ".join(r.authors)))
        if r.title:
            fields.append(("title", r.title.rstrip(".")))
        if r.journal:
            fields.append(("journal", r.journal))
        for name in ("year", "volume"):
            if getattr(r, name):
                fields.append((name, getattr(r, name)))
        if r.issue:
            fields.append(("number", r.issue))
        if r.pages:
            fields.append(("pages", r.pages.replace("-", "--") if "--" not in r.pages else r.pages))
        if r.doi:
            fields.append(("doi", r.doi))
        if r.pmid:
            fields.append(("pmid", r.pmid))
        if r.abstract:
            fields.append(("abstract", r.abstract.replace("\n", " ")))
        body = ",\n".join(f"  {name} = {{{_bib_escape(value)}}}" for name, value in fields)
        entries.append(f"@article{{{key},\n{body}\n}}")
    return "\n\n".join(entries) + ("\n" if entries else "")
