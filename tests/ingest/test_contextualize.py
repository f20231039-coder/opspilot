from opspilot.common.contracts import Chunk
from opspilot.ingest.contextualize import (
    ContextCache,
    apply_contexts,
    chunk_key,
    contextualize,
    parse_contexts,
)


def chunk(cid, doc, text):
    return Chunk(chunk_id=cid, doc_id=doc, tenant="tenant_a", section_path=["Models", "Export"], anchor=cid,
                 kind="text", text=text, header=f"[Pydantic | {doc}]", page=None, language="en")


class FakeCall:
    def __init__(self):
        self.prompts = []

    def __call__(self, prompt):
        self.prompts.append(prompt)
        n = prompt.count("<chunk n=")
        return "\n".join(f"{i}: Context for chunk {i}." for i in range(1, n + 1))


def test_parse_contexts_reads_numbered_lines():
    assert parse_contexts("1: A.\n2) B.\nnoise\n5: out of range", 2) == {1: "A.", 2: "B."}


def test_batches_are_per_document_and_cached(tmp_path):
    chunks = [chunk(f"a#{i}", "a", f"text a{i}") for i in range(3)] + [chunk("b#0", "b", "text b0")]
    cache = ContextCache(tmp_path / "ctx.jsonl")
    call = FakeCall()
    got = contextualize(chunks, call, cache, batch=2, titles={"a": "Doc A", "b": "Doc B"})
    assert len(call.prompts) == 3                     # a: 2 + 1, b: 1 -- never two documents in one call
    assert all(("Doc A" in p) != ("Doc B" in p) for p in call.prompts)
    assert got["a#2"] == "Context for chunk 1." and len(got) == 4
    again = FakeCall()
    assert contextualize(chunks, again, ContextCache(tmp_path / "ctx.jsonl"), batch=2,
                         titles={"a": "Doc A", "b": "Doc B"}) == got
    assert again.prompts == []                        # every chunk came from the cache


def test_cache_is_keyed_by_content_so_an_edited_chunk_is_redone(tmp_path):
    a = chunk("a#0", "a", "old text")
    cache = ContextCache(tmp_path / "ctx.jsonl")
    contextualize([a], FakeCall(), cache, titles={"a": "A"})
    edited = a.model_copy(update={"text": "new text"})
    assert chunk_key(edited) != chunk_key(a)
    call = FakeCall()
    contextualize([edited], call, ContextCache(tmp_path / "ctx.jsonl"), titles={"a": "A"})
    assert len(call.prompts) == 1


def test_apply_contexts_sets_cached_context_and_leaves_others_alone(tmp_path):
    a, b = chunk("a#0", "a", "x"), chunk("b#0", "b", "y")
    cache = ContextCache(tmp_path / "ctx.jsonl")
    cache.put(a, "About x.")
    out = apply_contexts([a, b], cache)
    assert out[0].context == "About x." and out[1].context is None


def test_quota_stop_keeps_what_was_done(tmp_path):
    from opspilot.common.llm import QuotaExhausted

    chunks = [chunk(f"a#{i}", "a", f"t{i}") for i in range(4)]
    calls = {"n": 0}

    def flaky(prompt):
        calls["n"] += 1
        if calls["n"] == 2:
            raise QuotaExhausted("daily limit")
        return "1: C1.\n2: C2."

    cache = ContextCache(tmp_path / "ctx.jsonl")
    got = contextualize(chunks, flaky, cache, batch=2, titles={"a": "A"})
    assert set(got) == {"a#0", "a#1"} and len(ContextCache(tmp_path / "ctx.jsonl")) == 2
