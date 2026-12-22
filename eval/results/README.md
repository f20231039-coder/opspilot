# Evaluation results

Every number in the README and in `reports/eval_report.md` comes from the rows in this folder.

| Path | What it is |
|---|---|
| `mistral/knowledge_v2_1/` | Knowledge ablation, Mistral Large 3, golden set v2.1 (200 items): the headline |
| `mistral/knowledge/` | The same answers scored against v2 before the gold lists were widened |
| `knowledge_*.jsonl`, `knowledge_ablation.md`, `knowledge_ablation_notes.md` | Knowledge ablation, Gemini 3.5 Flash-Lite, golden set v1 (100 items) |
| `mistral/agent/`, `agent/` | Agent scenarios: Mistral (30 x 3 runs) and Flash-Lite (50 runs) |
| `mistral/approval_sandbox/` | The 6 approval scenarios against a real GitHub sandbox repo |
| `mistral/redteam/`, `redteam/` | Red-team: 16 attacks on Mistral, 8 on Flash-Lite, guardrails off and on |
| `judge_mistral/`, `judge_audit.md` | LLM-judge audit (position and length bias) |
| `phase_q.md`, `experiments/` | Accuracy experiments on the practice set, each run with its baseline and comparison |
| `edge_precision.md` | Spot check of version-graph edges |
| `golden_freeze.txt` | sha256 of the golden set each results folder was scored against |
