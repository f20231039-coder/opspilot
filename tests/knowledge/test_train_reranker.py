from datetime import date

import pytest
from helpers import make_doc

from opspilot.common.contracts import Chunk
from opspilot.knowledge.retriever import SearchResult
from opspilot.knowledge.train_reranker import (
    SynthQuery,
    batch_prompt,
    drop_leaks,
    mine_negatives,
    parse_questions,
    training_rows,
)


def chunk(cid, doc, section=("S",), text="text"):
    return Chunk(chunk_id=cid, doc_id=doc, tenant="tenant_a", section_path=list(section), anchor=cid,
                 kind="text", text=text, header="h", page=None, language="en")


def hit(c):
    return SearchResult(c, make_doc(doc_id=c.doc_id, tenant="tenant_a", issue_date=date(2024, 1, 1)), 1.0)


def test_batch_prompt_numbers_passages_and_parse_reads_one_question_each():
    chunks = [chunk("a#1", "a", text="Use model_dump to export."), chunk("b#1", "b", text="Strict mode.")]
    prompt = batch_prompt(chunks)
    assert "[1]" in prompt and "[2]" in prompt and "model_dump" in prompt
    reply = "1: How do I export a model to a dict?\n2) What does strict mode do?\n3: stray line\nnoise"
    got = parse_questions(reply, chunks)
    assert got == [SynthQuery("a#1", "a", "How do I export a model to a dict?"),
                   SynthQuery("b#1", "b", "What does strict mode do?")]


def test_unanswerable_marker_and_empty_questions_are_skipped():
    chunks = [chunk("a#1", "a"), chunk("b#1", "b")]
    assert parse_questions("1: NONE\n2:   ", chunks) == []


def test_drop_leaks_removes_questions_matching_protected_ones_by_text_or_embedding():
    qs = [SynthQuery("a#1", "a", "How do I export a model?"), SynthQuery("b#1", "b", "What is strict mode?"),
          SynthQuery("c#1", "c", "Where do escrow funds go?")]
    protected = ["how do I  export a MODEL?", "Explain strict mode"]
    vectors = {"what is strict mode?": [1.0, 0.0], "explain strict mode": [0.99, 0.141],
               "where do escrow funds go?": [0.0, 1.0], "how do i export a model?": [0.5, 0.5]}

    def embed(texts):
        return [vectors[t.casefold()] for t in texts]

    kept = drop_leaks(qs, protected, embed=embed, threshold=0.9)
    assert [q.chunk_id for q in kept] == ["c#1"]


def test_negatives_exclude_the_source_chunk_and_its_section():
    source = chunk("a#1", "a", ("Models", "Export"))
    same_section = chunk("a#2", "a", ("Models", "Export"))
    other_section = chunk("a#3", "a", ("Models", "Validate"))
    other_doc = chunk("b#1", "b", ("Models", "Export"))
    hits = [hit(c) for c in (source, same_section, other_section, other_doc)]
    assert [c.chunk_id for c in mine_negatives(source, hits, k=5)] == ["a#3", "b#1"]
    assert [c.chunk_id for c in mine_negatives(source, hits, k=1)] == ["a#3"]


def test_training_rows_pair_each_question_with_its_positive_and_negatives():
    q = SynthQuery("a#1", "a", "q?")
    pos, neg = chunk("a#1", "a", text="P"), chunk("b#1", "b", text="N")
    rows = training_rows([(q, pos, [neg])])
    assert rows == [("q?", "h\nP", 1.0), ("q?", "h\nN", 0.0)]


@pytest.mark.slow
def test_one_training_step_runs_and_saves_a_model(tmp_path):
    from opspilot.knowledge.train_reranker import train

    rows = [("export a model", "h\nmodel_dump exports a model", 1.0), ("export a model", "h\nescrow rules", 0.0)] * 4
    out = train(rows, base_model="cross-encoder/ms-marco-MiniLM-L-6-v2", out_dir=tmp_path / "m", epochs=1,
                batch_size=4, max_steps=1)
    assert (out / "config.json").exists()


def test_questions_whose_source_chunk_left_the_corpus_are_set_aside():
    from opspilot.knowledge.train_reranker import split_by_corpus

    kept_q = SynthQuery(chunk_id="c1", doc_id="d1", question="still here?")
    gone_q = SynthQuery(chunk_id="api#gone", doc_id="api", question="from a rejected ingest?")
    kept, missing = split_by_corpus([kept_q, gone_q], {"c1"})
    assert kept == [kept_q]
    assert missing == [gone_q]
