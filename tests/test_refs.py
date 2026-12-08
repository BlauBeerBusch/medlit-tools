from __future__ import annotations

from medlit.records import Record
from medlit.refs import format_vancouver, render_reference_list


def _rec(n_authors: int) -> Record:
    return Record(
        pmid="123",
        doi="10.1/x",
        title="A title without final dot",
        authors=[f"Author{i} A" for i in range(1, n_authors + 1)],
        journal="J Example",
        year="2024",
        volume="10",
        issue="2",
        pages="15-20",
    )


def test_vancouver_full() -> None:
    assert (
        format_vancouver(_rec(2))
        == "Author1 A, Author2 A. A title without final dot. J Example. 2024;10(2):15-20. doi:10.1/x. PMID: 123."
    )


def test_vancouver_more_than_six_authors() -> None:
    text = format_vancouver(_rec(8))
    assert text.startswith("Author1 A, Author2 A, Author3 A, Author4 A, Author5 A, Author6 A, et al. ")
    assert "Author7" not in text


def test_vancouver_exactly_six_authors_no_et_al() -> None:
    assert "et al." not in format_vancouver(_rec(6))


def test_vancouver_markdown_italic_journal() -> None:
    assert "*J Example*" in format_vancouver(_rec(1), markdown=True)


def test_missing_fields_are_skipped() -> None:
    rec = Record(title="Only a title.", year="2020")
    assert format_vancouver(rec) == "Only a title. 2020."


def test_numbered_list() -> None:
    out = render_reference_list([_rec(1), _rec(1)], "text")
    lines = out.splitlines()
    assert lines[0].startswith("1. ") and lines[1].startswith("2. ")


def test_bibtex() -> None:
    r1 = Record(pmid="1", doi="10.1/a&b", title="Title & more.", authors=["Müller A", "Smith JR"],
                journal="J Ex", year="2024", volume="1", issue="2", pages="10-12")
    r2 = Record(pmid="2", title="Second", authors=["Müller B"], year="2024")
    out = render_reference_list([r1, r2], "bibtex")
    assert out.startswith("@article{muller2024,")
    assert "@article{muller2024a," in out
    assert "author = {Müller A and Smith JR}" in out
    assert r"doi = {10.1/a\&b}" in out
    assert "pages = {10--12}" in out
    assert r"title = {Title \& more}" in out
