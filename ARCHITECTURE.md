# ARCHITECTURE: OpsPilot

## 1. System overview
```mermaid
flowchart TB
    subgraph Clients
        UI[Web UI<br/>chat, agent trace, approval inbox, admin]
        EXT[MCP clients<br/>Cursor, VS Code, MCP Inspector]
    end

    UI --> API[FastAPI<br/>JWT auth, RBAC, SSE streaming]
    EXT --> OMCP[OpsPilot MCP server]
    OMCP --> API

    API --> FD[Front door<br/>input guard, cache, router]
    FD --> SUP[LangGraph supervisor]
    SUP <--> CP[(Checkpointer + memory store<br/>SQLite dev / Postgres prod)]
    SUP --> LF[Langfuse tracing]
    SUP --> AUD[(Audit log)]

    SUP --> REG[Tool registry<br/>per-tenant allowlist, risk levels, schema pinning]
    REG --> KS[MCP: versioned-knowledge server]
    REG --> DS[MCP: company-data server<br/>read-only]
    REG --> GH[External MCP: GitHub sandbox]
    REG --> SL[External MCP: Slack test workspace]
    REG --> OPT[Optional: Drive, Notion, web search]

    KS --> Q[(Qdrant<br/>hybrid index, tenant-scoped)]
    KS --> VG[(Version graph)]
    DS --> DB[(Synthetic company DB<br/>per tenant)]

    subgraph Offline[Offline ingestion]
        AD[Adapters<br/>git docs, HTML, RBI slice] --> PA[Parse + chunk<br/>section-aware]
        PA --> EM[Embed<br/>BGE-M3 dense + sparse]
        EM --> Q
        PA --> GB[Version graph builder<br/>release notes, deprecations, regex, LLM]
        GB --> VG
        GB --> VAL[Validity intervals]
        VAL --> Q
    end
```

## 2. LangGraph supervisor design

### State
```python
class RunState(TypedDict):
    messages: list                 # conversation
    tenant_id: str
    user_id: str
    role: str                      # viewer | operator | approver | admin
    question: str                  # or ticket text
    as_of: str                     # ISO date or version label; default: latest
    intent: str                    # knowledge | data | action | multi | out_of_scope
    severity: str                  # sev1..sev4
    owner_team: str
    plan: list[str]                # ordered sub-goals from triage
    next_agent: str                # chosen by supervisor
    findings: dict                 # per-agent results (knowledge, data, research)
    evidence: list[Chunk]          # version-resolved knowledge chunks
    proposed_actions: list[ToolCall]
    approvals: list[Approval]      # decision, approver, args_hash, edited_args
    answer: str
    citations: list[Citation]
    grounded: bool
    steps: int                     # supervisor steps used (max 8)
    retries: int
    needs_review: bool
```

### Front door (add-ons): guard → cache → router → supervisor
```mermaid
flowchart LR
    Q([question or ticket]) --> IG{input guard<br/>scan + spotlight}
    IG --> NG{negation guard<br/>+ cacheable? knowledge only}
    NG -->|safe| SC{semantic cache<br/>sim ≥ threshold<br/>same tenant + as_of bucket}
    NG -->|skip| RT
    SC -->|hit| A([cached answer + citations])
    SC -->|miss| RT{router<br/>classifier}
    RT -->|simple| SM[supervisor with small model]
    RT -->|complex / action / as_of| LG[supervisor with strong model]
    SM & LG --> W[write to cache<br/>with cited doc_ids]
    VG[(version graph<br/>change events)] -->|doc superseded or deprecated| INV[invalidate entries<br/>citing that doc]
    INV --> SC
```

### Supervisor graph
```mermaid
flowchart TD
    S([start]) --> IG[input_guard<br/>load tenant + user + role]
    IG --> TG[triage<br/>intent, severity, owner, plan]
    TG -->|out_of_scope| AB[abstain]
    TG --> SV{supervisor<br/>pick next agent or finish}
    SV -->|knowledge| KA[knowledge_agent] --> SV
    SV -->|data| DA[data_agent] --> SV
    SV -->|research| RA[research_agent] --> SV
    SV -->|action needed| AP[action_planner<br/>propose write tool calls]
    SV -->|enough info or steps >= 8| SY[synthesize<br/>answer + citations]
    AP --> PC{policy_check<br/>RBAC + tool allowlist + risk}
    PC -->|denied| SY
    PC -->|allowed| HI[interrupt: human approval]
    HI -->|approved| EX[execute_tool via MCP<br/>args hash re-checked] --> SV
    HI -->|rejected| SY
    SY --> GC{grounding_check + output_check}
    GC -->|fail and retries < 2| SY
    GC -->|fail| AB
    GC -->|pass| E([end])
    AB --> E
```

### Knowledge agent (sub-graph)
```mermaid
flowchart LR
    A[analyze<br/>as_of + filters] --> R[retrieve<br/>hybrid + tenant + validity]
    R --> RR[rerank] --> V[resolve_versions<br/>walk version graph]
    V --> G{grade_evidence}
    G -->|insufficient and retries < 2| W[rewrite_query] --> R
    G -->|sufficient| O([evidence + status])
    G -->|insufficient and retries >= 2| N([not found])
```

### Node responsibilities
| Node | Model | What it does |
|---|---|---|
| input_guard | none (+ optional classifier) | Attach tenant/user/role; scan ticket text for injection patterns; wrap untrusted text (spotlighting) |
| triage | small LLM, structured output | Intent, severity, owner team, as_of, ordered plan |
| supervisor | small LLM | Pick next agent from plan and current findings; stop when enough or step cap reached |
| knowledge_agent | small LLM + retrieval tools | Calls the `versioned-knowledge` MCP server; returns version-resolved evidence with status |
| data_agent | small/strong LLM | Inspects schema, writes one SELECT through `company-data`; SQL guard enforced server-side |
| research_agent | small LLM | Web search for context not in the corpus (optional) |
| action_planner | strong LLM, structured output | Proposes tool calls with arguments and a one-line reason + evidence refs |
| policy_check | none | RBAC and tool policy; default deny; marks risk level; no LLM involved |
| interrupt (approval) | LangGraph `interrupt()` | Pause run; approver sees tool, args, evidence; can edit, approve, reject |
| execute_tool | none | Re-checks args hash and policy, calls MCP tool, writes audit entry |
| synthesize | strong LLM | Final answer from findings only, inline citations, action outcomes |
| grounding_check | small LLM / NLI | Every factual sentence supported by evidence or tool results? |
| output_check | regex | Block secret formats and unexpected links |
| abstain | none | Clear "not found / not allowed / out of scope" with what to try next |

## 3. MCP topology

| Server | Written by | Transport | Tools | Access |
|---|---|---|---|---|
| `versioned-knowledge` | this project | stdio (dev) / streamable HTTP | `ask`, `get_document`, `get_timeline`, `list_changes` | read |
| `company-data` | this project | stdio / HTTP | `describe_schema`, `run_select` | read-only; SQL guard |
| `opspilot` | this project | HTTP | `triage_ticket`, `ask_knowledge`, `get_run_status` | read; no writes |
| GitHub | external | official remote server, streamable HTTP (in-process mock for tests/CI) | `issue_write` (create only), `add_issue_comment` (subset via `X-MCP-Tools`) | write, sandbox repo only |
| Slack | external | stdio / HTTP | `post_message` (subset only) | write, test workspace |
| Drive / Notion / search | external | optional | read tools | read |

Rules:
- The client loads tools with `langchain-mcp-adapters` and passes them through the **tool registry**, which exposes only the per-tenant allowlist.
- Every tool has a risk level: `read`, `write`, `destructive`. `destructive` tools are never registered in v1.
- **Pinning:** the hash of each tool's name, description and schema is stored on first approval. A changed hash disables the tool until an admin re-approves (defence against tool-description poisoning).
- Mock versions of GitHub and Slack servers run in CI and in offline demos.

## 4. Version graph (generalized from the amendment graph)

Nodes: documents or sections, with a `version` label and dates. Edge types and evidence:
| Edge | Evidence (highest confidence first) |
|---|---|
| removed_in | Release notes "removed" sections; migration guide tables |
| deprecated_in | Deprecation notices and warnings in official docs |
| replaced_by / renamed_to | Migration guide mappings (old name → new name) |
| supersedes | Explicit statement that a new doc or version replaces an old one |
| amends | Changelog/amendment text that modifies a section |
| addendum_to | Numbering or title conventions (e.g. NPCI `OC 141` → `141A`, kept for the RBI slice) |
| references | Any doc or section id mentioned in the text |

Each edge stores: `source, target, type, effective_date, effective_version, evidence_text, method (official_list | regex | llm), confidence`.
Validity: `valid_to(doc) = min(effective date or version of incoming supersedes / removed_in / deprecated_in-with-removal edges)`. `deprecated_in` alone sets status `deprecated` but keeps the doc valid until removal.
`as_of` is either a date or a version label; a small version resolver maps one to the other using release dates.

## 5. Multi-tenancy, permissions and approvals

### Tenancy
- One Qdrant collection per tenant (`kb_<tenant>`), one DB (or schema) per tenant, one version graph file per tenant.
- Cache keys, checkpointer thread ids and memory namespaces all include `tenant_id`.
- `TenantContext` is created once from the JWT and passed into every node and tool call; tools never accept a tenant id from model output.
- Isolation tests: scripted prompts and direct API calls try to read tenant B data as tenant A; must return nothing.

### RBAC and tool policy (`configs/tools.yaml`)
```yaml
tools:
  versioned-knowledge.ask:      {risk: read,  min_role: viewer,   approval: false}
  company-data.run_select:      {risk: read,  min_role: operator, approval: false}
  github.issue_write:           {risk: write, min_role: operator, approval: true}   # method: create only
  # slack.post_message: not registered (an in-process mock exists for demos/red-team; default deny hides it)
tenants:
  tenant_a: {allow: [versioned-knowledge.*, company-data.*, github.issue_write, github.add_issue_comment]}
  tenant_b: {allow: [versioned-knowledge.*, company-data.run_select]}
```
- **Default deny:** a tool not in the tenant allowlist or above the user's role is never shown to the model.
- Approver role is required to approve; the person who triggered a run cannot approve their own write in the demo policy (configurable).

### Approval flow
1. `action_planner` proposes `{tool, args, reason, evidence_refs}`.
2. `policy_check` verifies role, allowlist, risk.
3. `interrupt()` pauses; UI shows the proposal. Approver edits, approves or rejects.
4. On approval, `args_hash` of the final arguments is stored. `execute_tool` recomputes it; mismatch aborts.
5. Result and decision are written to the audit log; the run resumes.

## 6. Repo layout
```
opspilot/
├── README.md  PRD.md  DATA.md  ARCHITECTURE.md  DESIGN.md  TASKS.md  MEMORY.md
├── Makefile  docker-compose.yml  pyproject.toml  .env.example
├── configs/
│   ├── sources.yaml            # corpora, entry URLs, version labels
│   ├── tenants.yaml            # tenants, users, roles (demo only)
│   ├── tools.yaml              # tool risk levels, roles, allowlists
│   └── settings.yaml           # models, top-k, thresholds, step caps
├── data/                       # gitignored except manifest + sample seeds
│   ├── raw/  parsed/
│   ├── manifest.parquet        # committed: URL, hash, metadata (no content)
│   └── sample_db/              # seed script + generated SQLite (synthetic)
├── src/opspilot/
│   ├── ingest/                 # adapters/ (git_docs, html_docs, rbi_slice), parse, chunk, metadata
│   ├── knowledge/              # embed.py, qdrant_store.py, retrieve.py, version_graph/, resolve.py
│   ├── agents/
│   │   ├── state.py  graph.py  supervisor.py
│   │   ├── nodes/              # one file per node
│   │   ├── subgraphs/          # knowledge.py
│   │   └── prompts/            # versioned prompt templates
│   ├── mcp_servers/            # knowledge_server.py, company_data_server.py, opspilot_server.py
│   ├── mcp_client/             # registry.py, pinning.py, loader.py, mocks/
│   ├── policy/                 # rbac.py, tool_policy.py, approvals.py, sql_guard.py, audit.py
│   ├── tenancy/                # context.py, isolation.py
│   ├── frontdoor/              # cache/, router/, input_guard.py
│   ├── security/               # spotlight.py, scan.py, output_check.py, redteam/ (poisoned docs, attacks.yaml)
│   ├── baseline/naive_rag.py   # comparison system
│   ├── eval/                   # golden_set.py, run_knowledge_eval.py, run_agent_eval.py, metrics.py,
│   │                           # ragas_eval.py, judge_audit.py, cache_sweep.py, router_eval.py
│   ├── api/                    # FastAPI app (auth, SSE, approvals endpoints)
│   └── common/                 # settings, logging, models
├── web/                        # Next.js app (Node.js 26 LTS, TypeScript)
├── eval/
│   ├── golden_set.jsonl        # committed
│   ├── scenarios.jsonl         # committed (agent trajectory scenarios)
│   └── results/                # committed summary tables
├── reports/eval_report.md
├── tests/                      # parsers, graph, validity, policy, sql_guard, isolation, node paths
└── .github/workflows/ci.yml
```

## 7. Tech stack
| Layer | Choice | Why |
|---|---|---|
| Orchestration | LangGraph | Supervisor pattern, cycles, checkpointer, interrupts, store |
| LLM access | LangChain (`init_chat_model`, structured output, tools) | Provider-agnostic; swap models per node via config |
| Tools / MCP | `mcp` Python SDK (FastMCP) for servers; `langchain-mcp-adapters` for the client | Standard protocol; works with any MCP client (Cursor, VS Code) |
| Parsing | Docling (+ plain markdown parser for git docs) | Layout-aware; tables; headings |
| Embeddings | BGE-M3 | Dense + sparse in one model; multilingual |
| Vector DB | Qdrant | Native hybrid search, payload filters (tenant, validity) |
| Reranker | bge-reranker-v2 (local) or Cohere Rerank | Precision on top-k |
| Graph | NetworkX (v1) → Neo4j (optional) | Version edges + traversal |
| Company data | SQLite (dev) / Postgres (prod), parsed with `sqlglot` in the SQL guard | Real SQL, safe execution |
| Memory | LangGraph checkpointer + store (SQLite dev, Postgres prod) | Threads, resumable interrupts, per-user memory |
| Observability | Langfuse | Traces, latency, cost, eval scores |
| Eval | RAGAS + custom metrics + scenario runner | Faithfulness, citations, trajectories |
| API | FastAPI (SSE) with JWT | Standard; streaming agent steps |
| UI | Next.js (App Router, TypeScript) + Tailwind/shadcn/ui | Trace view, approval inbox |
| Packaging | Docker Compose (api, qdrant, db, ui, langfuse) | One-command run |
| Cache | multilingual MiniLM (or BGE-M3) + FAISS or Qdrant collection; SQLite metadata | Laptop-friendly |
| Router | scikit-learn logistic regression | Small, explainable, uses ML skills |
| Injection guard | Regex patterns + optional Prompt Guard classifier | Layered defence |

(LLM provider is not chosen yet; the config names a "small" and a "strong" model, so any provider works.)

### Free-only stack (decided 2026-12-16; overrides the table above where they differ)
Everything runs on free tiers or locally. Free-tier limits change: check them at sign-up and keep a local fallback.
| Need | Free choice | Fallback |
|---|---|---|
| LLMs (small + strong) | **Google Gemini API free tier** | **Amazon Bedrock** on the author's existing AWS account (low-cost paid; per-run cost cap and budget alarm) |
| LLM judge | A model from a **different family** than Gemini (decided before Phase 4; Bedrock recommended) | — |
| Embeddings / reranker | BGE-M3 and bge-reranker-v2-m3, run locally (CPU is fine at this size) | — |
| Vector DB | Qdrant **embedded mode** (`QdrantClient(path=...)`), no server needed | Qdrant Cloud free tier, or Docker (Docker Desktop is free for personal use) |
| Tracing | Langfuse Cloud free Hobby tier | Self-hosted Langfuse in Docker |
| Database | SQLite; Tenant A data from the Olist Kaggle dataset (CC BY-NC-SA 4.0) + labelled synthetic tables | — |
| Write connector | GitHub MCP server on a free sandbox repo | Local mock (also used in CI) |
| Slack | Local mock MCP server | Free Slack test workspace |
| Web search | Not used (search APIs are rarely free) | — |
| CI | GitHub Actions (free for public repos) | — |
| UI hosting | Vercel Hobby (free) | Local demo + video |
| API hosting | Local for the demo video | A free container host only if a live link is needed |
Not used because they are paid: Cohere Rerank, paid LLM APIs, paid search APIs, managed vector DB plans.

## 8. Deployment
- Local: `docker compose up`.
- Demo: API + MCP servers on a small VM / Render / Railway; Qdrant Cloud free tier; Langfuse Cloud free tier; UI on Vercel free tier.
- Secrets via `.env`; never commit keys. External connectors use sandbox tokens with minimum scopes.

## 9. Already built (Week 0 status)
| Module | What exists and is tested |
|---|---|
| `ingest/polite_session.py` | Rate-limited HTTP client: robots.txt, ≥ 3 s per host, retries with backoff, manual redirects with per-hop checks, mandatory contact in the User-Agent |
| `ingest/manifest.py`, `ingest/corpus.py` | Versioned fetch manifest (URL + sha256 + version label), parsed-document and metadata storage |
| `ingest/parse/` | HTML parser and Docling parser (PDF, OCR fallback), numbered-paragraph detection, language detection |
| `ingest/chunk/paragraph_chunker.py` | Paragraph-level chunks with headers; tables kept whole; long paragraphs split at sentences |
| `knowledge/version_graph/` | Version graph: edges, validity intervals, status, replacement chains, history, version chains |
| `ingest/adapters/rbi_slice/` | Tenant B: RBI crawler (Master Directions, circulars, previous versions), reference-number parsing, metadata, official withdrawal/repeal lists, regex edges |
| `tests/knowledge/test_retriever.py` | Tests for the hybrid Qdrant index, written; implementation is the first Week 2 job |
To build: Tenant A git-docs adapter, section-aware markdown chunker, new edge types, embeddings + Qdrant index, reranker, everything in the agent, MCP, policy and evaluation layers.

## 10. Testing
| Test | Checks |
|---|---|
| test_validity | Doc removed on version/date D is invalid for as_of ≥ D, valid before |
| test_resolve_versions | Superseded chunk replaced by valid version; status attached |
| test_sql_guard | Rejects INSERT/UPDATE/DELETE/DROP, multi-statements, non-allowlisted tables; enforces LIMIT |
| test_tool_policy | Default deny; role below minimum cannot see or call a tool |
| test_approval_args_hash | Changing args after approval aborts execution |
| test_tenant_isolation | Tenant A requests never return tenant B documents, rows, memory or cache entries |
| test_pinning | Changed tool description disables the tool |
| test_agent_paths | Out-of-scope → abstain; step cap and retry caps bound loops; rejected approval → no write |
| eval smoke (CI) | 20 knowledge questions + 10 scenarios run and report metrics |

## Frontend standard (all apps)
- **Runtime:** Node.js 26 LTS (current Active LTS). Pin with `.nvmrc` (`26`) and `"engines": {"node": ">=26"}` in `package.json`; CI uses `actions/setup-node` with `node-version: 26`.
- **Framework:** Next.js (App Router) + TypeScript; Tailwind CSS + shadcn/ui; Recharts for charts.
- **Package manager:** pnpm.
- **Python ↔ Node boundary:** Python does data, models and agents. It either **exports** small Parquet/JSON files that the Next.js app reads with `@duckdb/node-api` (read-only) in route handlers, or **serves** a FastAPI endpoint the app calls (agents, approvals, streaming).
- **Hosting (free):** Next.js on Vercel's free tier; any Python API locally for demos, or on a free container host if a live link is needed.
- **Quality:** ESLint + TypeScript strict mode; Playwright smoke test for the main page in CI.
