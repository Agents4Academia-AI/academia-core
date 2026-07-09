"""arXiv adapter — http://export.arxiv.org/api

Clean abstracts and full-text PDFs for preprints; no citation graph. Returns
Atom XML, parsed with stdlib. Carved from Prior's src/prior/sources/arxiv.py.
"""

from __future__ import annotations

import re
import time
import xml.etree.ElementTree as ET

import requests

from .. import config
from ..http import get_with_backoff
from ..models import Paper
from ._filters import looks_like_review

API = "http://export.arxiv.org/api/query"
NS = {"atom": "http://www.w3.org/2005/Atom"}

# New-style (2401.00001) and old-style (math.GT/0309136) arXiv ids.
ARXIV_ID_RE = re.compile(
    r"^(?:arxiv:)?((?:\d{4}\.\d{4,5})|(?:[a-z-]+(?:\.[A-Z]{2})?/\d{7}))(v\d+)?$",
    re.I)


def normalize_id(raw: str) -> str | None:
    """'arXiv:2308.08155v2' / '2308.08155' -> '2308.08155' (version dropped)."""
    m = ARXIV_ID_RE.match((raw or "").strip())
    return m.group(1) if m else None


def _to_paper(entry: ET.Element) -> Paper:
    def txt(tag: str) -> str:
        el = entry.find(f"atom:{tag}", NS)
        return (el.text or "").strip() if el is not None else ""

    raw_id = txt("id")                       # http://arxiv.org/abs/2401.00001v1
    arxiv_id = raw_id.rstrip("/").split("/")[-1]
    authors = [
        (a.find("atom:name", NS).text or "").strip()
        for a in entry.findall("atom:author", NS)
        if a.find("atom:name", NS) is not None
    ]
    year = None
    published = txt("published")
    if len(published) >= 4 and published[:4].isdigit():
        year = int(published[:4])
    title = " ".join(txt("title").split())
    return Paper(
        id=f"arxiv:{arxiv_id}",
        source="arxiv",
        title=title,
        abstract=" ".join(txt("summary").split()),
        url=raw_id,
        year=year,
        authors=authors,
        is_review=looks_like_review(title),
    )


def fetch_ids(arxiv_ids: list[str], *, batch: int = 50) -> dict[str, Paper]:
    """Fetch specific arXiv papers by id (e.g. '2504.01848'), keyed 'arxiv:<id>'."""
    clean = [i.split(":")[-1].split("v")[0] for i in dict.fromkeys(arxiv_ids) if i]
    out: dict[str, Paper] = {}
    for k in range(0, len(clean), batch):
        chunk = clean[k:k + batch]
        params = {"id_list": ",".join(chunk), "max_results": len(chunk)}
        try:
            r = get_with_backoff(API, params=params)
        except requests.RequestException:
            continue
        for e in ET.fromstring(r.text).findall("atom:entry", NS):
            p = _to_paper(e)
            out[p.id] = p
        time.sleep(1.0)                          # be polite to arXiv
    return out


def find_id_by_title(title: str) -> str | None:
    """Find a paper's arXiv 'twin' by title — return its arXiv id on a high-
    confidence title match, else None."""
    want = set(re.sub(r"[^a-z0-9]", " ", (title or "").lower()).split())
    if len(want) < 4:
        return None
    try:
        r = get_with_backoff(API, params={"search_query": f'ti:"{title}"',
                                          "max_results": 3})
        root = ET.fromstring(r.text)
    except (requests.RequestException, ET.ParseError):
        return None
    for e in root.findall("atom:entry", NS):
        el, tl = e.find("atom:id", NS), e.find("atom:title", NS)
        if el is None or tl is None:
            continue
        aid = (el.text or "").rstrip("/").split("/")[-1].split("v")[0]
        at = set(re.sub(r"[^a-z0-9]", " ", (tl.text or "").lower()).split())
        if at and len(want & at) / max(len(want), len(at)) > 0.85:   # strict
            return aid
    return None


def search(query: str, *, max_papers: int = config.DEFAULT_MAX_PAPERS,
           exclude_reviews: bool = True) -> list[Paper]:
    params = {
        "search_query": f"all:{query}",
        "start": 0,
        "max_results": max_papers * 2,   # over-fetch: reviews get filtered
        "sortBy": "relevance",
    }
    r = get_with_backoff(API, params=params)
    root = ET.fromstring(r.text)
    papers = [_to_paper(e) for e in root.findall("atom:entry", NS)]
    if exclude_reviews:
        papers = [p for p in papers if not p.is_review]
    return papers[:max_papers]
