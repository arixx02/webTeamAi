// Dashboard: project list + creation.
"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import type { BackendInfo, Project } from "@/lib/types";
import { TopBar } from "@/components/TopBar";
import { Btn, Panel, StatusDot, cx, timeAgo } from "@/components/ui";

export default function DashboardPage() {
  const router = useRouter();
  const [projects, setProjects] = useState<Project[]>([]);
  const [backends, setBackends] = useState<BackendInfo[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // create form
  const [showForm, setShowForm] = useState(false);
  const [name, setName] = useState("");
  const [mode, setMode] = useState<"managed" | "linked">("managed");
  const [path, setPath] = useState("");
  const [backend, setBackend] = useState("local");
  const [creating, setCreating] = useState(false);

  const refresh = useCallback(async () => {
    try {
      const [p, b] = await Promise.all([
        api.get<Project[]>("/api/projects"),
        api.get<BackendInfo[]>("/api/backends"),
      ]);
      setProjects(p);
      setBackends(b);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      if (cancelled) return;
      await refresh();
    })();
    return () => {
      cancelled = true;
    };
  }, [refresh]);

  const create = async () => {
    if (!name.trim()) return;
    setCreating(true);
    setError(null);
    try {
      const project = await api.post<Project>("/api/projects", {
        name: name.trim(),
        workspace_mode: mode,
        workspace_path: mode === "linked" ? path.trim() : null,
        backend,
      });
      router.push(`/project/${project.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setCreating(false);
    }
  };

  return (
    <div className="flex min-h-screen flex-col bg-[#0a0e17]">
      <TopBar title="Projects" />

      <main className="mx-auto w-full max-w-6xl flex-1 px-6 py-8">
        {error && (
          <div className="mb-5 rounded-lg border border-rose-800/60 bg-rose-950/40 px-4 py-3 text-sm text-rose-200">
            {error}
          </div>
        )}

        <div className="mb-7 flex items-end justify-between gap-4">
          <div>
            <h1 className="text-2xl font-bold tracking-tight text-slate-100">
              Your agent teams
            </h1>
            <p className="mt-1 text-sm text-slate-500">
              Each project gets its own workspace, run history, and approval inbox.
            </p>
          </div>
          <Btn onClick={() => setShowForm((v) => !v)}>
            {showForm ? "Cancel" : "+ New project"}
          </Btn>
        </div>

        {showForm && (
          <Panel className="mb-7 p-5">
            <div className="grid gap-4 md:grid-cols-2">
              <div>
                <label className="mb-1.5 block text-xs font-medium text-slate-400">
                  Project name
                </label>
                <input
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="my-awesome-app"
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-200 placeholder:text-slate-600 focus:border-indigo-500 focus:outline-none"
                />
              </div>
              <div>
                <label className="mb-1.5 block text-xs font-medium text-slate-400">
                  Execution backend
                </label>
                <select
                  value={backend}
                  onChange={(e) => setBackend(e.target.value)}
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-200 focus:border-indigo-500 focus:outline-none"
                >
                  {backends.map((b) => (
                    <option key={b.name} value={b.name} disabled={!b.available}>
                      {b.label}
                      {b.available ? "" : " (unavailable)"}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div className="mt-4">
              <label className="mb-1.5 block text-xs font-medium text-slate-400">Workspace</label>
              <div className="flex gap-2">
                <button
                  onClick={() => setMode("managed")}
                  className={cx(
                    "flex-1 rounded-lg border px-3 py-2.5 text-left transition",
                    mode === "managed"
                      ? "border-indigo-500 bg-indigo-500/10"
                      : "border-slate-800 hover:border-slate-700",
                  )}
                >
                  <div className="text-sm font-medium text-slate-200">Managed folder</div>
                  <div className="mt-0.5 text-xs text-slate-500">
                    Created under <code className="font-mono">workspaces/</code> — safe to let the
                    team write freely (still gated by approvals).
                  </div>
                </button>
                <button
                  onClick={() => setMode("linked")}
                  className={cx(
                    "flex-1 rounded-lg border px-3 py-2.5 text-left transition",
                    mode === "linked"
                      ? "border-amber-500 bg-amber-500/10"
                      : "border-slate-800 hover:border-slate-700",
                  )}
                >
                  <div className="text-sm font-medium text-slate-200">Link existing folder</div>
                  <div className="mt-0.5 text-xs text-slate-500">
                    Use a folder you already have. The first write triggers an extra warning
                    approval.
                  </div>
                </button>
              </div>
            </div>

            {mode === "linked" && (
              <div className="mt-3">
                <label className="mb-1.5 block text-xs font-medium text-slate-400">
                  Absolute folder path
                </label>
                <input
                  value={path}
                  onChange={(e) => setPath(e.target.value)}
                  placeholder="C:\Users\you\projects\my-app"
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 font-mono text-sm text-slate-200 placeholder:text-slate-600 focus:border-indigo-500 focus:outline-none"
                />
              </div>
            )}

            <div className="mt-4 flex justify-end">
              <Btn disabled={creating || !name.trim()} onClick={create}>
                {creating ? "Creating…" : "Create project"}
              </Btn>
            </div>
          </Panel>
        )}

        {loading ? (
          <p className="text-sm text-slate-600">Loading projects…</p>
        ) : projects.length === 0 ? (
          <Panel className="flex flex-col items-center gap-3 px-6 py-16 text-center">
            <div className="text-4xl">🛰️</div>
            <p className="font-medium text-slate-300">No projects yet</p>
            <p className="max-w-md text-sm text-slate-500">
              Create your first project, describe a goal, and watch the team plan, build, and
              test it — pausing for your approval at every important step.
            </p>
            <Btn onClick={() => setShowForm(true)}>+ Create your first project</Btn>
          </Panel>
        ) : (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {projects.map((p) => {
              const latest = p.latest_status;
              return (
                <button
                  key={p.id}
                  onClick={() => router.push(`/project/${p.id}`)}
                  className="group rounded-xl border border-slate-800 bg-slate-900/60 p-4 text-left transition hover:border-indigo-600/60 hover:bg-slate-900"
                >
                  <div className="flex items-start justify-between gap-2">
                    <h2 className="truncate font-semibold text-slate-100 group-hover:text-indigo-300">
                      {p.name}
                    </h2>
                    <span className="shrink-0 rounded bg-slate-800 px-1.5 py-0.5 text-[10px] uppercase tracking-wide text-slate-400">
                      {p.backend || "local"}
                    </span>
                  </div>

                  <div className="mt-2 truncate font-mono text-[11px] text-slate-600">
                    {p.workspace_mode === "linked" ? "🔗 " : "📁 "}
                    {p.workspace_path}
                  </div>

                  <div className="mt-3 flex items-center justify-between border-t border-slate-800/70 pt-2.5">
                    {latest ? (
                      <StatusDot status={latest} />
                    ) : (
                      <span className="text-xs text-slate-600">No runs yet</span>
                    )}
                    <span className="text-[11px] text-slate-600">
                      {p.run_count ?? 0} run{(p.run_count ?? 0) === 1 ? "" : "s"} ·{" "}
                      {timeAgo(p.created_at)}
                    </span>
                  </div>
                </button>
              );
            })}
          </div>
        )}
      </main>

      <footer className="border-t border-slate-900 py-4 text-center text-[11px] text-slate-700">
        Agent Team · FastAPI + LangGraph + LiteLLM · Next.js + React Flow
        {backends.some((b) => b.name === "opencode" && b.available) && (
          <span className="ml-2 text-slate-600">· OpenCode backend detected</span>
        )}
      </footer>
    </div>
  );
}
