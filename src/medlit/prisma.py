"""Simple PRISMA-style flow counts: identified, duplicates removed, remaining."""

from __future__ import annotations

from dataclasses import dataclass

from .dedupe import DedupeStats, dedupe
from .records import Record, ResultSet


@dataclass
class SourceCount:
    label: str
    query: str | None
    retrieved: int
    identified: int | None  # total PubMed hits, if known


def prisma_counts(sets: list[ResultSet], labels: list[str]) -> tuple[list[SourceCount], DedupeStats]:
    sources = [
        SourceCount(label=label, query=s.query, retrieved=len(s.records), identified=s.identified)
        for s, label in zip(sets, labels)
    ]
    merged: list[Record] = []
    for s in sets:
        merged.extend(s.records)
    _, stats = dedupe(merged)
    return sources, stats


def render_prisma(sources: list[SourceCount], stats: DedupeStats) -> str:
    width = max([len(s.label) for s in sources] + [6])
    lines = ["PRISMA-style counts", "", "Identification"]
    for s in sources:
        q = f'  query: "{s.query}"' if s.query else ""
        hits = f", PubMed hits: {s.identified}" if s.identified is not None else ""
        lines.append(f"  {s.label:<{width}}  records retrieved: {s.retrieved}{hits}{q}")
    total_hits = [s.identified for s in sources if s.identified is not None]
    lines.append(f"  {'Total':<{width}}  records retrieved: {stats.total_input}")
    if total_hits and len(total_hits) == len(sources):
        lines.append(f"  {'':<{width}}  PubMed hits (sum of queries): {sum(total_hits)}")
    lines += [
        "",
        "Duplicates",
        f"  Duplicates removed: {stats.duplicates_removed}"
        f"  (by PMID: {stats.removed_by['pmid']}, by DOI: {stats.removed_by['doi']},"
        f" by title: {stats.removed_by['title']})",
        "",
        "Screening",
        f"  Records remaining after duplicates removed: {stats.remaining}",
    ]
    return "\n".join(lines) + "\n"
