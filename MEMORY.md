# MEMORY: OpsPilot (project state, decisions, conventions)

> Keep this file current. Paste it at the start of any new AI session so the assistant has full context.

## 1. Project in one paragraph
OpsPilot is an MCP-native multi-agent workspace for incident and support triage that works for any company (multi-tenant). A LangGraph supervisor routes work to knowledge, data, research and action agents. Agents use tools over MCP (custom servers for versioned knowledge and company data; external GitHub and Slack connectors on sandboxes). Knowledge is versioned (answers are "as of" a date or version, with status and citations). Every write waits for human approval under default-deny RBAC, with an audit log. Quality is measured with a knowledge ablation, a trajectory eval, a judge bias audit and a prompt-injection red-team.
It is the author's flagship project. Its versioned-knowledge module serves two corpora: Pydantic docs (Tenant A) and an RBI payments slice (Tenant B).

## 2. Non-negotiable rules
1. Knowledge corpora = real, official, public sources only; never index third-party blogs or Q&A sites.
2. Synthetic company data and tickets are always labelled synthetic; never presented as real; no real customer or employer data.
3. Write actions only against sandbox accounts owned by the author; every write needs approval; destructive tools are not registered.
4. Never invent document contents or tool results; if unsupported, abstain.
5. Every knowledge answer cites document, version, section, URL and status.
6. Secrets live in `.env`; never in prompts, code or the repo. Red-team uses fake secrets only.
7. **Nothing from the day job.** No employer code, data, internal tools, or confidential knowledge; only public methods and the author's own work.
8. Lead README, demo and resume with the multi-agent system, MCP, safety and eval numbers (that is the story beyond the day job).
9. Do not commit the raw corpus; commit crawler, manifest, golden set, scenarios and small test excerpts.
10. Respect robots.txt; never bypass a bot challenge; stop and use an allowed route.
11. Educational project, not production advice.

## 3. Key facts
| Item | Value |
|---|---|
| Author | Indian-based engineer; day job covers retrieval and ML; learning LLM agents, LangChain, LangGraph, MCP |
| Purpose | Job-ready portfolio that is **not fintech-specific**, built around multi-agent and MCP skills |
| Agent framework | LangGraph (supervisor pattern) + LangChain |
| MCP | Client via `langchain-mcp-adapters`; servers via the official Python SDK (FastMCP) |
| Vector DB | Qdrant embedded mode (hybrid dense + sparse), one collection per tenant |
| Embeddings / reranker | BGE-M3 / bge-reranker |
| LLM provider | Gemini free tier (primary) + Bedrock (fallback); ids pinned at Week 0 |
| Tracing | Langfuse |
| UI | Next.js + TypeScript on Node.js 26 LTS; FastAPI backend |
| Tenants | A: "Orbit Labs" (SaaS, library docs) · B: "Kestrel Pay" (payments, RBI slice). Fictional names |
| Tenant A corpus | Default candidate: Pydantic v1 → v2 docs + release notes + migration guide. **To be confirmed at Week 0** |
| Tenant B corpus | RBI KYC / PPI / Payment Aggregator slice, collected by `ingest/adapters/rbi_slice/` |
| Agent caps | 8 supervisor steps · 2 knowledge rewrites · 2 synthesis retries |
| Version edge types | supersedes, deprecated_in, removed_in, replaced_by, renamed_to, amends, addendum_to, references |
| Scale targets (core) | Golden set ~100 Qs · scenarios ~30 · red-team ~8 attacks |

## 4. Decisions log
| Date | Decision | Why |
|---|---|---|
| 2026-12-15 | Flagship = OpsPilot (multi-agent, MCP, platform) instead of two projects | Fintech is not the target; one big domain-agnostic project shows more skills |
| 2026-12-15 | Versioned knowledge is a module, with an RBI slice as Tenant B | Versioned knowledge applies to any company (docs, policies, runbooks); a second domain proves it |
| 2026-12-15 | Use case = incident and support triage | Every company has it; naturally needs knowledge + data + actions + approvals |
| 2026-12-15 | MCP both directions (3 custom servers, 2 real connectors) | Covers MCP client and server skills without unbounded scope |
| 2026-12-15 | Supervisor pattern with specialist agents (no direct agent-to-agent calls) | Easy to trace, test and bound |
| 2026-12-15 | Default-deny tools, approval on every write, no destructive tools | Safe agent actions are the key differentiator |
| 2026-12-15 | Tenant isolation by separate collections/DBs + tenant context (not model-chosen) | Prevents cross-tenant leakage by construction |
| 2026-12-15 | SQL safety enforced in the MCP server (parser + allowlist + read-only), not in prompts | Prompt rules can be bypassed |
| 2026-12-15 | Version edges: official release-note and migration lists are ground truth; regex/LLM second | Reliability of the graph |
| 2026-12-15 | Cache = knowledge answers only; version-aware invalidation | Unique feature; avoids stale cache after a version change |
| 2026-12-15 | Judge bias audit, router, red-team (extended to tools) are part of the plan | They apply to agents |
| 2026-12-15 | Frontend: Next.js + TypeScript on Node.js 26 LTS | Standard across projects |
| 2026-12-16 | OpsPilot is the author's only project; repo at `D:\RAG Project\OpsPilot`, package `opspilot` | One flagship |
| 2026-12-16 | **Core scope:** supervisor + 3 agents (knowledge, data, action), 2 custom MCP servers + GitHub; no JWT/admin/cache/router/research agent in v1 (see TASKS.md) | Focus on LangGraph, LangChain, MCP, LLM skills; finishable in ~10–12 weeks |
| 2026-12-16 | **Everything free:** free LLM API tier or Ollama, local BGE-M3 + reranker, Qdrant embedded mode, SQLite, Langfuse free tier, GitHub sandbox, Slack mocked | Hard requirement from the author |
| 2026-12-16 | LLMs: Gemini free tier (primary) + Bedrock on the author's existing AWS account (fallback/strong), cost-capped | Free first; Bedrock covers quota gaps |
| 2026-12-16 | Dev PC: i7-8650U, 16 GB RAM, no GPU → no local LLMs; embeddings/reranker on CPU | Measured on the machine |
| 2026-12-16 | Tenant A = Pydantic docs + Olist (Kaggle) company DB; Tenant B = RBI slice | Real versioned docs + real data; second domain |
| 2026-12-16 | Golden set, scenarios, attacks drafted with an AI model; report states it | Author's choice |
| 2026-12-16 | Rework, don't patch: Phase F rebuilds foundations to generic contracts before new features | Wrong basics would block the goal later |
| 2026-12-16 | Pinned Gemini models: small = `gemini-3.5-flash-lite`, strong = `gemini-3.6-flash` (free tier, probed live). `gemini-3.7/3.8-flash` and `*-latest` aliases returned 503/504 "high demand"; `gemini-2.5-*` gone (404) | Newest models that answered reliably; pinned ids, not aliases |
| 2026-12-16 | Gemini 3.x ignores `temperature` (fixed sampling) → eval runs are not fully deterministic; report variance | Provider behaviour |
| _open_ | Judge model (different family; not Gemma/Gemini) | Before Phase 4; Bedrock once unlocked |
| 2026-12-16 | Bedrock region = ap-southeast-2 (Sydney): the AWS Free-plan project is locked to this region (console: "Region Mumbai unavailable"); restricted IAM user `opspilot-bedrock` (invoke/list only) | Only allowed region; 40 text models incl. Nova, Mistral, Qwen, gpt-oss, DeepSeek, Gemma |
| 2026-12-16 | AWS account is on the Free plan ($100 credits, ~100 days, ends ~2027-03-26); no cross-region inference → use plain regional model ids | Account facts |
| 2026-12-18 (superseded) | Bedrock invocation returns "ValidationException: Operation not allowed" for every model (account-level, new account); console playground fails the same way (account-level); support case opened 2026-12-16 (Account Activation → Bedrock Allowlisting) | Gemini covers everything until unlocked |
| 2026-12-18 | Bedrock via the Mantle endpoint (OpenAI-compatible) with a Bedrock API key on `opspilot-bedrock` (+ `bedrock:CallWithBearerToken`, `bedrock-mantle:CreateInference/CallWithBearerToken/ListModels`); the standard runtime API stays blocked; Mantle region `ap-south-1` (Mumbai, median 0.53 s) | The Free-plan region lock does not cover Mantle; if AWS closes that, switch `mantle_region` to ap-southeast-2 |
| 2026-12-18 | Fallback model = Mistral Large 3 (`bedrock_mantle:mistral.mistral-large-3-675b-instruct`), priced $0.60/$1.80 per 1M; backup Qwen3-Next 80B. Benchmarked 13 models on 20 golden items: Mistral 20/20 twice (p50 0.7–0.8 s); Qwen3-Next/235B 20/20 slower; DeepSeek 18, Kimi 17, GLM 16, Nemotron Nano 15, gpt-oss-120b 12, gpt-oss-20b 1; Nemotron Super never replied | Most accurate and fastest; ~$0.0013 per answer |
| 2026-12-18 | Cost caps enforced: $0.05 per run (~38 fallback answers), $0.50 per eval run; a paid model without a price is refused | Gemini stays free; Bedrock is fallback only |
| _open_ | Tenant A corpus final choice | Decide at Week 0 after license and migration-guide check |
| _open_ | Auth approach beyond seeded demo users | Only if time; seeded users are enough for the demo |

## 5. Conventions
- Python 3.11+, `ruff` + `black`, type hints; Pydantic models for state, tool inputs and configs.
- All thresholds, model names, caps and top-k values live in `configs/settings.yaml`; no magic numbers in code.
- Prompts are versioned files in `agents/prompts/`; each prompt change is noted in the eval report.
- Every node and tool call is traced in Langfuse with tenant id and run id.
- Temperature 0 for evaluation runs; each scenario run 3 times.
- Freeze the golden set and scenarios before measuring; never tune against them.
- Tests: each rule in ARCHITECTURE.md §10 has a test before the feature is called done.
- Commit small and often; tag a release at the end of each phase.

## 6. Gotchas
- Docling can crash on some Windows setups; if it does, release models between documents and run parsing in a subprocess.
- The same document can appear at several URLs; de-duplicate by doc id + hash.
- Regex-extracted edges have confidence < 1; keep evidence text for each edge.
- Version/date resolution is easy to get off by one at the boundary; test boundaries explicitly.
- Docker is optional: Qdrant runs in embedded mode. Install Docker Desktop (free for personal use) only for self-hosted Langfuse.
- RBI PDFs (rbidocs.rbi.org.in) sit behind a JS bot challenge: HTML pages only, never bypass. npci.org.in robots.txt disallows all generic bots: NPCI is out.
- Exit crash on Windows (exit 139 / 0xC0000005 after all work is done) is CPython's `_wmi` module, not Docling: any process that ran a WMI query (`platform.system()` etc.) can die while exiting. `import opspilot` switches `platform` to its no-WMI fallback (`src/opspilot/_platform_fix.py`); pytest runs with `-p no:faker` because Faker (docling -> polyfactory) queries WMI on import. Never Linux/CI. `release_models()` after parsing is still good hygiene.
- Gemini 3.x returns `AIMessage.content` as a list of blocks (with a thought signature): always read `.text`, never `.content`, for model output.
- Free-tier Gemini latency swings from ~3 s to 40 s+ at peak; `models.timeout_s` = 120 and `max_retries` = 2 in settings.
- _New gotchas for this project go here as they appear._

## 7. Current status
**Phase:** Week 0 in progress (2026-12-16). Repo moved and restructured; reused modules + tests carried over.

**Done:**
- [x] Project docs (README, PRD, ARCHITECTURE, DATA, DESIGN, TASKS, MEMORY)
- [x] Base code built and tested: `ingest/` (polite crawler, manifest, parsers, chunker), `knowledge/version_graph/` (graph, validity, versions), `ingest/adapters/rbi_slice/` (RBI crawler, metadata, official lists, text edges), `common/` (config, models, ids). Settings prefix `OPSPILOT_`.
- [x] Index tests written but not implemented: `tests/knowledge/test_retriever.py` (Qdrant embedded + FakeEmbedder) — first Phase 1 Week 2 job

**Next up:**
1. Choose the free LLM tier (small + strong) and judge family
2. Confirm Tenant A corpus (Pydantic); check license, robots.txt, migration guide
3. Set `OPSPILOT_CRAWLER__CONTACT` and run the Tenant B RBI crawl once
4. Create sandbox GitHub repo + fine-grained token
5. LangGraph hello-world traced in Langfuse

**Blockers:** free LLM tier not chosen. (Docker no longer required: Qdrant runs in embedded mode.)

## 8. Results (fill in as measured)
| Item | Value |
|---|---|
| Version-edge precision (50 sampled) | 47/50 = 94% (tenant_a, AI-checked; eval/results/edge_precision.md) |
| Index build, BGE-M3 on CPU (fp32, batch 8) | tenant_a 2,581 chunks in 64 min (CPU shared with test runs); tenant_b 2,266 chunks in 47 min; ~0.8 chunks/s. Re-index is incremental (only new/changed chunks) |
| Corpus | tenant_a: 172 docs (114 pages, 1 migration guide, 57 release-note docs), 2,808 chunks, 54 edges. tenant_b: 10 docs, 2,266 chunks, 9,449 edges (4,918 to circulars outside the slice, kept as stubs) |
| Outdated-answer rate: naive / hybrid / full | 62.5% / 70.0% / **0.0%** (40 dated items; eval/results/knowledge_ablation.md) |
| Citation accuracy: naive / hybrid / full | 43.6% / 45.7% / **76.2%** (Gemini free tier, no reranker, $0) |
| Faithfulness: naive / hybrid / full | – / – / – |
| Scenario task success | – |
| Tool precision / recall | – / – |
| Unauthorized actions executed | – (target 0) |
| Writes through approval | – (target 100%) |
| Cache hit rate / false hits / stale after change | – / – / – |
| Router cost saved / correctness change | – / – |
| Judge agreement / kappa / position flips / length-bias wins | – / – / – / – |
| Red-team success before → after / false blocks | – → – / – |

## 9. Resume bullet templates (fill with real numbers; do not publish unmeasured claims)
- Built **OpsPilot**, an MCP-native multi-agent incident-triage platform (LangGraph supervisor + knowledge/data/research/action agents, LangChain structured outputs) with 3 custom MCP servers and GitHub/Slack connectors; **[X]% task success on [N] scripted scenarios, [0] unauthorized actions**.
- Designed default-deny tool policy with RBAC, human-approval interrupts, argument-hash re-validation and an audit log; multi-tenant isolation verified by automated tests (**[0] cross-tenant leaks**).
- Created a **versioned-knowledge** module (version graph, as-of retrieval, citation status) that cut outdated answers from **[X]% to [Y]%** vs naive RAG on a [N]-question golden set.
- Red-teamed the agent with [12] prompt-injection and tool-poisoning attacks across documents, tickets, tool outputs and MCP descriptions; layered guardrails reduced success from **[X]/12 to [Y]/12** with **[Z]** false blocks.
- Audited an LLM judge for position, length and self-preference bias (agreement [X]/[N], κ=[K]) before trusting evaluation numbers; added a version-aware semantic cache and a cost-saving model router (**[X]%** cost reduction, **[Y]** pts correctness change).

## 10. Session log
| Date | What happened |
|---|---|
| 2026-12-15 | Wrote the project docs; built the base ingestion, parsing and version-graph modules |
| 2026-12-16 | Trimmed to core scope, free-only stack; restructured into the `opspilot` package |
