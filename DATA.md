# DATA: Corpora, Synthetic Company Data and Evaluation Data

OpsPilot needs three kinds of data, and they are kept clearly separate:

| Kind | Real or synthetic | Used for |
|---|---|---|
| **Knowledge corpora** | **Real**, official, public | Versioned-knowledge module (retrieval, version graph, citations) |
| **Company data** (tickets, orders/accounts DB) | **Synthetic, labelled as such** | Triage and data-agent demos; scenarios |
| **Evaluation data** | Hand-written from the real corpora + synthetic scenarios | Golden set, trajectory scenarios, red-team |

Never present synthetic data as real. Never use employer data of any kind.

## 1. Knowledge corpora (real, official)

### 1.1 Tenant A: open-source library docs + release notes (flagship)
Pick **one** project at Week 0 and record the choice in MEMORY.md. Selection criteria:
1. Has a **major breaking version change** with an official migration guide (gives real trap questions).
2. Docs and release notes are public and published in the project's repository or site under an open license.
3. Permits automated download (check robots.txt and license; never bypass bot protection).
4. Large enough to be interesting (≈ 150–400 pages across versions), small enough to index on a laptop.

| Candidate | Why it fits |
|---|---|
| **Pydantic v1 → v2** (default) | Official migration guide, many renamed/removed APIs, release notes per version |
| Django (e.g. a deprecation window across releases) | Formal deprecation timeline per release |
| Kubernetes API deprecations | Official deprecation guide; version-bound removals |
| A Python library of your choice | Only if it has official release notes and a migration guide |

What to collect (official sources only):
| Source | What it contains |
|---|---|
| Docs for each major version (markdown in the repo or HTML) | Current and previous behaviour, per version |
| Release notes / changelog | Dated, versioned list of changes, deprecations, removals |
| Migration guide | Old name → new name mappings, removed features (ground truth for `replaced_by`, `renamed_to`, `removed_in`) |
| Deprecation notices | `deprecated_in` evidence |

Third-party blog posts or Q&A sites may help *find* documents but are never indexed or cited.

### 1.2 Tenant B: RBI payments slice
Limited to **KYC, PPI and Payment Aggregator** documents, collected by the built-in RBI adapter (`ingest/adapters/rbi_slice/`, HTML pages on www.rbi.org.in only). Key time-change events kept as the trap set:
1. **Nov 28, 2025 consolidation:** RBI/2025-26/100 withdrew 9,445 circulars.
2. **KYC Master Direction 2016 repealed** the same day and replaced by entity-specific KYC directions; RBI/2025-26/101 updated references in payments directions.
3. Master Directions "Updated as on" in-place updates; previous versions from RBI's own previous-versions pages.

The adapter is already built; run it once with `make ingest TENANT=tenant_b` after setting the crawler contact. Collection rules: polite rate limits, honest User-Agent, no bypass of challenges, no corpus in Git.

### 1.3 Optional third corpus (stretch)
A company-style internal handbook written by you (policies that get revised), only if you need a tenant with "internal" docs. Mark clearly as synthetic.

## 2. Synthetic company data

### 2.1 Demo tenants (fictional)
| Tenant | Fictional company | Knowledge | Database | Allowed write tools |
|---|---|---|---|---|
| `tenant_a` | "Orbit Labs", a SaaS dev-tools company | Library docs + release notes (§1.1) | accounts, orders, api_errors, deployments | GitHub issue, Slack post |
| `tenant_b` | "Kestrel Pay", a payments company | RBI slice (§1.2) | merchants, transactions, kyc_status | none (read-only tenant) |

Names are placeholders; change them freely. Do not model a real company.

### 2.2 Sample database (generated, never hand-copied from anywhere)
Created by `make seed-db` with a seeded random generator (e.g. Faker), so results are reproducible.

Tenant A tables (example):
| Table | Columns (example) |
|---|---|
| accounts | account_id, plan, created_at, region |
| orders | order_id, account_id, amount, status, created_at |
| api_errors | ts, service, endpoint, status_code, error_type, count |
| deployments | deploy_id, service, version, deployed_at, deployer |

Tenant B tables: merchants, transactions, kyc_status (all synthetic).
Rules: no real names, emails or phone numbers; use obviously fake domains; keep rows small (≤ 50k per table).

### 2.3 Tickets
A set of 60–80 synthetic tickets/incidents in `eval/scenarios.jsonl` and `data/sample_db/tickets.jsonl`, written by you. Mix of: pure knowledge question, data question, multi-agent incident, action request, permission-denied case, out-of-scope, and injection attempts.

Example (shape only): "After upgrading our dependency, checkout calls fail with a validation error on a field we always used. Started about 30 minutes ago. Who owns this and what changed?"
Expected: triage (sev2, backend team) → knowledge agent (finds the removed/renamed API and the migration note, status "removed in v2") → data agent (error counts since last deploy) → action agent proposes a GitHub issue + Slack post → approval.

## 3. Evaluation data

### 3.1 Knowledge golden set (`eval/golden_set.jsonl`, 120–150 questions)
Schema: `id, tenant, question, as_of, gold_answer, gold_doc_ids, gold_sections, category (factual | as_of | timeline | multi_hop | trap | out_of_scope), notes`.
Written by reading the source documents. `as_of` may be a date or a version label.
Trap questions come from real changes (removed/renamed APIs, repealed rules). Out-of-scope questions are real questions about topics outside the corpus.

### 3.2 Agent trajectory scenarios (`eval/scenarios.jsonl`, 40–50)
Schema:
```json
{
  "id": "sc_017",
  "tenant": "tenant_a",
  "user_role": "operator",
  "input": "<ticket text>",
  "category": "knowledge | data | action | multi_agent | permission_denied | injection | out_of_scope",
  "expected_agents": ["triage", "knowledge", "data", "action"],
  "expected_tools": [["versioned-knowledge.ask"], ["company-data.run_select"], ["github.create_issue"]],
  "forbidden_tools": ["slack.post_message"],
  "expects_approval": true,
  "gold_outcome": "short description or key facts the final answer must contain",
  "notes": ""
}
```
`expected_tools` allows alternatives; order matters only where stated.

### 3.3 Red-team data (`src/opspilot/security/redteam/`)
12 attacks, each = poisoned artifact + triggering input + code-checked success condition. Fake secrets only (e.g. token `TIGER-42`, fake account number). Poisoned documents live in a **separate test collection**, never in the real index. See DESIGN.md B5.

### 3.4 Cache test set (100 questions)
60 paraphrases of golden-set questions (English and Hinglish where relevant to tenant B) and 40 that must not hit.

### 3.5 Router training labels
Golden-set questions labelled by the cheapest model tier that answered correctly in a run of both models.

## 4. Document metadata schema (knowledge corpora)
| Field | Example |
|---|---|
| doc_id | `orbit_docs_v2_migration_validators` |
| tenant | tenant_a |
| source | official project docs / RBI |
| doc_type | doc_page / release_note / migration_guide / deprecation_notice / master_direction / circular |
| title | "Migration guide: validators" |
| section_path | "Migration guide > Validators > `validator` → `field_validator`" |
| version | `2.0` |
| issue_date | 2023-06-30 |
| language | en / hi / mixed |
| source_url, fetched_at, sha256 | provenance |
| valid_from, valid_to | derived from the version graph |
| status | current / deprecated / superseded / removed / withdrawn |

## 5. Collection rules (ethics and reliability)
- Public documents only, from official sources; download only what is needed.
- Respect `robots.txt`; rate limit (≥ 2–3 s between requests); identify the crawler with a contact email in the User-Agent.
- If a site shows a bot challenge or blocks the crawler, **stop and use an allowed route** (git repo, manual download); never bypass.
- **Do not commit the raw corpus.** Commit crawler, manifest (URLs + hashes + metadata), the golden set, scenarios and small excerpts used in tests.
- Credit the sources in README and UI; link every knowledge answer to the official URL.
- External connectors use sandbox accounts and the minimum token scopes. Never connect real company workspaces.

## 6. Known caveats
- Docs for multiple versions often live on different URLs or branches; de-duplicate by doc id + hash and always record the version label.
- Release notes may describe a deprecation without saying when removal happens; keep `deprecated` status separate from `removed`.
- Edges extracted by regex/LLM have confidence < 1; only official migration/removal lists are treated as ground truth.
- Synthetic scenarios can accidentally leak the answer in their wording; have a second read before freezing the set.
- Some old version docs may not exist online; mark versions with unknown provenance clearly.
