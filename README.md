# academia-core

Shared plumbing for academic-literature agents — carved out of
[Prior](https://github.com/Agents4Academia-AI) per the *academia-core* RFC.
Deliberately thin: the boring, shared 20% every team needs (clean full text,
id resolution, resilient source clients, grounded judging, an LLM seam) and no
one's application logic.

MIT licensed. Python ≥ 3.10. One required dependency (`requests`).

## Install

```bash
pip install "academia-core @ git+https://github.com/Agents4Academia-AI/academia-core"
# optional extras: [anthropic] (metered API backend), [pdf] (pypdf extraction)
```

## API

```python
from academia_core.ingest import fetch_fulltext
text = fetch_fulltext("arxiv:2308.08155")          # doi / url / local PDF / .tex zip all work

from academia_core.resolve import resolve_ref
ref = resolve_ref(title="...", authors="...", year=2024)   # -> exists?, ids, metadata_issues

from academia_core.judge import supports
v = supports(claim="RAG reduces hallucination", evidence=abstract)   # -> verdict + justification + confidence

from academia_core.sources import openalex
hits = openalex.search("retrieval augmented generation", per_page=50)   # backoff handled

from academia_core.retrieve import Index
idx = Index.build(folder="notes/", glob="**/*.md")   # pure-python BM25+, no new deps
hits = idx.search("reward model", k=5)               # -> [{path, score, title, snippet}]
idx.save(".index/bm25.pkl"); idx = Index.load(".index/bm25.pkl")
```

## Modules

- **`sources/`** — resilient, rate-limited clients for OpenAlex, arXiv,
  Semantic Scholar, Unpaywall, Crossref. Exponential backoff on 429/5xx and
  polite-pool headers baked in (`academia_core.http`).
- **`ingest/`** — `fetch_fulltext(ref)` accepts an arXiv id, DOI, URL, or
  local PDF path and returns clean text via a multi-source cascade
  (arXiv HTML → arXiv PDF → OpenAlex OA → preprint servers → Unpaywall →
  `citation_pdf_url` → arXiv title-twin). License-aware: free, legal channels
  only by default. Successful fetches are cached under
  `~/.cache/academia_core/fulltext/`.
- **`resolve/`** — `resolve_ref(title=, authors=, year=, doi=, arxiv_id=)` →
  `{doi, arxiv_id, openalex_id, exists, metadata_issues}`: is this citation
  real, and are its title / authors / year right?
- **`judge/`** — `supports(claim, evidence)` →
  `{verdict: supported|partial|unsupported|inconclusive, justification,
  confidence}`; one grounded-judging prompt + schema.
- **`retrieve/`** — `Index.build(paths | folder, glob="**/*.md")` →
  BM25+ index over local text/markdown; `index.search(query, k=10)` →
  `[{path, score, title, snippet}]`; `save()`/`Index.load()` persistence.
  Pure Python (scoring matches `rank_bm25.BM25Plus`; carved from UReKA's
  `retrieve_cli.py`). `register_embedder(fn)` is the seam for embedding /
  hybrid scoring — no embedding model is shipped.
- **`llm/`** — `complete(prompt, system=None, model=None, backend=None)` with
  two backends: `"claude-code"` (default — subprocess `claude -p`, runs on
  your Claude subscription, never a metered API by default) and `"anthropic"`
  (SDK, only if `ANTHROPIC_API_KEY` is set). `register_backend()` is the seam
  for openai / gemini / ollama later.

## Skills

`skills/` contains drop-in [Claude Code skills](https://code.claude.com/docs/en/skills)
that wrap the library (they call it, never reimplement it):

- **`fetch-fulltext`** — arXiv id / DOI / URL / local PDF → clean text via
  `ingest.fetch_fulltext`.
- **`verify-citation`** — citation string or id → exists? / canonical ids /
  metadata issues via `resolve.resolve_ref`.
- **`extract-claims`** — paper → structured JSON of its main claims
  (claim, section, verbatim quote), grounded in the fetched full text.

Install by copying (or symlinking) into a project's `.claude/skills/`, with
`academia-core` installed in that project's Python environment:

```bash
cp -r skills/fetch-fulltext skills/verify-citation skills/extract-claims \
      /path/to/your-project/.claude/skills/
```

## Configuration

Everything is env-var driven (see `academia_core/config.py`):
`ACADEMIA_CONTACT_EMAIL` (polite pools), `ACADEMIA_UNPAYWALL_EMAIL`,
`ACADEMIA_S2_API_KEY`, `ACADEMIA_CACHE_DIR`, `ACADEMIA_LLM_BACKEND`,
`ACADEMIA_LLM_MODEL`. Legacy `PRIOR_*` names are also accepted.

## Development

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
python -m pytest         # offline unit tests: no network, no LLM calls
```

## License

MIT — see [LICENSE](LICENSE).
