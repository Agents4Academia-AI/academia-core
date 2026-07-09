---
name: fetch-fulltext
description: Fetch the clean full text of a paper given an arXiv id, DOI, URL,
  or local PDF path, via academia-core's license-aware multi-source cascade
  (arXiv HTML/PDF, OpenAlex OA, preprint servers, Unpaywall, citation_pdf_url).
  Use when asked to "get the full text", "read this paper", or "download this
  paper as text".
argument-hint: <arxiv-id | doi | url | /path/to/paper.pdf> [output-file]
allowed-tools: Bash, Read, Write
---

# Fetch a paper's full text

Turn any paper reference into clean plain text using
`academia_core.ingest.fetch_fulltext`. Do **not** reimplement fetching (no
manual `curl` of arXiv, no ad-hoc PDF parsing) — the library already handles
the source cascade, rate limits, license checks, and caching.

## Steps

1. Take the reference from the arguments. Accepted forms (all handled by the
   library — pass the string through as-is):
   - arXiv id: `arxiv:2308.08155`, `2308.08155`, or an arxiv.org URL
   - DOI: `10.1101/...`, `doi:10.1/...`, or a doi.org URL
   - direct URL to a PDF or HTML full-text page
   - local PDF path

2. Run it through the library (requires `academia-core` installed in the
   current Python environment; if the import fails, tell the user to
   `pip install "academia-core @ git+https://github.com/Agents4Academia-AI/academia-core"`):

   ```bash
   python -c '
   import sys
   from academia_core.ingest import fetch_fulltext_with_source
   text, channel = fetch_fulltext_with_source(sys.argv[1])
   if text is None:
       print(f"NO TEXT AVAILABLE (channel={channel})", file=sys.stderr)
       sys.exit(1)
   print(f"# channel: {channel}  chars: {len(text)}", file=sys.stderr)
   sys.stdout.write(text)
   ' 'REF' > OUTPUT.txt
   ```

   Replace `REF` with the reference and `OUTPUT.txt` with the requested output
   file (default: a slug of the reference, e.g. `arxiv-2308.08155.txt`, in the
   current directory). The stderr line reports which channel produced the text
   (`cache`, `arxiv`, `arxiv_pdf`, `oa_pdf`, `preprint`, `unpaywall`,
   `meta_pdf`, `arxiv_search`, `url_pdf`, `url_html`, `local_pdf`).

3. Report to the user: the channel used, the character count, where the text
   was saved, and the first few lines as a sanity check (Read the head of the
   output file). Successful non-local fetches are also cached under
   `~/.cache/academia_core/fulltext/`, so re-runs are instant.

4. If the fetch returns nothing (`NO TEXT AVAILABLE`): the paper has no
   legally accessible free copy in the cascade. Say so honestly — do not
   scrape paywalled sources. Suggest the user supply a local PDF they are
   entitled to, and rerun this skill on that path.
