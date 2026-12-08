from __future__ import annotations

import json
from pathlib import Path

import pytest

from medlit import cli
from medlit.pubmed import PubMedClient, RateLimiter
from medlit.records import Record, ResultSet, load_results, save_results


def test_json_roundtrip(tmp_path: Path) -> None:
    rs = ResultSet(records=[Record(pmid="1", authors=["A B", "C D"], title="T")], query="q", identified=9)
    p = tmp_path / "r.json"
    save_results(rs, p)
    loaded = load_results(p)
    assert loaded.query == "q" and loaded.identified == 9
    assert loaded.records[0].authors == ["A B", "C D"]


def test_csv_roundtrip_with_sidecar(tmp_path: Path) -> None:
    rs = ResultSet(records=[Record(pmid="1", authors=["A B", "C D"], title="T, with comma")], query="q", identified=3)
    p = tmp_path / "r.csv"
    save_results(rs, p)
    assert (tmp_path / "r.csv.meta.json").exists()
    loaded = load_results(p)
    assert loaded.query == "q" and loaded.identified == 3
    assert loaded.records[0].authors == ["A B", "C D"]
    assert loaded.records[0].title == "T, with comma"


def _write(path: Path, query: str, identified: int, records: list[Record]) -> None:
    save_results(ResultSet(records=records, query=query, identified=identified), path)


def test_dedupe_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    a = tmp_path / "a.json"
    b = tmp_path / "b.json"
    _write(a, "query a", 50, [Record(pmid="1", title="One"), Record(pmid="2", title="Two")])
    _write(b, "query b", 70, [Record(pmid="2", title="Two"), Record(title="Three")])
    out = tmp_path / "merged.json"
    assert cli.main(["dedupe", str(a), str(b), "-o", str(out)]) == 0
    merged = load_results(out)
    assert [r.pmid for r in merged.records] == ["1", "2", ""]
    err = capsys.readouterr().err
    assert "duplicates removed: 1" in err


def test_prisma_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    a = tmp_path / "a.json"
    b = tmp_path / "b.json"
    _write(a, "query a", 50, [Record(pmid="1", title="One"), Record(pmid="2", title="Two")])
    _write(b, "query b", 70, [Record(pmid="2", title="Two"), Record(title="Three")])
    assert cli.main(["prisma", str(a), str(b)]) == 0
    out = capsys.readouterr().out
    assert "records retrieved: 2, PubMed hits: 50" in out
    assert "PubMed hits (sum of queries): 120" in out
    assert "Duplicates removed: 1" in out
    assert "Records remaining after duplicates removed: 3" in out


def test_refs_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    a = tmp_path / "a.json"
    _write(a, "q", 1, [Record(pmid="1", title="One.", authors=["Doe J"], journal="J", year="2020")])
    assert cli.main(["refs", str(a), "--format", "text"]) == 0
    assert capsys.readouterr().out == "1. Doe J. One. J. 2020. PMID: 1.\n"


def test_search_cli_offline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, esearch_json: bytes, pubmed_xml: bytes
) -> None:
    def fake(url: str, params: dict[str, str]) -> bytes:
        return esearch_json if url.endswith("esearch.fcgi") else pubmed_xml

    monkeypatch.setattr(
        cli, "PubMedClient", lambda email=None: PubMedClient(transport=fake, limiter=RateLimiter(1000), api_key="")
    )
    out = tmp_path / "s.json"
    assert cli.main(["search", "example", "-n", "4", "-o", str(out)]) == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["query"] == "example"
    assert data["identified"] == 42
    assert len(data["records"]) == 4
    assert data["records"][0]["pmid"] == "10000001"


def test_bad_date_returns_error(capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        cli, "PubMedClient", lambda email=None: PubMedClient(transport=lambda u, p: b"{}", limiter=RateLimiter(1000), api_key="")
    )
    assert cli.main(["search", "x", "--since", "yesterday"]) == 1
    assert "invalid date" in capsys.readouterr().err
