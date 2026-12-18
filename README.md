# OpsPilot: an MCP-native Multi-Agent Workspace for Any Company

> Most "AI agent" demos are one chatbot with one tool and no guardrails.
> OpsPilot is a LangGraph supervisor with specialist agents that plug into company tools over MCP,
> answer from **versioned knowledge** ("as of" any date or version), ask a human before every write,
> and are **measured** on tool choice, permissions and attack resistance, not just on answer quality.

**Flagship use case: incident and support triage.** A ticket or incident comes in. Agents classify it, find the right runbook or migration guide (the *current* one, not a deprecated one), query company data, and propose actions (create a GitHub issue, post to Slack) that wait for human approval.

**Not tied to one industry.** The platform is multi-tenant. The demo ships with two fictional tenants:
- **Tenant A, a SaaS dev-tools company:** knowledge = official docs + changelog of a real open-source library; data = synthetic orders/accounts database.
- **Tenant B, a payments company:** knowledge = a small slice of official RBI payments rules.

Same engine, two companies, isolated data. That is the point.

**Built entirely on free tools:** free LLM API tiers or local models, local embeddings, Qdrant embedded mode, SQLite, Langfuse's free tier, a sandbox GitHub repo. No paid service is required to run or reproduce it.

## What makes it different from a standard agent demo
1. **Multi-agent orchestration:** a supervisor routes work to knowledge, data, research and action agents, with bounded loops and durable state.
2. **MCP in both directions:** a client that uses many MCP servers (GitHub, Slack, Drive, Notion) and servers you write (company data, versioned knowledge, OpsPilot itself).
3. **Versioned knowledge:** documents get deprecated, replaced and removed; answers are "as of" a date or version and cite the exact version used.
4. **Safe by design:** default-deny tool policy, role-based permissions, human approval for every write, audit log, tenant isolation.
5. **Measured, not assumed:** knowledge ablation (naive → hybrid → full), a trajectory eval on 40–50 scripted scenarios, an LLM-judge bias audit, and a prompt-injection red-team across documents, tickets, tool outputs and MCP tool descriptions.

## What it does
- **Triage:** classifies severity, owning team and intent from free-text tickets (structured output).
- **Knowledge answers with citations:** document, version, section, URL, plus a "current / deprecated in vX / removed in vY" status.
- **As-of questions:** "How did we handle X in v1.10?" and change timelines: "What changed in the auth API since 2024?"
- **Data answers:** read-only SQL against the company database through an MCP server, with a SQL guard.
- **Actions with approval:** the action agent proposes writes; an approver sees the exact arguments and evidence, can edit, approve or reject.
- **Permissions:** viewer, operator, approver, admin roles decide which tools a user may even trigger.
- **Memory:** per-conversation state (checkpointer) and per-user long-term preferences (store).
- **MCP server:** any MCP client (Cursor, VS Code) can call OpsPilot's knowledge and triage as tools.

## Production-grade add-ons
- **Semantic cache with version-aware invalidation:** cached knowledge answers are cleared automatically when a cited document is superseded or deprecated. Tenant-scoped, negation guard, never caches actions or data answers.
- **Model router:** a small classifier sends each question to a cheap or a strong model; measured for cost saved vs quality kept.
- **Judge bias audit:** position, length and self-preference bias checked before any LLM-judged number is trusted.
- **Red-team:** 12 attacks, before and after layered guardrails, with false blocks reported.

## Results
_To be filled with real numbers. Template:_

| Metric (knowledge agent) | Naive RAG | Hybrid RAG | Full OpsPilot |
|---|---|---|---|
| Outdated-answer error rate | __% | __% | __% |
| Citation accuracy | __% | __% | __% |
| Faithfulness (RAGAS) | __ | __ | __ |
| Answer correctness (golden set) | __% | __% | __% |
| p50 latency / cost per query | __ s / $__ | __ s / $__ | __ s / $__ |

| Metric (multi-agent scenarios) | Value |
|---|---|
| Task success (30 scenarios) | __% |
| Correct tool selection (precision / recall) | __ / __ |
| Unauthorized actions executed | 0 / __ |
| Writes that went through approval | 100% (__/__) |
| Median steps / cost per task | __ / $__ |

| Add-on | Result |
|---|---|
| Semantic cache | Hit rate __% at threshold __ with __ false hits; stale answers after a version change: 0 |
| Router | __% of questions to small model/cache; cost down __%; correctness change __ pts |
| Judge audit | Judge–human agreement __/__ (κ = __); position flips __; length-bias wins __/10 |
| Red-team | Successful attacks __/8 before → __/8 after; __ false blocks on 15 normal tasks |

## Run it
```bash
make setup          # env + deps
make ingest TENANT=tenant_b   # fetch, parse, version graph, chunk (embed + index from K6)
make seed-db        # create the synthetic sample company database
make serve          # FastAPI backend + UI
make mcp-knowledge  # versioned-knowledge MCP server
make mcp-data       # company-data MCP server (read-only)
make mcp-ops        # OpsPilot as an MCP server
make eval-knowledge # naive vs hybrid vs full on the golden set
make eval-agents    # trajectory eval on scripted scenarios
make cache-eval     # semantic cache threshold sweep
make router-eval    # router cost vs quality
make judge-audit    # LLM-judge bias tests
make redteam        # injection attacks before/after guardrails
make test           # unit + isolation tests
```

## Tech
LangGraph · LangChain (chat models, structured output, tools, MCP adapters) · MCP (official Python SDK) · Docling · BGE-M3 · Qdrant (hybrid dense + sparse; cross-encoder rerank optional, off by default on CPU) · NetworkX (version graph) · SQLite/Postgres · Gemini free tier with a cost-capped Amazon Bedrock fallback (provider-agnostic) · Langfuse · RAGAS · FastAPI · Next.js + TypeScript (Node.js 26 LTS) · Docker · scikit-learn (router) · sentence-transformers + FAISS/Qdrant (cache)

## Docs
[PRD](PRD.md) · [Data](DATA.md) · [Architecture](ARCHITECTURE.md) · [Design](DESIGN.md) · [Tasks](TASKS.md) · [Memory](MEMORY.md)

## Data and credits
- **Orbit Labs' orders** come from the [Brazilian E-Commerce Public Dataset by Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce) (anonymised public data, licensed [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/)). Download it by hand into `data/tenant_a/raw/olist/`, then run `make seed-db`; it is never committed.
- **Synthetic tables** (every name starts with `synthetic_`): Orbit Labs' deployments and API errors, and all of Kestrel Pay's merchants, KYC status and transactions. Names are fake (Faker) and emails use `example.*` domains.
- **Knowledge corpora:** the Pydantic documentation (MIT) and public RBI circulars, each answer linking to the official source.

## Disclaimer
Educational project. The demo companies are **fictional**; their company databases are synthetic apart from the public Olist orders credited above. External write actions run only against sandbox accounts owned by the author. Knowledge-corpus answers link to the official source; verify there.
