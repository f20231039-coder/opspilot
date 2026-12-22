# Knowledge ablation

Golden set: 200 items, sha256 `7c6d1ffbdd38202a1351c4d7d4f3f8367ded73a40e687539902bef96066fcf7c` (AI-drafted from official sources; see eval/golden_set.jsonl).
Metrics are deterministic (no LLM judge). Lower is better for outdated-answer rate.

| System | Answered | Outdated-answer rate | Citation accuracy | Abstention recall | Latency p50 (s) | Cost / query (USD) |
|---|---|---|---|---|---|---|
| naive | 200 | 63.3% | 50.0% | 100.0% | 0.92 | 0.0000 |
| hybrid | 200 | 68.4% | 39.5% | 95.0% | 0.77 | 0.0000 |
| full | 200 | 0.0% | 70.2% | 95.0% | 2.24 | 0.0000 |

Right = in-scope items that cite at least one gold document (or a valid replacement) and no document outdated at the question's date; declines count as misses. (Scoring adopted 2026-12-22; before, every cited page had to be on the gold list.) Brackets: 95% bootstrap interval. Retrieval metrics score the ranked evidence documents against the gold documents (and their valid replacements).

| System | Right | Hit@5 | MRR | Recall@5 | nDCG@5 |
|---|---|---|---|---|---|
| naive | 55.0% [47.2, 62.2] | 82.2% | 0.601 | 75.6% | 0.608 |
| hybrid | 48.9% [41.7, 56.7] | 79.4% | 0.582 | 73.1% | 0.592 |
| full | 83.3% [77.8, 88.3] | 93.3% | 0.823 | 87.0% | 0.804 |

Phase 1 done (full > hybrid > naive on both): **no**
