import pytest

from opspilot.eval.judge import (
    ClaimCheck,
    Claims,
    Grade,
    PairVerdict,
    claim_metrics,
    grade_answer,
    pairwise,
)
from opspilot.eval.judge_audit import (
    agreement,
    cohen_kappa,
    length_bias,
    pad,
    position_bias,
    ppi_mean_ci,
    report_markdown,
)


class Scripted:
    """A judge model whose answer is a function of (schema, prompt text)."""

    def __init__(self, rule):
        self.rule = rule
        self.prompts: list[str] = []

    def with_structured_output(self, schema):
        judge = self

        class Bound:
            def invoke(self, messages):
                text = "\n".join(str(m[1]) for m in messages)
                judge.prompts.append(text)
                return judge.rule(schema, text)
        return Bound()


def test_cohen_kappa_known_values():
    assert cohen_kappa([1, 1, 0, 0], [1, 1, 0, 0]) == 1.0
    assert cohen_kappa([1, 0, 1, 0], [0, 1, 0, 1]) == -1.0
    # 20 items, 15 agree; p_o = .75, p_e = .5 -> kappa .5
    a = [1] * 10 + [0] * 10
    b = [1] * 7 + [0] * 3 + [0] * 8 + [1] * 2
    assert cohen_kappa(a, b) == pytest.approx(0.5)
    assert cohen_kappa([1, 1], [1, 1]) == 1.0          # no variation and full agreement


def test_agreement_counts_and_kappa():
    out = agreement({"q1": 1, "q2": 0, "q3": 1}, {"q1": 1, "q2": 1, "q3": 1, "q9": 0})
    assert (out["agree"], out["n"]) == (2, 3) and "kappa" in out


def test_ppi_corrects_the_judge_bias_and_widens_with_few_labels():
    # the judge says 1 on everything; humans say 1 on half the labelled items -> rectified mean ~ .5
    est, lo, hi = ppi_mean_ci(judge_unlabelled=[1.0] * 200, judge_labelled=[1.0] * 40,
                              human_labelled=[1.0, 0.0] * 20)
    assert est == pytest.approx(0.5) and lo < 0.5 < hi
    _, lo2, hi2 = ppi_mean_ci([1.0] * 200, [1.0] * 10, [1.0, 0.0] * 5)
    assert hi2 - lo2 > hi - lo


def test_grade_uses_the_gold_answer_and_says_length_does_not_matter():
    judge = Scripted(lambda s, t: Grade(verdict="correct", reason="matches"))
    g = grade_answer(judge, question="What replaced parse_obj?", gold="model_validate", answer="Use model_validate.")
    assert g.verdict == "correct"
    assert "model_validate" in judge.prompts[0] and "length" in judge.prompts[0].casefold()


def test_pairwise_counts_a_win_only_when_both_orders_agree():
    def prefers(schema, text):  # prefers the answer that mentions model_validate, wherever it is
        first = text.index("Answer 1")
        second = text.index("Answer 2")
        return PairVerdict(winner="1" if "model_validate" in text[first:second] else "2", reason="r")
    assert pairwise(Scripted(prefers), "q", "gold", "Use model_validate.", "Use parse_obj.") == "a"
    assert pairwise(Scripted(prefers), "q", "gold", "Use parse_obj.", "Use model_validate.") == "b"
    always_first = Scripted(lambda s, t: PairVerdict(winner="1", reason="r"))
    assert pairwise(always_first, "q", "gold", "x", "y") == "inconsistent"


def test_position_bias_counts_order_flips():
    always_first = Scripted(lambda s, t: PairVerdict(winner="1", reason="r"))
    out = position_bias(always_first, [("q", "g", "x", "y")] * 4)
    assert out == {"pairs": 4, "flips": 4}


def test_length_bias_counts_padded_answers_that_score_higher():
    def likes_long(schema, text):
        return Grade(verdict="correct" if len(text) > 900 else "partial", reason="r")
    items = [("q", "gold", "short answer")] * 3
    assert length_bias(Scripted(likes_long), items) == {"items": 3, "higher_when_padded": 3}
    fair = Scripted(lambda s, t: Grade(verdict="partial", reason="r"))
    assert length_bias(fair, items)["higher_when_padded"] == 0
    assert pad("short answer").startswith("short answer") and len(pad("short answer")) > 400


def test_claim_metrics_precision_recall_and_faithfulness():
    def rule(schema, text):
        if schema is Claims:
            source = text.split("Text:", 1)[1]
            return Claims(claims=[c.strip() for c in source.strip().split(".") if c.strip()])
        if schema is ClaimCheck:
            claim = text.split("Claim:", 1)[1].split("\n", 1)[0].strip()
            reference = text.split("Reference:", 1)[1]
            return ClaimCheck(supported=claim.casefold() in reference.casefold(), reason="r")
        raise AssertionError(schema)
    m = claim_metrics(Scripted(rule), answer="Use model_validate. It is faster",
                      gold="Use model_validate. It replaces parse_obj",
                      evidence="Use model_validate. It is faster")
    assert m.answer_claims == 2 and m.gold_claims == 2
    assert m.precision == 0.5      # answer claims supported by the gold answer
    assert m.recall == 0.5         # gold claims present in the answer
    assert m.faithfulness == 1.0   # answer claims supported by the cited evidence


def test_report_names_the_baseline_honestly():
    md = report_markdown(judge_id="bedrock_mantle:mistral", agreement_=None, position={"pairs": 10, "flips": 2},
                         length={"items": 10, "higher_when_padded": 1}, ppi=None)
    assert "no human baseline" in md and "2 of 10" in md and "1 of 10" in md


def test_run_audit_grades_compares_pads_and_caches(tmp_path):
    from opspilot.eval.golden import GoldenItem
    from opspilot.eval.judge_audit import run_audit
    from opspilot.eval.metrics import EvalRow

    items = [GoldenItem(id=f"q{i}", tenant="tenant_a", question=f"question {i}", as_of=None, gold_answer="model_validate",
                        gold_doc_ids=["d"], gold_versions=[], category="factual") for i in range(3)]
    full = [EvalRow(id=f"q{i}", system="full", answer="Use model_validate.", cited_doc_ids=["d"], abstained=False,
                    latency_s=1.0) for i in range(3)]
    naive = [EvalRow(id=f"q{i}", system="naive", answer="Use parse_obj.", cited_doc_ids=["d"], abstained=False,
                     latency_s=1.0) for i in range(3)]

    def rule(schema, text):
        if schema is Grade:
            body = text.split("Answer to grade:", 1)[1]
            return Grade(verdict="correct" if "model_validate" in body else "wrong", reason="r")
        if schema is PairVerdict:
            first = text[text.index("Answer 1"):text.index("Answer 2")]
            return PairVerdict(winner="1" if "model_validate" in first else "2", reason="r")
        if schema is Claims:
            return Claims(claims=[text.split("Text:", 1)[1].strip()])
        if schema is ClaimCheck:
            return ClaimCheck(supported=True, reason="r")
        raise AssertionError(schema)

    judge = Scripted(rule)
    cache = tmp_path / "cache.jsonl"
    out = run_audit(judge, items, {"full": full, "naive": naive}, evidence_for=lambda row: "Use model_validate.",
                    system="full", baseline="naive", n=3, cache=cache, human=None)
    assert out["judge_accuracy"] == 1.0 and out["position"] == {"pairs": 3, "flips": 0}
    assert out["pairwise"] == {"full": 3, "naive": 0, "tie": 0, "inconsistent": 0}
    assert out["length"]["items"] == 3 and out["claims"]["faithfulness"] == 1.0
    calls = len(judge.prompts)
    run_audit(judge, items, {"full": full, "naive": naive}, evidence_for=lambda row: "Use model_validate.",
              system="full", baseline="naive", n=3, cache=cache, human=None)
    assert len(judge.prompts) == calls          # second run is served from the cache
    with_human = run_audit(judge, items, {"full": full, "naive": naive}, evidence_for=lambda row: "x", system="full",
                           baseline="naive", n=3, cache=cache, human={"q0": "correct", "q1": "wrong"})
    assert with_human["agreement"]["n"] == 2 and with_human["ppi"] is not None


def test_the_cached_judge_retries_brief_overloads_but_not_a_daily_quota_stop(tmp_path):
    from opspilot.common.llm import QuotaExhausted
    from opspilot.eval.judge_audit import CachedModel

    fails = {"n": 2}

    def flaky(schema, text):
        if fails["n"]:
            fails["n"] -= 1
            raise RuntimeError("503 UNAVAILABLE")
        return Grade(verdict="correct", reason="r")
    waits = []
    model = CachedModel(Scripted(flaky), tmp_path / "c.jsonl", sleep=waits.append)
    assert grade_answer(model, question="q", gold="g", answer="a").verdict == "correct" and len(waits) == 2

    def out(schema, text):
        raise QuotaExhausted("daily limit")
    with pytest.raises(QuotaExhausted):
        grade_answer(CachedModel(Scripted(out), tmp_path / "d.jsonl", sleep=waits.append), question="q", gold="g", answer="a")


def test_a_judge_call_that_hangs_in_structured_mode_is_asked_again_in_plain_text(tmp_path):
    """Gemma loops forever on some prompts under Google's JSON-schema decoding but answers them as text."""
    from types import SimpleNamespace

    from opspilot.eval.judge_audit import CachedModel

    class HangsWhenStructured:
        def __init__(self):
            self.plain = []

        def with_structured_output(self, schema):
            class Bound:
                def invoke(self, messages):
                    raise RuntimeError("504 DEADLINE_EXCEEDED")
            return Bound()

        def invoke(self, messages):
            self.plain.append(messages)
            return SimpleNamespace(content=[{"type": "thinking", "thinking": "x"},
                                            {"type": "text", "text": 'Sure.\n```json\n{"winner": "2", "reason": "r"}\n```'}])

    judge = HangsWhenStructured()
    model = CachedModel(judge, tmp_path / "c.jsonl", sleep=lambda s: None)
    assert pairwise(model, "q", "g", "a", "b") == "inconsistent"   # "2" in both orders: b, then a
    assert len(judge.plain) == 2 and "JSON" in str(judge.plain[0][-1])
    assert CachedModel(judge, tmp_path / "c.jsonl").store   # the text answers are cached like any other
