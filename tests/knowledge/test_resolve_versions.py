from datetime import date

from helpers import make_doc

from opspilot.common.contracts import Chunk
from opspilot.knowledge.resolve import citation_for, query_symbols, resolve_versions
from opspilot.knowledge.retriever import SearchResult
from opspilot.knowledge.version_graph.calendar import VersionCalendar
from opspilot.knowledge.version_graph.changes import ApiChange, ChangeIndex
from opspilot.knowledge.version_graph.graph import VersionGraph
from opspilot.knowledge.version_graph.raw_edges import RawEdge


def doc(doc_id, version, issued, kind="doc_page", title=None):
    return make_doc(doc_id=doc_id, tenant="tenant_a", source="Pydantic", kind=kind, version=version,
                    issue_date=issued, refs=[], title=title or doc_id, topics=["x"])


V1 = doc("pyd_1.10_usage_validators", "1.10", date(2022, 8, 30), title="Validators")
V2 = doc("pyd_2.x_concepts_validators", "2.x", date(2023, 6, 30), title="Validators")
GUIDE = doc("pyd_2.x_migration", "2.x", date(2023, 6, 30), kind="migration_guide", title="Migration Guide")
DEP = doc("pyd_2.x_api_tools", "2.x", date(2023, 6, 30), title="Tools")


def edge(source, type_, target, conf=1.0, method="version_history"):
    return RawEdge(tenant="tenant_a", source_doc=source, type=type_, target_doc=target, effective_date=None,
                   effective_version="2.0", evidence_text="e", method=method, confidence=conf)


CAL = VersionCalendar("tenant_a", {"1.10": date(2022, 8, 30), "2.0": date(2023, 6, 30)})
GRAPH = VersionGraph.build([V1, V2, GUIDE, DEP], [
    edge(V2.doc_id, "supersedes", V1.doc_id),
    edge(GUIDE.doc_id, "renamed_to", V1.doc_id, method="official_list"),
    edge(GUIDE.doc_id, "deprecated_in", DEP.doc_id, method="official_list"),
], CAL)
CHANGES = ChangeIndex([ApiChange(tenant="tenant_a", old_symbol="validator", new_symbol="field_validator",
                                 change="deprecated", version="2.0", evidence="x", source_doc=GUIDE.doc_id)])


def result(d, anchor="a", score=1.0):
    d = GRAPH.document(d.doc_id)
    c = Chunk(chunk_id=f"{d.doc_id}#{anchor}", doc_id=d.doc_id, tenant="tenant_a", section_path=[d.title, "Use"],
              anchor=anchor, kind="text", text=f"text of {d.doc_id}", header="h", page=None, language="en")
    return SearchResult(c, d, score)


class FakeRetriever:
    def __init__(self):
        self.calls = []

    def search(self, query, *, tenant, as_of, k=8, filters=None, doc_ids=None, include_superseded=False):
        self.calls.append(doc_ids)
        return [result(d) for d in (V2, GUIDE, DEP, V1) if doc_ids is None or d.doc_id in doc_ids][:k]


def run(results, as_of=date(2024, 1, 1), query="how do validators work?", **kw):
    retriever = FakeRetriever()
    out = resolve_versions(results, GRAPH, CHANGES, retriever, tenant="tenant_a", as_of=as_of, query=query,
                           keep=kw.pop("keep", 5), **kw)
    return out, retriever


def docs_of(evidence):
    return [r.document.doc_id for r in evidence.chunks]


def test_superseded_chunk_swapped_for_its_valid_replacement():
    evidence, retriever = run([result(V1)])
    assert V1.doc_id not in docs_of(evidence) and docs_of(evidence)[0] == V2.doc_id
    assert evidence.swapped == [(V1.doc_id, V2.doc_id)]
    assert retriever.calls == [[V2.doc_id, GUIDE.doc_id]]  # search restricted to graph replacements


def test_valid_chunk_is_kept_without_searching():
    evidence, retriever = run([result(V1)], as_of=date(2023, 1, 1))
    assert docs_of(evidence) == [V1.doc_id] and not evidence.swapped and retriever.calls == []


def test_deprecated_chunk_kept_with_note():
    evidence, _ = run([result(DEP)])
    assert docs_of(evidence) == [DEP.doc_id]
    assert any("Tools" in n and "deprecated in v2.0" in n for n in evidence.notes)


def test_timeline_keeps_every_version():
    evidence, _ = run([result(V1), result(V2)], timeline=True)
    assert {V1.doc_id, V2.doc_id} <= set(docs_of(evidence))


def test_timeline_follows_the_version_graph_to_other_versions():
    evidence, retriever = run([result(V2)], timeline=True, query="how did validators change?")
    assert {V1.doc_id, V2.doc_id, GUIDE.doc_id} <= set(docs_of(evidence))
    assert all(call is not None for call in retriever.calls)  # searches restricted to linked documents


def test_api_change_note_for_symbols_in_the_query():
    evidence, _ = run([result(V2)], query="How do I use `@validator` now?")
    assert "`validator` was deprecated in v2.0; use `field_validator`" in evidence.notes


def test_duplicates_dropped_and_keep_respected():
    evidence, _ = run([result(V2, "a"), result(V2, "a"), result(GUIDE), result(DEP)], keep=2)
    assert len(evidence.chunks) == 2 and len({r.chunk.chunk_id for r in evidence.chunks}) == 2


def test_latest_uses_current_validity():
    evidence, _ = run([result(V1)], as_of=None)
    assert docs_of(evidence)[0] == V2.doc_id


def test_citation_carries_status_note():
    old = citation_for(result(V1), GRAPH)
    assert (old.doc_id, old.version, old.section, old.status) == (V1.doc_id, "1.10", "Validators > Use", "superseded")
    assert old.status_note == "superseded in v2.0 (2023-06-30)"
    assert citation_for(result(DEP), GRAPH).status_note == "deprecated in v2.0"
    assert citation_for(result(V2), GRAPH).status_note is None
    assert citation_for(result(V1), None).status == "superseded"  # from the indexed document alone


def test_history_questions_are_recognised_by_their_wording():
    from opspilot.knowledge.resolve import wants_history

    for q in ("How did field aliases change in the new major version?",
              "What changed between version 3 and version 4 of the config API?",
              "How has the outsourcing guideline been amended since March?",
              "Show me the history of the settings module",
              "How has error handling evolved over time?",
              "What happened to the Schema class after the upgrade?",
              "Compare v1 and v2 handling of defaults"):
        assert wants_history(q), q
    for q in ("How do I declare an alias for a field?",
              "What is the current KYC limit for small wallets?",
              "Which settings class should I import?",
              "Explain how validation works"):
        assert not wants_history(q), q


def test_full_system_does_not_read_the_golden_category(monkeypatch):
    import inspect

    from opspilot.eval import systems

    assert "item.category" not in inspect.getsource(systems.FullSystem.answer)


def test_camel_case_and_dunder_symbols_are_found():
    assert "ConstrainedInt" in query_symbols("Should I subclass ConstrainedInt to constrain an integer?")
    assert "__fields__" in query_symbols("How do I read a model's fields through __fields__?")
    assert query_symbols("How do I write a validator for a field?") == []


def test_a_changed_symbol_pulls_in_its_change_record():
    evidence, retriever = run([result(V2)], query="How do I use `@validator` now?")
    assert GUIDE.doc_id in docs_of(evidence) and [GUIDE.doc_id] in retriever.calls


def test_no_change_record_from_before_it_existed():
    evidence, _ = run([result(V1)], as_of=date(2023, 1, 1), query="How do I use `@validator`?")
    assert GUIDE.doc_id not in docs_of(evidence)


def test_change_record_evidence_survives_the_keep_cap():
    many = [result(V2, a) for a in "abcde"]
    evidence, _ = run(many, keep=5, query="How do I use `@validator` now?")
    assert len(evidence.chunks) == 5 and GUIDE.doc_id in docs_of(evidence)


class LiteralRetriever(FakeRetriever):
    def search(self, query, **kw):
        self.calls.append(kw.get("doc_ids"))
        hit = result(GUIDE, "p")
        hit.chunk.text = "parse_raw is deprecated; use model_validate_json"
        return [hit, result(DEP, "q")]


def test_a_symbol_without_a_change_record_needs_a_literal_match():
    retriever = LiteralRetriever()
    out = resolve_versions([result(V2)], GRAPH, CHANGES, retriever, tenant="tenant_a", as_of=date(2024, 1, 1),
                           query="How do I use parse_raw?", keep=5)
    assert docs_of(out) == [V2.doc_id, GUIDE.doc_id]  # the literal match only, not the unrelated DEP hit
    plain = run([result(V2)], query="How do I use `model_dump_json`?")[0]
    assert docs_of(plain) == [V2.doc_id]  # FakeRetriever's chunks never contain the name
