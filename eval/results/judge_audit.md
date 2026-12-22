# Judge audit


Run 2026-12-21 with **Mistral Large 3** as the judge (a different model family from the Gemini answerer). The
earlier Gemma judge kept returning 503 "high demand", so the audit was rerun from scratch on one judge rather
than mixing Gemma's cached verdicts with Mistral's. Output: `eval/results/judge_mistral/judge_audit.md`.

| Check | Result | Reading |
|---|---|---|
| Judge score of the full system (40 golden items, correct = 1, partial = 0.5) | 0.963 | High, but see the bias rows |
| Pairwise full vs naive (a win counts only if it holds in both orders) | full 17, naive 11, inconsistent 12 | 12 of 40 verdicts changed with the order |
| Position bias | 12 of 40 verdicts followed the order shown | **Notable**: pairwise results are weak evidence |
| Length bias | 0 of 10 padded answers scored higher | None found |
| Claim level (20 answers) | precision 0.48, recall 0.74, faithfulness 0.55 | Many claims in answers are not in the cited text the judge saw (first 3,000 characters per cited page) |
| Agreement with a person | not measured | No hand grades exist, so the judge is **unvalidated**; the deterministic metrics above stay the headline |

