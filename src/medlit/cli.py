"""Command-line interface: ``medlit search | dedupe | refs | prisma``."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .dedupe import dedupe
from .prisma import prisma_counts, render_prisma
from .pubmed import PubMedClient, PubMedError
from .records import Record, ResultSet, load_results, save_results
from .refs import render_reference_list


def _add_output(p: argparse.ArgumentParser) -> None:
    p.add_argument("-o", "--output", help="output file ('-' or omitted: stdout)")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="medlit",
        description="Medical literature search helper for PubMed (generic literature tooling, no patient data).",
    )
    parser.add_argument("--version", action="version", version=f"medlit {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    s = sub.add_parser("search", help="search PubMed via NCBI E-utilities")
    s.add_argument("query", help='PubMed query, e.g. "sternal wound infection"')
    s.add_argument("--since", help="start of publication date range: YYYY, YYYY/MM or YYYY/MM/DD")
    s.add_argument("--until", help="end of publication date range: YYYY, YYYY/MM or YYYY/MM/DD")
    s.add_argument("-n", "--max-results", type=int, default=20, help="maximum records to fetch (default: 20)")
    s.add_argument("--format", choices=["json", "csv"], help="output format (default: by extension, else json)")
    s.add_argument("--email", help="contact email sent to NCBI (or set NCBI_EMAIL)")
    _add_output(s)

    d = sub.add_parser("dedupe", help="merge result files and remove duplicates (PMID, DOI, title)")
    d.add_argument("files", nargs="+", help="result files (JSON or CSV)")
    d.add_argument("--format", choices=["json", "csv"], help="output format (default: by extension, else json)")
    _add_output(d)

    r = sub.add_parser("refs", help="render a numbered Vancouver reference list or BibTeX")
    r.add_argument("file", help="result file (JSON or CSV)")
    r.add_argument("--format", choices=["markdown", "text", "bibtex"], default="markdown")
    _add_output(r)

    p = sub.add_parser("prisma", help="print PRISMA-style counts for one or more result files")
    p.add_argument("files", nargs="+", help="result files (JSON or CSV), one per search")
    return parser


def _write_text(text: str, output: str | None) -> None:
    if output and output != "-":
        Path(output).write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)


def cmd_search(args: argparse.Namespace) -> int:
    client = PubMedClient(email=args.email)
    found = client.search(args.query, max_results=args.max_results, since=args.since, until=args.until)
    records = client.fetch(found.pmids)
    rs = ResultSet(
        records=records,
        query=args.query,
        identified=found.identified,
        extra_meta={
            "source": "pubmed",
            "date_range": {"since": args.since, "until": args.until},
            "medlit_version": __version__,
        },
    )
    save_results(rs, args.output, args.format)
    print(
        f"PubMed hits: {found.identified}; records saved: {len(records)}"
        + (f" -> {args.output}" if args.output and args.output != "-" else ""),
        file=sys.stderr,
    )
    return 0


def cmd_dedupe(args: argparse.Namespace) -> int:
    sets = [load_results(f) for f in args.files]
    merged: list[Record] = []
    for s in sets:
        merged.extend(s.records)
    unique, stats = dedupe(merged)
    queries = [s.query for s in sets if s.query]
    rs = ResultSet(records=unique, extra_meta={"source": "dedupe", "inputs": list(args.files)})
    if queries:
        rs.extra_meta["queries"] = queries
    save_results(rs, args.output, args.format)
    print(
        f"Input records: {stats.total_input}; duplicates removed: {stats.duplicates_removed}; "
        f"remaining: {stats.remaining}",
        file=sys.stderr,
    )
    return 0


def cmd_refs(args: argparse.Namespace) -> int:
    rs = load_results(args.file)
    _write_text(render_reference_list(rs.records, args.format), args.output)
    return 0


def cmd_prisma(args: argparse.Namespace) -> int:
    sets = [load_results(f) for f in args.files]
    sources, stats = prisma_counts(sets, list(args.files))
    sys.stdout.write(render_prisma(sources, stats))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    handlers = {"search": cmd_search, "dedupe": cmd_dedupe, "refs": cmd_refs, "prisma": cmd_prisma}
    try:
        return handlers[args.command](args)
    except (PubMedError, ValueError, OSError) as exc:
        print(f"medlit: error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
