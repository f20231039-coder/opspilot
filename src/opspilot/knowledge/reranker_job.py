"""CPU job: domain-tuned reranker (plan Q4). Stages are resumable and run separately:

    uv run python -m opspilot.knowledge.reranker_job generate   # synthetic questions (Gemma, free tier)
    uv run python -m opspilot.knowledge.reranker_job build      # leak filter + hard negatives -> rows
    uv run python -m opspilot.knowledge.reranker_job train      # MiniLM-L6, CPU

Outputs live under data/models/ (never committed).
"""

import json
import random
import sys
import time
from pathlib import Path

from opspilot.knowledge.train_reranker import (
    SynthQuery,
    batch_prompt,
    drop_leaks,
    mine_negatives,
    parse_questions,
    split_by_corpus,
    train,
    training_rows,
)

SAMPLE = {"tenant_a": 1500, "tenant_b": 700}
MIN_CHARS = 200
BATCH = 10
BASE_MODEL = "cross-encoder/ms-marco-MiniLM-L-6-v2"
PROTECTED = ("eval/golden_set.jsonl", "eval/practice_set.jsonl")


def _paths(settings) -> dict[str, Path]:
    root = Path(settings.data_dir) / "models"
    root.mkdir(parents=True, exist_ok=True)
    return {"queries": root / "synth_queries.jsonl", "rows": root / "reranker_rows.jsonl",
            "model": root / "reranker-minilm-opspilot"}


def _sample(store_for, seed: int = 0) -> list:
    out = []
    for tenant, n in SAMPLE.items():
        chunks = [c for c in store_for(tenant).load_chunks() if len(c.text) >= MIN_CHARS]
        random.Random(seed).shuffle(chunks)
        out += chunks[:n]
    return out


def generate(settings) -> None:  # pragma: no cover - network job
    from opspilot.common.generator import free_generator, paid_generator
    from opspilot.common.llm import QuotaExhausted
    from opspilot.ingest.corpus import TenantStore

    call = paid_generator() if "--paid" in sys.argv else free_generator()
    paths = _paths(settings)
    done = set()
    if paths["queries"].exists():
        done = {json.loads(line)["chunk_id"] for line in paths["queries"].read_text(encoding="utf-8").splitlines()
                if line.strip()}
    done |= _skipped(paths)
    todo = [c for c in _sample(lambda t: TenantStore(settings.data_dir, t)) if c.chunk_id not in done]
    print(f"{len(todo)} chunks to go ({len(done)} done)", flush=True)
    for start in range(0, len(todo), BATCH):
        batch = todo[start:start + BATCH]
        try:
            reply = call(batch_prompt(batch))
        except QuotaExhausted as e:
            print(f"{e}; re-run later to continue")
            return
        got = parse_questions(reply, batch)
        with paths["queries"].open("a", encoding="utf-8") as f:
            for q in got:
                f.write(json.dumps(q.__dict__) + "\n")
        answered = {q.chunk_id for q in got}
        with (paths["queries"].parent / "synth_skipped.txt").open("a", encoding="utf-8") as f:
            f.writelines(c.chunk_id + "\n" for c in batch if c.chunk_id not in answered)
        print(f"{start + len(batch)}/{len(todo)}", flush=True)


def _skipped(paths) -> set[str]:
    p = paths["queries"].parent / "synth_skipped.txt"
    return set(p.read_text(encoding="utf-8").split()) if p.exists() else set()


def build(settings) -> None:  # pragma: no cover - needs the index
    from opspilot.eval.golden import load_golden
    from opspilot.ingest.corpus import TenantStore
    from opspilot.knowledge.embed import embedder_from_settings
    from opspilot.knowledge.qdrant_store import open_client
    from opspilot.knowledge.retriever import HybridRetriever

    paths = _paths(settings)
    queries = [SynthQuery(**json.loads(line)) for line in paths["queries"].read_text(encoding="utf-8").splitlines()
               if line.strip()]
    protected = [i.question for f in PROTECTED for i in load_golden(Path(f))]
    embedder = embedder_from_settings(settings)

    def embed(texts):
        return [d for d, _ in embedder.encode(texts)]

    kept = drop_leaks(queries, protected, embed=embed)
    print(f"{len(queries)} questions, {len(queries) - len(kept)} dropped as near-duplicates of eval questions")
    chunks = {c.chunk_id: (t, c) for t in SAMPLE for c in TenantStore(settings.data_dir, t).load_chunks()}
    kept, missing = split_by_corpus(kept, set(chunks))
    print(f"{len(missing)} questions set aside: their source chunk is no longer in the corpus")
    retriever = HybridRetriever(open_client(settings), embedder, None, candidates=30)
    examples = []
    for n, q in enumerate(kept, 1):
        tenant, source = chunks[q.chunk_id]
        hits = retriever.search(q.question, tenant=tenant, as_of=None, k=30, include_superseded=True)
        examples.append((q, source, mine_negatives(source, hits, k=3)))
        if n % 200 == 0:
            print(f"{n}/{len(kept)}", flush=True)
    rows = training_rows(examples)
    with paths["rows"].open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    print(f"{len(rows)} training rows -> {paths['rows']}")


def train_stage(settings) -> None:  # pragma: no cover - CPU job
    paths = _paths(settings)
    rows = [tuple(json.loads(line)) for line in paths["rows"].read_text(encoding="utf-8").splitlines() if line.strip()]
    start = time.perf_counter()
    out = train(rows, base_model=BASE_MODEL, out_dir=paths["model"], epochs=1, batch_size=16,
                max_length=settings.retrieval.reranker_max_length, model_dir=settings.models_dir)
    print(f"trained on {len(rows)} rows in {time.perf_counter() - start:.0f} s -> {out}")


def main(argv: list[str] | None = None) -> int:  # pragma: no cover
    from opspilot.common.config import get_settings

    stage = (argv or sys.argv[1:] or ["generate"])[0]
    {"generate": generate, "build": build, "train": train_stage}[stage](get_settings())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
