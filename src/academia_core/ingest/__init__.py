"""Ingest: `fetch_fulltext(ref)` — one call from any paper reference to clean
full text, via a multi-source cascade of *free, legal* channels.

Carved from Prior's src/prior/fulltext.py (the cascade, parsers, throttle and
raw-text cache), generalised from Prior's `Paper` objects to plain references:

    fetch_fulltext("arxiv:2308.08155")     # arXiv id
    fetch_fulltext("10.1101/2024.01.01.573000")   # DOI (any form)
    fetch_fulltext("https://example.org/paper.pdf")  # direct URL
    fetch_fulltext("/path/to/local.pdf")   # local PDF file

Cascade (free channels only, license-aware):
  arXiv HTML → arXiv PDF → OpenAlex best-OA PDF → preprint servers
  (bioRxiv/medRxiv) → Unpaywall (legal OA by DOI) → landing-page
  `citation_pdf_url` → arXiv title-twin search.

Deliberately left behind in Prior (entitlement-bound application plumbing):
publisher TDM APIs (Elsevier/Springer/Wiley keys), institutional
EZproxy/cookie access, and the Playwright browser fallback.
"""

from __future__ import annotations

import io
import re
from pathlib import Path

import requests

from .. import config
from ..http import Throttle, get_with_backoff
from ..sources import arxiv as arxiv_client
from ..sources import crossref, openalex, unpaywall

_UA = {"User-Agent": config.USER_AGENT}
_ARXIV_IN_URL = re.compile(r"arxiv\.org/(?:abs|pdf|html)/([0-9]{4}\.[0-9]{4,5})")
_throttle = Throttle()


# ── reference parsing (dispatch) ────────────────────────────────────────────────

def parse_ref(ref) -> tuple[str, str]:
    """Classify a reference into ('arxiv'|'doi'|'pdf'|'url', normalized value).

    Accepts arXiv ids ('arxiv:2308.08155', '2308.08155v2'), DOIs
    ('doi:10.1/x', 'https://doi.org/10.1/x', '10.1/x'), http(s) URLs
    (arxiv.org URLs classify as 'arxiv'), and local PDF paths.
    """
    if isinstance(ref, Path):
        ref = str(ref)
    s = (ref or "").strip()
    if not s:
        raise ValueError("empty reference")
    if aid := arxiv_client.normalize_id(s):
        return "arxiv", aid
    if s.lower().startswith(("http://", "https://")):
        if m := _ARXIV_IN_URL.search(s):
            return "arxiv", m.group(1)
        if doi := crossref.normalize_doi(s):
            return "doi", doi
        return "url", s
    if doi := crossref.normalize_doi(s):
        return "doi", doi
    if s.lower().endswith(".pdf") or Path(s).expanduser().is_file():
        return "pdf", str(Path(s).expanduser())
    raise ValueError(f"unrecognised reference: {ref!r}")


# ── parsing helpers (carved from Prior fulltext.py) ─────────────────────────────

def _html_to_text(html: str) -> str:
    html = re.sub(r"(?is)<(script|style|math|svg).*?</\1>", " ", html)
    html = re.sub(r"(?s)<[^>]+>", " ", html)
    html = re.sub(r"&#?\w+;", " ", html)
    return re.sub(r"\s+", " ", html).strip()


def _pdf_text(content: bytes, max_pages: int = 14) -> str | None:
    if not content[:5].startswith(b"%PDF"):          # landing/paywall page, not a PDF
        return None
    text = None
    try:
        import fitz  # PyMuPDF — infers word spacing far better than pypdf
        doc = fitz.open(stream=content, filetype="pdf")
        text = "\n".join(doc[i].get_text() for i in range(min(max_pages, len(doc))))
    except Exception:  # noqa: BLE001 — fall back to pypdf if fitz unavailable/fails
        try:
            from pypdf import PdfReader
            reader = PdfReader(io.BytesIO(content))
            text = "\n".join((p.extract_text() or "") for p in reader.pages[:max_pages])
        except Exception:  # noqa: BLE001 — full text is best-effort
            return None
    text = text.replace("ﬁ", "fi").replace("ﬂ", "fl").replace("ﬀ", "ff")
    return text.strip() or None


# ── raw full-text cache ─────────────────────────────────────────────────────────

def _cache_path(key: str) -> Path:
    config.FULLTEXT_CACHE.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", key)
    return config.FULLTEXT_CACHE / f"{safe}.txt"


def cached_text(key: str) -> str | None:
    cp = _cache_path(key)
    return cp.read_text() if cp.exists() and cp.stat().st_size else None


# ── channels ────────────────────────────────────────────────────────────────────

def _arxiv_html(arxiv_id: str) -> str | None:
    for url in (f"https://arxiv.org/html/{arxiv_id}", f"https://ar5iv.org/abs/{arxiv_id}"):
        try:
            r = requests.get(url, headers=_UA, timeout=config.HTTP_TIMEOUT)
        except requests.RequestException:
            continue
        if r.status_code == 200 and "<html" in r.text[:2000].lower():
            text = _html_to_text(r.text)
            if len(text) > 1000:        # guard against stub/error pages
                return text
    return None


def _arxiv_pdf(arxiv_id: str) -> str | None:
    """Fallback when arxiv.org/html has no rendering (older / LaTeX-source papers)."""
    try:
        r = requests.get(f"https://arxiv.org/pdf/{arxiv_id}", headers=_UA,
                         timeout=config.HTTP_TIMEOUT)
    except requests.RequestException:
        return None
    return _pdf_text(r.content)


def _arxiv_twin(title: str) -> str | None:
    """A paywalled/repository paper often has an open arXiv twin — find it by
    title and use its clean HTML/PDF."""
    if not title:
        return None
    _throttle.wait()                    # arXiv API asks for slow polling
    aid = arxiv_client.find_id_by_title(title)
    return (_arxiv_html(aid) or _arxiv_pdf(aid)) if aid else None


_PREPRINT_PREFIXES = ("10.1101", "10.64898")   # bioRxiv/medRxiv (openRxiv)


def _preprint(doi: str) -> str | None:
    if not any(doi.startswith(p) for p in _PREPRINT_PREFIXES):
        return None
    _throttle.wait()                    # bio/medRxiv rate-limit automated bursts
    try:                                # resolve to the bio/medRxiv landing URL
        r = requests.head(f"https://doi.org/{doi}", headers=_UA,
                          timeout=config.HTTP_TIMEOUT, allow_redirects=True)
        base = r.url.rstrip("/")
    except requests.RequestException:
        return None
    if "/content/" not in base:
        return None
    if text := _oa_pdf(base + ".full.pdf"):    # the rendered PDF
        return text
    try:                                # fall back to the full-text HTML page
        r = requests.get(base + ".full", headers=_UA, timeout=config.HTTP_TIMEOUT)
        if r.status_code == 200 and "<html" in r.text[:2000].lower():
            text = _html_to_text(r.text)
            if len(text) > 1000:
                return text
    except requests.RequestException:
        pass
    return None


def _oa_pdf(url: str) -> str | None:
    try:
        r = requests.get(url, headers=_UA, timeout=config.HTTP_TIMEOUT)
    except requests.RequestException:
        return None
    return _pdf_text(r.content)


def _unpaywall(doi: str) -> str | None:
    for url in unpaywall.oa_urls(doi):
        if text := _oa_pdf(url):
            return text
    return None


def _meta_pdf(doi: str) -> str | None:
    """Resolve doi.org -> landing page -> <meta name=citation_pdf_url> -> PDF.
    Catches preprint servers (ChemRxiv, OSF, Zenodo, ...) and OA journals that
    Unpaywall misses. None for paywalled (the linked 'PDF' is a login page,
    rejected by the %PDF check)."""
    try:
        r = requests.get(f"https://doi.org/{doi}", headers=_UA,
                         timeout=config.HTTP_TIMEOUT, allow_redirects=True)
        if r.status_code != 200:
            return None
        html = r.text
    except requests.RequestException:
        return None
    for pat in (r'name=["\']citation_pdf_url["\'][^>]*?content=["\']([^"\']+)',
                r'content=["\']([^"\']+)["\'][^>]*?name=["\']citation_pdf_url["\']'):
        m = re.search(pat, html, re.I | re.S)
        if m and (text := _oa_pdf(m.group(1).replace("&amp;", "&"))):
            return text
    return None


# ── cascades per reference kind ─────────────────────────────────────────────────

def _fetch_arxiv(aid: str) -> tuple[str | None, str]:
    if text := _arxiv_html(aid):
        return text, "arxiv"
    if text := _arxiv_pdf(aid):
        return text, "arxiv_pdf"
    return None, "none"


def _fetch_doi(doi: str) -> tuple[str | None, str]:
    # A DOI'd paper may still have an arXiv edition (cleanest text) — check
    # OpenAlex for the OA location and an arXiv locator first.
    work = openalex.fetch_doi(doi)
    if work:
        if (m := _ARXIV_IN_URL.search(work.pdf_url or work.url or "")):
            text, ch = _fetch_arxiv(m.group(1))
            if text:
                return text, ch
        if work.pdf_url and (text := _oa_pdf(work.pdf_url)):
            return text, "oa_pdf"
    if text := _preprint(doi):
        return text, "preprint"
    if text := _unpaywall(doi):
        return text, "unpaywall"
    if text := _meta_pdf(doi):
        return text, "meta_pdf"
    if work and (text := _arxiv_twin(work.title)):
        return text, "arxiv_search"
    return None, "none"


def _fetch_url(url: str) -> tuple[str | None, str]:
    try:
        r = requests.get(url, headers=_UA, timeout=config.HTTP_TIMEOUT,
                         allow_redirects=True)
    except requests.RequestException:
        return None, "none"
    if text := _pdf_text(r.content):
        return text, "url_pdf"
    if "<html" in r.text[:2000].lower():
        text = _html_to_text(r.text)
        if len(text) > 1000:
            return text, "url_html"
    return None, "none"


def _fetch_local(path: str) -> tuple[str | None, str]:
    try:
        content = Path(path).read_bytes()
    except OSError:
        return None, "none"
    return _pdf_text(content), "local_pdf"


# ── public API ──────────────────────────────────────────────────────────────────

def fetch_fulltext_with_source(ref, *, use_cache: bool = True) -> tuple[str | None, str]:
    """Full text plus the channel that produced it. Reads the raw-text cache
    first (channel 'cache'); a fresh hit is written back so rate-limited
    fetches never repeat. Channel ∈ {cache, arxiv, arxiv_pdf, oa_pdf, preprint,
    unpaywall, meta_pdf, arxiv_search, url_pdf, url_html, local_pdf, none}."""
    kind, value = parse_ref(ref)
    key = f"{kind}:{value}" if kind in ("arxiv", "doi") else value
    if use_cache and kind != "pdf" and (t := cached_text(key)):
        return t, "cache"
    text, channel = {
        "arxiv": _fetch_arxiv,
        "doi": _fetch_doi,
        "url": _fetch_url,
        "pdf": _fetch_local,
    }[kind](value)
    if text and kind != "pdf":
        try:
            _cache_path(key).write_text(text)      # persist raw full text
        except OSError:
            pass
    return text, channel


def fetch_fulltext(ref, *, use_cache: bool = True) -> str | None:
    """Clean full text for an arXiv id / DOI / URL / local PDF path, or None
    if nothing is legally accessible."""
    return fetch_fulltext_with_source(ref, use_cache=use_cache)[0]


__all__ = ["fetch_fulltext", "fetch_fulltext_with_source", "parse_ref",
           "cached_text"]
