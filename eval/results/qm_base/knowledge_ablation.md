# Knowledge ablation

Golden set: 106 items, sha256 `1649ae4e7e1f13bb4a636af1d5d9b956fcda1c83d75c70001ffe056ff62652e3` (AI-drafted from official sources; see eval/golden_set.jsonl).
Metrics are deterministic (no LLM judge). Lower is better for outdated-answer rate.

| System | Answered | Outdated-answer rate | Citation accuracy | Abstention recall | Latency p50 (s) | Cost / query (USD) |
|---|---|---|---|---|---|---|
| full | 106 | 0.0% | 67.3% | 100.0% | 2.65 | 0.0000 |
| agentic | 106 | 0.0% | 70.9% | 100.0% | 4.52 | 0.0000 |

Fully right = in-scope items whose citations are all gold documents or valid replacements; declines count as misses. Brackets: 95% bootstrap interval. Retrieval metrics score the ranked evidence documents against the gold documents (and their valid replacements).

| System | Fully right | Hit@5 | MRR | Recall@5 | nDCG@5 |
|---|---|---|---|---|---|
| full | 66.0% [57.0, 75.0] | 96.0% | 0.853 | 83.2% | 0.763 |
| agentic | 61.0% [52.0, 70.0] | 91.0% | 0.798 | 77.5% | 0.722 |

Phase 1 done (full > hybrid > naive on both): **no**
