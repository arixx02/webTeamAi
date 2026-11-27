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

`tests/probe_models.py` checks which free models answer **right now** (OpenRouter's
free limits rotate daily/hourly). `tests/configure_free.py` then applies the best
probe-verified setup: `openrouter/nvidia/nemotron-3-ultra-550b-a55b:free` as the
primary for every role, with `nemotron-3.5-super-vl:free`,
`ernie-5.5-flash-preview:free`, `ollama/qwen2.5-coder:7b` and `1.5b` behind it
(`auto` mode, so a quota hit falls through to the next model). Ollama is the
unlimited local floor: 7b is solid but CPU-slow (minutes per call), 1.5b is quick
but often emits malformed JSON. Quality guardrails: `test_real.py` rejects
stub-sized output, and the supervisor marks malformed output as a run error
instead of a false "completed".

`tests/test_real.py "your goal"` runs a full unattended real run (auto-approves),
with goal as an argument (default: the portfolio goal).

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
                     _migrate_ws_names.py (one-time readable-folder rename)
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
