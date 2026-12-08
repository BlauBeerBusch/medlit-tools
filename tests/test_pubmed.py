from __future__ import annotations

import urllib.error

import pytest

from medlit.pubmed import PubMedClient, PubMedError, RateLimiter, normalize_date, parse_pubmed_xml


def test_parse_pubmed_xml_fields(pubmed_xml: bytes) -> None:
    records = parse_pubmed_xml(pubmed_xml)
    assert [r.pmid for r in records] == ["10000001", "10000002", "10000003", "10000004"]
    first = records[0]
    assert first.doi == "10.1000/jes.2024.001"
    assert first.title == "Negative-pressure wound therapy & sternal healing: a randomized trial."
    assert first.authors == ["Müller A", "Smith JR"]
    assert first.journal == "J Example Surg"
    assert (first.year, first.volume, first.issue, first.pages) == ("2024", "12", "3", "101-9")
    assert first.abstract == "BACKGROUND: Background text.\nMETHODS: Methods text with 2."


def test_parse_medline_date_and_missing_fields(pubmed_xml: bytes) -> None:
    second, third = parse_pubmed_xml(pubmed_xml)[1:3]
    assert second.year == "2019"
    assert second.journal == "Example Medical Reviews"  # no ISO abbreviation -> full title
    assert second.doi == ""
    assert len(second.authors) == 8
    assert second.authors[-1] == "Example Study Group"
    assert third.authors == []
    assert third.abstract == ""


def test_parse_book_article(pubmed_xml: bytes) -> None:
    book = parse_pubmed_xml(pubmed_xml)[3]
    assert book.pmid == "10000004"
    assert book.doi == "10.1000/book.ch1"
    assert book.title == "A book chapter title"
    assert book.journal == "Example NCBI Book"
    assert book.year == "2020"
    assert book.authors == ["Bookauthor B"]


def test_parse_invalid_xml() -> None:
    with pytest.raises(PubMedError):
        parse_pubmed_xml(b"<not-closed>")


class FakeTransport:
    def __init__(self, esearch: bytes, efetch: bytes) -> None:
        self.esearch = esearch
        self.efetch = efetch
        self.calls: list[tuple[str, dict[str, str]]] = []

    def __call__(self, url: str, params: dict[str, str]) -> bytes:
        self.calls.append((url, dict(params)))
        return self.esearch if url.endswith("esearch.fcgi") else self.efetch


def _client(transport: FakeTransport, **kw: object) -> PubMedClient:
    limiter = RateLimiter(1000)  # no real sleeping in tests
    return PubMedClient(transport=transport, limiter=limiter, api_key=kw.get("api_key", ""), email=kw.get("email"))  # type: ignore[arg-type]


def test_search_and_fetch_offline(esearch_json: bytes, pubmed_xml: bytes) -> None:
    t = FakeTransport(esearch_json, pubmed_xml)
    client = _client(t, email="someone@example.org")
    found = client.search("example query", max_results=4, since="2020", until="2024/06")
    assert found.identified == 42
    assert found.pmids == ["10000001", "10000002", "10000003", "10000004"]
    url, params = t.calls[0]
    assert url.endswith("esearch.fcgi")
    assert params["term"] == "example query"
    assert params["tool"] == "medlit"
    assert params["email"] == "someone@example.org"
    assert params["mindate"] == "2020" and params["maxdate"] == "2024/06"
    assert params["datetype"] == "pdat"
    assert "api_key" not in params

    records = client.fetch(found.pmids)
    assert len(records) == 4
    assert t.calls[1][0].endswith("efetch.fcgi")
    assert t.calls[1][1]["id"] == "10000001,10000002,10000003,10000004"


def test_api_key_is_sent(esearch_json: bytes, pubmed_xml: bytes) -> None:
    t = FakeTransport(esearch_json, pubmed_xml)
    client = _client(t, api_key="KEY123")
    client.search("x", max_results=1)
    assert t.calls[0][1]["api_key"] == "KEY123"


def test_rate_limiter_spacing() -> None:
    now = [0.0]
    sleeps: list[float] = []

    def clock() -> float:
        return now[0]

    def sleep(s: float) -> None:
        sleeps.append(s)
        now[0] += s

    limiter = RateLimiter(3, clock=clock, sleep=sleep)
    limiter.wait()
    limiter.wait()
    limiter.wait()
    assert len(sleeps) == 2
    assert all(abs(s - 1 / 3) < 1e-9 for s in sleeps)


def test_retry_on_429(esearch_json: bytes, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("medlit.pubmed.time.sleep", lambda s: None)
    attempts = {"n": 0}

    def flaky(url: str, params: dict[str, str]) -> bytes:
        attempts["n"] += 1
        if attempts["n"] == 1:
            raise urllib.error.HTTPError(url, 429, "Too Many Requests", {}, None)  # type: ignore[arg-type]
        return esearch_json

    client = PubMedClient(transport=flaky, limiter=RateLimiter(1000), api_key="")
    assert client.search("x", max_results=2).identified == 42
    assert attempts["n"] == 2


def test_error_after_retries(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("medlit.pubmed.time.sleep", lambda s: None)

    def broken(url: str, params: dict[str, str]) -> bytes:
        raise urllib.error.URLError("offline")

    client = PubMedClient(transport=broken, limiter=RateLimiter(1000), api_key="", max_retries=1)
    with pytest.raises(PubMedError):
        client.search("x")


@pytest.mark.parametrize(
    "value,expected",
    [("2020", "2020"), ("2020/3", "2020/03"), ("2020-03-05", "2020/03/05")],
)
def test_normalize_date(value: str, expected: str) -> None:
    assert normalize_date(value) == expected


def test_normalize_date_invalid() -> None:
    with pytest.raises(ValueError):
        normalize_date("March 2020")
