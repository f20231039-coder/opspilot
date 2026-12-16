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
