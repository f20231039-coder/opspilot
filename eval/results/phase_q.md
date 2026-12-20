# Accuracy experiments

Five changes to the full system were tried on the practice set (106 items, 100 in scope), each against the
same baseline, with Gemini 3.5 Flash-Lite answering. Nothing here touched the frozen golden set.

**The rule for adopting a change, fixed before any run:** the 95% bootstrap interval of the gain in
fully-right answers excludes 0, or at least 3 more items are gained than lost with no category losing more
than 1. In both cases the outdated-answer rate must stay at 0% and median latency may grow by 1.5 s at most.

**Baseline (Q0):** 67.0% fully right [58.0, 76.0], 75.3% citation accuracy, 0% outdated, hit@5 96.0%,
MRR 0.853, p50 3.96 s.

| Change | Fully right (Δ, 95% CI) | Hit@5 Δ | MRR Δ (95% CI) | Items gained / lost | p50 | Decision |
|---|---|---|---|---|---|---|
| Q1: index rendered API reference pages | 58.0% (−9.0 [−16, −2]) | −2.0 | −0.073 [−0.112, −0.037] | 2 / 11 | 5.96 s | Rejected |
| Q2: only cite passages whose quote is verified | 65.0% (−2.0 [−10, +6]) | 0.0 | 0.000 | 6 / 8 | 6.02 s | Rejected |
| Q3: BGE-M3 multi-vector rescoring | not run | — | — | — | +17.3 s at 10 candidates (CPU) | Stopped at the latency check |
| Q5: add document context to each chunk | 60.0% (−7.0 [−16, +2]) | −3.0 | −0.039 [−0.077, +0.002] | 7 / 14 | 5.91 s | Rejected |
| Q4: cross-encoder fine-tuned on 6,424 synthetic hard-negative rows | 61.0% (−6.0 [−16, +5]) | −3.0 | −0.046 [−0.090, 0.000] | 11 / 17 | 6.36 s | Rejected |

No change cleared the rule, so the shipped pipeline is the baseline. The frozen golden set was therefore not
re-scored: its earlier run already scores this pipeline (see the knowledge ablation above).

**Latency caveat:** the Gemini API answered about 2 s slower in the evening than at the 13:31 baseline run.
Q2 changes nothing before the model call and still shows +2 s, so the p50 column mostly reflects time of
day. For Q4 the latency check compared against the same evening's unchanged pipeline (5.91 s).

**Q4 note:** 370 of the 1,994 synthetic questions were set aside because their source chunk left the
corpus when Q1 was rolled back; 18 more were dropped as near-duplicates of eval questions.
