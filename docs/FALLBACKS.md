# Model fallbacks

All LLM traffic goes through **LiteLLM** (`app/llm.py`) — no provider is ever hardcoded.
Every model is a config value like `openai/gpt-4o-mini`, `anthropic/claude-sonnet-4.5`,
`openrouter/auto`, `ollama/llama3.1`.

## Fallback chain

Resolution order when calling the model for a node:

1. **Node-specific choice** — `fallback_choice` (set after you picked a model at a
   fallback gate), then role override from `agent_models`, then `supervisor_model`,
   then `default_model`.
2. **Fallback chain** — per-member overrides from `agent_fallback_chains[role|supervisor]`
   if set, otherwise the global settings key `fallback_chain`, an ordered list of models.
3. **Primary failure** — LiteLLM raises → the gateway walks the chain in order.

The first model that answers wins; the run continues from the same node.

Team members are configured in Settings → **Team models & fallbacks**: for each one
(Tech Lead, Dev, QA, Tester, Designer and the Supervisor) you pick a model, an ordered
fallback chain and a mode. Blank fields mean "use the global defaults below". A
per-member chain needs at least one model id; the chosen primary is always tried first
even if it also appears in the chain (deduplicated). The `fallback_choice` you make at an
`ask` gate overrides the primary for the rest of that node's call, not the stored config.

## Modes (`fallback_mode`, per-member: `agent_fallback_modes`)

Resolution: `agent_fallback_modes[role|supervisor]` → global `fallback_mode` → `auto`.
Same three values are accepted at both levels:

| Mode | Behavior |
| --- | --- |
| `auto` *(default)* | Switch to the next model in the chain silently, then post a **notification** so you know it happened |
| `ask` | Pause: create a `fallback` approval (failed model + error + candidate list) and `interrupt()` at `fallback_gate`. You choose **Use model / Retry same / Stop run** |
| `fail` | No switching — surface the error, mark the run failed, notify |

## Rules

- **Never fail silently.** Every model error produces a notification (`error` level) and,
  on terminal failure, a run-status `error` event plus an `error` message in the feed.
- **`ask` pauses cleanly.** The fallback approval is created before the interrupt, so a
  quick decision before the gate pauses is still honored on the post-pause resume
  (see APPROVALS § invariants).
- **After your choice**, the same node re-runs with the selected model — the propose
  node's earlier work is already committed, so nothing is duplicated.

## Candidates

In `ask` mode the card lists candidates: the models in `fallback_chain`, or a default
provider-agnostic set when the chain is empty. Configure chains in
**Settings → Fallback chain** (or `PUT /api/settings`).

## Where errors can originate

| Source | Handling |
| --- | --- |
| Provider outage / auth / rate limit | LiteLLM exception → fallback chain per mode |
| Timeout (`llm_timeout`, default 120s) | treated as a model failure → same path |
| Malformed model output | propos falls back to raw content; never crashes the run |
| No API key configured at all | first call fails → `auto` walks chain / `ask` pauses / `fail` notifies |
