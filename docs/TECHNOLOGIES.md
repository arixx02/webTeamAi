# Technologies

## Backend (Python)

| Technology | Version | Role | Why this one |
| --- | --- | --- | --- |
| **FastAPI** | ≥0.115 | HTTP + WebSocket server | async-native (fits aiosqlite + background graph tasks), auto OpenAPI, first-class WS for the event bus |
| **LangGraph** | ≥1.2 (installed 1.2.24) | agent orchestration | supervisor pattern + **`interrupt()`** gives per-action human-in-the-loop gates; chosen over CrewAI specifically for granular approval interrupts |
| **LangGraph SQLite checkpointer** | ≥2.0 | durable run state | runs resume after restart; approvals decided while the server was down are picked up |
| **LiteLLM** | ≥1.70 (installed 1.111.0) | LLM gateway | one API for OpenAI/Anthropic/OpenRouter/Groq/Gemini/Ollama — provider-agnostic with built-in fallback chains; no provider is ever hardcoded |
| **SQLite** (aiosqlite) | ≥0.20 | persistence | zero-ops local store for projects/runs/messages/approvals/tasks/notifications/settings |
| **Pydantic Settings** | ≥2.5 | configuration | typed `.env` loading |
| **Uvicorn** | ≥0.30 | ASGI server | standard FastAPI runner |
| **httpx** | ≥0.27 | HTTP client | backend ↔ OpenCode server, health probes |

## Frontend (TypeScript)

| Technology | Version | Role | Why this one |
| --- | --- | --- | --- |
| **Next.js** | 16.4.6 (App Router) | app framework | create-next-app default; App Router + Turbopack builds; `params` is a `Promise` (use `use()` in client components) |
| **React** | 19.3 | UI | concurrent rendering; `use()` for reading promise props |
| **Tailwind CSS** | 4.3 | styling | utility-first, zero config (`@import "tailwindcss"`) |
| **React Flow** (`@xyflow/react`) | 13.0.3 | workflow graph | declarative nodes/edges, custom node types, `forceColorMode="dark"`; page theming via `data-theme` |
| **Geist / Geist Mono** | via `next/font` | typography | default create-next-app fonts (sans + mono for commands/diffs) |

## Deliberate non-choices

- **CrewAI** — rejected: coarser human-in-the-loop; LangGraph's `interrupt()` maps 1:1 to approval gates.
- **Hardcoded single LLM provider** — rejected: LiteLLM gateway keeps every model name a config value with a fallback chain behind it.
- **OpenCode as the core runtime** — rejected: OpenCode is one *optional* execution backend behind the `ExecutionBackend` interface; `local` is the default.
- **ORM-heavy persistence (SQLAlchemy)** — not needed: a thin async helper layer over SQLite keeps the schema visible in `db.py`.

## Runtime topology

- Backend: `http://127.0.0.1:8000` (CORS allows `http://localhost:3000`)
- Frontend: `http://localhost:3000` (`npm run dev`), WS to `ws://127.0.0.1:8000/ws`
- Data: `backend/data/app.db` (SQLite), `workspaces/` (managed project files)
