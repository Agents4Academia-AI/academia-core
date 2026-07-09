"""Grounded judging: does this evidence support this claim?

`supports(claim, evidence)` -> {"verdict", "justification", "confidence"} with
verdict ∈ {supported, partial, unsupported, inconclusive}. One prompt + one
schema, shared by citation-support, claim-faithfulness and correctness checks.

A clean minimal implementation on academia_core.llm (Prior's shipped self-eval
judge was lexical-overlap based — evals/groundedness.py — so the LLM judge is
written fresh here; JSON handling reuses llm.extract_json, carved from Prior's
src/prior/llm.py).
"""

from __future__ import annotations

import json
from typing import Any, Optional

from .. import llm

VERDICTS = ("supported", "partial", "unsupported", "inconclusive")

SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "verdict": {"type": "string", "enum": list(VERDICTS)},
        "justification": {"type": "string"},
        "confidence": {"type": "number", "minimum": 0.0, "maximum": 1.0},
    },
    "required": ["verdict", "justification", "confidence"],
    "additionalProperties": False,
}

SYSTEM = (
    "You are a careful scientific fact-checker. Judge ONLY from the evidence "
    "given — no outside knowledge. Verdicts: 'supported' (the evidence clearly "
    "entails the claim), 'partial' (the evidence supports part of the claim or "
    "a weaker version), 'unsupported' (the evidence contradicts the claim or "
    "clearly fails to back its key assertion), 'inconclusive' (the evidence is "
    "irrelevant or insufficient to judge). Respond with ONLY a single JSON "
    "object conforming to this JSON Schema — no prose, no markdown fences:\n"
    + json.dumps(SCHEMA)
)

_PROMPT = "CLAIM:\n{claim}\n\nEVIDENCE:\n{evidence}\n\nJudge whether the evidence supports the claim."


def validate(result: dict) -> dict:
    """Validate/normalise a judge result against SCHEMA. Raises ValueError."""
    if not isinstance(result, dict):
        raise ValueError("judge result must be a JSON object")
    verdict = result.get("verdict")
    if verdict not in VERDICTS:
        raise ValueError(f"invalid verdict: {verdict!r}")
    justification = result.get("justification")
    if not isinstance(justification, str) or not justification.strip():
        raise ValueError("missing justification")
    confidence = result.get("confidence")
    if not isinstance(confidence, (int, float)) or not 0.0 <= float(confidence) <= 1.0:
        raise ValueError(f"confidence out of range: {confidence!r}")
    return {"verdict": verdict, "justification": justification.strip(),
            "confidence": float(confidence)}


def supports(claim: str, evidence: str, *, backend: Optional[str] = None,
             model: Optional[str] = None, retries: int = 3) -> dict:
    """Judge claim-vs-evidence. Returns a validated dict:
    {"verdict": ..., "justification": ..., "confidence": ...}."""
    prompt = _PROMPT.format(claim=claim.strip(), evidence=evidence.strip())
    last: Exception | None = None
    for _ in range(max(1, retries)):
        raw = llm.complete(prompt, system=SYSTEM, model=model, backend=backend)
        try:
            return validate(llm.extract_json(raw))
        except (ValueError, json.JSONDecodeError) as e:
            last = e
    raise RuntimeError(f"judge.supports failed after {retries} attempts: {last}")


__all__ = ["supports", "validate", "SCHEMA", "VERDICTS"]
