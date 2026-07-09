"""academia-core — shared plumbing for academic-literature agents.

Carved out of the Prior project (Agents4Academia hackathon) per the
academia-core RFC: sources clients, full-text ingest, reference resolution,
grounded judging, and a thin LLM backend. Plumbing only — no application logic.
"""

from .models import Paper  # noqa: F401

__version__ = "0.1.0"
__all__ = ["Paper", "__version__"]
