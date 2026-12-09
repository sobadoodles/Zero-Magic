# How an LLM produces text (Day 11) — and what it costs here

## The five-step version

1. **Tokenise.** Text becomes integers from the model's vocabulary. "Preferences survive
   restarts" is ~6 tokens; a whole card with acceptance criteria is a few hundred. Models bill
   and limit in **tokens**, not characters or words, which is why a "short" prompt can still be
   expensive in a language that tokenises poorly.
2. **Embed + attend.** Each token becomes a vector; attention layers let every position weigh
   every earlier position. This is the entire trick behind "read the card and the repo": the
   model is computing relevance over a big context window, not looking anything up in a database.
3. **Predict a distribution.** The final layer scores every vocabulary item as the next token.
   Temperature/top-p shape how adventurous the sampling is; a structured-output run wants boring,
   so we constrain the *shape* rather than the creativity.
4. **Sample, append, repeat.** One token per forward pass. Generation is a loop, which is why
   output tokens cost more than input tokens and why long answers take seconds.
5. **Stop** on an end token or a length limit. Nothing in the loop "finishes the task" — the model
   stops when the text says stop. Tool-using agents wrap this loop: model proposes a tool call →
   the harness executes it → the result goes back into the context → the model continues. Our
   runner's "turn" is one such iteration, and it is why the wrapper counts `step_finish` events
   instead of trusting the model to stop.

## Why this matters for Zero Magic specifically

- **The model never writes to the board.** It proposes; the preview → approval → receipt engine
  disposes. Text prediction is not authority.
- **Grounding beats memory.** Documents are retrieved and quoted (`source_passages`) because a
  model's recollection of your brief is not evidence.
- **Structured output is a schema problem**, not a politeness problem: `instructor` + Pydantic
  re-asks until the JSON validates, and `MODELS` falls through to the next provider model on
  failure.

## Token and cost table (this project)

| Where | Input tokens | Output tokens | Cost handling |
|---|---|---|---|
| Board chat / plan (`app/assistant.py`) | board context + history | proposal or answer | per-account budget, 20 model calls/min shared across paid routes |
| PRD breakdown (`app/prds.py`) | the brief + schema instructions | typed `CardDraft[]` | same shared budget; durable reservation so a crash cannot leak quota |
| Document answers (`app/knowledge.py`) | retrieved chunks + question | cited answer | same shared budget; refusals are cheap and correct |
| Agent runner (`app/runner.py`) | card text + repo files the agent reads | the whole edit/test loop | per-run wall-clock, **cost cap** (`RUNNER_MAX_COST`) and **turn cap** (`RUNNER_MAX_TURNS`, default 25) |
| Resume on a human reply | the previous session + the reply | a fixup commit | same caps; the session id is stored on the run row |

The runner records `cost`, `tokens_in`, `tokens_out` per run in `runner_runs`, visible on the
card's "Agent runs" panel. Groq reports `cost 0.0` on free-tier models — **that is not proof of
no spend**, which is exactly why the turn and wall-clock caps exist independently of price.
