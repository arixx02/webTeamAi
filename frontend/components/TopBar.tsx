// App top bar: branding + live notifications bell.
"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { api } from "@/lib/api";
import { subscribe } from "@/lib/bus";
import type { Notification } from "@/lib/types";
import { cx, timeAgo } from "./ui";

const LEVEL_COLOR: Record<string, string> = {
  error: "#fb7185",
  warning: "#fbbf24",
  info: "#60a5fa",
  success: "#34d399",
};

export function TopBar({
  title,
  subtitle,
  actions,
}: {
  title?: React.ReactNode;
  subtitle?: React.ReactNode;
  actions?: React.ReactNode;
}) {
  const [items, setItems] = useState<Notification[]>([]);
  const [open, setOpen] = useState(false);
  const unread = items.filter((n) => !n.read).length;
  const seen = useRef(new Set<number>());

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const list = await api.get<Notification[]>("/api/notifications");
        if (!cancelled) setItems(list);
      } catch {
        // notifications are non-critical; ignore
      }
    })();
    const unsubscribe = subscribe((e) => {
      if (e.type === "notification" && e.data) {
        setItems((prev) => {
          if (seen.current.has(e.data.id)) return prev;
          seen.current.add(e.data.id);
          return [e.data, ...prev];
        });
      }
    });
    return () => {
      cancelled = true;
      unsubscribe();
    };
  }, []);

  const markAllRead = async () => {
    try {
      await api.post("/api/notifications/read");
      setItems((prev) => prev.map((n) => ({ ...n, read: 1 })));
    } catch {
      // ignore
    }
  };

  return (
    <header className="flex h-14 shrink-0 items-center gap-4 border-b border-slate-800 bg-slate-950/80 px-4 backdrop-blur">
      <Link href="/" className="flex items-center gap-2.5">
        <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-gradient-to-br from-indigo-500 to-violet-600 text-sm font-black text-white">
          ◈
        </span>
        <span className="text-sm font-semibold tracking-tight text-slate-100">Agent Team</span>
      </Link>

      {subtitle && <span className="text-slate-600">/</span>}
      <div className="min-w-0 flex-1 truncate text-sm text-slate-300">
        {title}
        {subtitle && <span className="ml-2 text-slate-500">{subtitle}</span>}
      </div>

      {actions}

      <div className="relative">
        <button
          onClick={() => setOpen((v) => !v)}
          className={cx(
            "relative rounded-lg p-2 text-slate-400 transition hover:bg-slate-800 hover:text-slate-200",
            open && "bg-slate-800 text-slate-200",
          )}
          title="Notifications"
        >
          🔔
          {unread > 0 && (
            <span className="absolute -right-0.5 -top-0.5 flex h-4 min-w-4 items-center justify-center rounded-full bg-rose-500 px-1 text-[10px] font-bold text-white">
              {unread > 9 ? "9+" : unread}
            </span>
          )}
        </button>

        {open && (
          <>
            <div className="fixed inset-0 z-40" onClick={() => setOpen(false)} />
            <div className="absolute right-0 z-50 mt-2 max-h-[70vh] w-96 overflow-y-auto rounded-xl border border-slate-800 bg-slate-900 shadow-2xl shadow-black/50">
              <div className="sticky top-0 flex items-center justify-between border-b border-slate-800 bg-slate-900 px-4 py-3">
                <span className="text-sm font-semibold text-slate-200">Notifications</span>
                <button
                  onClick={markAllRead}
                  className="text-xs text-indigo-400 hover:text-indigo-300"
                >
                  Mark all read
                </button>
              </div>
              {items.length === 0 ? (
                <div className="px-4 py-8 text-center text-sm text-slate-500">
                  Nothing yet. Errors and run events show up here.
                </div>
              ) : (
                <ul className="divide-y divide-slate-800/70">
                  {items.slice(0, 40).map((n) => (
                    <li key={n.id} className={cx("px-4 py-3", !n.read && "bg-slate-800/40")}>
                      <div className="flex items-center gap-2">
                        <span
                          className="h-2 w-2 shrink-0 rounded-full"
                          style={{ background: LEVEL_COLOR[n.level] ?? "#94a3b8" }}
                        />
                        <span className="flex-1 truncate text-sm font-medium text-slate-200">
                          {n.title}
                        </span>
                        <span className="shrink-0 text-[11px] text-slate-500">
                          {timeAgo(n.created_at)}
                        </span>
                      </div>
                      {n.body && (
                        <p className="mt-1 break-words pl-4 text-xs leading-relaxed text-slate-400">
                          {n.body}
                        </p>
                      )}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </>
        )}
      </div>
    </header>
  );
}
