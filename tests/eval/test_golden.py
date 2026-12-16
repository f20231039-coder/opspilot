import json

import pytest

from opspilot.eval.golden import GoldenItem, GoldenSetError, freeze, load_golden


def item(**kw):
    base = {"id": "a-001", "tenant": "tenant_a", "question": "q?", "as_of": None, "gold_answer": "a",
            "gold_doc_ids": ["pyd_2.x_index"], "gold_versions": ["2.x"], "category": "factual", "notes": ""}
    return {**base, **kw}


def write(tmp_path, rows, header=True):
    path = tmp_path / "golden.jsonl"
    lines = ['// AI-drafted from official sources'] if header else []
    path.write_text("\n".join(lines + [json.dumps(r) for r in rows]) + "\n", encoding="utf-8")
    return path


def test_loads_items_and_skips_comment_lines(tmp_path):
    items = load_golden(write(tmp_path, [item(), item(id="b-001", tenant="tenant_b", category="trap",
                                                       as_of="2025-12-01")]))
    assert [i.id for i in items] == ["a-001", "b-001"] and isinstance(items[0], GoldenItem)


@pytest.mark.parametrize(("bad", "message"), [
    ([item(), item()], "duplicate id a-001"),
    ([item(category="trivia")], "a-001"),
    ([item(tenant="tenant_z")], "unknown tenant tenant_z"),
    ([item(category="factual", gold_doc_ids=[])], "needs gold_doc_ids"),
])
def test_validation(tmp_path, bad, message):
    with pytest.raises(GoldenSetError, match=message):
        load_golden(write(tmp_path, bad), tenants={"tenant_a", "tenant_b"})


def test_out_of_scope_items_need_no_gold_docs(tmp_path):
    [i] = load_golden(write(tmp_path, [item(category="out_of_scope", gold_doc_ids=[], gold_answer="")]))
    assert i.category == "out_of_scope"


def test_freeze_records_sha256_and_detects_edits(tmp_path):
    path = write(tmp_path, [item()])
    record = tmp_path / "freeze.txt"
    digest = freeze(path, record)
    assert len(digest) == 64 and digest in record.read_text(encoding="utf-8")
    assert freeze(path, record) == digest  # unchanged file: same digest, fine
    path.write_text(path.read_text(encoding="utf-8") + json.dumps(item(id="a-002")) + "\n", encoding="utf-8")
    with pytest.raises(GoldenSetError, match="changed since it was frozen"):
        freeze(path, record)
