"""Resolve: "is this citation real, and are its ids / metadata right?"

`resolve_ref(title=..., authors=..., year=..., doi=..., arxiv_id=...)` ->
{"doi", "arxiv_id", "openalex_id", "exists", "metadata_issues", ...}.

Built on academia_core.sources (Crossref bibliographic search, OpenAlex DOI
lookup, arXiv id fetch / title-twin search). Id normalisation reuses
crossref.normalize_doi and arxiv.normalize_id; the title-similarity check is
carved from Prior's arxiv.find_id_by_title matcher.
"""

from __future__ import annotations

import re
from typing import Optional

from ..sources import arxiv, crossref, openalex


def _norm_tokens(s: str) -> set[str]:
    return set(re.sub(r"[^a-z0-9]", " ", (s or "").lower()).split())


def title_similarity(a: str, b: str) -> float:
    """Token-Jaccard similarity between two titles (0..1)."""
    ta, tb = _norm_tokens(a), _norm_tokens(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / max(len(ta), len(tb))


def _surname(name: str) -> str:
    name = name.strip()
    if "," in name:
        return name.split(",")[0].strip().lower()
    return name.split()[-1].lower() if name.split() else ""


def _author_list(authors) -> list[str]:
    if authors is None:
        return []
    if isinstance(authors, str):
        return [a for a in re.split(r"[;,]| and ", authors) if a.strip()]
    return list(authors)


def _crossref_authors(item: dict) -> list[str]:
    return [f"{a.get('given', '')} {a.get('family', '')}".strip()
            for a in item.get("author", []) or []]


def _crossref_year(item: dict) -> Optional[int]:
    for key in ("published-print", "published-online", "published", "issued"):
        parts = (item.get(key) or {}).get("date-parts") or []
        if parts and parts[0] and parts[0][0]:
            return int(parts[0][0])
    return None


def _crossref_title(item: dict) -> str:
    t = item.get("title") or []
    return t[0] if t else ""


def resolve_ref(*, title: Optional[str] = None, authors=None,
                year: Optional[int] = None, doi: Optional[str] = None,
                arxiv_id: Optional[str] = None,
                min_title_similarity: float = 0.85) -> dict:
    """Resolve a citation to canonical ids and check its metadata.

    Returns a dict with keys: doi, arxiv_id, openalex_id, exists (bool),
    metadata_issues (list[str]), plus resolved_title / resolved_year /
    resolved_authors when a record was found.
    """
    issues: list[str] = []
    result: dict = {"doi": None, "arxiv_id": None, "openalex_id": None,
                    "exists": False, "metadata_issues": issues,
                    "resolved_title": None, "resolved_year": None,
                    "resolved_authors": []}

    # ── normalise the ids we were given ──
    if doi:
        norm = crossref.normalize_doi(doi)
        if norm:
            result["doi"] = norm
        else:
            issues.append(f"malformed DOI: {doi!r}")
    if arxiv_id:
        norm = arxiv.normalize_id(arxiv_id)
        if norm:
            result["arxiv_id"] = norm
        else:
            issues.append(f"malformed arXiv id: {arxiv_id!r}")

    found_title, found_year, found_authors = None, None, []

    # ── DOI path: Crossref is the registry of record ──
    if result["doi"]:
        item = crossref.fetch(result["doi"])
        if item:
            result["exists"] = True
            found_title = _crossref_title(item)
            found_year = _crossref_year(item)
            found_authors = _crossref_authors(item)
        else:
            issues.append(f"DOI not registered with Crossref: {result['doi']}")
        work = openalex.fetch_doi(result["doi"])
        if work:
            result["exists"] = True
            result["openalex_id"] = work.id
            found_title = found_title or work.title
            found_year = found_year or work.year
            found_authors = found_authors or work.authors

    # ── arXiv path ──
    if result["arxiv_id"] and not result["exists"]:
        papers = arxiv.fetch_ids([result["arxiv_id"]])
        p = papers.get(f"arxiv:{result['arxiv_id']}")
        if p:
            result["exists"] = True
            found_title = found_title or p.title
            found_year = found_year or p.year
            found_authors = found_authors or p.authors
        else:
            issues.append(f"arXiv id not found: {result['arxiv_id']}")

    # ── title path: bibliographic search when no id resolved ──
    if not result["exists"] and title:
        query = " ".join(str(x) for x in
                         (title, *(_author_list(authors)), year) if x)
        matches = [(item, _crossref_year(item))
                   for item in crossref.search_bibliographic(query, rows=5)
                   if title_similarity(title, _crossref_title(item)) >= min_title_similarity]
        candidate_years = {item_year for _, item_year in matches if item_year is not None}
        ambiguous = False
        if year and candidate_years:
            compatible = [(item, abs(int(year) - item_year))
                          for item, item_year in matches
                          if item_year is not None and abs(int(year) - item_year) <= 1]
            if compatible:
                # Prefer the exact cited year, retaining search order for ties.
                item, _ = min(compatible, key=lambda candidate: candidate[1])
                matches = [(item, _crossref_year(item))]
            elif result["arxiv_id"] or len(candidate_years) > 1:
                # A conflicting title match cannot establish the identity of a
                # missing arXiv record or distinguish competing editions.
                # Give the arXiv twin path a chance instead.
                ambiguous = True
                matches = []
        if matches:
            item, found_year = matches[0]
            result["exists"] = True
            result["doi"] = result["doi"] or crossref.normalize_doi(item.get("DOI", ""))
            found_title = _crossref_title(item)
            found_authors = _crossref_authors(item)
        if not result["exists"]:                    # arXiv twin (preprints)
            aid = arxiv.find_id_by_title(title)
            if aid:
                result["exists"] = True
                requested_id = result["arxiv_id"]
                result["arxiv_id"] = aid
                p = arxiv.fetch_ids([aid]).get(f"arxiv:{aid}")
                if p:
                    found_title, found_year = p.title, p.year
                    found_authors = p.authors
                    # A subsequent successful fetch confirms the original id.
                    missing_id = f"arXiv id not found: {aid}"
                    if aid == requested_id and missing_id in issues:
                        issues.remove(missing_id)
        if not result["exists"]:
            if ambiguous:
                issues.append("ambiguous title match: cited year "
                              f"{year}, Crossref candidate years "
                              + ", ".join(str(y) for y in sorted(candidate_years)))
            else:
                issues.append("no record found matching the title")

    # ── metadata validation against the resolved record ──
    if result["exists"]:
        result["resolved_title"] = found_title
        result["resolved_year"] = found_year
        result["resolved_authors"] = found_authors
        if title and found_title and \
                title_similarity(title, found_title) < min_title_similarity:
            issues.append(f"title mismatch: cited {title!r}, "
                          f"record has {found_title!r}")
        if year and found_year and abs(int(year) - int(found_year)) > 1:
            issues.append(f"year mismatch: cited {year}, record has {found_year}")
        cited = _author_list(authors)
        if cited and found_authors:
            want = {_surname(a) for a in cited if _surname(a)}
            have = {_surname(a) for a in found_authors if _surname(a)}
            missing = want - have
            if missing:
                issues.append("author mismatch: cited author(s) not on record: "
                              + ", ".join(sorted(missing)))
    return result


__all__ = ["resolve_ref", "title_similarity"]
