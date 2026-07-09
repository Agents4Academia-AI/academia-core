"""Resilient, rate-limited clients for the primary bibliographic sources:
OpenAlex, arXiv, Semantic Scholar, Unpaywall, Crossref. Backoff and politeness
are baked in (academia_core.http), so no consumer eats the 429 tax.

Carved from Prior's src/prior/sources/ package.
"""

from . import arxiv, crossref, openalex, semanticscholar, unpaywall  # noqa: F401
from ._filters import looks_like_review  # noqa: F401

__all__ = ["openalex", "arxiv", "semanticscholar", "unpaywall", "crossref",
           "looks_like_review"]
