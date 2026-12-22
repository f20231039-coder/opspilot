"""Golden set v2.1: v2 with the gold-document lists of its 100 new items widened by one fixed rule.

    uv run python scripts/widen_golden_v2.py

Why: v2's new items were labelled with the single page their evidence came from, so an answer citing a second
page that says the same thing (e.g. the validators page next to the migration guide) scored as wrong. v1's
items list every such page. The rule, applied to every new item alike and without looking at any answer:

    a document is added to an item's gold list when it is in the same tenant, is valid when the item asks
    (still current for an undated item; valid on as_of for a dated one), and its text contains the item's
    evidence phrase, exactly. (A first draft also matched a dotted name's last part; it was dropped before any
    scoring because "validator" alone matched 62 pages, which would have made those items nearly free.)

v1's 100 items and every question and answer are unchanged. Written 2026-12-22, after v2's first scoring.
"""

import json
from datetime import date
from pathlib import Path

from opspilot.common.config import get_settings
from opspilot.eval.golden import load_golden
from opspilot.ingest.corpus import TenantStore
from opspilot.knowledge.version_graph.graph import VersionGraph

ROOT = Path(__file__).resolve().parents[1]
SRC, OUT = ROOT / "eval/golden_set_v2.jsonl", ROOT / "eval/golden_set_v2_1.jsonl"


def needles(evidence: str) -> list[str]:
    return [evidence.strip().strip("`")]


def main() -> None:
    settings = get_settings()
    lines = SRC.read_text(encoding="utf-8").splitlines()
    texts, graphs, docs = {}, {}, {}
    for tenant in ("tenant_a", "tenant_b"):
        store = TenantStore(settings.data_dir, tenant)
        graphs[tenant] = VersionGraph.load(store.graph_path)
        docs[tenant] = [d.doc_id for d in store.load_documents()]
        for ch in store.load_chunks():
            texts[ch.doc_id] = texts.get(ch.doc_id, "") + "\n" + ch.text
    out, added = [], 0
    for line in lines:
        if line.startswith("//"):
            out.append(line)
            continue
        if not line.strip():
            continue
        item = json.loads(line)
        evidence = item["notes"].split("evidence:", 1)[1].split(" (redrafted")[0] if "evidence:" in item["notes"] else ""
        if item["id"].startswith("v2-") and item["gold_doc_ids"] and evidence.strip():
            g, keys = graphs[item["tenant"]], needles(evidence)
            day = date.fromisoformat(item["as_of"]) if item["as_of"] else None
            for doc_id in docs[item["tenant"]]:
                if doc_id in item["gold_doc_ids"]:
                    continue
                valid = g.is_valid(doc_id, day) if day else g.validity(doc_id)[1] is None
                if valid and any(k in texts.get(doc_id, "") for k in keys):
                    item["gold_doc_ids"].append(doc_id)
                    added += 1
        out.append(json.dumps(item, ensure_ascii=False))
    out[0] = out[0] + (" v2.1: gold lists of the new items widened by the fixed rule in scripts/widen_golden_v2.py "
                       "(same tenant, valid when asked, text contains the evidence phrase).")
    OUT.write_text("\n".join(out) + "\n", encoding="utf-8")
    print(f"wrote {OUT.name}: {len(load_golden(OUT))} items, {added} gold documents added")


if __name__ == "__main__":
    main()
