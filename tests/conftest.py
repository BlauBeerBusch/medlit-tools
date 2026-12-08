from __future__ import annotations

from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def pubmed_xml() -> bytes:
    return (FIXTURES / "pubmed_sample.xml").read_bytes()


@pytest.fixture
def esearch_json() -> bytes:
    return (FIXTURES / "esearch_sample.json").read_bytes()
