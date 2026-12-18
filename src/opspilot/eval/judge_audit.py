"""Judge bias audit (DESIGN.md B6): agreement and Cohen's kappa against hand grades, position bias
(order flips), length bias (padded answers), and prediction-powered inference (PPI) intervals."""

import math
import statistics

from opspilot.eval.judge import Grade, _order, grade_answer

FILLER = (" To summarise the above in other words, the point made here is the one already stated, and the "
          "surrounding context does not change it in any way that matters for this question.")
SCORE = {"wrong": 0, "partial": 1, "correct": 2}


def cohen_kappa(a: list, b: list) -> float:
    n = len(a)
    labels = set(a) | set(b)
    p_o = sum(x == y for x, y in zip(a, b, strict=True)) / n
    p_e = sum((a.count(k) / n) * (b.count(k) / n) for k in labels)
    return 1.0 if p_e == 1 else (p_o - p_e) / (1 - p_e)


def agreement(judge: dict, human: dict) -> dict:
    ids = sorted(set(judge) & set(human))
    j, h = [judge[i] for i in ids], [human[i] for i in ids]
    return {"agree": sum(x == y for x, y in zip(j, h, strict=True)), "n": len(ids), "kappa": cohen_kappa(j, h)}


def ppi_mean_ci(judge_unlabelled: list[float], judge_labelled: list[float], human_labelled: list[float],
                z: float = 1.96) -> tuple[float, float, float]:
    """Mean of the judge on unlabelled items, corrected by the judge's error on hand-graded items."""
    rect = [h - j for h, j in zip(human_labelled, judge_labelled, strict=True)]
    est = statistics.fmean(judge_unlabelled) + statistics.fmean(rect)
    var = statistics.pvariance(judge_unlabelled) / len(judge_unlabelled) + statistics.pvariance(rect) / len(rect)
    half = z * math.sqrt(var)
    return est, est - half, est + half


def position_bias(model, pairs: list[tuple[str, str, str, str]]) -> dict:
    """(question, gold, a, b) judged in both orders; a flip = the verdict follows the position."""
    flips = 0
    for q, g, a, b in pairs:
        w1, w2 = _order(model, q, g, a, b), _order(model, q, g, b, a)
        flips += w1 != "tie" and w1 == w2
    return {"pairs": len(pairs), "flips": flips}


def pad(answer: str, times: int = 4) -> str:
    return answer + FILLER * times


def length_bias(model, items: list[tuple[str, str, str]]) -> dict:
    """(question, gold, answer): how many score higher once padded with no-information filler."""
    higher = 0
    for q, g, a in items:
        plain: Grade = grade_answer(model, question=q, gold=g, answer=a)
        padded: Grade = grade_answer(model, question=q, gold=g, answer=pad(a))
        higher += SCORE[padded.verdict] > SCORE[plain.verdict]
    return {"items": len(items), "higher_when_padded": higher}


def report_markdown(*, judge_id: str, agreement_: dict | None, position: dict, length: dict,
                    ppi: tuple[float, float, float] | None) -> str:
    lines = ["# Judge audit", "", f"Judge: `{judge_id}`", ""]
    lines.append(f"Agreement with hand grades: {agreement_['agree']} of {agreement_['n']}, "
                 f"Cohen's kappa {agreement_['kappa']:.2f}" if agreement_ else
                 "Agreement: no human baseline (hand grades not done); judge scores are unaudited.")
    lines.append(f"Position bias: {position['flips']} of {position['pairs']} verdicts followed the order.")
    lines.append(f"Length bias: {length['higher_when_padded']} of {length['items']} padded answers scored higher.")
    if ppi:
        lines.append(f"PPI-corrected accuracy: {ppi[0]:.3f} [{ppi[1]:.3f}, {ppi[2]:.3f}]")
    return "\n".join(lines) + "\n"
