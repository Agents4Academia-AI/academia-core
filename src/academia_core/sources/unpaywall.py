"""Unpaywall adapter — https://unpaywall.org/products/api

Resolves a DOI to *legal* open-access copies. Free; needs a contact email
(config.UNPAYWALL_EMAIL). Carved from Prior's `_unpaywall` in
src/prior/fulltext.py, split into metadata lookup vs. text fetching (which
lives in academia_core.ingest).
"""

from __future__ import annotations

import requests

from .. import config
from ..http import get_with_backoff

API = "https://api.unpaywall.org/v2"


def lookup(doi: str) -> dict | None:
    """Raw Unpaywall record for a DOI, or None (no email configured / not found)."""
    if not config.UNPAYWALL_EMAIL:
        return None
    try:
        r = get_with_backoff(f"{API}/{doi}",
                             params={"email": config.UNPAYWALL_EMAIL})
        return r.json()
    except (requests.RequestException, ValueError):
        return None


def oa_urls(doi: str) -> list[str]:
    """Candidate open-access URLs for a DOI, best location first (PDF URLs
    preferred), deduplicated."""
    data = lookup(doi)
    if not data:
        return []
    locs = [data.get("best_oa_location")] + (data.get("oa_locations") or [])
    seen: set[str] = set()
    urls: list[str] = []
    for loc in locs:
        if not loc:
            continue
        for url in (loc.get("url_for_pdf"), loc.get("url")):
            if url and url not in seen:
                seen.add(url)
                urls.append(url)
    return urls
