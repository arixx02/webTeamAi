# API

Base URL: `http://127.0.0.1:8000` (CORS allows `http://localhost:3000`).
All bodies are JSON. Errors: `{"detail": "…"}` with 4xx/5xx.

## REST

### Projects

| Method | Path | Body | Returns |
| --- | --- | --- | --- |
| GET | `/api/projects` | — | projects + `run_count`, `latest_status` |
| POST | `/api/projects` | `{name, workspace_mode: "managed"\|"linked", workspace_path?, backend}` | `201` project |
| GET | `/api/projects/{pid}` | — | project + `runs[]` + `backend` |
| DELETE | `/api/projects/{pid}?delete_workspace=bool` | — | `{deleted, workspace_removed}`; `409` while a run is active |
| POST | `/api/projects/{pid}/open-folder` | — | `{opened}` — reveals the workspace in the OS file manager |

- `linked` requires an existing `workspace_path` (400 otherwise); managed workspaces are
  created under `workspaces/{slug}-{pid}/` (readable name derived from the project name,
  e.g. `ana-portfolio-f735ccf2f58a`). Legacy id-only folders are renamed by
  `backend/tests/_migrate_ws_names.py`.
- Deleting a project cascades runs/messages/approvals/tasks and its settings keys.
  Workspace files are **kept** unless `delete_workspace=true` — and even then only a
  direct child of `workspaces/` is ever removed (linked folders are never touched).
- `backend` choice is stored as `backend:{pid}` (see CONFIGURATION).

### Runs

| Method | Path | Body | Notes |
| --- | --- | --- | --- |
| POST | `/api/projects/{pid}/runs` | `{goal}` | `201`; `409` if the project already has a `running`/`awaiting_approval` run |
| GET | `/api/runs/{rid}` | — | `{run, messages[], approvals[], tasks[]}` |
| POST | `/api/runs/{rid}/messages` | `{content}` | user follow-up; `409` if run is `error` |
| POST | `/api/runs/{rid}/cancel` | — | stops the run (`error` + "cancelled by user") |

Run status: `running → awaiting_approval → completed | error`.

### Approvals

| Method | Path | Body | Notes |
| --- | --- | --- | --- |
| GET | `/api/approvals?run_id=&status=` | — | filterable list |
| POST | `/api/approvals/{aid}/decide` | `{action, answer?, model?, reason?, feedback?}` | `409` if already decided |

`action`: `approve` · `reject` · `approve_always` · `answer` · `use_model` · `retry` · `abort`.

The decision is recorded **immediately** (instant UI), then the graph resumes when the
whole approval batch is decided: `{"ok": true, "resumed": true|false}`.

### Tasks

| Method | Path | Body |
| --- | --- | --- |
| GET | `/api/runs/{rid}/tasks` | — |
| POST | `/api/tasks/{tid}/status` | `?status=todo\|in_progress\|done` (as body: `{status}`) |

### Notifications

| Method | Path | Body |
| --- | --- | --- |
| GET | `/api/notifications?unread=` | — newest first |
| POST | `/api/notifications/read` | `[ids]` optional; empty body = all |

### Settings

| Method | Path | Body |
| --- | --- | --- |
| GET | `/api/settings` | — all key/value pairs, plus the effective `default_model` (env fallback) |
| PUT | `/api/settings` | `{key, value}` publishes `settings_changed` |

### Meta

| Method | Path | Returns |
| --- | --- | --- |
| GET | `/api/health` | `{ok, ws}` |
| GET | `/api/backends` | detected execution backends + capabilities |
| GET | `/api/providers` | `[{provider, env, configured}]` for 9 provider env keys (incl. OpenCode) |
| GET | `/api/models` | `{models: [{provider, model}], warnings: []}` — live model ids from OpenRouter (public), OpenCode Zen (key required) and OpenCode CLI (local service) + static hints; cached 10 min |
| GET | `/api/agents` | `[{role, prompt}]` role config |

## WebSocket — `ws://127.0.0.1:8000/ws`

Single stream of `{type, data}` events. The frontend keeps **one** socket with
exponential-backoff reconnect (`lib/bus.ts`).

| type | data | meaning |
| --- | --- | --- |
| `hello` | `{ok}` | connection accepted |
| `message` | message row + `color` | new feed entry (agent/user/system) |
| `run_status` | `{run_id, status, error?}` | run lifecycle change |
| `node` | `{run_id, node}` | graph node became active (drives the graph highlight) |
| `approval_requested` | `{run_id, approval_id, batch}` | new interrupt batch paused the run |
| `approval_updated` | `{approval}` | a decision was recorded |
| `approval_resolved` | `{run_id}` | fallback approval decided |
| `tasks_changed` | `{run_id}` | tasks added/updated — refetch |
| `settings_changed` | `{key}` | a settings key changed |
| `notification` | notification row | error/warning/info/success toast source |

**Contract:** events are hints; SQLite is the source of truth. Consumers refetch on
`*_changed`/`approval_*` events and append `message` events with id-dedup.
