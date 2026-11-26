# Execution backends

There are **two independent layers** — keep them separate in your head:

| Layer | What it does | Keys it uses |
| --- | --- | --- |
| **Team LLM** (LangGraph + LiteLLM) | The agents' reasoning: plan, messages, code suggestions | Provider keys in `backend/.env` (`OPENROUTER_API_KEY`, `OPENAI_API_KEY`, …) |
| **Execution backend** (this document) | What happens when an agent's approved action touches files or runs a command | None for `local`; `OPENCODE_API_KEY` for `opencode` |

OpenCode is **one optional backend, never the core runtime**. Your team's models are
selected in Settings and called through LiteLLM — an OpenCode login/key does **not**
power the team's reasoning, and a LiteLLM key does **not** authorize OpenCode.

## The two "background servers"

Three processes can be in play; only the first one belongs to this app:

1. **App backend** — `uvicorn app.main:app --port 8000`, started in the background.
   Owns the REST API, the WebSocket event bus, SQLite state and the LangGraph run
   loop. It is always required, whether or not OpenCode is installed.
2. **App frontend** — `npm run dev` (Next.js on :3000). Just the UI.
3. **OpenCode's shared background service** — OpenCode CLI v2 automatically
   discovers or starts one shared server per user account. **Our app does not
   manage it and does not call its HTTP API.** When the app runs an OpenCode
   backend command, it spawns `opencode run "…"`; that CLI connects to the shared
   service, which owns the OpenCode session, config, permissions and tool
   execution. `--standalone` / `--server http://…` are OpenCode CLI options; we
   currently use neither.

So there is no "configure the app to point at my OpenCode server" step. You
install the CLI and pick the `opencode` backend on a project; the CLI takes care
of its own service.

## Do I still need keys in the app if OpenCode is configured?

**Yes — for the team.** LiteLLM calls in `backend/app/llm.py` never go through
OpenCode. Without at least one provider key in `backend/.env`, runs fail with
`All models failed` (plus a notification), even if `opencode` is installed.

**For the `opencode` backend's commands**, either of these is enough:

- You already ran `opencode auth login` (OpenCode stores its own credentials), or
- `OPENCODE_API_KEY=<key>` is set in `backend/.env`. We read it into
  `Settings.opencode_api_key` and inject it as `OPENCODE_API_KEY` /
  `OPENCODE_ZEN_API_KEY` into the `opencode run` subprocess environment.

Important: `.env` is read by pydantic-settings into the app's settings, but
**not exported to child processes automatically** — that explicit injection is
why putting the key in `.env` actually works. Provider keys are never forwarded to
OpenCode.

The same key can additionally authorize **team LLM calls** when a model id starts
with `opencode/` (our alias for OpenCode Zen's OpenAI-compatible endpoint — see
CONFIGURATION.md). That is a separate path from the execution backend: the key is
read by the gateway directly, not injected into a subprocess. OpenCode's free tier
has its own usage limits, so a model can appear in the picker yet still fail
with a 429/503 from Zen — the app surfaces that as a notification.

A second alias, `opencode-cli/<id>`, routes team calls through OpenCode's own
background service instead (LiteLLM custom provider), which uses the CLI's
entitlements. The app reads the service URL/password from
`~/.local/state/opencode/service.json`; it neither spawns nor stops that shared
service. This is the path to the free models listed by `opencode models` —
subject to the same account limits.

Copy `backend/.env.example` → `backend/.env` and fill in only what you use; the
`.env.example` template stays key-free.

## Capability detection

`GET /api/backends` reports what's available on this machine:

```json
[
  {"name": "local", "label": "Local (direct)", "available": true,
   "detail": "Runs in this machine's shell, cwd = workspace",
   "capabilities": ["write_file", "read_file", "delete_file", "run_command"]},
  {"name": "opencode", "label": "OpenCode (session)", "available": true,
   "detail": "found at C:\\node\\...\\opencode.CMD",
   "capabilities": ["write_file", "read_file", "delete_file", "run_command"]}
]
```

Detection is `shutil.which("opencode")` — the CLI must be on `PATH`. It runs when
the endpoint is called, so installing OpenCode later needs no backend restart
(refresh the project-create dialog). **Only `opencode` is recognized.** If you
have Crush, Claude Code, Aider or another agent CLI installed, the app does not
detect or use it automatically — select `local`, or add a backend (see below).

## Tool calling and file operations, side by side

All paths are relative to the project workspace and validated against escaping
(`ExecutionBackend.safe_path`). Approvals are identical in both backends; the
allowlist applies to both.

| Operation | `local` (default) | `opencode` (CLI present) |
| --- | --- | --- |
| `read_file` | Direct Python `Path.read_text()` | **Same local I/O** — no OpenCode call |
| `write_file` | Direct `Path.write_text()` | **Same local I/O** — no OpenCode call |
| `delete_file` | Direct `Path.unlink()` | **Same local I/O** — no OpenCode call |
| `run_command` | `asyncio.create_subprocess_shell` in the workspace cwd; raw shell output | `opencode run "Run this shell command …: <command>"` in the workspace cwd — an **OpenCode agent** executes it with its own tools/session and reports output |

So even with the OpenCode backend, **files are always written by this app**, not
by an OpenCode tool call. Only approved *commands* are delegated to an OpenCode
session (useful when you want the work attributed/logged there and executed by
OpenCode's agent with its own permissions). Both backends share the same
`command_timeout` (120s) and `command_output_cap` (40 000 chars).

### If no OpenCode CLI is installed

- `GET /api/backends` shows `opencode.available = false` with detail
  `opencode CLI not found on PATH`; the UI marks it unavailable at project
  creation.
- File operations still work — they are local in both backends.
- `run_command` on the `opencode` backend returns a **visible error**
  (`opencode CLI not available`) → an error notification in the UI. There is
  deliberately **no silent fallback** to a raw shell: switching execution mode
  changes who runs the command, so the user must choose `local` explicitly.

## Where backends are used

| Call site | Purpose |
| --- | --- |
| `graph.py` propose nodes | read existing file content to build the diff on the `file_write` approval card |
| `graph.py` gate (`execute_action`) | execute approved `write_file` / `delete_file` / `run_command` |
| `main.py` `_resolve_workspace` | ensure the managed workspace exists before a run starts |

The backend is chosen at **project creation** (`backend:{project_id}` setting,
surfaced as `project.backend`); there is no UI control to switch it afterwards.

## Adding a backend (e.g. Crush)

1. Subclass `ExecutionBackend` in `backend/app/execution.py` with the four ops
   (probe the CLI with `shutil.which("crush")`, spawn it as a subprocess and
   forward any auth env var the same way we do for OpenCode).
2. Register it in `BACKENDS`; `detect_backends()` and `GET /api/backends` pick it
   up automatically.
3. Add the label/color to the project-create UI if you want it selectable.
   Approvals, diffs, allowlist and the QA gate work unchanged.
