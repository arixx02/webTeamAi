// Small shared UI primitives.
"use client";

import type { ButtonHTMLAttributes, ReactNode } from "react";

export function cx(...parts: (string | false | null | undefined)[]) {
  return parts.filter(Boolean).join(" ");
}

export function Panel({
  children,
  className,
}: {
  children: ReactNode;
  className?: string;
}) {
  return (
    <div className={cx("rounded-xl border border-slate-800 bg-slate-900/70", className)}>
      {children}
    </div>
  );
}

type BtnProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "primary" | "success" | "danger" | "ghost" | "warn";
};

const BTN_VARIANTS: Record<string, string> = {
  primary: "bg-indigo-600 hover:bg-indigo-500 text-white",
  success: "bg-emerald-600 hover:bg-emerald-500 text-white",
  danger: "bg-rose-600/90 hover:bg-rose-500 text-white",
  warn: "bg-amber-600 hover:bg-amber-500 text-white",
  ghost: "bg-slate-800 hover:bg-slate-700 text-slate-200",
};

export function Btn({ variant = "primary", className, ...rest }: BtnProps) {
  return (
    <button
      {...rest}
      className={cx(
        "rounded-lg px-3 py-1.5 text-sm font-medium transition disabled:pointer-events-none disabled:opacity-40",
        BTN_VARIANTS[variant],
        className,
      )}
    />
  );
}

export function Pill({
  color,
  children,
  className,
}: {
  color: string;
  children: ReactNode;
  className?: string;
}) {
  return (
    <span
      className={cx(
        "inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 text-xs font-medium",
        className,
      )}
      style={{ background: `${color}22`, color }}
    >
      {children}
    </span>
  );
}

export function Avatar({
  short,
  color,
  size = 28,
}: {
  short: string;
  color: string;
  size?: number;
}) {
  return (
    <span
      className="inline-flex shrink-0 items-center justify-center rounded-full font-bold"
      style={{
        width: size,
        height: size,
        background: `${color}2a`,
        color,
        fontSize: Math.round(size * 0.36),
        border: `1px solid ${color}55`,
      }}
    >
      {short}
    </span>
  );
}

export const STATUS_META: Record<string, { label: string; color: string }> = {
  running: { label: "Running", color: "#60a5fa" },
  awaiting_approval: { label: "Awaiting approval", color: "#fbbf24" },
  completed: { label: "Completed", color: "#34d399" },
  error: { label: "Failed", color: "#fb7185" },
};

export function StatusDot({ status }: { status: string }) {
  const meta = STATUS_META[status] ?? { label: status, color: "#94a3b8" };
  return (
    <span className="inline-flex items-center gap-1.5 text-xs" style={{ color: meta.color }}>
      <span
        className={cx("h-1.5 w-1.5 rounded-full", status === "running" && "animate-pulse")}
        style={{ background: meta.color }}
      />
      {meta.label}
    </span>
  );
}

export function timeShort(iso: string): string {
  try {
    return new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  } catch {
    return "";
  }
}

export function timeAgo(iso: string): string {
  const diff = Date.now() - new Date(iso).getTime();
  const mins = Math.floor(diff / 60000);
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins}m ago`;
  const hours = Math.floor(mins / 60);
  if (hours < 24) return `${hours}h ago`;
  return `${Math.floor(hours / 24)}d ago`;
}
