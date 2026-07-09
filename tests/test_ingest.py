"""Offline tests for the ingest cascade's dispatch logic — which channel
handles which input type. No network."""

import pytest

import academia_core.ingest as ingest


# ── parse_ref dispatch ──────────────────────────────────────────────────────────

@pytest.mark.parametrize("ref,kind,value", [
    ("arxiv:2308.08155", "arxiv", "2308.08155"),
    ("2308.08155v2", "arxiv", "2308.08155"),
    ("https://arxiv.org/abs/2308.08155", "arxiv", "2308.08155"),
    ("https://arxiv.org/pdf/2401.00001", "arxiv", "2401.00001"),
    ("10.1101/2024.01.01.573000", "doi", "10.1101/2024.01.01.573000"),
    ("doi:10.1038/nature12373", "doi", "10.1038/nature12373"),
    ("https://doi.org/10.1038/nature12373", "doi", "10.1038/nature12373"),
    ("https://example.org/papers/foo.pdf", "url",
     "https://example.org/papers/foo.pdf"),
    ("https://example.org/article/42", "url", "https://example.org/article/42"),
])
def test_parse_ref(ref, kind, value):
    assert ingest.parse_ref(ref) == (kind, value)


def test_parse_ref_local_pdf(tmp_path):
    p = tmp_path / "paper.pdf"
    p.write_bytes(b"%PDF-1.4 fake")
    assert ingest.parse_ref(str(p)) == ("pdf", str(p))
    assert ingest.parse_ref(p) == ("pdf", str(p))


def test_parse_ref_rejects_garbage():
    with pytest.raises(ValueError):
        ingest.parse_ref("just some words")
    with pytest.raises(ValueError):
        ingest.parse_ref("")


# ── fetch_fulltext routes to the right cascade ──────────────────────────────────

@pytest.fixture
def no_cache(monkeypatch, tmp_path):
    from academia_core import config
    monkeypatch.setattr(config, "FULLTEXT_CACHE", tmp_path / "ft")
    return tmp_path


def test_arxiv_ref_uses_arxiv_cascade(monkeypatch, no_cache):
    called = {}

    def fake(aid):
        called["aid"] = aid
        return "FULL TEXT", "arxiv"

    monkeypatch.setattr(ingest, "_fetch_arxiv", fake)
    text, channel = ingest.fetch_fulltext_with_source("arxiv:2308.08155",
                                                      use_cache=False)
    assert (text, channel) == ("FULL TEXT", "arxiv")
    assert called["aid"] == "2308.08155"


def test_doi_ref_uses_doi_cascade(monkeypatch, no_cache):
    monkeypatch.setattr(ingest, "_fetch_doi",
                        lambda doi: (f"text-for-{doi}", "unpaywall"))
    text, channel = ingest.fetch_fulltext_with_source(
        "https://doi.org/10.1038/nature12373", use_cache=False)
    assert text == "text-for-10.1038/nature12373"
    assert channel == "unpaywall"


def test_url_ref_uses_url_fetch(monkeypatch, no_cache):
    monkeypatch.setattr(ingest, "_fetch_url", lambda u: ("web text", "url_html"))
    assert ingest.fetch_fulltext("https://example.org/article/42",
                                 use_cache=False) == "web text"


def test_local_pdf_read_directly(monkeypatch, no_cache, tmp_path):
    p = tmp_path / "local.pdf"
    p.write_bytes(b"%PDF-1.4")
    monkeypatch.setattr(ingest, "_pdf_text", lambda content, max_pages=14: "pdf text")
    text, channel = ingest.fetch_fulltext_with_source(str(p))
    assert (text, channel) == ("pdf text", "local_pdf")


def test_cache_hit_skips_fetch(monkeypatch, no_cache):
    def boom(aid):
        raise AssertionError("network cascade must not run on a cache hit")

    monkeypatch.setattr(ingest, "_fetch_arxiv",
                        lambda aid: ("fresh text", "arxiv"))
    # first call fetches and caches
    assert ingest.fetch_fulltext("arxiv:2308.08155") == "fresh text"
    # second call must come from cache
    monkeypatch.setattr(ingest, "_fetch_arxiv", boom)
    text, channel = ingest.fetch_fulltext_with_source("arxiv:2308.08155")
    assert (text, channel) == ("fresh text", "cache")


def test_pdf_magic_check_rejects_html():
    assert ingest._pdf_text(b"<html>login please</html>") is None


def test_html_to_text_strips_markup():
    out = ingest._html_to_text(
        "<html><script>x()</script><p>Hello <b>world</b></p></html>")
    assert out == "Hello world"
