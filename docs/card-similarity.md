# Card similarity - the threshold and why

Feature 5 of the plan: find near-duplicate cards, not just exact-title ones.
`app/card_similarity.py` embeds title + goal + acceptance criteria with the
same multilingual model as knowledge search and ranks the board's cards by
cosine similarity. `scripts/card_similarity_threshold.py` produced the numbers
below on 10 Dec 2026.

## The examples

Six pairs a team would call the same work and six clearly different pairs
(including "Login page" vs "Login page fails on Safari" and "Reviewer agent"
vs "Agent runner" - related, but different cards). Every pair is embedded
twice, so the table is reproducible on any machine with the model cached.

## The choice

| threshold | precision | recall | F1 |
|---|---|---|---|
| 0.30 | 0.75 | 1.00 | 0.86 |
| 0.35 | 0.75 | 1.00 | 0.86 |
| 0.40 | 0.67 | 0.67 | 0.67 |
| 0.45 | 0.50 | 0.33 | 0.40 |
| 0.50 | 0.50 | 0.33 | 0.40 |
| 0.55 | 0.67 | 0.33 | 0.44 |
| 0.60 | 0.67 | 0.33 | 0.44 |

**Chosen: 0.35** (`DEFAULT_THRESHOLD`) - the same best F1 as 0.30 but one step
more conservative. At 0.35 every hand-labelled duplicate is found and two
related-but-distinct pairs are flagged; at 0.55 only a third of the paraphrases
are found.

## What this threshold is not

- **It is not a duplicate detector.** paraphrase-MiniLM compares meaning at the
  sentence level; "Login page" and "Login page fails on Safari" score 0.66, so
  related work will appear. That is why the feature is advisory: a ranked hint
  list with percentages, never a block on creating a card.
- **It is not the hard rule.** The exact-title check in
  `app/assistant.py::duplicate_titles` still refuses a PRD apply that would
  create an already-existing title. Similarity notices; exactness refuses.
- **It is a small sample.** Twelve pairs are enough to rule out 0.55 and pick a
  starting point, not enough to claim a calibrated probability. Add pairs and
  re-run the script when real duplicates show up on the board.
