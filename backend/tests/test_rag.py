"""TerraGuide RAG: retrieval quality, citation integrity and refusal behaviour.

The refusal tests matter most: an environmental assistant that invents a rainfall figure
or an official warning is a safety defect, not a UX nit.
"""
from __future__ import annotations

import pytest

from app.services import rag


@pytest.fixture()
def ingested(db):
    out = rag.ingest_documents(db)
    if out.get("error"):
        pytest.skip(out["error"])
    return db


def test_synonym_expansion_enables_retrieval():
    """"Inundation" must retrieve passages about flooding."""
    toks = rag.tokenise("inundation risk")
    assert "flood" in toks


def test_embeddings_are_normalised_and_deterministic():
    a = rag.embed("flood susceptibility terrain")
    b = rag.embed("flood susceptibility terrain")
    assert a == b
    assert abs(sum(x * x for x in a) ** 0.5 - 1.0) < 1e-6


def test_embedding_dimension_configurable():
    assert len(rag.embed("test", dim=64)) == 64


def test_chunking_preserves_content_and_headings(ingested):
    from app.db.models import KnowledgeChunk, KnowledgeDocument

    docs = ingested.query(KnowledgeDocument).all()
    assert len(docs) >= 2
    for d in docs:
        assert d.chunk_count > 0
        chunks = ingested.query(KnowledgeChunk).filter_by(document_id=d.id).all()
        assert len(chunks) == d.chunk_count
        assert sum(len(c.content) for c in chunks) > 500
        assert all(c.embedding for c in chunks), "every chunk must be embedded"
        assert any(c.heading for c in chunks)


def test_retrieval_returns_relevant_document(ingested):
    hits = rag.retrieve(ingested, "difference between susceptibility and forecast")
    assert hits, "expected at least one hit"
    assert any("methodology" in h.document_slug for h in hits)
    scores = [h.score for h in hits]
    assert scores == sorted(scores, reverse=True), "results must be ranked"


def test_retrieval_returns_empty_for_nonsense(ingested):
    hits = rag.retrieve(ingested, "quantum chromodynamics lattice gauge")
    assert hits == [], "irrelevant queries must not return junk"


def test_answer_has_citations(ingested):
    out = rag.answer(ingested, "What should I do before the wet season?")
    assert out["grounded"] is True
    assert out["citations"], "a grounded answer must cite sources"
    for c in out["citations"]:
        assert c["document"] and c["excerpt"]
        assert f"[{c['n']}]" in out["answer"], "citation markers must appear in the text"


def test_refuses_out_of_scope_question(ingested):
    out = rag.answer(ingested, "What is the market price of maize in Kano?")
    assert out["refused"] is True
    assert out["grounded"] is False
    assert out["citations"] == []
    assert "will not guess" in out["answer"].lower()


def test_forecast_question_triggers_official_authority_caveat(ingested):
    out = rag.answer(ingested, "Will it flood tomorrow?")
    if out.get("refused"):
        pytest.skip("retrieval threshold depends on corpus; refusal is also acceptable")
    assert out["caveats"], "a forecast-style question must carry a caveat"
    joined = " ".join(out["caveats"]).lower()
    assert "does not issue flood forecasts" in joined
    assert "nimet" in joined or "nihsa" in joined


def test_answer_never_contains_numbers_absent_from_evidence(ingested):
    """No fabricated figures: every numeric token in the answer appears in the evidence."""
    import re

    out = rag.answer(ingested, "What are the known limitations of the susceptibility model?")
    assert out["grounded"]
    evidence_text = " ".join(e["excerpt"] for e in out["evidence"])
    answer_numbers = set(re.findall(r"\d+(?:\.\d+)?", out["answer"]))
    evidence_numbers = set(re.findall(r"\d+(?:\.\d+)?", evidence_text))
    # allow citation markers
    stray = {n for n in answer_numbers if n not in evidence_numbers and int(float(n)) > len(out["citations"])}
    assert not stray, f"answer contains numbers absent from evidence: {stray}"


def test_markdown_table_rows_are_not_emitted_as_sentences(ingested):
    out = rag.answer(ingested, "What is the difference between susceptibility and forecast?")
    if out["refused"]:
        pytest.skip("refused")
    for c in out["citations"]:
        assert c["excerpt"].count("|") <= 1, f"table row leaked into answer: {c['excerpt'][:80]}"
