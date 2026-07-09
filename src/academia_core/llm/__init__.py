"""Thin LLM backend: one `complete(prompt, system=None, model=None)` seam.

Backends (selected by the `backend` argument or ACADEMIA_LLM_BACKEND):

  "claude-code"  (default) — shells out to the `claude` CLI (`claude -p`),
                 which runs on the user's Claude Code login / subscription.
                 NEVER a metered API by default.
  "anthropic"   — the Anthropic SDK (optional extra); only usable if
                 ANTHROPIC_API_KEY is set.

The registry is the extension seam: openai/gemini/ollama backends can be added
later with `register_backend(name, fn)` — deliberately not implemented now.

Carved from Prior's src/prior/llm.py (backend split, JSON extraction); the
claude-code path is reworked from the Agent SDK onto the plain `claude -p`
subprocess so the library needs no extra dependency.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from typing import Any, Callable, Optional

from .. import config

Backend = Callable[..., str]   # (prompt, system, model) -> text


# ── backends ────────────────────────────────────────────────────────────────────

def _complete_claude_code(prompt: str, system: Optional[str],
                          model: Optional[str]) -> str:
    """One-shot completion through the Claude Code CLI (`claude -p`)."""
    exe = shutil.which("claude")
    if not exe:
        raise RuntimeError(
            "backend 'claude-code' needs the `claude` CLI on PATH "
            "(install Claude Code and log in), or choose backend='anthropic'.")
    cmd = [exe, "-p", prompt]
    if system:
        cmd += ["--append-system-prompt", system]
    if model:
        cmd += ["--model", model]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if proc.returncode != 0:
        raise RuntimeError(f"claude -p failed: {proc.stderr.strip()[:500]}")
    return proc.stdout.strip()


def _complete_anthropic(prompt: str, system: Optional[str],
                        model: Optional[str]) -> str:
    """The Anthropic SDK — opt-in, metered; requires ANTHROPIC_API_KEY."""
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise RuntimeError("backend 'anthropic' requires ANTHROPIC_API_KEY.")
    try:
        import anthropic
    except ImportError as e:
        raise RuntimeError(
            "backend 'anthropic' needs the SDK: "
            "pip install 'academia-core[anthropic]'") from e
    client = anthropic.Anthropic()
    kwargs: dict[str, Any] = {}
    if system:
        kwargs["system"] = system
    resp = client.messages.create(
        model=model or "claude-sonnet-4-6", max_tokens=4096,
        messages=[{"role": "user", "content": prompt}], **kwargs)
    return "".join(b.text for b in resp.content if b.type == "text")


_BACKENDS: dict[str, Backend] = {
    "claude-code": _complete_claude_code,
    "anthropic": _complete_anthropic,
    # future: "openai", "gemini", "ollama" — register_backend() is the seam.
}


def register_backend(name: str, fn: Backend) -> None:
    """Extension seam for additional providers."""
    _BACKENDS[name.lower()] = fn


# ── public API ──────────────────────────────────────────────────────────────────

def complete(prompt: str, system: Optional[str] = None,
             model: Optional[str] = None, backend: Optional[str] = None) -> str:
    """A single text completion via the chosen backend."""
    name = (backend or config.LLM_BACKEND or "claude-code").lower()
    try:
        fn = _BACKENDS[name]
    except KeyError:
        raise ValueError(
            f"unknown LLM backend {name!r}; available: {sorted(_BACKENDS)}")
    return fn(prompt, system, model or (config.LLM_MODEL or None))


# ── helpers (carved from Prior llm.extract_json) ────────────────────────────────

_FENCE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.S)


def extract_json(raw: str) -> dict[str, Any]:
    """Best-effort parse of a JSON object out of a model's text response."""
    s = (raw or "").strip()
    m = _FENCE.search(s)
    if m:
        s = m.group(1).strip()
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        start, end = s.find("{"), s.rfind("}")
        if 0 <= start < end:
            return json.loads(s[start:end + 1])
        raise


__all__ = ["complete", "register_backend", "extract_json"]
