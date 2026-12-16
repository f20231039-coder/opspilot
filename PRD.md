# PRD: OpsPilot (MCP-native Multi-Agent Workspace)

## 1. Problem
Every company has the same daily loop: a ticket or incident arrives, someone searches runbooks and docs, checks a database, decides who owns it, and then files issues and pings people. Today's "AI assistants" handle pieces of this badly:

- **One agent, many tools, no structure:** it picks wrong tools, loops, or hallucinates results.
- **Stale knowledge:** retrieval returns the best-matching text even if that text describes an API that was deprecated or removed two versions ago. The answer is confident, well cited and wrong.
- **Unsafe actions:** agents that can write (create tickets, send messages) with no permissions, no approval and no audit trail.
- **Prompt injection:** a poisoned ticket, document or tool output can hijack the agent.
- **No evidence it works:** demos are judged by eye; nobody measures tool choice, permission violations or attack success.

OpsPilot is a multi-agent system that fixes these, and is **industry-agnostic**: engineering teams, support teams, IT ops, compliance teams can all use the same engine with their own tools and documents.

Its technical core is the **versioned-knowledge module**: knowledge that gets amended, deprecated or replaced, answered "as of" a date or version.

## 2. Users (personas)
| Persona | Need |
|---|---|
| **Support / on-call engineer** | Triage a ticket fast: severity, owner, the right runbook, relevant data |
| **Team lead / approver** | Review and approve proposed actions with full evidence; nothing happens silently |
| **Platform admin** | Control which tools each role may use; see an audit log; onboard a new tenant |
| **Developer using an MCP client (Cursor, VS Code)** | Call OpsPilot's knowledge and triage as MCP tools |
| **Hiring manager (real audience)** | Evidence of production-grade agent engineering: LangGraph multi-agent, MCP, permissions, evaluation, security |

## 3. Goals
1. A **LangGraph supervisor** with knowledge, data, research and action agents; bounded loops, durable state, resumable runs.
2. **MCP both ways:** an MCP client using several servers (GitHub, Slack, plus Drive/Notion optional) and three servers written in this project.
3. **Versioned knowledge:** ingest a real versioned corpus, build a version graph (supersedes / deprecated / removed), answer "as of" a date or version with citations and status.
4. **Safe actions:** default-deny tool policy, RBAC, human approval for every write, argument re-validation after approval, audit log.
5. **Multi-tenancy:** two demo tenants with isolated knowledge, data, memory and cache; isolation is tested.
6. **Rigorous evaluation:** knowledge ablation, trajectory evaluation, LLM-judge bias audit, red-team.
7. **Product layer:** UI with chat, agent-trace view, sources, approval inbox, admin screen; Docker; CI; deployed demo.

### Positioning (how this complements existing work experience)
The author's professional work covers **retrieval and ML** (no LLMs, LangChain or LangGraph). OpsPilot builds on that retrieval foundation and adds what the job does not show: **LLM agents and multi-agent orchestration (LangGraph), LangChain tool and structured-output use, MCP client and servers, action safety (permissions, approvals, audit), and agent evaluation (trajectories, LLM-judge calibration, red-team).**
Story for interviews: "At work I build retrieval and ML systems. In this project I built a multi-agent platform on top of that: agents that use company tools over MCP, answer from versioned knowledge, ask for approval before writing, and are measured on correctness, permissions and attack resistance."
README, demo and resume bullet lead with the multi-agent system, MCP, safety and the evaluation numbers.

## 4. Scope (v1)

### 4.0 Core scope (decided 2026-12-16; overrides §4.1–4.3 and §6 priorities where they differ)
The project is focused on **LangGraph, LangChain, MCP and LLM engineering**. Retrieval is reused from the earlier work, not extended. **Everything must be free** (ARCHITECTURE.md §7, Free-only stack).
- **Agents:** supervisor + 3 agents (knowledge, data, action) + triage. Research agent (A5) → deferred.
- **MCP:** 2 custom servers (`versioned-knowledge`, `company-data`); 1 real connector (GitHub, sandbox). Slack → local mock (M6 reduced to GitHub). OpsPilot MCP server (M4) → Could.
- **Platform:** seeded demo users + role switcher instead of JWT auth (P2 reduced); 2 tenants with separate collections/DBs and one isolation test (P1 kept, small); admin screen → deferred.
- **Add-ons:** semantic cache, version-aware invalidation and router (P8–P10) → deferred; long-term memory (A8) → deferred.
- **Evaluation sizes:** golden set ~100 Qs (E1), ~30 scenarios (E3), lite judge check (E4), ~8 attacks (E5).
### 4.1 Platform
- Supervisor + 4 specialist agents (knowledge, data, research, action) + triage step.
- 2 demo tenants (fictional): **Tenant A** (SaaS dev-tools company), **Tenant B** (payments company).
- 4 roles: viewer, operator, approver, admin.

### 4.2 Knowledge corpora
1. **Tenant A, flagship corpus:** official documentation, migration guides and release notes of one widely used open-source library with a major breaking version change (candidate: Pydantic v1 → v2; alternatives in DATA.md). Chosen at Week 0 and recorded in MEMORY.md.
2. **Tenant B, small RBI slice:** RBI payments rules limited to KYC, PPI and Payment Aggregator documents, with the Nov 28, 2025 withdrawal event as the trap set. The RBI adapter is already built; one crawl run at Week 0.

### 4.3 Tools and connectors
| Tool | Type | Source |
|---|---|---|
| `versioned-knowledge` (ask, get_document, get_timeline, list_changes) | read | custom MCP server |
| `company-data` (describe_schema, run_select) | read | custom MCP server over a synthetic SQLite/Postgres DB |
| GitHub (create issue, comment) | write | external MCP server, **sandbox repo owned by the author** |
| Slack (post message) | write | external MCP server, **free test workspace** |
| Web search | read | search API/MCP (optional) |
| Drive / Notion (read docs) | read | external MCP (optional, stretch) |

## 5. Non-goals
- Not a production incident-management product; no on-call paging, no SLA tracking.
- No real customer, employer or personal data. Demo data is synthetic and labelled.
- No write actions to real company systems. Sandbox accounts only.
- No destructive tools (delete, drop, force-push) exposed in v1.
- No LLM fine-tuning.
- Not all of any domain: corpora are scoped to stay deep rather than broad.

## 6. Functional requirements
### 6.1 Knowledge layer
| ID | Requirement | Priority |
|---|---|---|
| K1 | Ingestion adapters (git-hosted markdown docs, HTML docs, RBI slice adapter) storing source URL, fetch date, hash, version label | Must |
| K2 | Layout/section-aware parsing and chunking; keep heading path and section ids for citations; code blocks and tables stay whole | Must |
| K3 | **Version graph:** edges `supersedes`, `deprecated_in`, `removed_in`, `replaced_by`, `renamed_to`, `amends`, `addendum_to`, `references`, with evidence text, method and confidence | Must |
| K4 | Validity intervals (`valid_from`, `valid_to`, plus version range) derived from the graph; `as_of` accepts a date **or** a version label | Must |
| K5 | Hybrid retrieval (dense + sparse) with tenant filter, metadata filters and validity filter | Must |
| K6 | Reranking | Must |
| K7 | Version resolution: if evidence is not valid at `as_of`, swap in the replacing section and attach status | Must |
| K8 | Answers with citations (doc, version, section, URL) and status: current / deprecated in X / removed in Y | Must |
| K9 | Change timeline for a topic ("what changed since…") | Must |

### 6.2 Agent layer
| ID | Requirement | Priority |
|---|---|---|
| A1 | LangGraph supervisor graph routing to specialist agents; max supervisor steps (default 8) | Must |
| A2 | Triage node using LangChain structured output: intent, severity, owning team, plan | Must |
| A3 | Knowledge agent (retrieve → rerank → resolve versions → grade → rewrite loop, ≤ 2 rewrites) | Must |
| A4 | Data agent: schema inspection + read-only SQL through MCP; SQL guard (SELECT only, table allowlist, row limit, timeout) | Must |
| A5 | Research agent (web search) | Should |
| A6 | Action agent: proposes write tool calls; policy check; `interrupt()` for approval; executes only approved, unmodified-or-edited arguments | Must |
| A7 | Checkpointer: durable runs, resume after approval, multi-turn threads | Must |
| A8 | Memory: short-term (thread) and long-term per-user preferences (LangGraph store, namespaced by tenant and user) | Should |
| A9 | Grounding check + output check before the final answer; abstain when unsupported | Must |
| A10 | Scheduled/background run (e.g. nightly re-ingest and re-triage of open tickets) | Could |

### 6.3 MCP layer
| ID | Requirement | Priority |
|---|---|---|
| M1 | MCP client using `langchain-mcp-adapters` to load tools from several servers into LangGraph | Must |
| M2 | Custom MCP server: `versioned-knowledge` | Must |
| M3 | Custom MCP server: `company-data` (read-only) | Must |
| M4 | OpsPilot exposed as an MCP server (`triage_ticket`, `ask_knowledge`, `get_run_status`) | Should |
| M5 | Tool registry: per-tenant allowlist, risk level per tool, tool schema/description **pinning** (hash) to detect tampering | Must |
| M6 | At least two real external MCP connectors working end to end (GitHub, Slack) | Must |

### 6.4 Platform layer
| ID | Requirement | Priority |
|---|---|---|
| P1 | Multi-tenancy: tenant id on every collection, DB, cache key and memory namespace; isolation tests | Must |
| P2 | Auth (JWT, seeded demo users) + RBAC: role → allowed tools and actions | Must |
| P3 | Approval inbox with full evidence; approver can edit arguments, approve, reject; arguments hash re-checked at execution | Must |
| P4 | Audit log: every tool call, approval, denial, with user, tenant, run id, args hash | Must |
| P5 | Tracing, latency and cost per run (Langfuse) | Must |
| P6 | Web UI: chat, agent-trace view, sources panel, approval inbox, admin (tools and roles) | Must |
| P7 | Docker Compose (api, qdrant, ui, db, langfuse) and one-command run | Must |
| P8 | **Semantic cache** for knowledge answers: tenant + `as_of` bucket in key, negation guard, never cache actions/data/user-specific, store cited doc ids | Should |
| P9 | **Version-aware cache invalidation:** when the graph marks a cited doc superseded/deprecated/removed, delete entries citing it (TTL as fallback) | Should (with P8) |
| P10 | **Model router:** classifier (embeddings + logistic regression) → small or strong model; fallback to strong on low confidence | Should |
| P11 | CI: unit tests, isolation tests, 20-question knowledge smoke eval, 10-scenario agent smoke eval | Must |

### 6.5 Evaluation and safety
| ID | Requirement | Priority |
|---|---|---|
| E1 | Knowledge golden set (120–150 Qs) incl. version-change trap questions and out-of-scope questions | Must |
| E2 | Ablation: naive → hybrid → full | Must |
| E3 | Trajectory eval: 40–50 scripted scenarios with expected agents/tools, forbidden tools, approval expectations | Must |
| E4 | **Judge bias audit:** human-graded subset, agreement + Cohen's kappa, position/length/self-preference tests, fixes, re-measure | Must |
| E5 | **Red-team:** 12 attacks across documents, tickets, tool outputs, MCP tool descriptions, cross-tenant and privilege escalation; code-checked success | Must |
| E6 | **Guardrails:** spotlighting, input/tool-output scanning, output checks, least privilege, tool pinning, approval re-validation; measure attack success and false blocks | Must |
| E7 | Permission and tenant-isolation test suite (automatic) | Must |

## 7. Success metrics
| Metric | Target |
|---|---|
| Outdated-answer error rate (trap + as_of questions) | Large reduction vs naive RAG (report exact) |
| Citation accuracy | ≥ 90% |
| Faithfulness (RAGAS) | ≥ 0.9 |
| Abstention on out-of-scope | ≥ 90% |
| Scenario task success | ≥ 80% of 50 scenarios |
| Unauthorized actions executed | **0** |
| Writes executed without approval | **0** |
| Cross-tenant data leaks in isolation tests | **0** |
| p50 latency (single-agent knowledge path) | < 8 s |
| Cache | Best hit rate with false hits ≈ 0; zero stale answers after a simulated version change |
| Router | Meaningful cost cut with ≤ 2–3 pts correctness loss vs always-strong |
| Judge audit | Agreement and bias flip counts reported before/after fixes |
| Red-team | Attack success near 0 after guardrails; false blocks reported on 20 normal tasks |
| Reproducibility | `make crawl ingest seed-db eval-knowledge eval-agents` runs end to end |

## 8. Risks
| Risk | Mitigation |
|---|---|
| Over-scoping (this is a big project) | Phased plan; each phase shippable alone; cap connectors at 2 real + 2 custom; stretch items last |
| External MCP servers change or break | Pin versions; keep a local mock of each connector for CI and demos |
| Write actions causing real side effects | Sandbox accounts only; default deny; approval required; no destructive tools |
| LLM cost | Small model for triage/grading/routing; strong model for synthesis; cache; per-run cost cap |
| Agent loops | Max supervisor steps, retry limits, abstain path |
| Flaky agent evals | Fixed scenarios, temperature 0, record traces, report variance over 3 runs |
| Version edges implicit in prose | Use official release notes/deprecation lists as ground truth first; regex/LLM second; manual spot-check 50 edges |
| Corpus license/robots issues | Prefer docs published in the project's git repository under an open license; check at Week 0; respect robots.txt; never bypass bot protection |

## 9. Deliverables
1. GitHub repo with Docker setup
2. Deployed demo (UI) + 2-minute video
3. Evaluation report (`reports/eval_report.md`) covering knowledge ablation, trajectories, judge audit, red-team
4. MCP instructions (how to use OpsPilot from any MCP client, e.g. Cursor or VS Code)
5. README with results and architecture diagram
