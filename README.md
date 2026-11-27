# Agent Team

Deploy a team of AI agents — **Tech Lead, Developer, QA, Tester, Designer** — that plan,
build, and test what you ask for, while you stay in control through an **approval inbox**
and a **live workflow view**.

- 🧠 **Supervisor orchestration** (LangGraph) — the supervisor routes work across configurable roles
- 🔌 **Provider-agnostic LLM access** (LiteLLM) — OpenRouter / OpenAI / Anthropic / Ollama / OpenCode Zen with fallback chains; Settings shows a **searchable** live model picker sourced from your configured keys, including `opencode-cli/<id>` models via the OpenCode CLI's own service
- 🎛️ **Per-member model control** — choose a model, fallback chain and fallback mode (auto/ask/fail) independently for Tech Lead, Dev, QA, Tester, Designer and the Supervisor
- ✅ **Approvals before anything important happens** — plans, file writes, commands, tool grants, model fallbacks, scope changes
- 📡 **Live UI** — React Flow graph, streaming message feed, approval inbox, task board, notifications
- 💾 **Resumable runs** — SQLite checkpointer; approvals decided while away are picked up on resume
- 🗂️ **Per-project workspaces** — managed folders (default) or link a folder you already have.
  Managed folders get readable names (`my-app-<id>`, not a bare hash); the dashboard can
  reveal them in Explorer and delete a project (optionally with its files)

## Quick start

Two processes: the FastAPI backend (port 8000) and the Next.js frontend (port 3000).

**Windows, one click:** double-click `run-local.bat` in the project root. It creates
the venv/installs dependencies on first run, opens both servers in separate windows
and launches the browser at `http://localhost:3000`. Close those two windows to stop.

### 1. Backend

```powershell
cd backend
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
Copy-Item .env.example .env   # then add at least one provider API key
.venv\Scripts\python -m uvicorn app.main:app --port 8000
```

macOS/Linux: `python -m venv .venv && .venv/bin/pip install -r requirements.txt && .venv/bin/python -m uvicorn app.main:app --port 8000`

API keys are read from `backend/.env` (never hardcoded): `OPENAI_API_KEY`,
`ANTHROPIC_API_KEY`, `OPENROUTER_API_KEY`, `GEMINI_API_KEY`, `GROQ_API_KEY`, …
Ollama works keyless via `ollama/<model>`.

### 2. Frontend

```powershell
cd frontend
npm install
npm run dev
```

Open **http://localhost:3000** → *New project* → describe a goal → approve what matters.

## How a run works

```
goal → plan proposal ──▶ [you approve] → supervisor → role proposes → [you approve actions]
                                   ↑______________________________________| (loop)
        any model error → fallback gate (auto / ask / fail) → notification
```

1. You describe a goal; the **Tech Lead** drafts a plan → *plan approval*.
2. The **supervisor** dispatches each role in turn; a role may post messages,
   propose file writes / commands → each gated by *approval cards* (with diffs!).
3. Approved actions execute through the selected **execution backend** (`local` by default).
4. Every error surfaces as a notification — nothing fails silently.

## Repository layout

```
backend/            FastAPI + LangGraph + LiteLLM + SQLite
  app/config.py     env settings
  app/db.py         SQLite schema + persistence (approvals carry `batch`)
  app/llm.py        LiteLLM gateway with fallback chains
  app/graph.py      16-node supervisor graph with interrupt() gates
  app/execution.py  ExecutionBackend interface (local | opencode) + detection
  app/main.py       REST API + WebSocket event bus
  tests/test_flow.py  end-to-end mocked-LLM test
frontend/           Next.js 16 (App Router) + Tailwind 4 + React Flow 13
  app/page.tsx      dashboard (projects, creation)
  app/project/[id]/page.tsx  3-column workspace
  components/       graph, feed, approval cards, sidebar, tasks, settings
  lib/              API client, WebSocket bus, types, diff, agent metadata
docs/               architecture & feature docs (see below)
workspaces/         managed project workspaces (created at runtime)
```

## Documentation

| Doc | Contents |
| --- | --- |
| [docs/ARCHITECTURE](docs/ARCHITECTURE.md) | components, data flow, run lifecycle |
| [docs/TECHNOLOGIES](docs/TECHNOLOGIES.md) | stack + why each piece |
| [docs/AGENTS](docs/AGENTS.md) | in-app agent roles, supervisor, message bus |
| [docs/APPROVALS](docs/APPROVALS.md) | approval types, gates, resume semantics |
| [docs/FALLBACKS](docs/FALLBACKS.md) | LiteLLM fallback chains + modes |
| [docs/EXECUTION_BACKENDS](docs/EXECUTION_BACKENDS.md) | pluggable backends, capability detection |
| [docs/API](docs/API.md) | REST endpoints + WebSocket events |
| [docs/CONFIGURATION](docs/CONFIGURATION.md) | `.env` settings + runtime settings keys |
| [docs/DEVELOPMENT](docs/DEVELOPMENT.md) | dev/test/lint commands, how to extend |
| [docs/TODO](docs/TODO.md) | parked future features with proposed designs (images, 1:1 agent chats + mini-RAG) |

## Tests

```powershell
cd backend
$env:PYTHONIOENCODING='utf-8'; .venv\Scripts\python tests\test_flow.py   # graph e2e (mocked LLM)
$env:PYTHONIOENCODING='utf-8'; .venv\Scripts\python tests\test_ws.py     # WS bus (backend must run)
```

`test_flow.py` drives the full flow with a mocked LLM: plan approval → supervisor →
dev → file-write approval → resume → the QA gate blocks `FINISH` → QA reads the file and
passes → completed. A second scenario checks that a stuck QA loop is capped (3 rounds,
warning notification) instead of running forever.
`test_ws.py` verifies the `/ws` handshake and event delivery.
