# Accuracy experiment on the practice set (2026-12-18): tried, no gain, reverted

Practice set: `eval/practice_set.jsonl` (55 items, AI-drafted, kept apart from the frozen golden set; same
evidence and validity checks). The frozen golden set was not used to tune or to decide anything here.

Changes tried (commit 57688de, corrections after it; reverted):
1. cite only evidence marked inline in the answer, prompt asks for the fewest directly supporting citations;
2. code symbols in the question (incl. CamelCase/dunder) pull in a passage from the document recording the change,
   or a valid passage containing the name;
3. history questions add other versions of the retrieved pages from the version graph.

| Run (full system) | Items | Fully right* | Citation acc.** | Outdated | Notes |
|---|---|---|---|---|---|
| practice_before (pre-fix) | 43 | 31/40 (78%) | 79.5% | 0% | baseline |
| practice_after (first attempt) | 43 | 24/40 (60%) | 66.7% | 12.5% | added passages displaced retrieved ones; literal-match search skipped the date filter |
| practice_after2 (corrected) | 43 | 30/40 (75%) | 76.9% | 0% | regressions removed, no gain |
| practice55_base (pre-fix) | 55 | 38/52 (73%) | 77.6% | 0% | +12 items targeting old-name and history misses |
| practice55_fixed (corrected) | 55 | 38/52 (73%) | 79.2% | 0% | one item better (timeline), one worse (trap) |

\* in-scope items whose citations are all gold documents or valid replacements, counting declines as misses.
\** the report's metric: same, over answered items only.

Conclusion: no measurable gain (differences are 1-2 items, within noise for ~50 items), so the code was reverted to
2a9e20b. Remaining misses on this corpus are dominated by extra citations and by content gaps: 36 of 172 tenant_a
documents are API-reference stubs (`::: module` placeholders) with no text.
