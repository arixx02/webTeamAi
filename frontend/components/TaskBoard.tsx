// Right-panel task board with click-to-cycle statuses.
"use client";

import { api } from "@/lib/api";
import type { Task } from "@/lib/types";
import { metaFor } from "@/lib/agents";
import { cx } from "./ui";

const COLUMNS: { key: Task["status"]; label: string; color: string }[] = [
  { key: "todo", label: "To do", color: "#94a3b8" },
  { key: "in_progress", label: "In progress", color: "#60a5fa" },
  { key: "done", label: "Done", color: "#34d399" },
];

const NEXT: Record<Task["status"], Task["status"]> = {
  todo: "in_progress",
  in_progress: "done",
  done: "todo",
};

export function TaskBoard({ tasks, onChange }: { tasks: Task[]; onChange: () => void }) {
  const cycle = async (t: Task) => {
    try {
      await api.put(`/api/tasks/${t.id}/status`, { status: NEXT[t.status] });
      onChange();
    } catch (err) {
      console.error(err);
    }
  };

  if (tasks.length === 0) {
    return (
      <p className="px-4 py-6 text-center text-xs text-slate-600">
        Tasks appear here when the team breaks the plan down.
      </p>
    );
  }

  return (
    <div className="space-y-4 p-3">
      {COLUMNS.map((col) => {
        const items = tasks.filter((t) => t.status === col.key);
        return (
          <div key={col.key}>
            <div className="mb-2 flex items-center gap-2 text-[11px] font-bold uppercase tracking-wider" style={{ color: col.color }}>
              <span className="h-1.5 w-1.5 rounded-full" style={{ background: col.color }} />
              {col.label}
              <span className="text-slate-600">{items.length}</span>
            </div>
            {items.length === 0 ? (
              <div className="rounded-lg border border-dashed border-slate-800 px-3 py-2 text-[11px] text-slate-700">
                Empty
              </div>
            ) : (
              <ul className="space-y-1.5">
                {items.map((t) => {
                  const who = t.assignee ? metaFor(t.assignee) : null;
                  return (
                    <li key={t.id}>
                      <button
                        onClick={() => cycle(t)}
                        title="Click to advance status"
                        className={cx(
                          "w-full rounded-lg border border-slate-800 bg-slate-950/50 px-3 py-2 text-left transition hover:border-slate-700",
                          t.status === "done" && "opacity-60",
                        )}
                      >
                        <div
                          className={cx(
                            "text-xs leading-snug text-slate-300",
                            t.status === "done" && "line-through text-slate-500",
                          )}
                        >
                          {t.title}
                        </div>
                        {who && (
                          <div className="mt-1 text-[10px]" style={{ color: who.color }}>
                            {who.short} · {who.label}
                          </div>
                        )}
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>
        );
      })}
    </div>
  );
}
