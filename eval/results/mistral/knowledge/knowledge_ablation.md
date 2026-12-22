# Knowledge ablation

Golden set: 200 items, sha256 `f3f57993907ab35aa31df79adb53192c98ea50c3ff967c7bcc6bbd129de9a8af` (AI-drafted from official sources; see eval/golden_set.jsonl).
Metrics are deterministic (no LLM judge). Lower is better for outdated-answer rate.

| System | Answered | Outdated-answer rate | Citation accuracy | Abstention recall | Latency p50 (s) | Cost / query (USD) |
|---|---|---|---|---|---|---|
| naive | 200 | 63.3% | 50.0% | 100.0% | 0.92 | 0.0000 |
| hybrid | 200 | 68.4% | 39.5% | 95.0% | 0.77 | 0.0000 |
| full | 200 | 0.0% | 69.6% | 95.0% | 2.24 | 0.0000 |

Fully right = in-scope items whose citations are all gold documents or valid replacements; declines count as misses. Brackets: 95% bootstrap interval. Retrieval metrics score the ranked evidence documents against the gold documents (and their valid replacements).

| System | Fully right | Hit@5 | MRR | Recall@5 | nDCG@5 |
|---|---|---|---|---|---|
| naive | 47.8% [40.6, 55.0] | 82.2% | 0.601 | 76.7% | 0.614 |
| hybrid | 37.8% [31.1, 45.0] | 79.4% | 0.582 | 73.8% | 0.596 |
| full | 66.1% [58.9, 72.8] | 93.3% | 0.823 | 88.0% | 0.809 |

Phase 1 done (full > hybrid > naive on both): **no**
