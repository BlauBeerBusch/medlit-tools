# medlit-tools

A small, dependency-free command-line helper for **medical literature searches** in PubMed,
meant for systematic or retrospective study work:

- `medlit search` queries PubMed through the NCBI E-utilities (`esearch` + `efetch`) and saves the
  results as JSON or CSV (PMID, DOI, title, authors, journal, year, volume, issue, pages, abstract).
- `medlit dedupe` merges several result files and removes duplicates by PMID, then DOI, then normalized title.
- `medlit refs` renders a numbered reference list in Vancouver/ICMJE style (Markdown or plain text),
  or exports BibTeX.
- `medlit prisma` prints simple PRISMA-style counts: records identified per query, duplicates removed,
  records remaining.

Requires Python 3.10+ and only the standard library.

> **Disclaimer:** This tool is generic literature tooling. It is **not medical advice**. It only handles
> public bibliographic metadata from PubMed. **Do not use it with patient data** or other confidential information.

## Install

```bash
git clone https://github.com/BlauBeerBusch/medlit-tools.git
cd medlit-tools
python -m pip install .
```

For development (runs the tests):

```bash
python -m pip install -e ".[dev]"
pytest
```

## Examples

```bash
# Search PubMed (default: 20 most recent records) and save as JSON
medlit search "sternal wound infection" --max-results 5 -o swi.json

# Restrict to a publication date range and save as CSV (format chosen by file extension)
medlit search "negative pressure wound therapy AND sternum" --since 2015 --until 2024/12 -o npwt.csv

# Merge searches and remove duplicates
medlit dedupe swi.json npwt.csv -o merged.json

# Numbered Vancouver reference list (Markdown), plain text, or BibTeX
medlit refs merged.json
medlit refs merged.json --format text
medlit refs merged.json --format bibtex -o merged.bib

# PRISMA-style counts
medlit prisma swi.json npwt.csv
```

Example reference output (Vancouver style):

```text
1. Author AA, Author BB. Article title. J Example. 2024;12(3):101-9. doi:10.1000/example. PMID: 10000001.
```

Output files are JSON objects with `query`, `identified` (total PubMed hits for the query) and `records`.
CSV output stores the same metadata in a small sidecar file `<name>.csv.meta.json`, which `prisma` uses.

### Duplicate rules

Two records are duplicates if they share a PMID. If at least one of them has no PMID, they are compared
by DOI (case-insensitive, URL prefixes ignored); if a DOI is missing too, by normalized title
(lower case, accents and punctuation removed). Two records with *different* PMIDs are never merged.

## NCBI usage policy

`medlit search` uses the public NCBI E-utilities. Please follow the
[NCBI E-utilities usage guidelines](https://www.ncbi.nlm.nih.gov/books/NBK25497/):

- Without an API key, NCBI allows **at most 3 requests per second**; with an API key, 10 per second.
  `medlit` spaces its requests accordingly.
- Set `NCBI_API_KEY` to use an API key (from your NCBI account).
- NCBI asks users to provide a `tool` name and a contact `email` so they can reach you if a script causes problems.
  `medlit` always sends `tool=medlit`; set `NCBI_EMAIL` (or pass `--email`) to include your email.
- Run large searches outside peak hours (US daytime on weekdays) and avoid unnecessary repeated queries.

```bash
export NCBI_EMAIL="you@example.org"
export NCBI_API_KEY="your-ncbi-api-key"   # optional
```

## License

[MIT](LICENSE) © 2026 Sebastian Al-Habib
