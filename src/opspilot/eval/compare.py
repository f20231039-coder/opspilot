"""Paired comparison of two runs over the same items, with bootstrap confidence intervals.

    uv run python -m opspilot.eval.compare RUN_A RUN_B [--golden eval/practice_set.jsonl]

Adoption rule for accuracy changes (plan, Phase Q): keep B only if the 95% CI of the strict-accuracy delta
excludes 0, or B gets at least 3 more items fully right with no category losing more than 1; and the
outdated-answer rate does not rise.
"""

import random
import statistics
from collections import Counter
from pathlib import Path


def paired_bootstrap(a: dict[str, float], b: dict[str, float], *, n: int = 2000, seed: int = 0) -> tuple[float, float, float]:
    """Mean of (b - a) over shared items, and its 95% percentile bootstrap interval."""
    ids = sorted(set(a) & set(b))
    if not ids:
        return 0.0, 0.0, 0.0
    diffs = [b[i] - a[i] for i in ids]
    rng = random.Random(seed)
    means = sorted(statistics.fmean(rng.choices(diffs, k=len(diffs))) for _ in range(n))
    return statistics.fmean(diffs), means[int(0.025 * n)], means[int(0.975 * n) - 1]


def mean_ci(scores: dict[str, float], *, n: int = 2000, seed: int = 0) -> tuple[float, float, float]:
    values = list(scores.values())
    if not values:
        return 0.0, 0.0, 0.0
    rng = random.Random(seed)
    means = sorted(statistics.fmean(rng.choices(values, k=len(values))) for _ in range(n))
    return statistics.fmean(values), means[int(0.025 * n)], means[int(0.975 * n) - 1]


def main(argv: list[str] | None = None) -> int:  # pragma: no cover - thin CLI over tested functions
    import argparse

    from opspilot.common.config import get_settings
    from opspilot.eval.golden import load_golden
    from opspilot.eval.metrics import compute_metrics, item_scores
    from opspilot.eval.run_knowledge_eval import read_rows
    from opspilot.eval.systems import GraphOracle
    from opspilot.ingest.corpus import TenantStore
    from opspilot.knowledge.version_graph.graph import VersionGraph

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("run_a", type=Path)
    ap.add_argument("run_b", type=Path)
    ap.add_argument("--golden", type=Path, default=Path("eval/practice_set.jsonl"))
    ap.add_argument("--system", default="full")
    args = ap.parse_args(argv)
    settings = get_settings()
    items = load_golden(args.golden)
    graphs = {t: VersionGraph.load(TenantStore(settings.data_dir, t).graph_path) for t in {i.tenant for i in items}}
    oracle = GraphOracle(graphs)
    rows_a = read_rows(args.run_a / f"knowledge_{args.system}.jsonl")
    rows_b = read_rows(args.run_b / f"knowledge_{args.system}.jsonl")
    ma, mb = compute_metrics(rows_a, items, oracle), compute_metrics(rows_b, items, oracle)
    print(f"strict accuracy  A {ma.strict_accuracy:.1%}  B {mb.strict_accuracy:.1%}")
    print(f"outdated rate    A {ma.outdated_answer_rate:.1%}  B {mb.outdated_answer_rate:.1%}")
    print(f"latency p50      A {ma.latency_p50:.2f}s  B {mb.latency_p50:.2f}s")
    for metric in ("strict", "hit5", "mrr"):
        a, b = item_scores(rows_a, items, oracle, metric), item_scores(rows_b, items, oracle, metric)
        if metric != "strict" and not (any(r.evidence_doc_ids for r in rows_a) and any(r.evidence_doc_ids for r in rows_b)):
            continue
        delta, lo, hi = paired_bootstrap(a, b)
        print(f"{metric:7s} delta {delta:+.3f}  95% CI [{lo:+.3f}, {hi:+.3f}]  over {len(set(a) & set(b))} items")
    sa, sb = item_scores(rows_a, items, oracle, "strict"), item_scores(rows_b, items, oracle, "strict")
    cats = {i.id: i.category for i in items}
    gained, lost = Counter(), Counter()
    for k in set(sa) & set(sb):
        if sb[k] > sa[k]:
            gained[cats[k]] += 1
        elif sb[k] < sa[k]:
            lost[cats[k]] += 1
    print(f"items gained {sum(gained.values())} {dict(gained)} | lost {sum(lost.values())} {dict(lost)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
