"""Core data type: `Paper`. Plain dataclass + JSON, no ORM.

Carved from Prior's src/prior/models.py (Paper only; Claim/Edge stayed with
Prior — they are application state, not plumbing).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, asdict
from typing import Optional


@dataclass
class Paper:
    """A primary source. `referenced_works` are the IDs this paper cites."""

    id: str                              # canonical id, e.g. "openalex:W123" / "arxiv:2401.00001"
    source: str                          # "openalex" | "arxiv" | "semanticscholar" | ...
    title: str
    abstract: str
    url: str
    year: Optional[int] = None
    authors: list[str] = field(default_factory=list)
    venue: Optional[str] = None
    doi: Optional[str] = None
    referenced_works: list[str] = field(default_factory=list)
    cited_by_count: int = 0
    pdf_url: str = ""          # open-access full-text PDF, when known
    type: str = ""             # OpenAlex work type: article/review/preprint/...
    is_review: bool = False    # survey/review heuristic

    def short_cite(self) -> str:
        first = self.authors[0].split()[-1] if self.authors else "Anon"
        etal = " et al." if len(self.authors) > 1 else ""
        return f"{first}{etal} ({self.year or 'n.d.'})"

    def key(self) -> str:
        """Canonical cross-source identity: the normalised title (the one
        identifier every source shares), falling back to the raw id."""
        t = " ".join(re.sub(r"[^a-z0-9]", " ", (self.title or "").lower()).split())
        return f"title:{t}" if len(t) >= 8 else self.id

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Paper":
        return cls(**{k: d[k] for k in cls.__dataclass_fields__ if k in d})  # type: ignore[attr-defined]
