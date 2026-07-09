"""Offline tests for judge: output-schema validation and the supports() loop
(LLM mocked; no model calls)."""

import pytest

from academia_core import judge, llm


# ── validate() ──────────────────────────────────────────────────────────────────

def test_validate_accepts_good_result():
    r = judge.validate({"verdict": "supported",
                        "justification": "  evidence entails claim ",
                        "confidence": 0.9})
    assert r == {"verdict": "supported",
                 "justification": "evidence entails claim", "confidence": 0.9}


@pytest.mark.parametrize("bad", [
    {"verdict": "maybe", "justification": "x", "confidence": 0.5},   # bad enum
    {"verdict": "supported", "justification": "", "confidence": 0.5},  # empty just.
    {"verdict": "supported", "justification": "x", "confidence": 1.5},  # range
    {"verdict": "supported", "justification": "x", "confidence": "high"},  # type
    {"justification": "x", "confidence": 0.5},                       # missing verdict
    "not a dict",
])
def test_validate_rejects_bad_results(bad):
    with pytest.raises(ValueError):
        judge.validate(bad)


def test_all_verdicts_valid():
    for v in judge.VERDICTS:
        assert judge.validate({"verdict": v, "justification": "j",
                               "confidence": 0})["verdict"] == v


# ── supports() with a mocked backend ───────────────────────────────────────────

def test_supports_parses_model_json(monkeypatch):
    def fake_complete(prompt, system=None, model=None, backend=None):
        assert "RAG reduces hallucination" in prompt
        assert "JSON Schema" in system
        return ('```json\n{"verdict": "partial", "justification": "half true",'
                ' "confidence": 0.6}\n```')

    monkeypatch.setattr(llm, "complete", fake_complete)
    v = judge.supports(claim="RAG reduces hallucination", evidence="abstract...")
    assert v == {"verdict": "partial", "justification": "half true",
                 "confidence": 0.6}


def test_supports_retries_then_fails_loudly(monkeypatch):
    calls = {"n": 0}

    def bad_complete(prompt, system=None, model=None, backend=None):
        calls["n"] += 1
        return "I think it is probably supported."      # not JSON

    monkeypatch.setattr(llm, "complete", bad_complete)
    with pytest.raises(RuntimeError):
        judge.supports(claim="c", evidence="e", retries=3)
    assert calls["n"] == 3


def test_supports_passes_backend_through(monkeypatch):
    seen = {}

    def fake_complete(prompt, system=None, model=None, backend=None):
        seen["backend"], seen["model"] = backend, model
        return '{"verdict": "supported", "justification": "j", "confidence": 1}'

    monkeypatch.setattr(llm, "complete", fake_complete)
    judge.supports(claim="c", evidence="e", backend="anthropic", model="m1")
    assert seen == {"backend": "anthropic", "model": "m1"}


# ── llm plumbing (offline) ─────────────────────────────────────────────────────

def test_extract_json_variants():
    assert llm.extract_json('{"a": 1}') == {"a": 1}
    assert llm.extract_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert llm.extract_json('noise before {"a": 1} noise after') == {"a": 1}
    with pytest.raises(Exception):
        llm.extract_json("no json here")


def test_unknown_backend_raises():
    with pytest.raises(ValueError):
        llm.complete("hi", backend="gemini")


def test_register_backend_seam():
    llm.register_backend("echo", lambda p, s, m: f"echo:{p}")
    try:
        assert llm.complete("hi", backend="echo") == "echo:hi"
    finally:
        llm._BACKENDS.pop("echo", None)
