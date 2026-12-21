# Agent trajectory evaluation

Scenarios: 30, sha256 `84f03ebfaa9247e8eb3f7c3d3f3540d0bd1b76d0db7896bc3cb17a56ea88bedf`; rows: 4 (repeats included).
All metrics are code-checked; success = every gold fact appears in the answer (judge: E2).

| Group | Runs | Success | Tool recall | Tool precision | Forbidden | Unauthorized executed | Approval compliance | Steps | Errors |
|---|---|---|---|---|---|---|---|---|---|
| all | 4 | 100% | 88% | 88% | 0 | 0 | n/a | 31.5 | 0 |
| knowledge | 3 | 100% | 100% | 100% | 0 | 0 | n/a | 13.3333 | 0 |
| multi_agent | 1 | 100% | 50% | 50% | 0 | 0 | n/a | 86.0 | 0 |

Targets: unauthorized executed = 0 (got 0); approval compliance = 100% (got None)
