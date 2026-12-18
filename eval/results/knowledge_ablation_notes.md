# Knowledge ablation: analysis (2026-12-18)

Run: 100 golden items x 3 systems, Gemini free tier (`gemini-3.5-flash-lite`), no reranker (K7 ruling),
Bedrock fallback configured but never used (cost $0). Golden set frozen before the run (sha256 in
`golden_freeze.txt`); nothing was tuned against it. Scores are in `knowledge_ablation.md`.

**Result.** The full system (validity filter at `as_of` + version-graph resolution + history notes)
gave **0 of 40** dated answers that cite a document not valid on the date asked, against 25/40 (naive)
and 28/40 (hybrid), and the highest citation accuracy (76.2% vs 43.6% and 45.7%).

**Phase 1 gate as written (full > hybrid > naive on both metrics): not met.** Hybrid cited an outdated
document on 3 more dated items than naive (28 vs 25 of 40). The items show why:

- `a-t14`, `a-t15` (traps): the question uses a v1 name (`ConstrainedInt`, `parse_raw`); hybrid's
  sparse, exact-term matching finds the v1 page that literally contains it, so better retrieval
  surfaces the outdated page more reliably.
- `a-a02`, `a-a04` (as of 2023-01-15, before v2): hybrid cites the v2 pages, which did not exist yet.
- `a-t10` went the other way (outdated only in naive).

Hybrid has no notion of time by design, so better matching alone does not reduce outdated answers;
on old terminology it can raise them. The gap between hybrid and naive is 3 items (7.5 points) on
40 and within noise; the gap to the full system is 25+ items. Version awareness, not retrieval
quality, is what removes outdated answers.

Hybrid does beat naive on citation accuracy (45.7% vs 43.6%), and all three systems declined all 10
out-of-scope questions.
