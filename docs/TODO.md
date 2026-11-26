# Future work (proposed, not implemented)

Two features are deliberately parked here. Each has enough design detail to pick up
in a future phase without re-deriving the decisions. Nothing below is wired into the
current app — do not treat it as existing behavior.

---

## 1. Image assets: upload, storage and visual inspection

**Motivation.** Today the workspace is text-only. A user can copy photos into
`workspaces/<project-id>/` and describe their paths in the goal, and the dev agent
will write `<img src="assets/photo.jpg">` — but there is no upload UI, no binary-safe
file operation, and the agent cannot actually *see* the image. `read_file` calls
`Path.read_text(encoding="utf-8", errors="replace")`, which turns a JPEG into garbage.

**Goal.** Let the user upload images from the UI, have them available to the generated
site, and let vision-capable models inspect them when layout depends on content
(aspect ratio, subject, colors).

### Proposed design

1. **Binary-safe backend ops** — either extend `ExecutionBackend` with
   `write_binary/read_binary` (base64 on the wire) or add a dedicated `upload_asset`
   operation with MIME detection, a size cap (e.g. 10 MB) and the existing
   `safe_path()` containment check. Keep text `write_file` unchanged.
2. **API** — `POST /api/projects/{pid}/assets` (multipart), stores under
   `workspace/assets/`, returns the relative path. `GET /api/projects/{pid}/assets`
   lists them for the composer/picker. Uploads are user-supplied: record them as an
   approved `file_write` row or as a distinct `asset_upload` event — decide whether
   the approval inbox should gate uploads (proposed: no gate, but publish a
   notification, since the user already chose the file).
3. **UI** — dropzone / attachment button in the project workspace and composer;
   thumbnails in the feed; an asset picker that inserts `assets/<name>` into the
   prompt text.
4. **Multimodal prompt path** — `llm.complete()` gains an optional `images: list[str]`
   argument. Build LiteLLM message parts as `{"type": "image_url", "image_url":
   {"url": "data:<mime>;base64,…"}}`. LiteLLM translates to each provider's format.
   For non-vision models, send only filename + dimensions instead of image bytes —
   never fail the whole run because a model lacks vision.
5. **Prompt integration** — designer/dev system prompts mention the available assets
   by relative path; if a model supports vision, include the attached images in the
   propose call for that role. QA can then verify that referenced paths exist.
6. **Events & state** — new `asset_uploaded` WS event; asset metadata (path, MIME,
   dimensions) stored per project so prompts do not need to re-read binaries.

### Acceptance criteria

- Upload 3 JPEGs → they land in the workspace and render from `index.html`.
- Vision-capable model describes/uses one when asked; non-vision model succeeds with
  path metadata only.
- Path traversal and oversized uploads are rejected with a notification.
- Restart-safe: assets survive backend restart (files on disk + metadata in SQLite).

**Effort:** medium. **Depends on:** binary-safe execution ops, frontend upload UI.

---

## 2. Private 1:1 agent chats + scoped context (mini-RAG)

**Motivation.** Every role prompt currently includes the same recent team feed window
(`feed_message_window`, default 40). On a long project that means: context bloat,
every agent sees everything, and a user who wants to talk to *just QA* has to post in
the shared channel, polluting everyone's context. Goal: direct conversations per agent
and retrieval of only relevant history, so large projects stay cheap and focused.

**Goal.** A per-agent chat panel (one thread per role) whose messages are visible only
to that agent, plus a retrieval layer that injects relevant older context instead of
the full transcript. The team channel stays clean; approvals and gates are unchanged.

### Phase A — private DM threads

1. **Storage** — new table `dm_messages(id, project_id, run_id|null, role, sender,
   content, kind, created_at)`, separate from `messages`. Scope decision: store per
   **project** so the thread survives runs; display it filtered by run when relevant.
2. **API** — `GET/POST /api/projects/{pid}/agents/{role}/messages` (and optional
   `/runs/{rid}/agents/{role}/messages`). Sending a DM must not add a row to the shared
   team feed.
3. **Graph injection** — two options, pick at implementation time:
   - *Simpler*: new state field `dm_pending: dict[role, list[str]]`; the propose node for
     that role merges its pending DMs into `_user_context(state, role)` and clears them.
   - *More explicit*: a `dm_{role}` node that routes straight to `{role}_propose` and
     returns to the supervisor afterwards, so the DM can trigger work without a new run.
   Whichever is chosen, **DM context must never leak into other roles' prompts** (test it).
4. **Active vs idle run** — if a run is `running`/`awaiting_approval`, queue the DM into
   it; otherwise start a lightweight "consult" run with a goal scoped to that role.
5. **Frontend** — per-agent chat slide-over/panel: avatar + role color, its own message
   list and composer, unread badge. Team feed, graph and approvals remain untouched.
6. **Events** — `dm_message` event on the singleton WS bus; subscribe by `{project_id,
   role}`. Reuse existing notification infrastructure for errors/fallbacks.
7. **Approvals** — a DM that causes actions still goes through the normal
   `propose → gate → interrupt` path. No approval bypass.

### Phase B — scoped memory / mini-RAG

1. **Index** — SQLite FTS5 (`fts5` ships with Python's sqlite3) over team messages,
   DM messages, task titles and file summaries, keyed by `project_id` and `role_scope`
   (`team` or the role name). No external vector DB needed for a first version.
2. **Retrieval** — at prompt build time: recent feed window (recency) **plus** top-k
   FTS matches for the current goal/role (relevance), rendered as a "Relevant memory"
   section. DMs are retrievable only by their own role.
3. **Compaction** — periodically summarize older messages into a `project_summaries`
   row; agents receive summary + recent window instead of thousands of lines.
4. **Transparency** — a Settings/debug toggle that shows which memory snippets were
   injected into each prompt; users can delete a project's index.
5. **Cost controls** — use existing per-role `agent_models` overrides so background
   DMs can run on a cheaper model; make retrieval top-k configurable.

### Acceptance criteria

- Send a DM to QA; dev's next prompt contains none of its text.
- A 500-message project still produces prompts under a configured token budget.
- Older relevant decision (e.g. "QA rejected X on Tuesday") is retrieved when needed.
- Runs remain resumable after restart; DM rows and index survive restart.
- No DM path can execute a file write or command without an approval row.

**Effort:** A — medium; B — large. **Order:** A first, B only if prompt size is
actually a problem in practice (measure before building retrieval).

---

## Explicitly out of scope for now

- Connecting to a running OpenCode HTTP server as the primary runtime (OpenCode stays
  a pluggable execution backend only — see EXECUTION_BACKENDS.md).
- Changing the supervisor pattern or removing approval interrupts.
- Storing API keys anywhere except `.env`/environment.
