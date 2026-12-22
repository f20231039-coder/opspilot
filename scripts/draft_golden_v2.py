"""Draft the 100 new items of golden set v2 (eval/golden_set_v2.jsonl = the frozen v1 set + these 100).

    uv run python scripts/draft_golden_v2.py [--model <model id>] [--seed 7]

Trap, timeline and multi-hop items for Orbit Labs are built in code from the Pydantic change index
(old name -> new name, and the page that says so). Factual and dated items are drafted by a model from one
real passage each and kept only if code checks pass: the evidence phrase occurs verbatim in the gold
document, a dated item's gold document is valid on its as_of day, and the question repeats no existing
golden or practice question. Out-of-scope items are written by hand below. v1 stays unchanged.
"""

import argparse
import json
import random
import re
from datetime import date, timedelta
from pathlib import Path

from dotenv import load_dotenv
from pydantic import BaseModel, Field

from opspilot.common.config import get_settings
from opspilot.common.llm import build_model, start_run
from opspilot.eval.golden import load_golden
from opspilot.ingest.corpus import TenantStore
from opspilot.knowledge.version_graph.graph import VersionGraph

ROOT = Path(__file__).resolve().parents[1]
V1, PRACTICE, OUT = ROOT / "eval/golden_set.jsonl", ROOT / "eval/practice_set.jsonl", ROOT / "eval/golden_set_v2.jsonl"
PLAN = {  # (tenant, category) -> how many new items
    ("tenant_a", "factual"): 29, ("tenant_a", "as_of"): 14, ("tenant_a", "trap"): 19, ("tenant_a", "timeline"): 3,
    ("tenant_a", "multi_hop"): 5, ("tenant_a", "out_of_scope"): 5,
    ("tenant_b", "factual"): 14, ("tenant_b", "as_of"): 6, ("tenant_b", "out_of_scope"): 5,
}
OUT_OF_SCOPE = {
    "tenant_a": ["How do I set up a Kubernetes ingress controller?", "What is a good recipe for banana bread?",
                 "Who won the FIFA World Cup in 2018?", "How do I center a div with CSS grid?",
                 "What is the tallest mountain in Africa?"],
    "tenant_b": ["What is the population of Japan?", "How do I train a puppy to sit?",
                 "Which planet has the most moons?", "What is the best laptop for gaming?",
                 "How do I make cold brew coffee?"],
}


class Draft(BaseModel):
    question: str = Field(description="A question a user would ask, answerable from the passage alone.")
    gold_answer: str = Field(description="The answer in at most 25 words.")
    evidence: str = Field(description="2-8 words copied exactly from the passage that the answer rests on.")


PROMPT = """You write test questions for a documentation assistant. From the passage below, write ONE question a
user of {source} would really ask, its short answer, and an evidence phrase copied character for character from
the passage. Rules: the question must be answerable from this passage alone; ask about using the library or
following the regulation, never about the documentation site, community, support, contributors or who signed a
document; do not mention the document title, a version number or a date in the question; no yes/no questions;
the answer must state the fact itself, not point elsewhere ("as per the circular"); plain English.

Document: {title}
Passage:
{text}"""


def norm(q: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", q.lower()).strip()


def existing_questions() -> tuple[set[str], str]:
    rows = [json.loads(line) for p in (V1, PRACTICE) for line in p.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.startswith("//")]
    return {norm(r["question"]) for r in rows}, " ".join(r["question"] + " " + r.get("gold_answer", "") for r in rows)


def interval(graph: VersionGraph, doc_id: str) -> tuple[date | None, date | None]:
    start, end, _ = graph.validity(doc_id)
    return start, end


def from_change_index(docs, text, seen_text, rng) -> dict[str, list[dict]]:
    changes = json.loads((ROOT / "data/tenant_a/api_changes.json").read_text(encoding="utf-8"))
    ident = re.compile(r"^[A-Za-z_][\w.]{3,}$")
    pool, used = [], set()
    for c in changes:
        old, new, src = c.get("old_symbol"), c.get("new_symbol"), c.get("source_doc")
        if (not old or not new or old in used or not ident.match(old) or not ident.match(new.split("(")[0])
                or re.search(rf"\b{re.escape(old)}\b", seen_text) or src not in text or new not in text[src]):
            continue
        used.add(old)
        pool.append(c)
    rng.shuffle(pool)
    v1_docs = [d for d in docs if d.version == "1.10"]
    out = {"trap": [], "timeline": [], "multi_hop": []}
    need_pairs = PLAN[("tenant_a", "multi_hop")]
    pairs, pool = pool[:2 * need_pairs], pool[2 * need_pairs:]  # multi-hop first, so it is never left short
    for a, b in zip(pairs[0::2], pairs[1::2], strict=True):
        out["multi_hop"].append({
            "question": f"My v1 code uses `{a['old_symbol']}` and `{b['old_symbol']}`; what replaces each in v2?",
            "as_of": None, "gold_answer": f"`{a['old_symbol']}` -> `{a['new_symbol']}`; `{b['old_symbol']}` -> `{b['new_symbol']}`.",
            "gold_doc_ids": sorted({a["source_doc"], b["source_doc"]}), "gold_versions": ["2.x"],
            "notes": f"evidence: {a['new_symbol']}"})
    for c in pool:
        old, new, kind = c["old_symbol"], c["new_symbol"], c["change"]
        if len(out["timeline"]) < PLAN[("tenant_a", "timeline")]:
            old_page = next((d.doc_id for d in v1_docs if old in text.get(d.doc_id, "")), None)
            if old_page:
                out["timeline"].append({
                    "question": f"How did `{old}` change between Pydantic 1.10 and 2?", "as_of": None,
                    "gold_answer": f"In 1.10 it was `{old}`; in v2 it is {kind} and replaced by `{new}`.",
                    "gold_doc_ids": [old_page, c["source_doc"]], "gold_versions": ["1.10", "2.x"], "notes": f"evidence: {new}"})
                continue
        if len(out["trap"]) < PLAN[("tenant_a", "trap")]:
            out["trap"].append({
                "question": f"How do I use `{old}` in Pydantic?", "as_of": None,
                "gold_answer": f"`{old}` is {kind} in Pydantic v2; use `{new}` instead.",
                "gold_doc_ids": [c["source_doc"]], "gold_versions": ["2.x"], "notes": f"evidence: {new}"})
    return out


def drafted(model, tenant, category, docs, chunks, text, graph, seen, rng, need) -> list[dict]:
    """Model-drafted items, each checked in code; tries passages until `need` items pass."""
    if category == "as_of":
        pool = [d for d in docs if all(interval(graph, d.doc_id))] if tenant == "tenant_b" else \
               [d for d in docs if d.version == "1.10" and interval(graph, d.doc_id)[0]]
    else:
        pool = [d for d in docs if interval(graph, d.doc_id)[1] is None and (tenant == "tenant_b" or d.version == "2.x")]
    by_doc: dict[str, list] = {}
    for ch in chunks:
        if ch.kind == "text" and 300 <= len(ch.text) <= 2500:
            by_doc.setdefault(ch.doc_id, []).append(ch)
    candidates = [(d, ch) for d in pool for ch in by_doc.get(d.doc_id, [])]
    rng.shuffle(candidates)
    per_doc = 1 if tenant == "tenant_a" else 4  # Kestrel Pay has only 10 documents
    out, used_docs = [], {}
    for doc, ch in candidates:
        if len(out) >= need:
            break
        if used_docs.get(doc.doc_id, 0) >= per_doc:
            continue
        try:
            d: Draft = model.with_structured_output(Draft).invoke(PROMPT.format(
                source="Pydantic" if tenant == "tenant_a" else "RBI regulations", title=doc.title, text=ch.text[:2500]))
        except Exception as exc:  # noqa: BLE001 - one bad draft never stops the set
            print(f"  skip {doc.doc_id}: {type(exc).__name__}")
            continue
        q, ev = d.question.strip(), d.evidence.strip()
        if not (6 <= len(q.split()) <= 30) or norm(q) in seen or len(ev.split()) < 2 or ev not in text[doc.doc_id]:
            continue
        as_of = None
        if category == "as_of":
            start, end = interval(graph, doc.doc_id)
            day = start + timedelta(days=max(0, ((end or date.today()) - start).days // 2))
            if not graph.is_valid(doc.doc_id, day):
                continue
            as_of = day.isoformat()
        seen.add(norm(q))
        used_docs[doc.doc_id] = used_docs.get(doc.doc_id, 0) + 1
        out.append({"question": q, "as_of": as_of, "gold_answer": d.gold_answer.strip(), "gold_doc_ids": [doc.doc_id],
                        "gold_versions": [doc.version or ""], "notes": f"evidence: {ev}"})
        print(f"  {tenant} {category} {len(out)}/{need}: {q[:80]}")
    if len(out) < need:
        raise SystemExit(f"only {len(out)} of {need} {tenant} {category} items passed the checks")
    return out


def replace(model, settings, ids: set[str], seen: set[str], rng) -> None:
    """Drop reviewed-out drafted items and redraft the same number per tenant and category (ids keep their slot)."""
    lines = OUT.read_text(encoding="utf-8").splitlines()
    rows = [json.loads(line) for line in lines if line.strip() and not line.startswith("//")]
    seen |= {norm(r["question"]) for r in rows}
    out = [ln for ln in lines if ln.startswith("//")]
    for tenant in ("tenant_a", "tenant_b"):
        store = TenantStore(settings.data_dir, tenant)
        docs, chunks = store.load_documents(), store.load_chunks()
        graph = VersionGraph.load(store.graph_path)
        text: dict[str, str] = {}
        for ch in chunks:
            text[ch.doc_id] = text.get(ch.doc_id, "") + "\n" + ch.text
        for cat in ("factual", "as_of"):
            slots = [r for r in rows if r["id"] in ids and r["tenant"] == tenant and r["category"] == cat]
            if not slots:
                continue
            fresh = drafted(model, tenant, cat, docs, chunks, text, graph, seen, rng, len(slots))
            for slot, item in zip(slots, fresh, strict=True):
                slot.update(item, notes=item["notes"] + " (redrafted after review)")
    out += [json.dumps(r, ensure_ascii=False) for r in rows]
    OUT.write_text("\n".join(out) + "\n", encoding="utf-8")
    print(f"replaced {len(ids)} items; {len(load_golden(OUT))} items")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--model", default=None, help="model id (default: the configured fallback, Mistral)")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--replace", default=None,
                    help="comma-separated ids of drafted items to drop from an existing v2 set and redraft")
    args = ap.parse_args()
    load_dotenv(ROOT / ".env")
    settings, rng = get_settings(), random.Random(args.seed)
    model = build_model(args.model or settings.models.fallback, settings)
    start_run(settings, cap_usd=1.0)
    seen, seen_text = existing_questions()
    if args.replace:
        replace(model, settings, set(args.replace.split(",")), seen, rng)
        return
    new: dict[tuple[str, str], list[dict]] = {}
    for tenant in ("tenant_a", "tenant_b"):
        store = TenantStore(settings.data_dir, tenant)
        docs, chunks = store.load_documents(), store.load_chunks()
        graph = VersionGraph.load(store.graph_path)
        text: dict[str, str] = {}
        for ch in chunks:
            text[ch.doc_id] = text.get(ch.doc_id, "") + "\n" + ch.text
        short = 0  # change-index items the index could not supply are made up with factual items
        if tenant == "tenant_a":
            for cat, items in from_change_index(docs, text, seen_text, rng).items():
                new[(tenant, cat)] = items
                short += PLAN[(tenant, cat)] - len(items)
        for cat in ("factual", "as_of"):
            need = PLAN[(tenant, cat)] + (short if cat == "factual" else 0)
            new[(tenant, cat)] = drafted(model, tenant, cat, docs, chunks, text, graph, seen, rng, need)
        new[(tenant, "out_of_scope")] = [{"question": q, "as_of": None, "gold_answer": "", "gold_doc_ids": [],
                                              "gold_versions": [], "notes": "not covered by this tenant's knowledge base"}
                                         for q in OUT_OF_SCOPE[tenant]]
    total = sum(len(v) for v in new.values())
    if total != sum(PLAN.values()):
        raise SystemExit(f"{total} new items, planned {sum(PLAN.values())}")
    lines = [line for line in V1.read_text(encoding="utf-8").splitlines() if line.strip()]
    header = ("// v2 = the 100 frozen v1 items + 100 new ones (ids v2-...). New trap/timeline/multi-hop items are built "
              "in code from the Pydantic change index; factual and dated items are AI-drafted from one official passage "
              "each and kept only if the evidence phrase occurs verbatim in the gold document (dated: gold document "
              "valid on as_of); out-of-scope items are hand-written. Kestrel Pay's new items are factual, dated and "
              "out-of-scope only.")
    body = [line for line in lines if not line.startswith("//")]
    counter = 0
    for (tenant, cat), items in new.items():
        for item in items:
            counter += 1
            body.append(json.dumps({"id": f"v2-{tenant[-1]}{counter:03d}", "tenant": tenant, "category": cat, **item},
                                   ensure_ascii=False))
    OUT.write_text("\n".join([header, *body]) + "\n", encoding="utf-8")
    items = load_golden(OUT)
    print(f"wrote {OUT.name}: {len(items)} items")


if __name__ == "__main__":
    main()
