# Approvals

Every important action passes through an **approval gate** implemented with LangGraph's
`interrupt()`. Nothing sensitive executes before you decide.

## Approval types

| Type | Triggered by | Card shows | Actions |
| --- | --- | --- | --- |
| `plan` | Tech Lead's plan | full plan text | Approve · Reject with feedback (feedback returns to the proposer) |
| `file_write` | proposed file creation/edit | **line diff** (existing vs new) + linked-folder warning | Approve · Always allow · Reject |
| `file_delete` | proposed file deletion | path + red warning | Approve · Reject |
| `command` | proposed shell command | `$ command` block + cwd | Approve · Always allow · Reject |
| `question` | agent needs user input | question + option buttons + free text | Answer (options or typed) |
| `tool_grant` | agent requests a tool/permission | tool name + reason | Approve · Reject |
| `scope` | work deviates from agreed scope | what + why | Approve · Reject |
| `fallback` | model error under `ask` mode | failed model + error + candidate models | Use model · Retry same · Stop run |

## Flow

```
propose node                          gate node                     API
────────────                          ─────────                     ───
create approval rows (batch B)
post messages
node completes ──────────────▶  interrupt() FIRST
                                      │  (run pauses, status=awaiting_approval)
                                      │                          POST /api/approvals/{id}/decide
                                      │                          · row updated immediately  → UI instant
                                      │                          · graph.maybe_resume()
                                      ▼
                                Command(resume={id: decision})
                                gate executes approved actions
```

### Invariants (do not regress)

1. **Interrupt first, side effects after.** The gate calls `interrupt()` before doing
   anything, so resume re-executes the gate safely and **never re-calls the LLM**
   (the propose node already committed its output to state).
2. **Resume value is the source of truth.** The API records your decision for instant UI
   feedback, then resumes the graph with it. The gate therefore reads decisions from the
   resume payload **regardless of the row's current status** (it may already say
   `approved`) — it must never skip rows whose status is no longer `pending`.
3. **Batched resume.** All approvals created for one interrupt share a `batch` id.
   `maybe_resume` resumes only when the **latest** batch is fully decided, the run status
   is `awaiting_approval`, and only **after** the run is released from `_active`
   (otherwise decisions made while the graph was still running are lost).
4. **Fallback approvals** are created *before* their interrupt (the model error happens
   inside a propose node). If you decide one before the gate even pauses, `maybe_resume`
   bails (status not yet `awaiting_approval`) and the post-pause `maybe_resume` picks it up.

## Allowlist ("Always allow")

Approving with **Always allow** appends a rule to the `allowlist` settings key
(`{type, pattern}` — `file_write` with the path, `run_command` with the command). Matching
proposed actions then skip the gate entirely. Manage rules in **Settings → Allowlist**.

## Linked-folder warning

If a project's workspace is a **user-linked folder**, the first write/delete approval
carries a `linked_warning` banner (extra confirmation that you are writing outside a
managed directory). Acknowledging it sets `warned:{project_id}`, so only the first
write shows the banner. See `graph.py` (`linked_warning`) and `ApprovalCard.tsx`.

## Questions

`question` approvals pause the run for input: click an option button or type an answer.
The answer is delivered as the resume value and continues the run.

## Restart safety

Approval state and graph state are both in SQLite (approvals table + LangGraph
checkpointer). After a backend restart, decided-but-unresumed batches resume as soon as
the remaining decisions land — no run is lost.
