# Knowledge ablation

Golden set: 43 items, sha256 `84cf2daa8c98c65ef4835dcae03131f62d647a001b3a984e2ed994effea7f3a1` (AI-drafted from official sources; see eval/golden_set.jsonl).
Metrics are deterministic (no LLM judge). Lower is better for outdated-answer rate.

| System | Answered | Outdated-answer rate | Citation accuracy | Abstention recall | Latency p50 (s) | Cost / query (USD) |
|---|---|---|---|---|---|---|
| full | 43 | 12.5% | 66.7% | 100.0% | 2.82 | 0.0000 |

Phase 1 done (full > hybrid > naive on both): **no**
