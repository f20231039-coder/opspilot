"""The knowledge ablation report (eval/results/knowledge_ablation.md)."""

from opspilot.eval.metrics import Metrics

ORDER = ("naive", "hybrid", "full")


def _pct(x: float | None) -> str:
    return "n/a" if x is None else f"{x * 100:.1f}%"


def _num(x: float | None, fmt: str) -> str:
    return "n/a" if x is None else format(x, fmt)


def phase1_done(results: dict[str, Metrics]) -> bool:
    """full > hybrid > naive: lower outdated-answer rate and higher citation accuracy, strictly."""
    if any(s not in results for s in ORDER):
        return False
    n, h, f = (results[s] for s in ORDER)
    rates = [n.outdated_answer_rate, h.outdated_answer_rate, f.outdated_answer_rate]
    accs = [n.citation_accuracy, h.citation_accuracy, f.citation_accuracy]
    if None in rates or None in accs:
        return False
    return rates[0] > rates[1] > rates[2] and accs[0] < accs[1] < accs[2]


def ablation_markdown(results: dict[str, Metrics], *, golden_sha: str, items: int) -> str:
    lines = [
        "# Knowledge ablation",
        "",
        f"Golden set: {items} items, sha256 `{golden_sha}` (AI-drafted from official sources; see eval/golden_set.jsonl).",
        "Metrics are deterministic (no LLM judge). Lower is better for outdated-answer rate.",
        "",
        "| System | Answered | Outdated-answer rate | Citation accuracy | Abstention recall | Latency p50 (s) | Cost / query (USD) |",
        "|---|---|---|---|---|---|---|",
    ]
    for name in [s for s in ORDER if s in results] + sorted(set(results) - set(ORDER)):
        r = results[name]
        lines.append(f"| {name} | {r.answered} | {_pct(r.outdated_answer_rate)} | {_pct(r.citation_accuracy)} | "
                     f"{_pct(r.abstention_recall)} | {_num(r.latency_p50, '.2f')} | {_num(r.cost_per_query, '.4f')} |")
    lines += ["", f"Phase 1 done (full > hybrid > naive on both): **{'yes' if phase1_done(results) else 'no'}**", ""]
    return "\n".join(lines)
