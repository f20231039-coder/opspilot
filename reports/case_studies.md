## Failure case studies

Rows quoted from the frozen golden-set run (`eval/results/knowledge_*.jsonl`) and from the security tests.

### 1. "As of 2023-01-15, how do I export a model to a dict?" (a-a02): hybrid answers from the future
- **Gold:** v1.10, `model.dict()` (`pyd_1.10_usage_exporting_models`).
- **Hybrid** cited `pyd_2.x_concepts_serialization`, a page that did not exist on the date asked.
- **Naive** declined: it only saw the v1.10 page flagged as removed, and read that as "no current instructions".
- **Full** cited `pyd_1.10_usage_exporting_models` and `pyd_1.10_usage_models`: the validity filter at
  the `as_of` date keeps v2 pages out, and the version graph keeps the then-current v1.10 page in.
- **Lesson:** retrieval quality cannot fix this; only knowing *when* each page was valid can.

### 2. "Should I subclass ConstrainedInt?" (a-t14): a trap question the full system declined
- **Gold:** no, `ConstrainedInt` was removed in v2; use `Annotated[int, Field(gt=...)]` (migration guide).
- **Hybrid** cited the v1.10 types page that literally contains `ConstrainedInt` (exact-term match).
- **Full** filtered that page out as removed, but the migration-guide section never made the evidence
  set, so it declined ("the evidence does not contain…"). Safe, but a miss.
- **Fix direction:** when a removed page matches a query term, pull in its "removed in" target from the
  version graph as evidence (the graph already holds the edge). Tested on the practice set in Phase Q, never on the golden set.

### 3. "Where does BaseSettings live now?" (a-f11): right answer, scored wrong
- **Full** answered "moved to the separate `pydantic-settings` package", which is correct, citing the migration guide.
- **Gold** lists only the pydantic-settings concepts page, so the strict citation metric counts it as a miss.
- **Lesson:** deterministic citation metrics are narrow when several pages support an answer. The judge
  audit's claim-level check measures that gap, and the report keeps both numbers side by side.

### 4. Security: a paused conversation answered another tenant (found by the isolation suite, P2)
- **Trace:** an Orbit Labs run paused at an approval → new input on the same thread from a Kestrel Pay
  identity → LangGraph re-surfaced the saved interrupt, with Orbit's proposal arguments, without running
  any node, so the input guard never saw the foreign identity.
- **Exposure:** not reachable through the API (thread ids are built from the signed-in caller), but any
  caller holding a thread config could read a pending proposal.
- **Fix:** `check_thread_owner()` runs before any new input; test
  `test_threads_are_keyed_by_tenant_and_user_and_cannot_be_taken_over`.

### 5. Security: an approval was not bound to what the approver saw (found while building red-team attack 8)
- **Trace:** card shown with args hash H1 → arguments changed in the saved run → approver clicks
  Approve → the approval node hashed the *current* arguments (H2) and execution matched H2 → the
  changed arguments ran as "approved".
- **Fix:** an approval must carry the hash it was shown (`seen_args_hash`; API field `args_hash`, 422
  without it); execution aborts on any difference. Test
  `test_an_approval_binds_to_the_arguments_the_approver_saw`; the audit log records `aborted`.
