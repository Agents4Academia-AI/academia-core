"""Offline tests for resolve: id parsing/normalisation and resolve_ref logic
(all source calls mocked; no network)."""

import pytest

from academia_core.resolve import resolve_ref, title_similarity
from academia_core.sources import arxiv, crossref
from academia_core.models import Paper


# ── id normalisation ────────────────────────────────────────────────────────────

@pytest.mark.parametrize("raw,expected", [
    ("10.1038/nature12373", "10.1038/nature12373"),
    ("https://doi.org/10.1038/Nature12373", "10.1038/nature12373"),
    ("http://dx.doi.org/10.1101/2024.01.01.573000", "10.1101/2024.01.01.573000"),
    ("doi:10.1016/j.cell.2023.01.001", "10.1016/j.cell.2023.01.001"),
    ("  10.5555/x  ", "10.5555/x"),
    ("not-a-doi", None),
    ("10.1234", None),                       # no suffix
    ("", None),
])
def test_normalize_doi(raw, expected):
    assert crossref.normalize_doi(raw) == expected


@pytest.mark.parametrize("raw,expected", [
    ("2308.08155", "2308.08155"),
    ("arxiv:2308.08155", "2308.08155"),
    ("arXiv:2308.08155v2", "2308.08155"),
    ("math.GT/0309136", "math.GT/0309136"),
    ("10.1038/nature12373", None),
    ("W2741809807", None),
    ("", None),
])
def test_normalize_arxiv_id(raw, expected):
    assert arxiv.normalize_id(raw) == expected


def test_title_similarity():
    assert title_similarity("Attention Is All You Need",
                            "Attention is all you need") == 1.0
    assert title_similarity("Attention Is All You Need",
                            "Sparse Mixture of Experts") < 0.2
    assert title_similarity("", "anything") == 0.0


# ── resolve_ref (mocked sources) ────────────────────────────────────────────────

CROSSREF_ITEM = {
    "DOI": "10.1000/demo",
    "title": ["A Great Paper on Retrieval"],
    "author": [{"given": "Ada", "family": "Lovelace"},
               {"given": "Alan", "family": "Turing"}],
    "published": {"date-parts": [[2024, 3]]},
}


def _paper(**kw):
    base = dict(id="openalex:W1", source="openalex",
                title="A Great Paper on Retrieval", abstract="", url="",
                year=2024, authors=["Ada Lovelace", "Alan Turing"],
                doi="https://doi.org/10.1000/demo")
    base.update(kw)
    return Paper(**base)


def test_resolve_by_doi(monkeypatch):
    monkeypatch.setattr(crossref, "fetch", lambda doi: CROSSREF_ITEM)
    from academia_core.sources import openalex
    monkeypatch.setattr(openalex, "fetch_doi", lambda doi: _paper())
    r = resolve_ref(doi="https://doi.org/10.1000/demo",
                    title="A Great Paper on Retrieval",
                    authors="Lovelace, Turing", year=2024)
    assert r["exists"] is True
    assert r["doi"] == "10.1000/demo"
    assert r["openalex_id"] == "openalex:W1"
    assert r["metadata_issues"] == []


def test_resolve_flags_metadata_mismatches(monkeypatch):
    monkeypatch.setattr(crossref, "fetch", lambda doi: CROSSREF_ITEM)
    from academia_core.sources import openalex
    monkeypatch.setattr(openalex, "fetch_doi", lambda doi: None)
    r = resolve_ref(doi="10.1000/demo", title="A Totally Different Paper Title",
                    authors=["Grace Hopper"], year=2019)
    assert r["exists"] is True
    issues = " | ".join(r["metadata_issues"])
    assert "title mismatch" in issues
    assert "year mismatch" in issues
    assert "hopper" in issues            # cited author not on record


def test_resolve_unregistered_doi(monkeypatch):
    monkeypatch.setattr(crossref, "fetch", lambda doi: None)
    from academia_core.sources import openalex
    monkeypatch.setattr(openalex, "fetch_doi", lambda doi: None)
    r = resolve_ref(doi="10.9999/ghost")
    assert r["exists"] is False
    assert any("not registered" in i for i in r["metadata_issues"])


def test_resolve_by_title_via_crossref(monkeypatch):
    monkeypatch.setattr(crossref, "search_bibliographic",
                        lambda q, rows=5: [CROSSREF_ITEM])
    r = resolve_ref(title="A Great Paper on Retrieval")
    assert r["exists"] is True
    assert r["doi"] == "10.1000/demo"
    assert r["resolved_year"] == 2024


def test_resolve_by_title_no_match(monkeypatch):
    monkeypatch.setattr(crossref, "search_bibliographic", lambda q, rows=5: [])
    monkeypatch.setattr(arxiv, "find_id_by_title", lambda t: None)
    r = resolve_ref(title="A Hallucinated Citation That Does Not Exist Anywhere")
    assert r["exists"] is False
    assert any("no record found" in i for i in r["metadata_issues"])


def test_resolve_by_arxiv_id(monkeypatch):
    p = _paper(id="arxiv:2308.08155", source="arxiv", year=2023, doi=None)
    monkeypatch.setattr(arxiv, "fetch_ids",
                        lambda ids, **kw: {"arxiv:2308.08155": p})
    r = resolve_ref(arxiv_id="arXiv:2308.08155v2")
    assert r["arxiv_id"] == "2308.08155"
    assert r["exists"] is True


def test_malformed_ids_reported():
    r = resolve_ref(doi="not a doi", arxiv_id="also wrong")
    assert r["exists"] is False
    assert any("malformed DOI" in i for i in r["metadata_issues"])
    assert any("malformed arXiv id" in i for i in r["metadata_issues"])
