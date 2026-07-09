"""Lexical retrieval over local text/markdown corpora — BM25 + embedding seam.

Carved from UReKA's ``retrieve_cli.py`` (and its ``src/retrieve/`` package,
Agents4Academia hackathon). The general parts kept here:

- the tokenizer (lowercase ``[a-z0-9]+`` runs);
- BM25+ scoring (UReKA used ``rank_bm25.BM25Plus`` because plain Okapi IDF
  collapses to <=0 on tiny corpora and inverts the ranking; we reimplement the
  same formula in pure Python to keep the dependency budget at zero);
- the token-overlap filter: only documents that actually share a term with the
  query are returned (a raw ``score > 0`` cutoff is unreliable on small corpora);
- pickle persistence of the fitted index.

Left behind (UReKA-specific): the sources/notes/papers/concepts vault layout,
frontmatter parsing, wikilink resolution and graph expansion. Titles here are
taken from a ``title:`` frontmatter line or the first ``# `` heading, falling
back to the file stem.

Usage::

    from academia_core.retrieve import Index

    idx = Index.build(folder="notes/", glob="**/*.md")
    for hit in idx.search("reward model", k=5):
        print(hit["path"], hit["score"], hit["title"], hit["snippet"])

    idx.save(".index/bm25.pkl")
    idx = Index.load(".index/bm25.pkl")

Embedding seam (no embedding implementation is shipped — no heavy deps):
``register_embedder(fn)`` installs a ``fn(text: str) -> list[float]``. An index
built *after* registration also stores one vector per document, and
``search(query, k, hybrid=True)`` blends min-max-normalised BM25 and cosine
scores 50/50. Without a registered embedder, ``hybrid=True`` raises.
"""

from __future__ import annotations

import math
import pickle
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional, Sequence, Union

__all__ = ["Index", "tokenize", "register_embedder"]

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_TITLE_FM_RE = re.compile(r"^title:\s*[\"']?(.+?)[\"']?\s*$", re.MULTILINE)
_TITLE_H1_RE = re.compile(r"^#\s+(.+?)\s*$", re.MULTILINE)

# BM25+ parameters (rank_bm25.BM25Plus defaults, as used by UReKA).
_K1, _B, _DELTA = 1.5, 0.75, 1.0

_embedder: Optional[Callable[[str], Sequence[float]]] = None


def register_embedder(fn: Optional[Callable[[str], Sequence[float]]]) -> None:
    """Install a text-embedding function ``fn(text) -> vector`` (or None to clear).

    This is a seam only: academia-core ships no embedding model. Indexes built
    while an embedder is registered store document vectors and support
    ``search(..., hybrid=True)``.
    """
    global _embedder
    _embedder = fn


def tokenize(text: str) -> list[str]:
    """Lowercase alphanumeric tokens — identical to UReKA's tokenizer."""
    return _TOKEN_RE.findall(text.lower())


def _title_of(text: str, path: Path) -> str:
    m = _TITLE_FM_RE.search(text[:2000]) or _TITLE_H1_RE.search(text)
    return m.group(1).strip() if m else path.stem


def _snippet(text: str, query_terms: set[str], width: int = 160) -> str:
    """A short window of the raw text around the first query-term hit."""
    lower = text.lower()
    pos = min(
        (i for i in (lower.find(t) for t in query_terms) if i >= 0), default=0
    )
    start = max(0, pos - width // 4)
    snip = " ".join(text[start : start + width].split())
    return snip


def _cosine(a: Sequence[float], b: Sequence[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(x * x for x in b))
    return dot / (na * nb) if na and nb else 0.0


def _minmax(scores: list[float]) -> list[float]:
    lo, hi = min(scores), max(scores)
    if hi == lo:
        return [1.0] * len(scores)
    return [(s - lo) / (hi - lo) for s in scores]


@dataclass
class _Doc:
    path: str
    title: str
    text: str
    tokens: list[str]
    vector: Optional[list[float]] = None


@dataclass
class Index:
    """A BM25+ index over text/markdown files. Build once, query many times."""

    _docs: list[_Doc] = field(default_factory=list)
    # term -> document frequency; per-doc term counts; avg doc length
    _df: dict[str, int] = field(default_factory=dict)
    _tf: list[dict[str, int]] = field(default_factory=list)
    _avgdl: float = 0.0

    # -- build / persistence -------------------------------------------------
    @classmethod
    def build(
        cls,
        paths: Optional[Sequence[Union[str, Path]]] = None,
        folder: Optional[Union[str, Path]] = None,
        glob: str = "**/*.md",
    ) -> "Index":
        """Build an index over explicit ``paths`` and/or ``folder``'s ``glob`` matches.

        Files that cannot be read as UTF-8 text are skipped. If an embedder is
        registered (``register_embedder``), a vector is stored per document.
        """
        files: list[Path] = [Path(p) for p in (paths or [])]
        if folder is not None:
            files.extend(sorted(Path(folder).glob(glob)))

        index = cls()
        for path in files:
            try:
                text = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            tokens = tokenize(f"{_title_of(text, path)}\n{text}")
            vec = list(_embedder(text)) if _embedder is not None else None
            index._docs.append(
                _Doc(str(path), _title_of(text, path), text, tokens, vec)
            )
        index._fit()
        return index

    def _fit(self) -> None:
        self._tf = []
        self._df = {}
        for doc in self._docs:
            counts: dict[str, int] = {}
            for tok in doc.tokens:
                counts[tok] = counts.get(tok, 0) + 1
            self._tf.append(counts)
            for term in counts:
                self._df[term] = self._df.get(term, 0) + 1
        n = len(self._docs)
        self._avgdl = (sum(len(d.tokens) for d in self._docs) / n) if n else 0.0

    def save(self, path: Union[str, Path]) -> None:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "wb") as fh:
            pickle.dump(self, fh)

    @classmethod
    def load(cls, path: Union[str, Path]) -> "Index":
        with open(path, "rb") as fh:
            index = pickle.load(fh)
        if not isinstance(index, cls):
            raise TypeError(f"{path} is not a pickled {cls.__name__}")
        return index

    # -- query ---------------------------------------------------------------
    def __len__(self) -> int:
        return len(self._docs)

    def _bm25_scores(self, query_tokens: list[str]) -> list[float]:
        """BM25+ (Lv & Zhai): idf = ln((N+1)/df), plus the delta lower bound.

        Matches ``rank_bm25.BM25Plus`` with default parameters, which UReKA
        chose because Okapi IDF goes non-positive on tiny corpora.
        """
        n = len(self._docs)
        scores = [0.0] * n
        for term in query_tokens:
            df = self._df.get(term)
            if not df:
                continue
            idf = math.log((n + 1) / df)
            for i, counts in enumerate(self._tf):
                f = counts.get(term, 0)
                dl = len(self._docs[i].tokens)
                denom = _K1 * (1 - _B + _B * dl / self._avgdl) + f
                scores[i] += idf * (_DELTA + (f * (_K1 + 1)) / denom)
        return scores

    def search(self, query: str, k: int = 10, hybrid: bool = False) -> list[dict]:
        """Return up to ``k`` hits as ``{path, score, title, snippet}``, best first.

        Only documents sharing at least one token with the query are returned.
        ``hybrid=True`` blends BM25 and embedding-cosine scores 50/50 and
        requires a registered embedder and an index built with vectors.
        """
        if not self._docs:
            return []
        q_tokens = tokenize(query)
        q_terms = set(q_tokens)
        scores = self._bm25_scores(q_tokens)

        if hybrid:
            if _embedder is None:
                raise RuntimeError(
                    "hybrid=True requires register_embedder(fn); no embedder is "
                    "registered (academia-core ships none)."
                )
            if any(d.vector is None for d in self._docs):
                raise RuntimeError(
                    "index has no document vectors — rebuild after register_embedder()"
                )
            qvec = list(_embedder(query))
            cos = [_cosine(qvec, d.vector) for d in self._docs]
            bm = _minmax(scores)
            scores = [0.5 * b + 0.5 * c for b, c in zip(bm, _minmax(cos))]

        hits = [
            (i, s)
            for i, s in enumerate(scores)
            if q_terms.intersection(self._tf[i])
        ]
        hits.sort(key=lambda t: t[1], reverse=True)
        return [
            {
                "path": self._docs[i].path,
                "score": round(float(s), 4),
                "title": self._docs[i].title,
                "snippet": _snippet(self._docs[i].text, q_terms),
            }
            for i, s in hits[:k]
        ]
