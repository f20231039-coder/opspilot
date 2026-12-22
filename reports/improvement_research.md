# Why answers fail, and what to change next

Research done 2026-12-21. Every item-level finding below comes from the **practice set** (106 questions,
`eval/practice_set.jsonl`) and its two saved baseline runs: Gemini 3.5 Flash-Lite (`eval/results/experiments/q0_base`)
and Mistral Large 3 (`eval/results/experiments/qm_base`). The frozen golden set was used for counts only, so nothing
here is tuned on it.

## 1. Where the 33 failures happen (practice set, Flash-Lite, 100 in-scope questions)

| Where it went wrong | Questions | What happened |
|---|---|---|
| Right | 67 | All cited pages are gold pages |
| Over-cited | 13 | Cited a gold page **and** an extra page |
| Declined, gold page was in the evidence | 10 | The answer was there; the model said it was not |
| Wrong page, gold page was in the evidence | 6 | Cited a neighbouring page |
| Retrieval miss (gold page not retrieved) | 4 | 3 wrong page, 1 declined |

**29 of the 33 failures (88%) happen after retrieval found the right page.** Retrieval is not the
bottleneck: hit@5 is 96% and only 4 of 100 answers failed for lack of the right page. The golden set shows
the same mix (counts only): over-cited 16.7%, declined 6.7%, wrong page 5.6%.

### How many answers are actually wrong?

Reading all 33 failed answers against the gold answer (one reader; the judge audit will give an
independent number):

| Outcome | Questions |
|---|---|
| Correct answer | 86 (67 right + all 13 over-cited + 6 of the 9 wrong-page ones) |
| Partly correct | 2 (p-b06 gives a cross-reference, not the definition; p-f10 gives an old import path) |
| Wrong | 1 (p-a12: invented a custom type instead of Enum/Literal) |
| No answer (declined) | 11 |

The strict score (67%) counts an answer wrong if it cites any page outside a 1-3 page gold list. So most
of the gap between 67% and about 86% is **correct answers citing an extra page that also supports them**
(for example the migration guide next to the concept page). The one real generation weakness is
**declining when the answer is in the evidence**.

## 2. Root causes

1. **Flash-Lite declines too readily.** On 5 of its 11 declines, Mistral answered correctly from **exactly the
   same evidence** (p-a03, p-t10, p-l13, p-m01, p-m02). Four Flash-Lite "declines" even contain a partial or
   full answer in the text: p-l13's decline states the gold answer, but marks it "not specific enough".
2. **The two models fail in opposite ways.** Flash-Lite: 10 declines, 13 over-citations. Mistral: 2 declines,
   23 over-citations. Overall they tie (67% vs 66%). So switching models doesn't help, but they complement
   each other.
3. **The yes/no `abstain` flag contradicts the text.** Mistral wrote "`missing` [E6]" (correct) for p-f19, but
   it also set `abstain`, so the code declined. The flag forces partial answers into "decline".
4. **The change index is missing the v1 Config settings and Field options.** It holds 235 changes, but none
   for `allow_population_by_field_name`, `underscore_attrs_are_private`, `copy_on_model_validation`,
   `allow_mutation` or `min_items`. The migration guide lists these as **bullet lists**, and the extractor
   only reads tables and headings. Trap questions whose old name *is* indexed (`construct`, `__fields__`,
   `dict`) were answered; those whose name is missing (p-t10, p-t15, p-t22) were declined.
5. **Agents: the version parser rejects normal phrasing.** 8 of the 11 failed agent runs refused outright
   because the ticket said "v2" (no bare-major label in the calendar) or "Pydantic 1.10" (product name
   before the version). Commit 8c6d2c2 stops those refusals, but the real fix is to read those forms.
6. **Scoring artifacts.**
   - Agent success: 3 failed runs answered "Carla Mendes", but the check wants the literal "carla.mendes".
   - Tool precision (73%): the data agent always reads the schema first, by design, and the metric counts
     that as an unneeded tool in 21 runs.
   - Fully right: the strict rule never checks that a two-source question cites both sources, so citing
     less can only raise it. This is a loophole to close before optimising against it.

## 3. Already tried: do not repeat

| Idea | Result |
|---|---|
| Index API reference pages (Q1) | −9 points |
| Keep only quote-verified citations (Q2) | −2 |
| BGE-M3 multi-vector rescoring (Q3) | +17 s per question on CPU |
| Fine-tuned cross-encoder reranker (Q4) | −6 |
| Model-written context on each chunk (Q5) | −7 |
| "Fewest citations" prompt + inline-only citations | No gain (reverted, 16f4377) |
| Pull in passages for symbols in the question | No gain (reverted) |
| Add other versions for history questions | No gain (reverted) |
| Mistral Large 3 for every answer | −1 (more over-citation) |

Everything on the retrieval side has lowered the score. Retrieval should be left alone.

**Caveat on the Q4 and Q5 comparisons.** Q2 added an optional `quotes` field to the answer format. That field
stayed after Q2 was rejected (switched off, still in the schema), so Q4 and Q5 answered with a slightly
different format than the Q0 baseline they were compared to. Both lost by 6-7 items, more than this
difference is likely to explain, but the fixes below are measured against a fresh baseline on the current
code (`eval/results/experiments/f_base`).

## 4. What to change, ranked

All of these run on CPU with Gemini free and/or Mistral on Bedrock. Each still has to pass the same adoption
rule on the practice set before it is kept.

| # | Change | Fixes | Evidence | Expected gain | Cost |
|---|---|---|---|---|---|
| 1 | **Version parser reads "v2", "V2", "Pydantic 1.10"**: strip a product-name prefix; a bare major means the latest release in that line | Agent refusals | 8 of 11 failed agent runs | Agent success 70% → about 86% | Free, code only |
| 2 | **Complete the change index**: parse the migration guide's Config and Field bullet lists | Trap declines | Indexed names answered, missing ones declined | +2 to +3 practice items | Free; rebuild the change index (no re-embedding) |
| 3 | **Three-way coverage instead of yes/no `abstain`** (full / partial / none): give partial answers with the gap stated; only "none" declines | Declines that hold an answer | p-l13, p-f19 and 2 other partial declines | +1 to +3 | One practice run of answer calls (about 100 Flash-Lite calls) |
| 4 | **Cascade on decline**: when Flash-Lite still says "none", ask Mistral Large 3 (or Gemini 3.6 Flash, free when not overloaded) on the same evidence | Over-cautious declines | Mistral answered 5 of 11 such declines correctly; it declined all 6 out-of-scope questions | About +5 | About 11 re-asks per 100 questions, about $0.02 |
| 5 | **Honest scoring**: answer correctness and citation support from the judge next to the strict score; check citation coverage for multi-source questions; normalise agent gold facts; count the schema lookup as an expected tool | Numbers that miss real quality | About 86% correct vs 67% strict | Changes what is measured, not the system | Code; the judge uses free Gemma |
| 6 | Optional: **version diff notes**: for "what changed between X and Y", give a section-level diff of the two versions as history notes | Timeline declines on amended RBI directions | p-b16 declined with the right version in hand | +1 to +2 | Free, more design work |

The items overlap (p-t10 and p-l13 appear under several changes), so the combined estimate is about
**+7 practice items (67% → about 74%)**. It has to be measured; it is not a promise. Agent success should
move from 70% toward 86%, and answer correctness from about 86% toward 90%.

## 5. Quota and budget

| Resource | Limit | What it allows |
|---|---|---|
| Gemini 3.5 Flash-Lite (free) | About 500 calls a day (resets about 13:30 IST) | The full pipeline uses 3-4 calls per question, so about 125-160 new questions a day. Generation-only changes reuse the cached search calls (`data/llm_cache.sqlite`), so about 1 call per question |
| Gemini 3.6 Flash (free) | Often 503 under load | Usable as the cascade model when it answers |
| Mistral Large 3, Bedrock | About $0.60 / $1.80 per million tokens, about $0.0013 per answer | The cascade costs about $0.02 per 100 questions; a whole run with Mistral for every step costs about $0.35-0.50. **$130 is not the constraint** |
| Bedrock access | Currently refused: "Access to Bedrock models is not allowed for this account" | Until AWS lifts it, the cascade uses Gemini 3.6 Flash |
| CPU | i7-8650U | No change above adds a model to run locally |

## 6. Order of work

1. Change 1, version parser: rerun only the failed agent scenarios.
2. Change 2, change index: tests from the migration guide's own lists, then rebuild the index.
3. Change 3, coverage field: one practice run.
4. Change 4, cascade: practice run, mostly cached; about 11 new calls.
5. Change 5, scoring: code and tests, then the judge.
6. One frozen golden re-score with everything that passed (the step Q6 was for).

## 7. Results (measured 2026-12-21)

Practice set, Flash-Lite, 100 in-scope questions, against a fresh baseline (`eval/results/experiments/f_base`, strict
65.0%, outdated 0%). Rule: keep a change if the 95% CI low end is above 0, or it gains at least 3 items net
with no category losing more than 1; in both cases outdated stays 0% and p50 latency grows by at most 1.5 s.

| # | Change | Strict | Items gained / lost | Outdated | p50 latency | Decision |
|---|---|---|---|---|---|---|
| 1 | Version parser | not on the practice set (agent change) | see below | | | Kept (bug fix) |
| 2 | Config/Field settings in the change index | 65.0% → 66.0%, CI [+0.000, +0.030] | +1 (trap) / 0 | 0% | no slower | **Rejected**: +1 net is below the bar; behind `setting_changes: false` in `configs/sources.yaml` |
| 3 | Three-way coverage (partial answers) | 65.0% → 69.0%, CI [-0.010, +0.100] | +6 / -2, no category net down | 0% | +1.43 s (see note) | **Kept**: `partial_answers` now on by default |
| 4 | Second opinion (Gemini 3.6 Flash) on declines | 65.0% → 67.0%, CI [+0.000, +0.050] | +2 / 0 | 0% | no slower | **Rejected**: +2 net is below the bar; 5 of 20 second opinions changed a decline, 4 failed on 503 |
| all | 2 + 3 + 4 together | 69.0% | same as 3 alone | 0% | | Not separable: all 15 second opinions failed on 503 that hour, and fix 2's one gain did not add on top |

Declines fell from 20 to 15 with partial answers: the model now answers the part the evidence supports and
states the gap, instead of declining the whole question.

**Note on latency.** The baseline mixes answers replayed from the cache (under 1.5 s) with fresh calls, so its
p50 (2.17 s) is not comparable with a run of fresh calls (6.46 s). On the 57 questions answered fresh in
both runs, partial answers add a median **+1.43 s**, inside the 1.5 s limit but close to it. Against the older
all-fresh baseline (`experiments/q0_base`, which had a slightly different answer schema) the median difference is +1.87 s.
The decision rests on the like-for-like comparison; the margin is small and is stated here so it is not hidden.

**Fix 1 (version parser)** reads "v2", "V2" and "Pydantic 1.10" (a bare major means the last release of that
line before the next major). Its unit tests are in the suite. A/B on Mistral Large 3 (same model, same index; one run per scenario; code before vs after the fix):
the scenarios it targets (sc_001, sc_003, sc_004, sc_019) succeeded 4/4 **before** and 3/4 **after**. Mistral
did not hit the parser failure that Flash-Lite hit, so this check cannot show a gain; the one miss (sc_019)
is a run that looped on knowledge calls and answered without the data, in both versions' traces, which is
run-to-run variation rather than the parser. Fix 1 stays as a bug fix backed by its unit tests; rerunning
these scenarios on Flash-Lite (the model they failed on) is the remaining check. Results:
`eval/results/experiments/fix1_after`, `eval/results/experiments/fix1_before`.
