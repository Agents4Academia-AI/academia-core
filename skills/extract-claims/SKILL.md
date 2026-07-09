---
name: extract-claims
description: Extract a paper's main claims as structured, quote-grounded JSON —
  given an arXiv id, DOI, URL, or local PDF, fetch the full text via
  academia-core and pull out each substantive claim with its section and a
  verbatim supporting quote. Use when asked "what does this paper claim?",
  "extract the claims/contributions", or to seed a claim graph.
argument-hint: <arxiv-id | doi | url | /path/to/paper.pdf> [output.json]
allowed-tools: Bash, Read, Write
---

# Extract a paper's claims

Produce a structured list of the paper's main claims, each grounded in a
verbatim quote from the actual text. Fetching goes through the library — never
work from memory of the paper.

## Steps

1. **Fetch the full text** with `academia_core.ingest.fetch_fulltext` (same
   contract as the `fetch-fulltext` skill):

   ```bash
   python -c '
   import sys
   from academia_core.ingest import fetch_fulltext
   text = fetch_fulltext(sys.argv[1])
   if text is None:
       sys.exit(1)
   sys.stdout.write(text)
   ' 'REF' > /tmp/paper.txt
   ```

   If no text is available, stop and say so — do not extract claims from
   memory or from the abstract alone unless the user explicitly accepts that.

2. **Read the text** (Read `/tmp/paper.txt`; for long papers read in chunks —
   abstract, introduction, results/experiments, discussion/conclusion carry
   most claims).

3. **Extract claims.** A claim is a substantive, checkable assertion the paper
   itself makes: a contribution ("we introduce X"), a quantitative result
   ("X improves Y by Z% on benchmark B"), a comparative finding ("X
   outperforms baseline C"), or a stated limitation. Skip background
   statements about other papers' work and pure motivation. Aim for the 5–15
   claims that define the paper; fewer for short papers.

   For each claim:
   - `claim` — one self-contained sentence, in your words, specific enough to
     be verified or refuted (include numbers, datasets, conditions).
   - `section` — where it comes from (e.g. `abstract`, `introduction`,
     `results`, `conclusion`; use the paper's own heading when visible).
   - `quote` — a short **verbatim** span copied from the fetched text that
     supports the claim. It must appear in `/tmp/paper.txt`. Note that PDF
     extraction can mangle whitespace/ligatures, so match on words, not exact
     spacing — but never paraphrase inside `quote`.

4. **Emit JSON** in this shape (write to the requested output file, or print
   if none was given):

   ```json
   {
     "ref": "<the input reference>",
     "claims": [
       {"claim": "...", "section": "...", "quote": "..."}
     ]
   }
   ```

   This is the same claim-vs-evidence framing as `academia_core.judge`
   (`supports(claim, evidence)` with verdicts supported / partial /
   unsupported / inconclusive): each `quote` should be evidence a judge would
   call `supported` for its `claim`. If the user asks to *check* the extracted
   claims, run each pair through `academia_core.judge.supports` (uses the
   configured LLM backend) and report the verdicts.

5. **Report**: the claim count, the JSON (or its file path), and any sections
   you could not access (truncated PDF, missing results section, etc.).
