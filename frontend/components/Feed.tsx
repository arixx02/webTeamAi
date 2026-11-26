// Live conversation feed: agent bubbles, plans, tool results, errors.
"use client";

import { useEffect, useRef } from "react";
import type { Message } from "@/lib/types";
import { metaFor } from "@/lib/agents";
import { Avatar, cx, timeShort } from "./ui";

function Content({ msg }: { msg: Message }) {
  if (msg.kind === "tool_result") {
    const ok = msg.meta?.ok !== false;
    return (
      <pre
        className={cx(
          "mt-1.5 overflow-x-auto whitespace-pre-wrap break-words rounded-lg border p-2.5 font-mono text-[11.5px] leading-relaxed",
          ok
            ? "border-emerald-800/60 bg-emerald-950/30 text-emerald-200"
            : "border-rose-800/60 bg-rose-950/30 text-rose-200",
        )}
      >
        {msg.content.length > 4000 ? msg.content.slice(0, 4000) + "\n… (truncated)" : msg.content}
      </pre>
    );
  }
  if (msg.kind === "plan") {
    return (
      <div className="mt-1.5 rounded-lg border border-violet-800/60 bg-violet-950/20 p-3">
        <div className="mb-1.5 text-[10px] font-bold uppercase tracking-wider text-violet-400">
          Plan
        </div>
        <div className="whitespace-pre-wrap break-words text-sm leading-relaxed text-slate-200">
          {msg.content}
        </div>
      </div>
    );
  }
  if (msg.kind === "error") {
    return (
      <div className="mt-1.5 whitespace-pre-wrap break-words rounded-lg border border-rose-800/60 bg-rose-950/30 p-2.5 text-sm text-rose-200">
        {msg.content}
      </div>
    );
  }
  return (
    <p className="mt-1 whitespace-pre-wrap break-words text-sm leading-relaxed text-slate-300">
      {msg.content}
    </p>
  );
}

export function Feed({ messages, caption }: { messages: Message[]; caption?: string | null }) {
  const endRef = useRef<HTMLDivElement>(null);
  const count = messages.length;

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [count]);

  if (messages.length === 0) {
    return (
      <div className="flex h-full flex-col items-center justify-center gap-2 px-8 text-center">
        <div className="text-4xl">🛰️</div>
        <p className="text-sm font-medium text-slate-300">No activity yet</p>
        <p className="max-w-sm text-xs leading-relaxed text-slate-500">
          Describe your goal below. The supervisor will plan the work, dispatch it across the
          team, and pause for your approval before anything important happens.
        </p>
      </div>
    );
  }

  return (
    <div className="h-full overflow-y-auto px-4 py-4">
      {messages.map((m) => {
        const meta = metaFor(m.agent);
        const color = m.color ?? meta.color;
        const isUser = m.agent === "user";
        return (
          <div key={m.id} className={cx("mb-4 flex gap-3", isUser && "flex-row-reverse")}>
            <Avatar short={meta.short} color={color} />
            <div className={cx("min-w-0 max-w-[85%]", isUser && "text-right")}>
              <div className="flex items-baseline gap-2 text-xs" style={{ justifyContent: isUser ? "flex-end" : "flex-start" }}>
                <span className="font-semibold" style={{ color }}>
                  {meta.label}
                </span>
                <span className="text-slate-600">{timeShort(m.created_at)}</span>
              </div>
              <div
                className={cx(
                  "mt-1 rounded-xl border border-slate-800 bg-slate-900/80 px-3 py-2 text-left",
                  isUser && "border-indigo-900/60 bg-indigo-950/30",
                )}
              >
                <Content msg={m} />
              </div>
            </div>
          </div>
        );
      })}
      {caption && (
        <div className="flex items-center gap-2 pl-10 text-xs text-slate-500">
          <span className="inline-flex gap-1">
            <i className="h-1.5 w-1.5 animate-bounce rounded-full bg-slate-600 [animation-delay:0ms]" />
            <i className="h-1.5 w-1.5 animate-bounce rounded-full bg-slate-600 [animation-delay:150ms]" />
            <i className="h-1.5 w-1.5 animate-bounce rounded-full bg-slate-600 [animation-delay:300ms]" />
          </span>
          {caption}
        </div>
      )}
      <div ref={endRef} />
    </div>
  );
}
