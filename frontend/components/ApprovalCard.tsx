// Approval card: renders the right controls per approval type.
"use client";

import { useState } from "react";
import type { Approval, Decision } from "@/lib/types";
import { diffStats, lineDiff } from "@/lib/diff";
import { Btn, cx, timeAgo } from "./ui";

const TYPE_META: Record<string, { label: string; icon: string; color: string }> = {
  plan: { label: "Plan", icon: "📋", color: "#a78bfa" },
  file_write: { label: "File write", icon: "✏️", color: "#60a5fa" },
  file_delete: { label: "File delete", icon: "🗑️", color: "#fb7185" },
  command: { label: "Command", icon: "⌘", color: "#fbbf24" },
  question: { label: "Question", icon: "❓", color: "#38bdf8" },
  tool_grant: { label: "Tool grant", icon: "🔑", color: "#f472b6" },
  scope: { label: "Scope change", icon: "🧭", color: "#fb923c" },
  fallback: { label: "Model fallback", icon: "⚡", color: "#fbbf24" },
};

function DiffView({ existing, next }: { existing: string | null; next: string }) {
  const lines = existing != null ? lineDiff(existing, next) : next.split("\n").map((line) => ({ type: "add" as const, line }));
  const { added, removed } = diffStats(lines);
  const shown = lines.slice(0, 500);
  return (
    <div className="mt-2 overflow-hidden rounded-lg border border-slate-800">
      <div className="flex items-center justify-between border-b border-slate-800 bg-slate-950/60 px-2.5 py-1.5 text-[11px]">
        <span className="text-slate-400">
          {existing != null ? "Modified file" : "New file"}
        </span>
        <span className="font-mono">
          <span className="text-emerald-400">+{added}</span>{" "}
          <span className="text-rose-400">−{removed}</span>
        </span>
      </div>
      <div className="max-h-72 overflow-auto bg-slate-950/40 py-1 font-mono text-[11.5px] leading-[1.55]">
        {shown.map((l, i) => (
          <div
            key={i}
            className={cx(
              "whitespace-pre px-2.5",
              l.type === "add" && "bg-emerald-500/10 text-emerald-300",
              l.type === "del" && "bg-rose-500/10 text-rose-300",
              l.type === "ctx" && "text-slate-500",
            )}
          >
            {l.type === "add" ? "+ " : l.type === "del" ? "− " : "  "}
            {l.line || " "}
          </div>
        ))}
        {lines.length > shown.length && (
          <div className="px-2.5 pt-1 text-slate-600">… {lines.length - shown.length} more lines</div>
        )}
      </div>
    </div>
  );
}

export function ApprovalCard({
  approval,
  onDecide,
  busy,
}: {
  approval: Approval;
  onDecide: (id: string, decision: Decision) => Promise<void>;
  busy: boolean;
}) {
  const meta = TYPE_META[approval.type] ?? { label: approval.type, icon: "•", color: "#94a3b8" };
  const p = approval.payload ?? {};
  const [note, setNote] = useState("");
  const [answer, setAnswer] = useState("");
  const [model, setModel] = useState<string>(p.candidates?.[0] ?? "");
  const [showReject, setShowReject] = useState(false);

  const pending = approval.status === "pending";
  const decide = (d: Decision) => onDecide(approval.id, d);

  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900/80 p-3.5 shadow-lg shadow-black/20">
      {/* header */}
      <div className="flex items-center gap-2">
        <span
          className="flex h-7 w-7 items-center justify-center rounded-lg text-sm"
          style={{ background: `${meta.color}22`, color: meta.color }}
        >
          {meta.icon}
        </span>
        <span className="text-xs font-bold uppercase tracking-wider" style={{ color: meta.color }}>
          {meta.label}
        </span>
        <span className="ml-auto text-[11px] text-slate-500">{timeAgo(approval.created_at)}</span>
      </div>

      {/* linked-folder warning */}
      {p.linked_warning && (
        <div className="mt-2.5 rounded-lg border border-amber-700/70 bg-amber-950/40 px-3 py-2 text-xs leading-relaxed text-amber-200">
          ⚠️ <strong>This workspace is a folder you linked</strong> — not a managed directory.
          Approving writes into your own folder at{" "}
          <code className="font-mono text-amber-100">{p.path ?? ""}</code> or runs commands there.
        </div>
      )}

      {/* body per type */}
      <div className="mt-2.5">
        {approval.type === "plan" && (
          <div className="max-h-80 overflow-y-auto whitespace-pre-wrap break-words rounded-lg border border-slate-800 bg-slate-950/50 p-3 text-sm leading-relaxed text-slate-200">
            {approval.summary}
          </div>
        )}

        {(approval.type === "file_write" || approval.type === "file_delete") && (
          <>
            <div className="font-mono text-xs text-slate-300">
              <span className="text-slate-500">path: </span>
              {p.path}
            </div>
            {approval.type === "file_write" ? (
              <DiffView existing={p.existing ?? null} next={p.content ?? ""} />
            ) : (
              <div className="mt-2 rounded-lg border border-rose-800/60 bg-rose-950/30 px-3 py-2 text-xs text-rose-200">
                This will permanently delete the file.
              </div>
            )}
          </>
        )}

        {approval.type === "command" && (
          <div className="overflow-x-auto rounded-lg border border-amber-800/60 bg-slate-950/60 p-3">
            <div className="font-mono text-[12.5px] text-amber-200">
              <span className="text-slate-600">$ </span>
              {p.command}
            </div>
            {p.cwd && (
              <div className="mt-1.5 font-mono text-[10.5px] text-slate-500">cwd: {p.cwd}</div>
            )}
          </div>
        )}

        {approval.type === "question" && (
          <div>
            <p className="text-sm text-slate-200">{p.question}</p>
            {Array.isArray(p.options) && p.options.length > 0 && (
              <div className="mt-2.5 flex flex-wrap gap-2">
                {p.options.map((opt: string) => (
                  <Btn
                    key={opt}
                    variant="ghost"
                    disabled={!pending || busy}
                    onClick={() => decide({ action: "answer", answer: opt })}
                    className="border border-slate-700"
                  >
                    {opt}
                  </Btn>
                ))}
              </div>
            )}
            <div className="mt-2.5 flex gap-2">
              <input
                value={answer}
                onChange={(e) => setAnswer(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && answer.trim() && pending && !busy)
                    decide({ action: "answer", answer: answer.trim() });
                }}
                placeholder="Type your answer…"
                disabled={!pending}
                className="min-w-0 flex-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-sm text-slate-200 placeholder:text-slate-600 focus:border-indigo-500 focus:outline-none disabled:opacity-50"
              />
              <Btn
                disabled={!pending || busy || !answer.trim()}
                onClick={() => decide({ action: "answer", answer: answer.trim() })}
              >
                Answer
              </Btn>
            </div>
          </div>
        )}

        {approval.type === "tool_grant" && (
          <div className="rounded-lg border border-slate-800 bg-slate-950/50 p-3 text-sm">
            <div className="font-mono text-sm text-pink-300">{p.tool}</div>
            {p.reason && <p className="mt-1 text-xs text-slate-400">{p.reason}</p>}
          </div>
        )}

        {approval.type === "scope" && (
          <div className="rounded-lg border border-slate-800 bg-slate-950/50 p-3 text-sm">
            <p className="text-slate-200">{p.what}</p>
            {p.why && <p className="mt-1 text-xs text-slate-400">{p.why}</p>}
          </div>
        )}

        {approval.type === "fallback" && (
          <div className="space-y-2.5">
            <div className="rounded-lg border border-rose-800/60 bg-rose-950/30 p-3 text-xs">
              <div className="font-mono text-rose-300">{p.failed_model}</div>
              <div className="mt-1 break-words text-rose-200/80">{p.error}</div>
            </div>
            <div className="text-xs font-medium text-slate-400">Choose a model to continue with:</div>
            <div className="space-y-1.5">
              {(p.candidates ?? []).map((c: string) => (
                <label
                  key={c}
                  className={cx(
                    "flex cursor-pointer items-center gap-2.5 rounded-lg border px-3 py-2 text-sm transition",
                    model === c
                      ? "border-indigo-500 bg-indigo-500/10 text-slate-100"
                      : "border-slate-800 bg-slate-950/40 text-slate-400 hover:border-slate-700",
                  )}
                >
                  <input
                    type="radio"
                    name={`fb-${approval.id}`}
                    checked={model === c}
                    onChange={() => setModel(c)}
                    disabled={!pending}
                    className="accent-indigo-500"
                  />
                  <span className="font-mono text-xs">{c}</span>
                </label>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* actions */}
      {pending && (
        <div className="mt-3 space-y-2">
          {approval.type === "fallback" ? (
            <div className="flex flex-wrap gap-2">
              <Btn
                disabled={busy || !model}
                onClick={() => decide({ action: "use_model", model })}
              >
                Use this model
              </Btn>
              <Btn variant="ghost" disabled={busy} onClick={() => decide({ action: "retry" })}>
                Retry same model
              </Btn>
              <Btn variant="danger" disabled={busy} onClick={() => decide({ action: "abort" })}>
                Stop run
              </Btn>
            </div>
          ) : approval.type === "question" ? null : (
            <div className="flex flex-wrap items-center gap-2">
              <Btn
                variant="success"
                disabled={busy}
                onClick={() =>
                  decide({
                    action: "approve",
                    ...(approval.type === "plan" ? { feedback: note } : {}),
                  })
                }
              >
                ✓ Approve
              </Btn>
              {(approval.type === "file_write" || approval.type === "command") && (
                <Btn
                  variant="ghost"
                  disabled={busy}
                  title="Add to the project allowlist so this always runs"
                  onClick={() => decide({ action: "approve_always" })}
                >
                  Always allow
                </Btn>
              )}
              <Btn variant="danger" disabled={busy} onClick={() => setShowReject((v) => !v)}>
                ✕ Reject
              </Btn>
            </div>
          )}

          {(showReject || approval.type === "plan") && approval.type !== "fallback" && approval.type !== "question" && (
            <div>
              <textarea
                value={note}
                onChange={(e) => setNote(e.target.value)}
                rows={2}
                placeholder={
                  approval.type === "plan"
                    ? "Feedback for the team (optional — sent back to the Tech Lead)…"
                    : "Reason (optional)…"
                }
                className="w-full resize-none rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-200 placeholder:text-slate-600 focus:border-indigo-500 focus:outline-none"
              />
              {approval.type !== "plan" && showReject && (
                <Btn
                  variant="danger"
                  disabled={busy}
                  className="mt-1.5"
                  onClick={() => decide({ action: "reject", reason: note })}
                >
                  Confirm reject
                </Btn>
              )}
              {approval.type === "plan" && (
                <div className="mt-1.5 flex gap-2">
                  <Btn
                    variant="ghost"
                    disabled={busy}
                    onClick={() => decide({ action: "reject", feedback: note })}
                  >
                    Reject with feedback
                  </Btn>
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {!pending && (
        <div className="mt-3 border-t border-slate-800 pt-2.5 text-[11px] text-slate-500">
          {approval.status === "approved" ? (
            <span className="text-emerald-500">✓ Approved</span>
          ) : approval.status === "rejected" ? (
            <span className="text-rose-500">✕ Rejected</span>
          ) : (
            <span>Expired</span>
          )}
          {approval.decision?.reason && <span> — {approval.decision.reason}</span>}
          {approval.decision?.feedback && <span> — {approval.decision.feedback}</span>}
          {approval.decision?.answer && <span> — {approval.decision.answer}</span>}
          {approval.decision?.model && <span> — {approval.decision.model}</span>}
        </div>
      )}
    </div>
  );
}
