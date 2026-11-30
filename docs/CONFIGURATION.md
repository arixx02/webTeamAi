# Configuration

Two layers: **`backend/.env`** (process config, read at startup) and **runtime settings**
(stored in SQLite, editable from the UI's Settings panel or `PUT /api/settings`).

## `backend/.env`

Copy `.env.example` → `.env`. Process-level keys:

| Key | Default | Purpose |
| --- | --- | --- |
| `DB_PATH` | `data/app.db` | SQLite location (relative resolves under `backend/`) |
| `WORKSPACE_ROOT` | `<repo>/workspaces` | managed workspace parent dir |
| `HOST` / `PORT` | `127.0.0.1` / `8000` | backend bind |
| `FRONTEND_ORIGIN` | `http://localhost:3000` | CORS origin (plus `http://127.0.0.1:3000`) |
| `DEFAULT_MODEL` | `gpt-4o-mini` | initial default model (runtime key overrides) |
| `LLM_TIMEOUT` | `120` | per-call seconds |
| `LLM_MAX_TOKENS` | `4096` | completion cap |
| `MAX_SUPERVISOR_ITERATIONS` | `12` | supervisor loop bound |
| `FEED_MESSAGE_WINDOW` | `40` | recent messages included in prompts |
| `COMMAND_TIMEOUT` | `120` | command exec seconds |
| `COMMAND_OUTPUT_CAP` | `40000` | chars of output retained |
| `OPENCODE_API_KEY` | *(unset)* | OpenCode CLI (Zen) auth, used only by the `opencode` execution backend — see EXECUTION_BACKENDS.md |

### Provider API keys (LiteLLM)

Read from environment (never hardcoded, never stored in the DB):

```
OPENAI_API_KEY  ANTHROPIC_API_KEY  OPENROUTER_API_KEY  GEMINI_API_KEY
GROQ_API_KEY  TOGETHERAI_API_KEY  MISTRAL_API_KEY  DEEPSEEK_API_KEY
```

Ollama needs no key — use model names like `ollama/llama3.1`.
`GET /api/providers` reports which are configured (Settings → Provider keys).

`OPENCODE_API_KEY` is **not** a LiteLLM provider key: the app forwards it to the
`opencode run` subprocess for the optional execution backend. OpenCode being
authenticated does not replace provider keys — the team's LLM calls still need
one of the keys above.

## Runtime settings (SQLite `settings` table)

| Key | Type | Default | Meaning |
| --- | --- | --- | --- |
| `default_model` | string | env default | primary model for all agents |
| `supervisor_model` | string | *(unset → default_model)* | supervisor override |
| `agent_models` | `{role: model}` | `{}` | per-role model overrides |
| `agent_fallback_chains` | `{role: string[]}` | `{}` | per-role fallback chains (incl. `supervisor`) |
| `agent_fallback_modes` | `{role: auto\|ask\|fail}` | `{}` | per-role fallback modes (incl. `supervisor`) |
| `fallback_mode` | `auto`\|`ask`\|`fail` | `auto` | see FALLBACKS.md |
| `fallback_chain` | `string[]` | `[]` | models tried in order |
| `allowlist` | `{type, pattern}[]` | `[]` | approvals skipped when matched ("Always allow") |
| `backend:{project_id}` | string | `local` | execution backend per project |
| `grants:{project_id}` | `string[]` | `[]` | tools granted to agents for this project |
| `warned:{project_id}` | bool | `false` | linked-folder first-write warning acknowledged |

Update any of them with `PUT /api/settings {"key": …, "value": …}` — the UI's Settings
panel does this per section.

**Recommended free setup**: run `backend/tests/probe_models.py` to see which free
models answer right now, then `backend/tests/configure_free.py` to apply the
probe-verified chain (currently Nemotron Ultra 550B `:free` → super-vl → ernie →
local Ollama `7b` → `1.5b`, `auto` mode). Re-run the probe when OpenRouter's daily
free quota or OpenCode's free tier resets — limits rotate. `backend/tests/
configure_worst.py` swaps in the weakest local chain (`1.5b` primary) when you want
a deliberate low-quality comparison run; re-run `configure_free.py` to restore.

## Frontend env

| Key | Default | Purpose |
| --- | --- | --- |
| `NEXT_PUBLIC_API_URL` | `http://127.0.0.1:8000` | REST base; the WS URL derives from it (`ws://…/ws`) |

## Conventions

- API keys belong **only** in `.env`/environment. `GET /api/settings` intentionally holds
  no secrets; if a key were ever stored it would be stripped (see `main.py`).
- Model names are always LiteLLM identifiers: `provider/model`, e.g.
  `openai/gpt-4o-mini`, `anthropic/claude-sonnet-4.5`, `openrouter/auto`.
  OpenCode Zen models use our `opencode/<id>` alias (e.g. `opencode/big-pickle`);
  the gateway routes it through the OpenAI-compatible Zen endpoint with
  `OPENCODE_API_KEY`. LiteLLM's own `opencode_go/` prefix is **not** used — it
  requires a session header we don't have.
  `opencode-cli/<id>` uses the OpenCode CLI's own local service through a LiteLLM
  custom provider (`app/opencode_local.py`), so the CLI's entitlements apply —
  including free models when the account's free tier allows it. Auth is read from
  `~/.local/state/opencode/service.json`; no config needed.
  `GET /api/models` lists live ids from all catalogs for the Settings picker.
  The picker has a search box that filters by model id or provider name across all
  groups (OpenRouter / OpenCode / OpenCode CLI / Suggested); typing e.g. `sonnet` or
  `openrouter` narrows the list before selecting.
- Changing `.env` requires a backend restart; runtime settings apply immediately.
  `GET /api/settings` reports the effective `default_model` (DB override or the
  `DEFAULT_MODEL` env fallback).
