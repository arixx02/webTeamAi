# Development

## Prerequisites

- Python 3.11+ (venv)
- Node.js 20+ / npm
- Optional: an API key for any LiteLLM provider (OpenAI, Anthropic, OpenRouter, …) or a
  local Ollama — put it in `backend/.env` (copy `.env.example`)

## Commands (verified working)

### Backend

```powershell
cd backend
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt

# run (http://127.0.0.1:8000, docs at /docs)
.venv\Scripts\python -m uvicorn app.main:app --port 8000
```

macOS/Linux: `.venv/bin/python -m uvicorn app.main:app --port 8000`

### Test (end-to-end, mocked LLM — no API key needed)

```powershell
cd backend
$env:PYTHONIOENCODING='utf-8'; .venv\Scripts\python tests\test_flow.py
```

Expected output ends with `ALL ASSERTIONS PASSED`. The test drives the real graph with a
mocked LLM in two scenarios:

1. plan approval → supervisor → dev → file-write approval → resume → the QA gate blocks
   the first `FINISH` → QA reads the file, passes → completed.
2. QA always reports the same issue → forced fix/review rounds are bounded by
   `MAX_QA_ROUNDS` → the run finishes with a warning notification instead of looping.

### Free-model setup (probed live)

Free limits rotate (OpenRouter daily, OpenCode periodically), so the setup is
**probe-first**: `tests/configure_free.py` sends a tiny live call to each candidate
(strongest first: Nemotron 3 Ultra → ernie-5.5 → particle-1 → gemma-4 → super-vl →
north-mini-code → flint → qwen3-coder → xing4.0 → dots-3 → lightning → lfm-3 →
`openrouter/free` router, then local Ollama 7b → 1.5b) and applies the best chain
that answers *right now* — primary for every role, the rest as the chain
(`auto` mode, so a quota hit falls through). Probes use `max_tokens=256`: reasoning
models burn tiny budgets on thinking and look "empty" at 10–64 tokens.
`tests/probe_models.py` prints the raw per-model results (OpenRouter + Ollama raw,
OpenCode aliases through the app gateway) when you want the full picture.
`tests/configure_worst.py` applies the deliberate *worst* setup (local 1.5b primary,
lightning → 7b chain) for quality comparisons; re-run `configure_free.py` after to
restore the best.

**Best vs worst, same retro goal** (Nov 2026): best (Nemotron 3 Ultra) passed the
anti-stub guard — 8.3KB `index.html` + 13KB `styles.css`, all sections, QA clean.
Worst (qwen2.5-coder:1.5b) **failed**: a 0.2KB skeleton `index.html` with empty
`<div>`s, `styles.css` never written, QA rubber-stamped the stub, and the run only
stopped because the loop breaker fired — exactly the failure mode the guard exists
to catch.

Ollama is the unlimited local floor: `qwen2.5-coder:7b` is solid but CPU-slow
(minutes per big write; cold model load can exceed 60s — probes use a 180s
timeout), `1.5b` is quick but often emits malformed JSON. Quality guardrails:
`test_real.py` rejects stub-sized output (HTML <600B, CSS <300B, missing sections,
no `@keyframes` for animation goals, or unresolved QA warnings), and the supervisor tolerates small-model
quirks — balanced-brace JSON extraction, field rescue from malformed JSON/prose,
`next`-value aliases ("Tech Lead" → `tech_lead`, "done" → `FINISH`), a deterministic
(`temperature=0`) retry that lists the valid destinations — before marking
malformed output as a run error with a notification (including the raw replies)
instead of a false "completed". A **loop breaker** overrides a supervisor that
re-tasks an agent that already reported completion (no new tool actions), or that
routes to the same role 3+ times in a row ("QA needs to review" with no verdict):
it sends QA to verify or finishes; `max_supervisor_iterations` is 20 to give slow
local models enough turns.

`tests/test_real.py "your goal"` runs a full unattended real run (auto-approves),
with goal as an argument (default: the portfolio goal); `MAX_WAIT` is 2400s for
CPU inference. If the test client dies mid-run (heavy system load), the run keeps
going on the backend — reattach with
`tests/_resume_run.py <run_id> <workspace_path>` (auto-approves and asserts).
`tests/_cleanup_orphan_workspaces.py` removes unreferenced `workspaces/<hash>`
folders (never touches readable `<name>-<id>` folders or linked workspaces).

### Test (WebSocket bus — needs the backend running on :8000)

```powershell
cd backend
$env:PYTHONIOENCODING='utf-8'; .venv\Scripts\python tests\test_ws.py
```

Verifies the `/ws` handshake (`hello`) and end-to-end event delivery
(`settings_changed` triggered via `PUT /api/settings`). Ends with `WS TEST PASSED`.

### Frontend

```powershell
cd frontend
npm install
npm run dev     # http://localhost:3000
npm run lint    # eslint (must be clean)
npm run build   # production build + type check (must pass)
```

> **Next.js 16 note:** read `frontend/node_modules/next/dist/docs/` before writing
> frontend code (see `frontend/AGENTS.md`). Current gotchas already handled:
> `params` is a `Promise` (await in server components, `use()` in client components),
> `PageProps<"/route">`/`LayoutProps<"/route">` are globals, dynamic pages that call
> `use(params)` need a `<Suspense>` wrapper to prerender, and `@xyflow/react` v13 uses
> `forceColorMode` (not `colorMode`) with page theming via `data-theme` on `<html>`.

## Running both

Terminal 1: backend uvicorn (8000) · Terminal 2: `npm run dev` (3000).
Open http://localhost:3000. WS connects to `ws://127.0.0.1:8000/ws` automatically.

## Project layout

```
backend/app/         config, db, events, llm, graph, execution, opencode_local, prompts, main
backend/tests/       test_flow.py (mocked-LLM e2e), test_ws.py (WS bus),
                     test_execution.py (OpenCode key forwarding),
                     test_models.py (model routing + per-member fallback overrides),
                     test_projects.py (project delete/open-folder), test_real.py (live LLM),
                     probe_models.py + configure_free.py (free model setup),
                     configure_worst.py (deliberate worst-model setup for comparison),
                     _migrate_ws_names.py (one-time readable-folder rename),
                      _cleanup_orphan_workspaces.py (remove unreferenced hash folders),
                      _resume_run.py (reattach to a live run if the test client dies)
frontend/app/        page.tsx (dashboard), project/[id]/page.tsx (workspace), layout, globals
frontend/components/ TopBar, WorkflowGraph, Feed, ApprovalCard, RunSidebar, TaskBoard, SettingsPanel, ui
frontend/lib/        api, bus (WS), types, diff, agents
docs/                this documentation set
```

## How to extend

### Add a team role

1. Add the role's prompt to `ROLE_PROMPTS` in `backend/app/prompts.py`.
2. Add a `{role}_propose` / `{role}_gate` pair in `backend/app/graph.py` — the propose
   node is created by `make_propose_node(role)`, the gate by `make_gate_node(role)` —
   and wire them into the supervisor's route map + `AGENT_COLORS`.
3. Add colors/labels in `frontend/lib/agents.ts` (`AGENT_META`, `AGENT_KEYS`) so the
   graph, avatars, and feed render it.
4. Optionally set `agent_models[role]` at runtime (Settings → Models).

### Add an approval type

1. Extend the propose node's `needs_approval` classification + `APPROVAL_TYPE` map in
   `graph.py`.
2. Handle the decision in `make_gate_node` (execute on `approve`).
3. Render a card branch in `frontend/components/ApprovalCard.tsx`.

### Change fallback behavior

See `docs/FALLBACKS.md` — chain/mode live in `llm.py` + the `fallback_*` settings keys;
the `ask` gate is `fallback_gate` in `graph.py`.

## Conventions

- Backend: async all the way (aiosqlite, background graph tasks); no sync I/O in handlers.
- Every error path must emit a **notification** — never fail silently (root `AGENTS.md`).
- Approval semantics are load-bearing — read `docs/APPROVALS.md` § invariants before
  touching `graph.py` gates.
- Frontend: single WS bus (`lib/bus.ts`); events are hints, SQLite is truth; dedupe by id.
- Update the matching doc in `docs/` in the same change as the feature.
