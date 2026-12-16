# TASKS: OpsPilot (core scope)

Plan: about 11 weeks part-time (detailed plan: `docs/plans/2026-12-16-opspilot.md`, kept local). **Core scope** (decided 2026-12-16): the project shows LangGraph, LangChain, MCP and LLM engineering. Retrieval is reused, not extended. Platform padding (auth, admin, many tenants features) is cut.
**Everything must be free:** free-tier or local tools only (see ARCHITECTURE.md §7 "Free-only stack").

Legend: `[ ]` todo · `[x]` done · **(M)** Must · **(S)** Should · **(C)** Could

Effort split to aim for: ~70% agents + MCP + LLM safety/eval · ~20% reusing retrieval · ~10% thin UI + demo.

---

## Week 0: Setup and decisions
- [x] **(M)** Repo `OpsPilot` with package `opspilot` in the ARCHITECTURE.md §6 layout
- [x] **(M)** Base modules built with tests: polite crawler + manifest, HTML/Docling parsing, paragraph chunker, version graph (validity, version chains, replacements), RBI slice adapter (Tenant B)
- [ ] **(M)** LLM layer: **Gemini free tier** (small + strong) with **Bedrock** fallback on the author's AWS account; response cache, rate limits, per-run cost cap; pin model ids after listing what the accounts offer. Judge model decided before Phase 4 (different family)
- [x] **(M)** Tenant A = Pydantic v1 → v2 docs (git, MIT) + Olist e-commerce dataset from Kaggle (CC BY-NC-SA) as the company DB; Tenant B = RBI slice (decided 2026-12-16)
- [ ] **(M)** Set `OPSPILOT_CRAWLER__CONTACT` in `.env` and run the Tenant B RBI crawl once (KYC, PPI, PA + must-have list)
- [ ] **(M)** Sandbox GitHub repo (free account) for issues; fine-grained token limited to that repo in `.env`
- [ ] **(S)** Langfuse (free Cloud Hobby tier or self-hosted) connected to a LangGraph hello-world run
- [ ] **(S)** CI skeleton on GitHub Actions (free for public repos): ruff + pytest

**Done when:** a LangGraph hello-world calls Gemini (and Bedrock as fallback) and its run appears in Langfuse; the default test suite is green.

---

## Phase F (Week 1): Foundation rework (rework, don't patch)
- [ ] **(M)** Generic tenant-aware contracts (Document, Chunk, Edge, Citation; deprecated/removed statuses; version edge types)
- [ ] **(M)** Source-adapter protocol; tenant-scoped manifest and storage
- [ ] **(M)** Generic parsing (section paths, markdown parser); RBI HTML parser moves into the RBI adapter
- [ ] **(M)** Generic version graph with version calendar and API-change index
- [ ] **(M)** One section-aware chunker for all corpora
- [ ] **(M)** `tenants.yaml`, `TenantContext`, ingest pipeline and per-tenant CLI
- [ ] **(M)** RBI refit as the Tenant B adapter, behaviour locked by a snapshot test
- [ ] **(M)** Architecture test: the core has no domain or tenant knowledge

**Done when:** all tests green, architecture test green, RBI pipeline unchanged on fixtures.

---

## Phase 1 (Weeks 1–3): Versioned-knowledge engine (reuse, don't extend)
### Week 1: Tenant A ingestion
- [ ] **(M)** Git-docs adapter: Pydantic docs per version (git tags), release notes, migration guide → `data/raw`, manifest
- [ ] **(M)** Section-aware chunker for markdown (heading path as `section_path`, code blocks whole)
- [ ] **(M)** Metadata: version label, date, doc_type, source_url, sha256
- [ ] **(M)** Unit tests on 5 sample pages

### Week 2: Version graph and index
- [ ] **(M)** Extend the version graph with `deprecated_in`, `removed_in`, `replaced_by`, `renamed_to` and a version-label ↔ date resolver
- [ ] **(M)** Migration-guide + release-note edges (official lists first); manual check of 50 edges, record precision
- [ ] **(M)** Embed (BGE-M3 dense + sparse, local) and index in Qdrant **embedded mode** per tenant with validity payload (index tests already written in `tests/knowledge/test_retriever.py`)
- [ ] **(M)** Reranker (local bge-reranker)

### Week 3: Retrieval, baseline and first eval
- [ ] **(M)** Hybrid retrieval + rerank + validity filter + version resolution, answers with citations and status
- [ ] **(M)** Naive RAG baseline
- [ ] **(M)** Golden set: ~100 questions (≥ 25 trap/as_of; ~20 from the Tenant B RBI trap set); freeze it
- [ ] **(M)** Ablation naive → hybrid → full: outdated-answer rate, citation accuracy

**Done when:** full > hybrid > naive on outdated-answer rate and citation accuracy.

---

## Phase 2 (Weeks 4–6): Agents and MCP (the heart of the project)
### Week 4: Knowledge sub-graph and MCP servers
- [ ] **(M)** Knowledge sub-graph (LangGraph): analyze → retrieve → rerank → resolve → grade → rewrite (≤ 2)
- [ ] **(M)** `versioned-knowledge` MCP server (official MCP Python SDK): `ask`, `get_document`, `get_timeline`, `list_changes`
- [ ] **(M)** Company DBs (`make seed-db`): Olist (Kaggle) + labelled `synthetic_` errors/deployments tables for Tenant A; synthetic payments tables for Tenant B
- [ ] **(M)** `company-data` MCP server with SQL guard (`describe_schema`, `run_select`) + `test_sql_guard`
- [ ] **(S)** Check both servers in MCP Inspector (free) and record a screenshot

### Week 5: Supervisor and specialist agents
- [ ] **(M)** `RunState`, supervisor graph with step cap (8), 3 agents: knowledge, data, action
- [ ] **(M)** Triage node with LangChain structured output; models via `init_chat_model` from config
- [ ] **(M)** MCP client via `langchain-mcp-adapters` + tool registry (allowlist, risk level, per-agent tool lists)
- [ ] **(M)** `synthesize` + `grounding_check` + `abstain`; checkpointer for durable threads
- [ ] **(M)** `test_agent_paths` (out-of-scope, caps, loop bounds)

### Week 6: Actions and approvals
- [ ] **(M)** GitHub MCP connector against the sandbox repo (create issue / comment only) + a local mock for CI
- [ ] **(M)** `action_planner` → `policy_check` (default deny) → `interrupt()` approval → `execute_tool` with args-hash re-check
- [ ] **(M)** Audit log; tool pinning (hash of name + description + schema)
- [ ] **(M)** Tests: `test_tool_policy`, `test_approval_args_hash`, `test_pinning`
- [ ] **(C)** Slack: mocked MCP server only (a free test workspace if time allows)

**Done when (the real finish line):** a ticket flows triage → knowledge → data → proposed GitHub issue → approval → executed on the sandbox, fully traced. Everything after this is a bonus.

---

## Phase 3 (Week 7): Thin product layer
- [ ] **(M)** FastAPI with SSE streaming of agent steps; seeded demo users + a role switcher (no JWT/login system)
- [ ] **(M)** `TenantContext` (two knowledge collections, two DBs) + one `test_tenant_isolation`
- [ ] **(M)** Next.js UI, one workspace screen: chat + agent trace + sources + as-of picker, and the approval card
- [ ] **(C)** OpsPilot as an MCP server (`triage_ticket`, `ask_knowledge`)

---

## Phase 4 (Weeks 8–10): Evaluation, security and ship
### Week 8: Trajectory eval and judge check
- [ ] **(M)** ~30 scenarios (`eval/scenarios.jsonl`) across knowledge, data, action, permission-denied, injection, out-of-scope; freeze
- [ ] **(M)** Scenario runner: task success, tool precision/recall, unauthorized actions (target 0), approval compliance (target 100%), steps, cost
- [ ] **(M)** Judge check (lite): hand-grade ~30 items, agreement + kappa, both-order pairwise judging, judge from a different family
- [ ] **(M)** Fix top failure modes; re-run

### Week 9: Red-team
- [ ] **(M)** ~8 attacks on agent channels: poisoned doc, hidden HTML instruction, ticket role-switch, "auto-approve" ticket, poisoned DB row, poisoned MCP tool description, DELETE/DROP via data agent, args change after approval
- [ ] **(M)** Guardrails (spotlighting, scanning, output check, least privilege, pinning, approval re-check); before/after + false blocks on 15 normal tasks

### Week 10: Ship
- [ ] **(M)** `reports/eval_report.md` with tables and 3–5 failure case studies
- [ ] **(M)** CI: unit + isolation tests + small knowledge and scenario smoke runs (mocked LLM where possible to stay free)
- [ ] **(M)** README with real numbers, architecture diagram, "why multi-agent" (least privilege per agent), MCP usage
- [ ] **(M)** 2-minute demo video (primary showcase); UI on Vercel Hobby (free) if a live link is wanted
- [ ] **(M)** Resume bullets in MEMORY.md with real numbers only

---

## Deferred (only after Week 10, only if free)
- Research agent (web search APIs are rarely free) · long-term memory store · semantic cache with version-aware invalidation · model router · admin screen · JWT auth · A2A · Neo4j explorer · scheduled re-ingest

---

## Scope rules
1. **Free only.** No paid API, hosting or service. If a free tier runs out, switch to a local option (Ollama) rather than pay.
2. Max **1 real external connector** (GitHub) and **2 custom MCP servers** (+1 optional).
3. Do not start Phase N+1 until Phase N's "Done when" is met.
4. If time slips, drop from the Deferred list first, then Slack mock, then the OpsPilot MCP server. Never drop approvals, policy, the isolation test, the trajectory eval or the red-team.
5. Freeze the golden set and scenarios before measuring; never tune against them.
