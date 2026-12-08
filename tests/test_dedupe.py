from __future__ import annotations

from medlit.dedupe import dedupe
from medlit.records import Record


def test_dedupe_by_pmid_doi_title() -> None:
    a = Record(pmid="1", doi="10.1/a", title="Alpha study")
    a_dup_pmid = Record(pmid="1", title="Alpha study (different spelling)")
    b = Record(doi="https://doi.org/10.1/B", title="Beta")
    b_dup_doi = Record(doi="10.1/b", title="Beta study")
    c = Record(title="Gamma: a review.")
    c_dup_title = Record(title="gamma a review")
    unique, stats = dedupe([a, a_dup_pmid, b, b_dup_doi, c, c_dup_title])
    assert [r.title for r in unique] == ["Alpha study", "Beta", "Gamma: a review."]
    assert stats.total_input == 6
    assert stats.duplicates_removed == 3
    assert stats.remaining == 3
    assert stats.removed_by == {"pmid": 1, "doi": 1, "title": 1}


def test_different_pmids_not_merged_by_title() -> None:
    r1 = Record(pmid="1", title="Same title")
    r2 = Record(pmid="2", title="Same title")
    unique, stats = dedupe([r1, r2])
    assert len(unique) == 2
    assert stats.duplicates_removed == 0


def test_doi_match_when_one_record_lacks_pmid() -> None:
    r1 = Record(pmid="10", doi="10.5/x", title="T")
    r2 = Record(doi="10.5/x", title="Other")
    unique, _ = dedupe([r1, r2])
    assert len(unique) == 1


def test_duplicate_fills_missing_fields() -> None:
    r1 = Record(pmid="7", title="Paper")
    r2 = Record(pmid="7", doi="10.7/p", abstract="Abstract text", authors=["Doe J"])
    unique, _ = dedupe([r1, r2])
    assert unique[0].doi == "10.7/p"
    assert unique[0].abstract == "Abstract text"
    assert unique[0].authors == ["Doe J"]
    assert r1.doi == ""  # input not mutated
