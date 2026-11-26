// Project workspace: runs sidebar | graph + feed + composer | approvals + tasks + settings.
"use client";

import { Suspense, useCallback, useEffect, use, useState } from "react";
import { api } from "@/lib/api";
import { subscribe } from "@/lib/bus";
import type {
  Approval,
  Decision,
  Message,
  Project,
  Run,
  RunDetail,
  Task,
} from "@/lib/types";
import { nodeCaption } from "@/lib/agents";
import { TopBar } from "@/components/TopBar";
import { WorkflowGraph } from "@/components/WorkflowGraph";
import { Feed } from "@/components/Feed";
import { ApprovalCard } from "@/components/ApprovalCard";
import { RunSidebar } from "@/components/RunSidebar";
import { TaskBoard } from "@/components/TaskBoard";
import { SettingsPanel } from "@/components/SettingsPanel";
import { Btn, StatusDot, cx } from "@/components/ui";

type Tab = "approvals" | "tasks" | "settings";

export default function WorkspacePage({ params }: { params: Promise<{ id: string }> }) {
  // `use(params)` suspends during prerender; the Suspense shell keeps the
  // static shell renderable (params resolve on client navigation/hydration).
  return (
    <Suspense
      fallback={
        <div className="flex h-screen items-center justify-center bg-[#0a0e17] text-sm text-slate-500">
          Loading workspace…
        </div>
      }
    >
      <WorkspaceShell params={params} />
    </Suspense>
  );
}

function WorkspaceShell({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);

  const [project, setProject] = useState<Project | null>(null);
  const [runs, setRuns] = useState<Run[]>([]);
  const [detail, setDetail] = useState<RunDetail | null>(null);
  const [activeRunId, setActiveRunId] = useState<string | null>(null);
  const [activeNode, setActiveNode] = useState<string | null>(null);
  const [tab, setTab] = useState<Tab>("approvals");
  const [composer, setComposer] = useState("");
  const [busy, setBusy] = useState(false);
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadProject = useCallback(async () => {
    const p = await api.get<Project & { runs: Run[] }>(`/api/projects/${id}`);
    setProject(p);
    setRuns(p.runs);
    return p;
  }, [id]);

  const loadDetail = useCallback(async (rid: string) => {
    const d = await api.get<RunDetail>(`/api/runs/${rid}`);
    setDetail(d);
    return d;
  }, []);

  // initial load — prefer a run that is waiting for approval
  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const p = await loadProject();
        if (cancelled || p.runs.length === 0) return;
        const target =
          p.runs.find((r) => r.status === "awaiting_approval") ?? p.runs[0];
        setActiveRunId(target.id);
        await loadDetail(target.id);
      } catch (err) {
        if (!cancelled) setError(err instanceof Error ? err.message : String(err));
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [loadProject, loadDetail]);

  // live events
  useEffect(
    () =>
      subscribe((e) => {
        const data = e.data ?? {};
        const rid = data.run_id ?? data.approval?.run_id;
        switch (e.type) {
          case "message": {
            if (rid !== activeRunId) return;
            setDetail((d) => {
              if (!d) return d;
              if (d.messages.some((m) => m.id === data.id)) return d;
              return { ...d, messages: [...d.messages, data as Message] };
            });
            break;
          }
          case "run_status": {
            setRuns((rs) => rs.map((r) => (r.id === rid ? { ...r, status: data.status, error: data.error ?? r.error } : r)));
            if (rid === activeRunId) {
              setDetail((d) =>
                d ? { ...d, run: { ...d.run, status: data.status, error: data.error ?? d.run.error } } : d,
              );
              if (data.status === "completed" || data.status === "error") {
                loadDetail(rid).catch(() => {});
              }
            }
            break;
          }
          case "approval_requested":
          case "approval_updated":
          case "approval_resolved": {
            if (rid === activeRunId) loadDetail(rid).catch(() => {});
            if (e.type === "approval_requested") setTab("approvals");
            break;
          }
          case "tasks_changed": {
            if (rid === activeRunId) loadDetail(rid).catch(() => {});
            break;
          }
          case "node": {
            if (rid === activeRunId) setActiveNode(data.node ?? null);
            break;
          }
        }
      }),
    [activeRunId, loadDetail],
  );

  // actions
  const selectRun = async (rid: string) => {
    setActiveRunId(rid);
    setActiveNode(null);
    setError(null);
    try {
      await loadDetail(rid);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  const startRun = async (goal: string) => {
    setStarting(true);
    setError(null);
    try {
      const run = await api.post<Run>(`/api/projects/${id}/runs`, { goal });
      setRuns((rs) => [run, ...rs]);
      setActiveRunId(run.id);
      setDetail({ run, messages: [], approvals: [], tasks: [] });
      await loadDetail(run.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setStarting(false);
    }
  };

  const sendMessage = async () => {
    const content = composer.trim();
    if (!content || !activeRunId || busy) return;
    setBusy(true);
    setError(null);
    try {
      await api.post(`/api/runs/${activeRunId}/messages`, { content });
      setComposer("");
      await loadDetail(activeRunId);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const decide = async (approvalId: string, decision: Decision) => {
    if (!activeRunId) return;
    setBusy(true);
    setError(null);
    try {
      await api.post(`/api/approvals/${approvalId}/decide`, decision);
      await loadDetail(activeRunId);
      await loadProject();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const cancelRun = async () => {
    if (!activeRunId) return;
    setBusy(true);
    try {
      await api.post(`/api/runs/${activeRunId}/cancel`);
      await loadDetail(activeRunId);
      await loadProject();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const run = detail?.run ?? null;
  const pendingApprovals: Approval[] = (detail?.approvals ?? []).filter(
    (a) => a.status === "pending",
  );
  const decidedApprovals: Approval[] = (detail?.approvals ?? []).filter(
    (a) => a.status !== "pending",
  );
  const tasks: Task[] = detail?.tasks ?? [];
  const isActive = run?.status === "running" || run?.status === "awaiting_approval";
  const caption = run?.status === "running" ? nodeCaption(activeNode) : null;

  return (
    <div className="flex h-screen flex-col overflow-hidden bg-[#0a0e17]">
      <TopBar
        title={project?.name ?? "…"}
        subtitle={
          run ? (
            <span className="inline-flex items-center gap-2">
              <StatusDot status={run.status} />
            </span>
          ) : null
        }
        actions={
          <div className="hidden items-center gap-2 text-xs text-slate-500 lg:flex">
            <span className="rounded bg-slate-800 px-1.5 py-0.5 font-mono">
              {project?.backend || "local"}
            </span>
            <span className="truncate font-mono" title={project?.workspace_path}>
              {project?.workspace_mode === "linked" ? "🔗" : "📁"}{" "}
              {project?.workspace_path?.split(/[\\/]/).slice(-2).join("/")}
            </span>
          </div>
        }
      />

      {error && (
        <div className="flex shrink-0 items-center justify-between border-b border-rose-900/60 bg-rose-950/50 px-4 py-2 text-xs text-rose-200">
          <span className="truncate">{error}</span>
          <button className="ml-3 shrink-0 text-rose-400 hover:text-rose-300" onClick={() => setError(null)}>
            ✕
          </button>
        </div>
      )}

      <div className="flex min-h-0 flex-1">
        {/* left: runs */}
        <aside className="w-64 shrink-0 border-r border-slate-800 bg-slate-950/50">
          <RunSidebar
            runs={runs}
            activeRunId={activeRunId}
            onSelect={selectRun}
            onStart={startRun}
            starting={starting}
          />
        </aside>

        {/* center: graph + feed + composer */}
        <main className="flex min-w-0 flex-1 flex-col">
          <div className="relative h-56 shrink-0 border-b border-slate-800 bg-slate-950/30">
            <WorkflowGraph activeNode={activeNode} />
            <div className="pointer-events-none absolute left-3 top-2.5 rounded-md bg-slate-950/80 px-2 py-1 text-[11px] text-slate-500 backdrop-blur">
              workflow · live
            </div>
          </div>

          <div className="min-h-0 flex-1">
            <Feed messages={detail?.messages ?? []} caption={caption} />
          </div>

          <div className="shrink-0 border-t border-slate-800 bg-slate-950/60 p-3">
            {run && isActive ? (
              <div className="flex items-center justify-between gap-3">
                <span className="text-xs text-slate-500">
                  {run.status === "awaiting_approval"
                    ? "⏸ Run paused — decide in the approval inbox to continue."
                    : "⏳ Run in progress…"}
                </span>
                <Btn variant="danger" disabled={busy} onClick={cancelRun}>
                  ■ Stop run
                </Btn>
              </div>
            ) : (
              <div className="flex items-end gap-2">
                <textarea
                  value={composer}
                  onChange={(e) => setComposer(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && !e.shiftKey) {
                      e.preventDefault();
                      sendMessage();
                    }
                  }}
                  rows={2}
                  placeholder={
                    runs.length === 0
                      ? "Describe your goal and press Enter to start the run…"
                      : "Send a follow-up message to the team…"
                  }
                  className="min-w-0 flex-1 resize-none rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-200 placeholder:text-slate-600 focus:border-indigo-500 focus:outline-none"
                />
                <Btn disabled={busy || !composer.trim()} onClick={sendMessage}>
                  Send
                </Btn>
              </div>
            )}
          </div>
        </main>

        {/* right: approvals / tasks / settings */}
        <aside className="flex w-[380px] shrink-0 flex-col border-l border-slate-800 bg-slate-950/50">
          <div className="flex shrink-0 border-b border-slate-800">
            {(
              [
                ["approvals", `Approvals${pendingApprovals.length ? ` (${pendingApprovals.length})` : ""}`],
                ["tasks", `Tasks${tasks.length ? ` (${tasks.length})` : ""}`],
                ["settings", "Settings"],
              ] as [Tab, string][]
            ).map(([key, label]) => (
              <button
                key={key}
                onClick={() => setTab(key)}
                className={cx(
                  "flex-1 border-b-2 px-3 py-2.5 text-xs font-medium transition",
                  tab === key
                    ? key === "approvals" && pendingApprovals.length > 0
                      ? "border-amber-500 text-amber-400"
                      : "border-indigo-500 text-indigo-300"
                    : "border-transparent text-slate-500 hover:text-slate-300",
                )}
              >
                {label}
              </button>
            ))}
          </div>

          <div className="min-h-0 flex-1 overflow-y-auto">
            {tab === "approvals" && (
              <div className="space-y-3 p-3">
                {pendingApprovals.length === 0 && decidedApprovals.length === 0 && (
                  <p className="px-2 py-6 text-center text-xs text-slate-600">
                    Nothing to approve yet. Important actions (plans, file writes, commands,
                    model fallbacks) pause here for your confirmation.
                  </p>
                )}
                {pendingApprovals.map((a) => (
                  <ApprovalCard key={a.id} approval={a} onDecide={decide} busy={busy} />
                ))}
                {pendingApprovals.length > 0 && decidedApprovals.length > 0 && (
                  <div className="!mt-5 border-t border-slate-800 pt-3 text-[11px] font-bold uppercase tracking-wider text-slate-600">
                    Earlier
                  </div>
                )}
                {decidedApprovals.map((a) => (
                  <div key={a.id} className="opacity-70 transition hover:opacity-100">
                    <ApprovalCard approval={a} onDecide={decide} busy={busy} />
                  </div>
                ))}
              </div>
            )}
            {tab === "tasks" && <TaskBoard tasks={tasks} onChange={() => activeRunId && loadDetail(activeRunId).catch(() => {})} />}
            {tab === "settings" && <SettingsPanel projectId={id} />}
          </div>
        </aside>
      </div>
    </div>
  );
}
