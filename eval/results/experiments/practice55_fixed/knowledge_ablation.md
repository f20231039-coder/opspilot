# Knowledge ablation

Golden set: 55 items, sha256 `ac355b52800cbaca045db8b13b8552dcca9acbd06ed32fb8c56e8da2fce62a15` (AI-drafted from official sources; see eval/golden_set.jsonl).
Metrics are deterministic (no LLM judge). Lower is better for outdated-answer rate.

| System | Answered | Outdated-answer rate | Citation accuracy | Abstention recall | Latency p50 (s) | Cost / query (USD) |
|---|---|---|---|---|---|---|
| full | 55 | 0.0% | 79.2% | 100.0% | 2.38 | 0.0000 |

Phase 1 done (full > hybrid > naive on both): **no**
