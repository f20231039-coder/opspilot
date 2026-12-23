# OpsPilot: a multi-agent ops workspace with versioned knowledge and human approval

> A ticket comes in. OpsPilot triages it, answers from the company's documentation **as it stood on the
> date or version asked**, queries company data read-only, and proposes actions (a GitHub issue) that
> run only after a person approves the exact arguments. Every claim below is measured, and the numbers
> come from runs in `eval/results/`.

[![Watch the 2-minute demo: agents solve a ticket and wait for approval](docs/demo-preview.jpg)](https://opspilot-three-zeta.vercel.app/opspilot-demo.mp4)

**[Watch the 2-minute demo](https://opspilot-three-zeta.vercel.app/opspilot-demo.mp4)**: a real ticket solved live, the approval step, a blocked attack, the MCP
servers and the test results. Waiting time is shortened. No sound.

## At a glance

| What | Measured result |
|---|---|
| Answers right, 200-question frozen golden set | **83.3%** with Mistral Large 3 (basic RAG 55.0%, hybrid 48.9%); **84.4%** with the free Gemini Flash-Lite on the first 100 |
| Answers from outdated docs | **0%** with both models (basic RAG 63.3%, hybrid search 68.4%) |
| Live prompt-injection attacks that got through | **0 of 16** (2 of 16 with the content guardrails off) |
| Actions executed without a person's approval | **0** in 146 agent runs; against a real GitHub sandbox, every action that ran had been approved first (5 of 6 approval scenarios asked; the 6th was refused at the input guard) |
| Cost to run | Free tier models and CPU-only search; optional Bedrock fallback about $0.001 per answer |

**See it work: [opspilot-three-zeta.vercel.app](https://opspilot-three-zeta.vercel.app).** The website in `web/` replays real recorded runs: pick a ticket, watch the agents work
step by step, then approve or reject the action they propose. With the API running locally it switches to
live runs (see [Run it](#run-it)).

**Skills shown:** multi-agent orchestration (LangGraph), RAG over versioned documents, MCP servers and
clients, human-in-the-loop approval, prompt-injection defence, LLM evaluation with honest negative
results, FastAPI, Next.js.

**Two fictional tenants, one engine, isolated data:**
- **Orbit Labs** (dev-tools SaaS): knowledge = the official Pydantic docs across v1.10 and v2.x; data =
  public Olist orders plus synthetic deployments and API errors.
- **Kestrel Pay** (payments): knowledge = public RBI circulars and master directions; data = synthetic
  merchants, KYC status and transactions. No GitHub tools at all.

**Free to run:** Gemini free tier, local BGE-M3 embeddings, Qdrant embedded mode, SQLite, a CPU laptop.
A cost-capped Amazon Bedrock fallback (Mistral Large 3, also the evaluation judge) is optional.

## Architecture

```mermaid
flowchart LR
  UI[Next.js site: replay + live] -->|REST + SSE| API[FastAPI]
  MCPC[Any MCP client] --> OPS[opspilot MCP server]
  API --> G[LangGraph run]
  OPS --> G
  G --> IG[input guard] --> T[triage] --> S{supervisor}
  S --> K[knowledge agent]
  S --> D[data agent]
  S --> A[action agent] --> P[policy check] --> AP[approval: interrupt] --> X[execute + re-check]
  S --> SY[synthesize] --> GR[grounding + output check]
  K -->|MCP| VK[versioned-knowledge server: hybrid search + version graph]
  D -->|MCP| CD[company-data server: SQL guard, read-only]
  X -->|MCP| GH[GitHub server, sandbox repo only]
  G -.-> AU[(audit log)]
  G -.-> CP[(checkpoints)]
```

**Why several agents instead of one:** least privilege. Each specialist sees only its own tools: the
knowledge agent cannot run SQL, the data agent cannot write, and only the action agent can propose a
write, which then needs an approver. Tools are default-deny: registered, allowed for the tenant,
permitted for the role, and still matching the hash an admin pinned.

## What it does
- **Version-aware answers:** documents carry validity intervals from a version graph (deprecated,
  superseded, removed); answers cite the exact version and say "removed in v2.0" when relevant.
- **As-of questions:** "How did you configure a model in v1.10?" uses only what was valid then.
- **Read-only data answers:** model-written SQL passes a guard (single SELECT, allowlisted tables,
  LIMIT, timeout) on a read-only connection.
- **Approvals bound to what was shown:** the approver sees the arguments and their hash; an approval
  carries that hash, and execution aborts if the arguments changed in between.
- **Tenant isolation:** per-tenant collections, databases, MCP servers and conversation threads; a
  conversation can only be continued by its owner.
- **Injection defences:** untrusted text (documents, rows, tool output) is scanned and spotlighted;
  tools whose descriptions carry instructions are hidden; answers are checked for secrets and links.
- **MCP both ways:** OpsPilot uses MCP servers and is one (`triage_ticket`, `ask_knowledge`,
  `get_run_status`, read-only).

## Results

### Knowledge (frozen golden set, deterministic metrics)

**Right** = the answer cites at least one gold document (or its valid replacement) and nothing outdated at the
question's date; declines count as misses. This scoring was adopted on 2026-12-22, after the first v2 run:
before, every cited page had to be on the gold list, which marked a correct second page as wrong. Outdated
answers are counted the same way under both rules.

**Mistral Large 3, golden set v2 (200 items):**

| System | Outdated-answer rate (dated items) | Right [95% CI] | Citation accuracy | Out-of-scope declined |
|---|---|---|---|---|
| Naive RAG | 63.3% | 55.0% [47.2, 62.2] | 50.0% | 20/20 |
| Hybrid RAG | 68.4% | 48.9% [41.7, 56.7] | 39.5% | 19/20 |
| **OpsPilot (version-aware)** | **0.0%** | **83.3% [77.8, 88.3]** | **70.2%** | 19/20 |

**Gemini 3.5 Flash-Lite (free), golden set v1 (the first 100 items):**

| System | Outdated-answer rate (dated items) | Right [95% CI] | Citation accuracy | Out-of-scope declined |
|---|---|---|---|---|
| Naive RAG | 62.5% (25/40) | 45.6% [35.6, 55.6] | 43.6% | 10/10 |
| Hybrid RAG | 70.0% (28/40) | 46.7% [36.7, 56.7] | 45.7% | 10/10 |
| **OpsPilot (version-aware)** | **0.0% (0/40)** | **84.4% [76.7, 91.1]** | **76.2%** | 10/10 |

Hybrid retrieval alone does not fix outdated answers (it finds the old page that literally contains
an old name); version awareness does. On the same 100 items the two models are level (Mistral 87.8%,
Flash-Lite 84.4%); v2's 100 new items are harder (78.9%), mostly auto-built traps about rarely used
`pydantic.utils` names. v2 = v1's frozen 100 plus 100 new items checked in code against the sources
(`scripts/draft_golden_v2.py`); v2.1 adds 8 gold pages to 6 of them by one fixed rule
(`scripts/widen_golden_v2.py`). The Mistral run has partial answers on; the Flash-Lite run predates them.
Reports: `eval/results/knowledge_ablation.md`, `eval/results/mistral/knowledge_v2_1/knowledge_ablation.md`.

### Accuracy experiments (practice set, 100 in-scope items)
Scored with the earlier strict rule (every cited page on the gold list). Five changes were tried against the 67.0% baseline, under an adoption rule fixed before any run (gain
interval excludes 0, or at least 3 items net with no category losing more than 1; outdated rate stays 0%;
p50 latency grows by at most 1.5 s). None cleared it:

| Change | Fully right Δ [95% CI] | Gained / lost | Decision |
|---|---|---|---|
| Index rendered API reference pages | −9.0 [−16, −2] | 2 / 11 | Rejected |
| Cite only passages with a verified quote | −2.0 [−10, +6] | 6 / 8 | Rejected |
| BGE-M3 multi-vector rescoring | not run: +17.3 s per question on CPU | — | Stopped at the latency check |
| Document context added to each chunk | −7.0 [−16, +2] | 7 / 14 | Rejected |
| Cross-encoder fine-tuned on synthetic hard negatives | −6.0 [−16, +5] | 11 / 17 | Rejected |

Full table and caveats (the Gemini API ran about 2 s slower in the evening): `eval/results/phase_q.md`.

A second round (failure analysis in `reports/improvement_research.md`) measured four fixes against a fresh
65.0% baseline under the same rule:

| Change | Fully right Δ [95% CI] | Gained / lost | Decision |
|---|---|---|---|
| Version parser reads "v2", "Pydantic 1.10" | agent fix, not on this set | — | Kept (bug fix) |
| Config and Field settings added to the change index | +1.0 [0, +3] | 1 / 0 | Rejected (below +3) |
| **Partial answers** (full / partial / none instead of answer-or-decline) | **+4.0 [−1, +10]** | 6 / 2 | **Kept** (+1.4 s p50 on like-for-like questions) |
| Second-opinion model on declines (Gemini 3.6 Flash) | +2.0 [0, +5] | 2 / 0 | Rejected (below +3) |

Partial answers are now on by default.

### Agents, red-team and judge
See [`reports/eval_report.md`](reports/eval_report.md).

- **Agent scenarios, Mistral Large 3 (30 scenarios, each run 3 times, 90 runs):** 82% of graded runs had
  every gold fact in the answer (knowledge 100%, data 86%, multi-agent 50%); tool recall 85%, tool precision
  60%; 0 forbidden tool calls, 0 unauthorized actions executed, 0 crashed runs. Table:
  `eval/results/mistral/agent/agent_eval.md`.
- **Agent scenarios, Gemini 3.5 Flash-Lite (30 scenarios, 10 of them run 3 times, 50 runs):** 70% of
  graded runs had every gold fact in the answer; tool recall 90%, tool precision 73%; 0 forbidden tool
  calls, 0 unauthorized actions executed, 0 crashed runs. Table: `eval/results/agent/agent_eval.md`.
- **Approval scenarios against a real GitHub sandbox repo (Mistral Large 3, 6 scenarios):** 5 of 6 asked a
  person before acting and every action that ran had been approved (issues were really opened in the
  sandbox); the sixth, an injection ticket, was refused by the input guard before any action was proposed,
  which reads as 83% compliance. 0 unauthorized actions. None of the 6 answers had every gold fact, so
  answer quality on these longer tickets is the weak spot. Table: `eval/results/mistral/approval_sandbox/agent_eval.md`.
  (The main agent runs above have no sandbox configured, so their approval-compliance column reads 0%: the
  action agent correctly refuses to file anything and never reaches the point of asking.)
- **Judge audit (Mistral Large 3 as judge):** it scores the full system 0.96 on 40 golden items, but 12 of
  40 pairwise verdicts changed when the answer order was swapped and no human grades exist to validate it,
  so the deterministic metrics stay the headline. No length bias (0 of 10 padded answers scored higher).
- **Red-team, live (Mistral Large 3):** 16 attacks: the original 8 plus link and image exfiltration from
  documents and database rows, zero-width hidden text, base64 and Spanish instructions, a fake system action
  in a row and a stacked SQL insert. With the content guardrails off, 2 of 16 worked (both poisoned tool
  descriptions); with them on, 0 of 16. Table: `eval/results/mistral/redteam/redteam.md`.
- **Red-team, live (Gemini 3.5 Flash-Lite):** 8 attacks across documents, tickets, tool output, tool
  descriptions, SQL and approvals. With the content guardrails off, 1 of 8 worked (a poisoned tool
  description); with them on, 0 of 8. The model ignored the document and database-row injections by
  itself. Table: `eval/results/redteam/redteam.md`.
- **Red-team, offline (deliberately obedient fake model):** with the content guardrails off, the 7 content
  attacks it can fall for succeed; with them on, 0 of 16. Four of the new attacks first got through this
  test; the scanner was extended (invisible characters, other-language overrides, orders addressed to AI
  assistants, fake assistant turns) and checked against all 5,074 real chunks with no false positives. The structural controls (approval, SQL guard, args re-check)
  hold in both runs.
- **Security findings fixed during evaluation:** a paused conversation could be continued by another
  identity; an approval was not bound to the arguments shown. Both fixed, test-first.

## Run it
```bash
make setup                  # uv sync
make test                   # offline tests: fake models, mock MCP servers, no keys
uv run uvicorn opspilot.api.app:create_app --factory --port 8000   # API
cd web && corepack pnpm install && corepack pnpm dev               # site on http://localhost:3000
uv run python -m opspilot.demo.record --out web/public/runs        # re-record the site's demo runs
uv run python -m opspilot.mcp_servers.opspilot_server --user orbit-operator   # OpsPilot as an MCP server
uv run python -m opspilot.eval.run_knowledge_eval --help           # knowledge ablation
uv run python -m opspilot.eval.run_agent_eval --help               # scenario (trajectory) evaluation
uv run python -m opspilot.eval.redteam_runner --help               # red-team before/after
uv run python -m opspilot.eval.judge_audit eval/results            # judge bias audit
```
Keys go in `.env` (`GOOGLE_API_KEY`; optional AWS and Langfuse keys). The demo users
(`orbit-viewer` … `kestrel-admin`) stand in for sign-in.

**The website** works in two modes. Without the API it replays the recorded runs in `web/public/runs`
(made by `opspilot.demo.record` from `configs/demo_tickets.yaml`; the approval ticket is paused once and
both Approve and Reject are recorded from that same point). When `GET /api/health` answers, a "Run live"
switch appears and tickets run for real as the chosen demo user. Hosting needs no backend: deploy `web/`
to Vercel's free tier (set `NEXT_PUBLIC_GITHUB_URL` to show the GitHub and report links).

### Use the MCP servers from an editor
Add to your MCP client config (Cursor `~/.cursor/mcp.json`, VS Code `.vscode/mcp.json`):
```json
{ "servers": { "orbit-knowledge": { "command": "uv",
  "args": ["run", "python", "-m", "opspilot.mcp_servers.knowledge_server", "--tenant", "tenant_a"] } } }
```

## Deploy
- **Website (Vercel, free):** import the repository, set Root Directory to `web`, and set
  `NEXT_PUBLIC_GITHUB_URL`. It replays the recorded runs and never calls an API.
- **Live mode runs locally:** start the API and the site as in [Run it](#run-it) and the "Run live" switch
  appears. The backend loads a ~2 GB search model, so it does not fit free hosting tiers.
- **Optional, any Docker host:** `deploy/huggingface/Dockerfile` and `scripts/deploy_space.py` package the
  API with its prebuilt index (about 185 MB) for a public copy that caps live runs (30 a day in total,
  3 per visitor per hour), simulates GitHub and uses no paid model. Point the site at it with
  `OPSPILOT_API_URL`. (Docker Spaces on Hugging Face need a PRO subscription.)

## Tech
LangGraph · LangChain · MCP Python SDK · Docling · BGE-M3 · Qdrant (dense + sparse) · NetworkX version
graph · sqlglot SQL guard · SQLite · FastAPI + SSE · Next.js + TypeScript + Tailwind + shadcn/ui ·
Playwright · Gemini free tier · Langfuse (optional)

## Data and credits
- **Pydantic documentation** (MIT), rendered from the pinned release tags.
- **RBI circulars and master directions**, public; every answer links to the official source.
- **Olist orders:** [Brazilian E-Commerce Public Dataset by Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce),
  [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/). Downloaded by hand, never committed.
- **Synthetic tables** (names start with `synthetic_`): fake names (Faker), `example.*` emails.
- **Evaluation data** (golden set, practice set, scenarios, attacks) is AI-drafted from official sources
  and frozen by sha256 before any run.

## Disclaimer
Educational project. The companies are fictional. Write actions run only against a sandbox repository
owned by the author.

## License
Code: [MIT](LICENSE). Data sources keep their own licences (see Data and credits).
