# Knowledge ablation

Golden set: 100 items, sha256 `92f4f4608a1146e707d1deb18f889f640c6ceee8027651e13d035c6825877513` (AI-drafted from official sources; see eval/golden_set.jsonl).
Metrics are deterministic (no LLM judge). Lower is better for outdated-answer rate.

| System | Answered | Outdated-answer rate | Citation accuracy | Abstention recall | Latency p50 (s) | Cost / query (USD) |
|---|---|---|---|---|---|---|
| naive | 100 | 62.5% | 43.6% | 100.0% | 5.94 | 0.0000 |
| hybrid | 100 | 70.0% | 45.7% | 100.0% | 5.78 | 0.0000 |
| full | 100 | 0.0% | 76.2% | 100.0% | 5.46 | 0.0000 |

Right = in-scope items that cite at least one gold document (or a valid replacement) and no document outdated at the question's date; declines count as misses. (Scoring adopted 2026-12-22; before, every cited page had to be on the gold list.) Brackets: 95% bootstrap interval. Retrieval metrics score the ranked evidence documents against the gold documents (and their valid replacements).

| System | Right | Hit@5 | MRR | Recall@5 | nDCG@5 |
|---|---|---|---|---|---|
| naive | 45.6% [35.6, 55.6] | n/a | n/a | n/a | n/a |
| hybrid | 46.7% [36.7, 56.7] | n/a | n/a | n/a | n/a |
| full | 84.4% [76.7, 91.1] | n/a | n/a | n/a | n/a |

Phase 1 done (full > hybrid > naive on both): **no**
