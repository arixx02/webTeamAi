# In-app agents

> This documents the **app's own agents** (the team you deploy). It is unrelated to the
> repository instruction file `AGENTS.md` at the repo root.

## Roles are config, not code

Roles come from configuration — adding or renaming a team member does not require touching
the graph. The default team:

| Role key | Label | Color | Typical duties |
| --- | --- | --- | --- |
| `tech_lead` | Tech Lead | violet `#a78bfa` | drafts the plan, leads planning |
| `dev` | Developer | blue `#60a5fa` | writes/edits files, runs commands |
| `qa` | QA | green `#34d399` | reads the actual files and reviews them against the goal; its verdict gates the finish |
| `tester` | Tester | amber `#fbbf24` | runs and reports on tests |
| `designer` | Designer | pink `#f472b6` | UI/UX decisions, layout and styling |

Plus two non-team participants:

- **Supervisor** (slate `#94a3b8`) — routes work between roles, decides when the goal is met.
- **System** — run lifecycle notices (`Run completed.`), error notices.

Colors are defined once in `backend/app/graph.py` (`AGENT_COLORS`) and mirrored in
`frontend/lib/agents.ts` (`AGENT_META`) — keep them in sync.

## Supervisor pattern

```
plan_propose (Tech Lead) → plan_gate (interrupt)
        ↓ approve
supervisor ── picks next role ──▶ role_propose ──▶ role_gate (interrupt)
        ↑______________________________________________│ (loop until done, ≤ max_supervisor_iterations)
```

- The **supervisor node** chooses who goes next based on the plan and the feed so far.
- Each **role propose** node: builds its prompt (role + plan + recent feed window),
  calls the LLM, posts its message, and turns any proposed file/command actions into
  approval rows. QA uses extra turns: it first reads the files, then assesses them with
  the contents in context (`verdict: pass|issues`).
- Each **role gate** node: `interrupt()`s until every approval in the batch is decided,
  executes approved actions, and reports tool results back as messages.
- The loop ends when the supervisor routes to `END` — **except** that a `FINISH` is
  overridden while there are unreviewed writes (`review_state: unreviewed` → QA) or open
  QA issues (`changes_requested` → dev). The team cannot skip review by declaring itself
  done. Review/fix rounds are capped at `MAX_QA_ROUNDS = 3`; hitting the cap finishes with
  a warning notification carrying the unresolved issues instead of looping forever.
  A **loop breaker** also intercepts a supervisor that tries to re-task an agent
  which already reported completion without any new tool action — it routes to QA
  to verify instead of burning iterations.

## Message bus

Agents communicate through **messages** persisted in SQLite and streamed live — not through
direct calls. Message kinds:

| kind | meaning |
| --- | --- |
| `message` | normal agent speech |
| `plan` | the Tech Lead's plan (also the plan-approval payload) |
| `action` | an action was executed (file written, command run) |
| `tool_result` | stdout/stderr of a command or file op (green/red in the feed) |
| `error` | something failed (always paired with a notification) |

The frontend subscribes to the singleton WebSocket and appends messages by id
(deduped), so a refetch and a streamed event can never double-post.

## Visibility of activity

Every node publishes a `node` event (`{run_id, node}`). The UI maps
`dev_propose` → Developer, `plan_gate` → Tech Lead waiting on you, etc.
(`nodeToAgent` / `nodeCaption` in `frontend/lib/agents.ts`) and highlights the active
node in the React Flow graph.

## Prompt construction (`prompts.py`)

- **System**: role identity + plan + granted tools (from `grants:{project_id}`).
- **User**: recent feed window (`feed_message_window`, default 40 messages) + goal context.
- Output contract: JSON-ish `{message, actions[]}` where actions are
  `write_file | delete_file | run_command | request_tool | propose_task | raise_question | scope_change`.

## Configuration knobs (per role)

- `agent_models` — per-role model override (settings key, see CONFIGURATION)
- `agent_fallback_chains` / `agent_fallback_modes` — per-role fallback chain + mode (blank → global)
- `default_model` / `supervisor_model` — fallbacks when no override is set
- Role list itself lives in the graph config; extending it means adding
  `{role}_propose` / `{role}_gate` pairs (see DEVELOPMENT.md).
