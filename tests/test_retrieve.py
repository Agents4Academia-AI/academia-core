"""Offline unit tests for academia_core.retrieve (no network, no LLM)."""

import pytest

from academia_core.retrieve import Index, register_embedder, tokenize


@pytest.fixture()
def corpus(tmp_path):
    (tmp_path / "rlhf.md").write_text(
        "---\ntitle: Reward models in RLHF\n---\n"
        "Reward model training for RLHF uses preference data. "
        "The reward model scores completions.\n",
        encoding="utf-8",
    )
    (tmp_path / "rag.md").write_text(
        "# Retrieval augmented generation\n\n"
        "RAG grounds generation in retrieved passages.\n",
        encoding="utf-8",
    )
    (tmp_path / "misc.md").write_text(
        "Notes about garden birds and feeders.\n", encoding="utf-8"
    )
    return tmp_path


def test_tokenize_matches_ureka_behavior():
    assert tokenize("Tool-Use: GPT-4's eval!") == ["tool", "use", "gpt", "4", "s", "eval"]
    assert tokenize("") == []


def test_ranking_doc_with_query_terms_ranks_above_one_without(corpus):
    idx = Index.build(folder=corpus)
    hits = idx.search("reward model preference")
    assert hits, "expected at least one hit"
    assert hits[0]["path"].endswith("rlhf.md")
    # The bird doc shares no query token, so the overlap filter drops it.
    assert all(not h["path"].endswith("misc.md") for h in hits)


def test_titles_and_snippets(corpus):
    idx = Index.build(folder=corpus)
    by_path = {h["path"]: h for h in idx.search("reward retrieval birds", k=10)}
    titles = {p.rsplit("/", 1)[-1]: h["title"] for p, h in by_path.items()}
    assert titles["rlhf.md"] == "Reward models in RLHF"      # frontmatter title
    assert titles["rag.md"] == "Retrieval augmented generation"  # H1 title
    assert titles["misc.md"] == "misc"                        # stem fallback
    assert "reward" in by_path[[p for p in by_path if p.endswith("rlhf.md")][0]][
        "snippet"
    ].lower()


def test_k_limits_results(corpus):
    idx = Index.build(folder=corpus)
    # "generation" and "reward" together match two docs; k=1 keeps the best.
    hits = idx.search("reward generation", k=1)
    assert len(hits) == 1


def test_build_from_explicit_paths(corpus):
    idx = Index.build(paths=[corpus / "rag.md"])
    assert len(idx) == 1
    assert idx.search("retrieval")[0]["path"].endswith("rag.md")


def test_save_load_round_trip(corpus, tmp_path):
    idx = Index.build(folder=corpus)
    pkl = tmp_path / ".index" / "bm25.pkl"
    idx.save(pkl)
    loaded = Index.load(pkl)
    assert len(loaded) == len(idx)
    assert loaded.search("reward model") == idx.search("reward model")


def test_empty_index(tmp_path):
    idx = Index.build(folder=tmp_path)  # no files
    assert len(idx) == 0
    assert idx.search("anything") == []


def test_no_overlap_returns_empty(corpus):
    idx = Index.build(folder=corpus)
    assert idx.search("zqxwv") == []


def test_hybrid_requires_embedder(corpus):
    register_embedder(None)
    idx = Index.build(folder=corpus)
    with pytest.raises(RuntimeError, match="register_embedder"):
        idx.search("reward", hybrid=True)


def test_embedding_seam_hybrid_scoring(corpus):
    # Toy embedder: 1-dim "how much is this about rewards" signal.
    def embed(text):
        return [float(text.lower().count("reward"))]

    register_embedder(embed)
    try:
        idx = Index.build(folder=corpus)
        hits = idx.search("reward model", hybrid=True)
        assert hits[0]["path"].endswith("rlhf.md")
    finally:
        register_embedder(None)


def test_hybrid_needs_vectors(corpus):
    idx = Index.build(folder=corpus)  # built without embedder -> no vectors
    register_embedder(lambda t: [1.0])
    try:
        with pytest.raises(RuntimeError, match="vectors"):
            idx.search("reward", hybrid=True)
    finally:
        register_embedder(None)
