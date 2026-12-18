from opspilot.eval.metrics import Metrics
from opspilot.eval.report import ablation_markdown, phase1_done


def m(outdated, accuracy, abstain=0.5, n=100):
    return Metrics(answered=n, outdated_answer_rate=outdated, citation_accuracy=accuracy, abstention_recall=abstain,
                   latency_p50=2.5, cost_per_query=0.0)


def test_table_lists_systems_in_order_with_percentages():
    md = ablation_markdown({"full": m(0.05, 0.9), "naive": m(0.4, 0.5), "hybrid": m(0.3, 0.6)},
                           golden_sha="abc123", items=100)
    rows = [line for line in md.splitlines() if line.startswith("| ")]
    assert rows[1].startswith("| naive ") and rows[2].startswith("| hybrid ") and rows[3].startswith("| full ")
    assert "40.0%" in rows[1] and "90.0%" in rows[3] and "abc123" in md and "100 items" in md


def test_phase1_done_needs_strict_ordering_on_both_metrics():
    good = {"naive": m(0.4, 0.5), "hybrid": m(0.3, 0.6), "full": m(0.05, 0.9)}
    assert phase1_done(good)
    assert not phase1_done({**good, "hybrid": m(0.4, 0.6)})   # hybrid not better than naive on outdated rate
    assert not phase1_done({"naive": m(0.4, 0.5), "full": m(0.05, 0.9)})  # a system missing
    assert not phase1_done({**good, "full": m(None, 0.9)})


def test_table_shows_strict_accuracy_with_ci_and_retrieval_metrics():
    from opspilot.eval.metrics import RetrievalMetrics

    md = ablation_markdown({"full": m(0.0, 0.8), "agentic": m(0.0, 0.85)}, golden_sha="x", items=10,
                           strict={"full": (0.7, 0.6, 0.8)},
                           retrieval={"full": RetrievalMetrics(items=9, hit_at_5=0.9, mrr=0.75, recall_at_5=0.8,
                                                               ndcg_at_5=0.7)})
    assert "70.0% [60.0, 80.0]" in md and "0.750" in md and "agentic" in md
    assert md.index("| full") < md.index("| agentic")
