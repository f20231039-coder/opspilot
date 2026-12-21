# Judge audit

Judge: `bedrock_mantle:mistral.mistral-large-3-675b-instruct`

Agreement: no human baseline (hand grades not done); judge scores are unaudited.
Position bias: 12 of 40 verdicts followed the order.
Length bias: 0 of 10 padded answers scored higher.

Judge accuracy (full, 40 items, correct=1, partial=0.5): 0.9625
Pairwise full vs naive (win counts only if it holds in both orders): {'full': 17, 'naive': 11, 'tie': 0, 'inconsistent': 12}
Claim-level (20 answers): precision 0.4807, recall 0.7401, faithfulness 0.5525
