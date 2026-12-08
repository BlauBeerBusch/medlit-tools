"""Record model and JSON/CSV input/output for literature search results."""

from __future__ import annotations

import csv
import json
import re
import unicodedata
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Iterable

RECORD_FIELDS: tuple[str, ...] = (
    "pmid",
    "doi",
    "title",
    "authors",
    "journal",
    "year",
    "volume",
    "issue",
    "pages",
    "abstract",
)
_AUTHOR_SEP = "; "


@dataclass
class Record:
    """One bibliographic record (public metadata only)."""

    pmid: str = ""
    doi: str = ""
    title: str = ""
    authors: list[str] = field(default_factory=list)
    journal: str = ""
    year: str = ""
    volume: str = ""
    issue: str = ""
    pages: str = ""
    abstract: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Record":
        kwargs: dict[str, Any] = {}
        for name in RECORD_FIELDS:
            value = data.get(name, "")
            if name == "authors":
                if isinstance(value, str):
                    value = [a.strip() for a in value.split(";") if a.strip()]
                kwargs[name] = list(value or [])
            else:
                kwargs[name] = "" if value is None else str(value).strip()
        return cls(**kwargs)


@dataclass
class ResultSet:
    """Records plus optional provenance (which query produced them)."""

    records: list[Record] = field(default_factory=list)
    query: str | None = None
    identified: int | None = None  # total PubMed hits for the query (esearch count)
    sources: list[str] = field(default_factory=list)
    extra_meta: dict[str, Any] = field(default_factory=dict)


# ---------------------------------------------------------------- normalization

_DOI_PREFIX = re.compile(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", re.IGNORECASE)


def normalize_doi(doi: str) -> str:
    """Lower-case a DOI and strip URL / 'doi:' prefixes."""
    return _DOI_PREFIX.sub("", doi.strip()).strip().lower()


def normalize_title(title: str) -> str:
    """Lower-case, strip accents and punctuation, collapse whitespace."""
    text = unicodedata.normalize("NFKD", title)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.casefold()
    text = re.sub(r"[^\w\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


# ---------------------------------------------------------------- file I/O


def _detect_format(path: Path, fmt: str | None) -> str:
    if fmt and fmt != "auto":
        return fmt
    return "csv" if path.suffix.lower() == ".csv" else "json"


def load_results(path: str | Path) -> ResultSet:
    """Load a result file written by ``medlit`` (JSON or CSV, chosen by extension)."""
    p = Path(path)
    if p.suffix.lower() == ".csv":
        rs = _load_csv(p)
    else:
        rs = _load_json(p)
    rs.sources = [str(p)]
    return rs


def _load_json(p: Path) -> ResultSet:
    with p.open(encoding="utf-8") as fh:
        data = json.load(fh)
    if isinstance(data, list):
        return ResultSet(records=[Record.from_dict(r) for r in data])
    if not isinstance(data, dict) or "records" not in data:
        raise ValueError(f"{p}: not a medlit JSON result file (missing 'records')")
    meta = {k: v for k, v in data.items() if k not in {"records", "query", "identified"}}
    return ResultSet(
        records=[Record.from_dict(r) for r in data["records"]],
        query=data.get("query"),
        identified=data.get("identified"),
        extra_meta=meta,
    )


def _load_csv(p: Path) -> ResultSet:
    with p.open(encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))
    meta_path = p.with_suffix(p.suffix + ".meta.json")
    query: str | None = None
    identified: int | None = None
    if meta_path.exists():
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        query = meta.get("query")
        identified = meta.get("identified")
    return ResultSet(records=[Record.from_dict(r) for r in rows], query=query, identified=identified)


def save_results(rs: ResultSet, path: str | Path | None, fmt: str | None = None) -> str:
    """Write a result set as JSON or CSV. ``path=None`` or '-' writes JSON/CSV text to stdout
    and returns it; otherwise returns the empty string."""
    import sys

    if path is None or str(path) == "-":
        text = _to_csv_text(rs) if fmt == "csv" else _to_json_text(rs)
        sys.stdout.write(text)
        return text
    p = Path(path)
    chosen = _detect_format(p, fmt)
    if chosen == "csv":
        p.write_text(_to_csv_text(rs), encoding="utf-8")
        meta = _meta(rs)
        if meta:
            p.with_suffix(p.suffix + ".meta.json").write_text(
                json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
    elif chosen == "json":
        p.write_text(_to_json_text(rs), encoding="utf-8")
    else:
        raise ValueError(f"unknown output format: {chosen}")
    return ""


def _meta(rs: ResultSet) -> dict[str, Any]:
    meta: dict[str, Any] = dict(rs.extra_meta)
    if rs.query is not None:
        meta["query"] = rs.query
    if rs.identified is not None:
        meta["identified"] = rs.identified
    return meta


def _to_json_text(rs: ResultSet) -> str:
    data = _meta(rs)
    data["records"] = [r.to_dict() for r in rs.records]
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def _to_csv_text(rs: ResultSet) -> str:
    import io

    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=list(RECORD_FIELDS), lineterminator="\n")
    writer.writeheader()
    for r in rs.records:
        row = r.to_dict()
        row["authors"] = _AUTHOR_SEP.join(r.authors)
        writer.writerow(row)
    return buf.getvalue()


def merge_records(sets: Iterable[ResultSet]) -> list[Record]:
    merged: list[Record] = []
    for s in sets:
        merged.extend(s.records)
    return merged
