"""Run a knowledge system over the golden set: one JSON line per answered item, resumable.

A run skips items already in its output file, stops cleanly (with a message, no row) when the
model's free quota runs out, and never writes a row for a call that failed — so it can be
re-run the next day and picks up where it stopped.
"""

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from opspilot.common.llm import QuotaExhausted, run_tracker
from opspilot.eval.golden import GoldenItem
from opspilot.eval.metrics import EvalRow


@dataclass
class SystemAnswer:
    answer: str
    cited_doc_ids: list[str]
    abstained: bool
    cost_usd: float = 0.0
    extra: dict = field(default_factory=dict)
    evidence_doc_ids: list[str] = field(default_factory=list)


class KnowledgeSystem(Protocol):
    name: str

    def answer(self, item: GoldenItem) -> SystemAnswer: ...


def single_model(settings):
    """Settings for an eval run: no fallback, so every row of a run comes from the same model and a
    quota stop is a clean stop (re-run later) rather than a silent switch to the paid fallback."""
    return settings.model_copy(update={"models": settings.models.model_copy(update={"fallback": None})})


def eval_model_id(settings, choice: str | None) -> str:
    """The model an eval run answers with: the small model by default, or a role name / model id."""
    if not choice:
        return settings.models.small
    if choice in ("small", "strong", "fallback", "judge"):
        return getattr(settings.models, choice) or choice
    return choice


def read_rows(path: Path) -> list[EvalRow]:
    if not Path(path).exists():
        return []
    return [EvalRow.model_validate_json(line) for line in Path(path).read_text(encoding="utf-8").splitlines()
            if line.strip()]


def run_eval(system: KnowledgeSystem, items: list[GoldenItem], *, out: Path) -> Path:
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    done = {r.id for r in read_rows(out)}
    todo = [i for i in items if i.id not in done]
    for n, item in enumerate(todo, 1):
        start, spent = time.perf_counter(), run_tracker().spent
        try:
            got = system.answer(item)
        except QuotaExhausted as e:
            print(f"Stopped at {item.id} ({n - 1}/{len(todo)} new rows): model quota exhausted. "
                  f"Re-run later to continue. ({e})")
            return out
        row = EvalRow(id=item.id, system=system.name, answer=got.answer, cited_doc_ids=got.cited_doc_ids,
                      abstained=got.abstained, latency_s=round(time.perf_counter() - start, 3),
                      cost_usd=got.cost_usd or round(run_tracker().spent - spent, 8), evidence_doc_ids=got.evidence_doc_ids,
                      second_opinion=got.extra.get("second_opinion"))
        with out.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row.model_dump()) + "\n")
    return out


class _QuotaGuarded:
    """Turns provider quota/outage errors into QuotaExhausted so run_eval stops cleanly."""

    def __init__(self, system: KnowledgeSystem, model_id: str) -> None:
        self.system, self.model_id, self.name = system, model_id, system.name

    def answer(self, item: GoldenItem) -> SystemAnswer:
        from opspilot.common.llm import quota_guard

        with quota_guard(self.model_id):
            return self.system.answer(item)


def main(argv: list[str] | None = None) -> int:
    import argparse

    from opspilot.common.config import get_settings
    from opspilot.common.llm import enable_llm_cache, start_run
    from opspilot.eval.compare import mean_ci
    from opspilot.eval.golden import freeze, load_golden
    from opspilot.eval.metrics import compute_metrics, item_scores, retrieval_metrics
    from opspilot.eval.report import EXTRA, ORDER, ablation_markdown
    from opspilot.eval.systems import (
        AgenticSystem,
        FullSystem,
        GraphOracle,
        HybridSystem,
        NaiveSystem,
    )
    from opspilot.ingest.corpus import TenantStore
    from opspilot.knowledge.embed import embedder_from_settings
    from opspilot.knowledge.qdrant_store import open_client
    from opspilot.knowledge.rerank import reranker_from_settings
    from opspilot.knowledge.version_graph.changes import ChangeIndex
    from opspilot.knowledge.version_graph.graph import VersionGraph

    parser = argparse.ArgumentParser(description="Run the knowledge ablation over the golden set (resumable).")
    parser.add_argument("--systems", default=",".join(ORDER))
    parser.add_argument("--golden", type=Path, default=Path("eval/golden_set.jsonl"))
    parser.add_argument("--results", type=Path, default=Path("eval/results"))
    parser.add_argument("--limit", type=int, default=None, help="only the first N items (smoke runs)")
    parser.add_argument("--report-only", action="store_true")
    parser.add_argument("--model", default=None, help="role (small/strong/fallback) or model id; default small")
    args = parser.parse_args(argv)

    base = get_settings()
    chosen = eval_model_id(base, args.model)
    settings = single_model(base)
    items = load_golden(args.golden)
    digest = freeze(args.golden, args.results / "golden_freeze.txt")
    if args.limit:
        items = items[: args.limit]
    tenants = sorted({i.tenant for i in items})
    graphs = {t: VersionGraph.load(TenantStore(settings.data_dir, t).graph_path) for t in tenants}
    if not args.report_only:
        enable_llm_cache(settings.data_dir / "llm_cache.sqlite")
        start_run(settings, cap_usd=settings.models.max_cost_usd_per_eval_run)
        client = open_client(settings)
        embedder = embedder_from_settings(settings)
        reranker = reranker_from_settings(settings, embedder=embedder)
        from opspilot.common.llm import build_model

        model_id = chosen
        model = build_model(model_id, settings)
        print(f"answering with {model_id}")
        # a declined answer is asked again of this model (fix 4); its own failures leave the decline standing
        second = build_model(settings.models.second_opinion, settings) if settings.models.second_opinion else None
        if second is not None:
            print(f"second opinion on declines: {settings.models.second_opinion}")
        if settings.retrieval.partial_answers:
            print("partial answers: on (three-way coverage)")
        resources = {t: {"graph": graphs[t], "changes": ChangeIndex(TenantStore(settings.data_dir, t).load_changes())}
                     for t in tenants}
        build = {"naive": lambda: NaiveSystem(client, embedder, model),
                 "hybrid": lambda: HybridSystem(client, embedder, model, reranker=reranker,
                                                candidates=settings.retrieval.candidates),
                 "full": lambda: FullSystem(client, embedder, model, resources, reranker=reranker,
                                            candidates=settings.retrieval.candidates,
                                            verify_quotes=settings.retrieval.quote_verified,
                                            partial_answers=settings.retrieval.partial_answers, second=second),
                 "agentic": lambda: AgenticSystem(client, embedder, model, resources, reranker=reranker,
                                                  candidates=settings.retrieval.candidates,
                                                  settings=settings.model_copy(deep=True), second=second)}
        try:
            for name in args.systems.split(","):
                out = run_eval(_QuotaGuarded(build[name](), model_id), items, out=args.results / f"knowledge_{name}.jsonl")
                print(f"{name}: {len(read_rows(out))}/{len(items)} items answered -> {out}")
        finally:
            client.close()
    oracle = GraphOracle(graphs)
    results, strict, retrieval = {}, {}, {}
    for name in ORDER + EXTRA:
        path = args.results / f"knowledge_{name}.jsonl"
        if path.exists():
            rows = read_rows(path)
            results[name] = compute_metrics(rows, items, oracle)
            strict[name] = mean_ci(item_scores(rows, items, oracle, "strict"))
            retrieval[name] = retrieval_metrics(rows, items, oracle)
    report = args.results / "knowledge_ablation.md"
    report.write_text(ablation_markdown(results, golden_sha=digest, items=len(items), strict=strict,
                                        retrieval=retrieval), encoding="utf-8")
    print(f"report -> {report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
