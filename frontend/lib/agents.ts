// Shared agent metadata (colors match backend/app/graph.py AGENT_COLORS).

export const AGENT_KEYS = ["tech_lead", "dev", "qa", "tester", "designer"] as const;

export interface AgentMeta {
  label: string;
  short: string;
  color: string;
}

export const AGENT_META: Record<string, AgentMeta> = {
  supervisor: { label: "Supervisor", short: "SUP", color: "#94a3b8" },
  user: { label: "You", short: "YOU", color: "#e2e8f0" },
  system: { label: "System", short: "SYS", color: "#64748b" },
  tech_lead: { label: "Tech Lead", short: "TL", color: "#a78bfa" },
  dev: { label: "Developer", short: "DEV", color: "#60a5fa" },
  qa: { label: "QA", short: "QA", color: "#34d399" },
  tester: { label: "Tester", short: "TST", color: "#fbbf24" },
  designer: { label: "Designer", short: "DSN", color: "#f472b6" },
};

export function metaFor(agent: string): AgentMeta {
  return AGENT_META[agent] ?? { label: agent, short: agent.slice(0, 3).toUpperCase(), color: "#94a3b8" };
}

/** Map a graph node name ("dev_propose", "plan_gate"…) to an agent key. */
export function nodeToAgent(node: string | null): string | null {
  if (!node) return null;
  if (node === "supervisor") return "supervisor";
  if (node.startsWith("plan_")) return "tech_lead";
  if (node === "fallback_gate") return "system";
  const m = node.match(/^(tech_lead|dev|qa|tester|designer)_(propose|gate)$/);
  return m ? m[1] : null;
}

export function nodeCaption(node: string | null): string | null {
  if (!node) return null;
  if (node === "plan_propose") return "Tech Lead is drafting the plan…";
  if (node === "plan_gate") return "Waiting for your plan approval…";
  if (node === "supervisor") return "Supervisor is routing work…";
  if (node === "fallback_gate") return "Waiting for your model fallback choice…";
  const m = node.match(/^(tech_lead|dev|qa|tester|designer)_(propose|gate)$/);
  if (m) {
    const meta = metaFor(m[1]);
    return m[2] === "propose" ? `${meta.label} is thinking…` : `${meta.label} is waiting for your approval…`;
  }
  return node;
}
