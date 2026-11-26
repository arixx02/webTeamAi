// Left sidebar: run history + new run composer.
"use client";

import { useState } from "react";
import type { Run } from "@/lib/types";
import { Btn, StatusDot, cx, timeAgo } from "./ui";

export function RunSidebar({
  runs,
  activeRunId,
  onSelect,
  onStart,
  starting,
}: {
  runs: Run[];
  activeRunId: string | null;
  onSelect: (id: string) => void;
  onStart: (goal: string) => void;
  starting: boolean;
}) {
  const [goal, setGoal] = useState("");
  const runActive = runs.some((r) => r.status === "running" || r.status === "awaiting_approval");

  return (
    <div className="flex h-full flex-col">
      <div className="border-b border-slate-800 p-3">
        <div className="mb-2 text-[11px] font-bold uppercase tracking-wider text-slate-500">
          New run
        </div>
        <textarea
          value={goal}
          onChange={(e) => setGoal(e.target.value)}
          rows={3}
          placeholder={
            runActive
              ? "A run is already active for this project…"
              : "What should the team build? e.g. “Add a REST endpoint for todos with tests”"
          }
          disabled={runActive || starting}
          className="w-full resize-none rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-200 placeholder:text-slate-600 focus:border-indigo-500 focus:outline-none disabled:opacity-50"
        />
        <Btn
          className="mt-2 w-full"
          disabled={runActive || starting || !goal.trim()}
          onClick={() => {
            onStart(goal.trim());
            setGoal("");
          }}
        >
          {starting ? "Starting…" : "▶ Start run"}
        </Btn>
        {runActive && (
          <p className="mt-1.5 text-[10.5px] leading-snug text-slate-600">
            One run at a time per project — wait for it to finish or stop it first.
          </p>
        )}
      </div>

      <div className="flex items-center justify-between px-3 pb-1.5 pt-3">
        <span className="text-[11px] font-bold uppercase tracking-wider text-slate-500">
          Runs
        </span>
        <span className="text-[11px] text-slate-600">{runs.length}</span>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto px-2 pb-3">
        {runs.length === 0 ? (
          <p className="px-2 py-4 text-xs text-slate-600">No runs yet.</p>
        ) : (
          <ul className="space-y-1">
            {runs.map((r) => (
              <li key={r.id}>
                <button
                  onClick={() => onSelect(r.id)}
                  className={cx(
                    "w-full rounded-lg border px-2.5 py-2 text-left transition",
                    r.id === activeRunId
                      ? "border-indigo-600/70 bg-indigo-500/10"
                      : "border-transparent hover:border-slate-800 hover:bg-slate-900",
                  )}
                >
                  <div className="line-clamp-2 text-xs leading-snug text-slate-300">{r.goal}</div>
                  <div className="mt-1.5 flex items-center justify-between">
                    <StatusDot status={r.status} />
                    <span className="text-[10px] text-slate-600">{timeAgo(r.created_at)}</span>
                  </div>
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
