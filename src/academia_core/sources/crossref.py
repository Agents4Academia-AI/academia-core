"""Crossref adapter — https://api.crossref.org

DOI metadata, bibliographic search (for resolving title/author/year to a DOI),
and text-mining (`link`) URLs. TDM-link extraction carved from Prior's
`_crossref_tdm_pdfs` in src/prior/fulltext.py; the rest written for
academia-core.
"""

from __future__ import annotations

import requests

from .. import config
from ..http import get_with_backoff

API = "https://api.crossref.org/works"


def _params() -> dict:
    return {"mailto": config.CONTACT_EMAIL} if config.CONTACT_EMAIL else {}


def normalize_doi(raw: str) -> str | None:
    """'https://doi.org/10.1/x' / 'doi:10.1/x' / '10.1/x' -> '10.1/x'."""
    doi = (raw or "").strip()
    for prefix in ("https://doi.org/", "http://doi.org/", "https://dx.doi.org/",
                   "http://dx.doi.org/", "doi:"):
        if doi.lower().startswith(prefix):
            doi = doi[len(prefix):]
    doi = doi.strip().strip("/")
    return doi.lower() if doi.startswith("10.") and "/" in doi else None


def fetch(doi: str) -> dict | None:
    """Crossref work metadata for a DOI, or None if unregistered."""
    doi = normalize_doi(doi) or doi
    try:
        r = get_with_backoff(f"{API}/{doi}", params=_params())
    except requests.HTTPError as e:
        if e.response is not None and e.response.status_code == 404:
            return None
        raise
    except requests.RequestException:
        return None
    return r.json().get("message")


def search_bibliographic(query: str, *, rows: int = 5) -> list[dict]:
    """Free-form bibliographic search (title + authors + year in one string) —
    the standard way to resolve a citation string to a DOI."""
    params = _params() | {"query.bibliographic": query, "rows": rows}
    try:
        r = get_with_backoff(API, params=params)
    except requests.RequestException:
        return []
    return r.json().get("message", {}).get("items", []) or []


def tdm_pdf_urls(doi: str) -> list[str]:
    """Crossref `link` entries flagged for text-mining — the sanctioned
    full-text URLs. Ordered text-mining-first, deduplicated."""
    try:
        r = get_with_backoff(f"{API}/{doi}", params=_params())
        links = r.json().get("message", {}).get("link", [])
    except (requests.RequestException, ValueError):
        return []
    pdfs = [l["URL"] for l in links
            if l.get("content-type") in ("application/pdf", "unspecified") and l.get("URL")]
    tdm = [l["URL"] for l in links
           if l.get("intended-application") == "text-mining" and l.get("URL")]
    seen: set[str] = set()
    ordered: list[str] = []
    for u in tdm + pdfs:                    # TDM links first, dedup preserving order
        if u not in seen:
            seen.add(u)
            ordered.append(u)
    return ordered
