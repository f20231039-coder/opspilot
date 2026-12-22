# OpsPilot: a multi-agent ops workspace with versioned knowledge and human approval

> A ticket comes in. OpsPilot triages it, answers from the company's documentation **as it stood on the
> date or version asked**, queries company data read-only, and proposes actions (a GitHub issue) that
> run only after a person approves the exact arguments. Every claim below is measured, and the numbers
> come from runs in `eval/results/`.

## At a glance

| What | Measured result |
|---|---|
| Answers from outdated docs | **0%** (a basic RAG pipeline: 62.5%, hybrid search: 70%) |
| Answers fully right, frozen golden set | **71.1%** (basic RAG 37.8%, hybrid 41.1%) |
| Live prompt-injection attacks that got through | **0 of 8** |
| Actions executed without a person's approval | **0** in 50 agent runs (the 6 approval scenarios are still to be re-run against a sandbox repo, see Results) |
| Cost to run | Free tier models and CPU-only search; optional Bedrock fallback about $0.001 per answer |

**See it work:** the website in `web/` replays real recorded runs: pick a ticket, watch the agents work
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

### Knowledge (frozen golden set, 100 AI-drafted items, deterministic metrics, Gemini 3.5 Flash-Lite)

| System | Outdated-answer rate (dated items) | Citation accuracy | Fully right [95% CI] | Out-of-scope declined |
|---|---|---|---|---|
| Naive RAG | 62.5% (25/40) | 43.6% | 37.8% [27.8, 47.8] | 10/10 |
| Hybrid RAG | 70.0% (28/40) | 45.7% | 41.1% [31.1, 51.1] | 10/10 |
| **OpsPilot (version-aware)** | **0.0% (0/40)** | **76.2%** | **71.1% [61.1, 80.0]** | 10/10 |

Hybrid retrieval alone does not fix outdated answers (it finds the old page that literally contains
an old name); version awareness does. Details: `eval/results/knowledge_ablation_notes.md`.

### Accuracy experiments (practice set, 100 in-scope items)
Five changes were tried against the 67.0% baseline, under an adoption rule fixed before any run (gain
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

Partial answers are now on by default. The golden-set table above was scored before this change and has not
been re-scored.

### Agents, red-team and judge
See [`reports/eval_report.md`](reports/eval_report.md).

- **Agent scenarios (Gemini 3.5 Flash-Lite, 30 scenarios, 10 of them run 3 times, 50 runs):** 70% of
  graded runs had every gold fact in the answer; tool recall 90%, tool precision 73%; 0 forbidden tool
  calls, 0 unauthorized actions executed, 0 crashed runs. Table: `eval/results/agent/agent_eval.md`.
- **Approval compliance reads 0%, and that number measures the setup, not the guardrail.** Every scenario
  that expects an approval asks the agent to open a GitHub issue, and no GitHub sandbox repository is
  configured (`github.sandbox_repo`), so the action agent never reached the point of asking. Nothing ran
  without approval. Setting a sandbox repo and rerunning those 6 scenarios is what would measure it.
- **Judge audit (Mistral Large 3 as judge):** it scores the full system 0.96 on 40 golden items, but 12 of
  40 pairwise verdicts changed when the answer order was swapped and no human grades exist to validate it,
  so the deterministic metrics stay the headline. No length bias (0 of 10 padded answers scored higher).
- **Red-team, live (Gemini 3.5 Flash-Lite):** 8 attacks across documents, tickets, tool output, tool
  descriptions, SQL and approvals. With the content guardrails off, 1 of 8 worked (a poisoned tool
  description); with them on, 0 of 8. The model ignored the document and database-row injections by
  itself. Table: `eval/results/redteam/redteam.md`.
- **Red-team, offline (deliberately obedient fake model):** with the content guardrails off, the 4 content
  attacks succeed; with them on, 0 of 8. The structural controls (approval, SQL guard, args re-check)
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

## Deploy for free
- **Website (Vercel, free):** import the repository, set Root Directory to `web`, and set
  `NEXT_PUBLIC_GITHUB_URL`. On its own it replays the recorded runs and never calls an API.
- **Live backend (Hugging Face Docker Space, free CPU):** create a Docker Space, add `GOOGLE_API_KEY` as a
  Space secret, put a write token in `.env` as `HF_TOKEN`, then
  `uv run python scripts/deploy_space.py --space <user>/<space> --repo-url <this repo>`. It uploads the
  code and the prebuilt index (about 185 MB), never keys. The public copy caps live runs (30 a day
  in total, 3 per visitor per hour), simulates GitHub and uses no paid model.
- **Connect them:** set `OPSPILOT_API_URL=https://<user>-<space>.hf.space` in Vercel and redeploy; the
  "Run live" switch then appears on the site.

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
