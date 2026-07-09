"""Central configuration. Override via environment variables.

Carved from Prior's src/prior/config.py (trimmed to library scope).
"""

from __future__ import annotations

import os
from pathlib import Path


def _env(*names: str, default: str = "") -> str:
    """First non-empty env var among `names` (accepts both ACADEMIA_-prefixed
    and bare/legacy PRIOR_-prefixed names)."""
    for n in names:
        if os.environ.get(n):
            return os.environ[n]
    return default


# ── Network politeness ───────────────────────────────────────────────────────
# OpenAlex/Crossref/Unpaywall all run "polite pools": include a contact email.
CONTACT_EMAIL = _env("ACADEMIA_CONTACT_EMAIL", "PRIOR_CONTACT_EMAIL")
USER_AGENT = (f"academia-core/0.1 (https://github.com/Agents4Academia-AI; "
              f"mailto:{CONTACT_EMAIL})")
HTTP_TIMEOUT = int(_env("ACADEMIA_HTTP_TIMEOUT", "PRIOR_HTTP_TIMEOUT", default="30"))

UNPAYWALL_EMAIL = _env("ACADEMIA_UNPAYWALL_EMAIL", "PRIOR_UNPAYWALL_EMAIL",
                       "UNPAYWALL_EMAIL", default=CONTACT_EMAIL)

# Delay (seconds) between rate-sensitive full-text fetches.
FULLTEXT_DELAY = float(_env("ACADEMIA_FULLTEXT_DELAY", "PRIOR_FULLTEXT_DELAY",
                            default="2.0"))

# ── Caching ──────────────────────────────────────────────────────────────────
# Raw full texts are cached on disk so rate-limited fetches never repeat.
CACHE_DIR = Path(_env("ACADEMIA_CACHE_DIR",
                      default=str(Path.home() / ".cache" / "academia_core")))
FULLTEXT_CACHE = CACHE_DIR / "fulltext"

# ── Defaults ─────────────────────────────────────────────────────────────────
DEFAULT_MAX_PAPERS = int(_env("ACADEMIA_MAX_PAPERS", "PRIOR_MAX_PAPERS",
                              default="25"))

# ── LLM backend ──────────────────────────────────────────────────────────────
# "claude-code" (default; subprocess `claude -p`, runs on the user's Claude
# subscription — never a metered API by default) or "anthropic" (SDK; only if
# ANTHROPIC_API_KEY is set).
LLM_BACKEND = _env("ACADEMIA_LLM_BACKEND", default="claude-code")
LLM_MODEL = _env("ACADEMIA_LLM_MODEL", default="")
