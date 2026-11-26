# AGENTS.md

Code now exists. Exact working commands (verified — prefer these over guesses):

```powershell
# Easiest: double-click run-local.bat (root) — sets up venv/node_modules on
# first run, opens backend :8000 + frontend :3000 in two windows, opens browser.

# Manual equivalent:
# Backend (FastAPI on :8000)
cd backend
python -m venv .venv                    # one-time
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python -m uvicorn app.main:app --port 8000

# Backend e2e test (mocked LLM, no API key needed)
cd backend
$env:PYTHONIOENCODING='utf-8'; .venv\Scripts\python tests\test_flow.py   # ends "ALL ASSERTIONS PASSED"

# Frontend (Next.js on :3000)
cd frontend
npm install
npm run dev
npm run lint        # must be clean
npm run build       # must pass (includes type check)
```

POSIX venv variant: `.venv/bin/python -m uvicorn app.main:app --port 8000`.

## Settled architecture (planning decisions — implemented; don't re-litigate)

- **Stack**: Python backend (FastAPI + LangGraph + LiteLLM + SQLite) and TypeScript frontend (Next.js + React Flow + Tailwind). Expect `backend/` and `frontend/` once created.
- **Orchestration**: LangGraph supervisor pattern. Team roles (Tech Lead, Dev, QA, Tester, Designer) are config, not hardcoded. LangGraph was chosen over CrewAI deliberately (granular human-in-the-loop via `interrupt()`).
- **LLM access**: LiteLLM gateway only — provider-agnostic (OpenRouter/OpenAI/Anthropic/Ollama) with fallback chains. Never hardcode a single provider. Fallback modes: auto / ask / fail. Errors must always surface a notification; never fail silently.
- **Approvals**: every important action gates through an approval interrupt — plan approval, file write/delete, command exec, tool/permission grants, model fallback choice, scope changes. Runs must be resumable after restart (SQLite checkpointer).
- **Execution backends are pluggable**: an interface with `local` (default) and `opencode` (optional, driven via its HTTP server) implementations, plus capability detection at startup. OpenCode is NOT the core runtime; future backends plug into the same interface.
- **Workspace**: per project — managed directory (default) or user-linked existing folder. First write to a user-linked folder requires a warning approval.

## Conventions

- Documentation is a deliverable: `docs/` holds README, ARCHITECTURE, TECHNOLOGIES, AGENTS, APPROVALS, FALLBACKS, EXECUTION_BACKENDS, API, CONFIGURATION, DEVELOPMENT, TODO. Update the matching doc in the same change as the phase it belongs to.
- Phase order (all complete): skeleton (ExecutionBackend interface stubbed) → LLM gateway → team graph → approvals → execution backends → fallback UX → polish. The interface was stubbed in phase 1, implemented in phase 5.
- Name collision: `docs/AGENTS.md` documents the *app's* in-app agents (roles, message bus) — unrelated to this instruction file.
- Not yet a git repo (only `frontend/` has its own `.git` from create-next-app); don't assume root-level git workflows, branches, or CI exist.
