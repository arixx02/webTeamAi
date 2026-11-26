# Architecture

## Overview

```
┌────────────────────────────── Frontend (Next.js 16) ──────────────────────────────┐
│  Dashboard ── Project workspace (3 columns)                                      │
│   ├─ RunSidebar      runs + new-run composer                                      │
│   ├─ WorkflowGraph   React Flow topology, active-node glow                        │
│   ├─ Feed            streamed messages + captions                                 │
│   ├─ ApprovalInbox   plan/diff/command/question/tool/scope/fallback cards         │
│   └─ Tasks · Settings (providers, models, fallback chain, allowlist)              │
│              ▲ REST (fetch)                    ▲ WebSocket (single bus, reconnect)│
└──────────────┼─────────────────────────────────┼─────────────────────────────────┘
               │                                 │
┌──────────────┼──────────── Backend (FastAPI) ──┼─────────────────────────────────┐
│  main.py     │  21 REST routes                 │  /ws event bus (pub/sub)        │
│  graph.py    │  LangGraph supervisor graph ────┘                                 │
│   ├─ interrupt() gates  ◀── approval decisions resume runs                       │
│   ├─ plan_propose/plan_gate, supervisor, 5× role propose/gate                    │
│   └─ fallback_gate, execute_action, spawn/maybe_resume/cancel                   │
│  llm.py      LiteLLM gateway (provider-agnostic, fallback chains)                │
│  execution.py ExecutionBackend: local (default) | opencode (detected)            │
│  db.py       SQLite: projects, runs, messages, approvals(+batch), tasks,         │
│              notifications, settings  + LangGraph SQLite checkpointer            │
└──────────────────────────────────────────────────────────────────────────────────┘
```

## Backend modules

| Module | Responsibility |
| --- | --- |
| `config.py` | Pydantic settings from `backend/.env` (db path, workspace root, timeouts). API keys are **not** here — LiteLLM reads them from env. |
| `db.py` | Async SQLite (aiosqlite) schema + helpers. Approvals have a `batch` column (see APPROVALS). `set_project_workspace` persists the resolved workspace path. |
| `events.py` | In-process pub/sub feeding `/ws`; every event is `{type, data}` JSON. |
| `llm.py` | `complete()` via LiteLLM with fallback chain; raises `FallbackNeeded` (mode `ask`) or `LLMError`; always emits a notification on failure. |
| `graph.py` | The supervisor graph (below), approval gates, run lifecycle, allowlist/grants, linked-folder warning. |
| `execution.py` | `ExecutionBackend` ABC — `read_file/write_file/delete_file/run_command/detect`; `LocalBackend` (default) and `OpenCodeBackend` (driven via its CLI/HTTP); startup capability detection. |
| `main.py` | REST routes + `/ws`; owns run spawn/cancel and approval decisions (decisions are recorded **immediately**, then the graph is resumed). |
| `prompts.py` | System prompts built from the role config + plan + recent feed window. |

## The supervisor graph

```
            plan_propose ──▶ plan_gate (interrupt)
                                   │ approved / rejected(feedback) → back to propose
                                   ▼
                              supervisor ──routes──▶ {role}_propose ──▶ {role}_gate (interrupt)
                                   ▲                     │ approved actions → execute_action
                                   └──── (loop, up to max_supervisor_iterations)

  any node may hit a model error ──▶ fallback_gate (interrupt) ──▶ resume same node
  spawn_run / maybe_resume / cancel_run manage lifecycle around the graph
```

Key invariants (do not regress):

1. **Propose commits, gate interrupts.** A propose node posts messages and creates
   approval rows in normal state, then the gate node calls `interrupt()` **first** —
   no side effects before the interrupt, so resume re-execution never re-calls the LLM.
2. **The resume value is the source of truth.** The API records the decision for instant
   UI feedback and resumes with `Command(resume={approval_id: decision})`. The gate reads
   decisions regardless of row status (rows may already say `approved`).
3. **Batch resume.** Every interrupt batch shares a `batch` id; `maybe_resume` fires only
   when the *latest* batch is fully decided, run status is `awaiting_approval`, and after
   `_active.discard(run_id)` (otherwise decisions made mid-run are lost).
4. **Restart-safe.** LangGraph state lives in the SQLite checkpointer; a backend restart
   followed by approval decisions resumes exactly where it paused.
5. **Errors surface.** Any LLM/tool failure posts a notification and a run-status event —
   never silently swallowed.
6. **QA gate (finish invariant).** Any executed write/delete sets `review_state=unreviewed`;
   a `qa` verdict of `pass` clears it, `issues` sets `changes_requested`. A supervisor
   `FINISH` is overridden to `qa` / `dev` while sign-off is missing. QA rounds and forced
   fix rounds share a cap of `MAX_QA_ROUNDS = 3`; on the cap the run finishes with a
   warning notification (`Finished with unresolved QA issues`) so a weak model cannot
   loop forever or silently ship unreviewed output. No writes → no QA round is forced.

## Run lifecycle

```
POST /api/projects/{id}/runs {goal}
  → run(status=running) → user message → graph task spawned (background)
  → nodes post messages / node events over /ws
  → gate interrupts → run(status=awaiting_approval) → approval_requested event
  → POST /api/approvals/{id}/decide  (row updated instantly + approval_updated)
  → graph.maybe_resume() → Command(resume=…) → gate continues → …
  → completed | error (each with run_status event + notification on error)
```

## Frontend structure

- `lib/api.ts` — REST base (`NEXT_PUBLIC_API_URL` or `127.0.0.1:8000`)
- `lib/bus.ts` — **singleton** WebSocket with exponential-backoff reconnect + pub/sub;
  all pages subscribe instead of opening their own sockets
- `lib/types.ts` — types mirroring backend responses (`Json` alias for dynamic payloads)
- `lib/diff.ts` — LCS line diff (600-line cap) used by file-write approval cards
- `lib/agents.ts` — role colors/labels (mirror `AGENT_COLORS` in `graph.py`), node→agent mapping
- `app/project/[id]/page.tsx` — workspace shell; `params` is a `Promise`, unwrapped with
  React `use()` inside a `<Suspense>` boundary (required for prerendering in Next 16)

## Data ownership

- **SQLite** (`backend/data/app.db`) is the single source of truth; WebSocket events are
  hints to refetch. The UI dedupes by id when appending streamed messages.
- Managed workspaces live under `workspaces/<project>/` (repo root); linked workspaces are
  user paths recorded via `set_project_workspace`.
