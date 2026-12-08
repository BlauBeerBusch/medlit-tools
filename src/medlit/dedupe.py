"""Duplicate removal across one or more result files.

Matching order: PMID, then DOI, then normalized title. Two records are only compared
on a weaker key if at least one of them lacks the stronger key, so two records with
different PMIDs are never merged just because their titles look alike.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .records import Record, normalize_doi, normalize_title


@dataclass
class DedupeStats:
    total_input: int = 0
    duplicates_removed: int = 0
    remaining: int = 0
    removed_by: dict[str, int] = field(default_factory=lambda: {"pmid": 0, "doi": 0, "title": 0})


def _keys(rec: Record) -> tuple[str, str, str]:
    return rec.pmid.strip(), normalize_doi(rec.doi), normalize_title(rec.title)


def _fill_missing(kept: Record, dup: Record) -> None:
    """Enrich the kept record with fields only present in the duplicate."""
    for name in ("pmid", "doi", "title", "journal", "year", "volume", "issue", "pages", "abstract"):
        if not getattr(kept, name) and getattr(dup, name):
            setattr(kept, name, getattr(dup, name))
    if not kept.authors and dup.authors:
        kept.authors = list(dup.authors)


def dedupe(records: list[Record]) -> tuple[list[Record], DedupeStats]:
    """Return unique records (first occurrence kept) and statistics."""
    kept: list[Record] = []
    kept_keys: list[tuple[str, str, str]] = []
    stats = DedupeStats(total_input=len(records))

    for rec in records:
        pmid, doi, title = _keys(rec)
        match_index: int | None = None
        match_by = ""
        for i, (k_pmid, k_doi, k_title) in enumerate(kept_keys):
            if pmid and k_pmid:
                if pmid == k_pmid:
                    match_index, match_by = i, "pmid"
                    break
                continue  # both have PMIDs and they differ -> distinct records
            if doi and k_doi:
                if doi == k_doi:
                    match_index, match_by = i, "doi"
                    break
                continue
            if title and k_title and title == k_title:
                match_index, match_by = i, "title"
                break
        if match_index is None:
            kept.append(Record.from_dict(rec.to_dict()))
            kept_keys.append((pmid, doi, title))
        else:
            _fill_missing(kept[match_index], rec)
            kept_keys[match_index] = _keys(kept[match_index])
            stats.duplicates_removed += 1
            stats.removed_by[match_by] += 1

    stats.remaining = len(kept)
    return kept, stats
