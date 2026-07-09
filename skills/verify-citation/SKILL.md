---
name: verify-citation
description: Verify that a citation is real and its metadata correct — given a
  citation string (title/authors/year) or an identifier (DOI / arXiv id),
  resolve it to canonical ids via academia-core and report exists / doi /
  arxiv_id / openalex_id / metadata_issues. Use when asked "is this citation
  real?", "check this reference", or to audit a bibliography entry.
argument-hint: <citation string, or doi:... / arxiv:...>
allowed-tools: Bash
---

# Verify a citation

Ground the answer in registry lookups (Crossref, OpenAlex, arXiv) via
`academia_core.resolve.resolve_ref`. **Never decide from memory whether a
paper exists or whether its authors/year are right** — an LLM "remembering" a
paper is exactly the failure mode this skill exists to catch.

## Steps

1. Parse the argument into `resolve_ref` keyword arguments:
   - a DOI (`10.x/...`, `doi:...`, doi.org URL) → `doi=...`
   - an arXiv id (`2308.08155`, `arxiv:...`, arxiv.org URL) → `arxiv_id=...`
   - a free-form citation string → split into `title=...`, `authors=...`
     (comma/`and`-separated string is fine), `year=...` (int). Pass whatever
     parts you can identify; title is the most important.

2. Call the library (requires `academia-core` installed; network access to
   Crossref/OpenAlex/arXiv):

   ```bash
   python -c '
   import json
   from academia_core.resolve import resolve_ref
   print(json.dumps(resolve_ref(
       title="TITLE or None",
       authors="AUTHORS or None",
       year=YEAR_or_None,
       doi=DOI_or_None,
       arxiv_id=ARXIV_or_None,
   ), indent=2))
   '
   ```

   Fill in only the fields you have; pass `None` for the rest. The result dict
   has: `doi`, `arxiv_id`, `openalex_id`, `exists` (bool),
   `metadata_issues` (list of human-readable strings), and
   `resolved_title` / `resolved_year` / `resolved_authors` when a record was
   found.

3. Report, in this order:
   - **Exists**: yes / no. If no, say where the lookup failed (the
     `metadata_issues` entries name the registries checked). "Not found" from
     Crossref+arXiv is strong but not absolute evidence of fabrication — books,
     theses, and non-indexed venues can be missed; say so.
   - **Canonical ids**: DOI, arXiv id, OpenAlex id (whichever resolved).
   - **Metadata issues**: each entry in `metadata_issues` verbatim (title /
     year / author mismatches against the resolved record), with the corrected
     value from `resolved_title` / `resolved_year` / `resolved_authors`.
   - If `metadata_issues` is empty and `exists` is true: the citation checks
     out.

4. For multiple citations, run one `resolve_ref` call per citation and emit a
   compact table: citation | exists | ids | issues.
