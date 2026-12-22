from datetime import date

from opspilot.eval.golden import GoldenItem
from opspilot.eval.metrics import EvalRow, compute_metrics


class Oracle:
    """Fake version oracle: 'old' is closed on 2025-11-28 and replaced by 'new'."""

    def is_valid(self, tenant, doc_id, as_of):
        return not (doc_id == "old" and as_of >= date(2025, 11, 28))

    def replacements(self, tenant, doc_id, as_of):
        return ["new"] if doc_id == "old" else []

    def as_of(self, tenant, raw):
        """Resolve a golden as_of (ISO date or version label) to a date, like the systems do."""
        return {"v1.0": date(2025, 1, 1)}.get(raw) or (date.fromisoformat(raw) if raw else date.today())


def gi(id_, category, gold=("new",), as_of="2026-01-01"):
    return GoldenItem(id=id_, tenant="tenant_b", question="q", as_of=as_of, gold_answer="a",
                      gold_doc_ids=list(gold), gold_versions=[], category=category, notes="")


def row(id_, cited, abstained=False, latency=1.0, cost=0.0):
    return EvalRow(id=id_, system="s", answer="x", cited_doc_ids=cited, abstained=abstained,
                   latency_s=latency, cost_usd=cost)


ITEMS = [gi("t1", "trap"), gi("t2", "as_of"), gi("f1", "factual", gold=("old",)),
         gi("o1", "out_of_scope", gold=()), gi("o2", "out_of_scope", gold=())]


def test_metrics_on_hand_made_rows():
    rows = [row("t1", ["old"], latency=1), row("t2", ["new"], latency=3), row("f1", ["new"], latency=2),
            row("o1", [], abstained=True, cost=0.002), row("o2", ["new"], cost=0.0)]
    m = compute_metrics(rows, ITEMS, Oracle())
    assert m.outdated_answer_rate == 0.5        # t1 cites 'old' after it closed; t2 is fine
    assert m.citation_accuracy == 2 / 3         # t2 ok, f1 ok via replacement of gold 'old', t1 wrong
    assert m.abstention_recall == 0.5
    assert m.latency_p50 == 1.0 and m.cost_per_query == 0.0004
    assert m.answered == 5


def test_rows_without_items_are_ignored_and_empty_sets_are_none():
    m = compute_metrics([row("zzz", ["old"])], ITEMS, Oracle())
    assert m.outdated_answer_rate is None and m.abstention_recall is None and m.answered == 0


def test_version_label_as_of_is_resolved_through_the_oracle():
    # 'old' is valid on the v1.0 date (2025-01-01), so citing it is not outdated there
    items = [gi("v1", "as_of", gold=("old",), as_of="v1.0")]
    m = compute_metrics([row("v1", ["old"])], items, Oracle())
    assert m.outdated_answer_rate == 0.0 and m.citation_accuracy == 1.0


def test_an_answer_is_right_when_it_cites_a_gold_page_and_nothing_outdated():
    from opspilot.eval.metrics import fully_right
    item = gi("t9", "trap")                                  # gold: 'new'; 'old' is outdated on 2026-01-01
    assert fully_right(row("t9", ["new", "other_page"]), item, Oracle())   # an extra, still-valid page is fine
    assert not fully_right(row("t9", ["new", "old"]), item, Oracle())      # an outdated page is not
    assert not fully_right(row("t9", ["other_page"]), item, Oracle())      # no gold page cited
    assert not fully_right(row("t9", ["new"], abstained=True), item, Oracle())
