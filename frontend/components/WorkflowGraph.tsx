// Static team topology rendered with React Flow; active node glows live.
"use client";

import { useMemo } from "react";
import {
  Background,
  Controls,
  Handle,
  Position,
  ReactFlow,
  type Edge,
  type Node,
} from "@xyflow/react";
import "@xyflow/react/style.css";
import { AGENT_META, nodeToAgent } from "@/lib/agents";
import { cx } from "./ui";

interface NodeData extends Record<string, unknown> {
  label: string;
  short: string;
  color: string;
  active: boolean;
}

function AgentNode({ data }: { data: NodeData }) {
  const { label, short, color, active } = data;
  return (
    <div
      className={cx(
        "relative flex items-center gap-2.5 rounded-xl border px-3 py-2 transition-all duration-300",
        active ? "scale-105 shadow-lg" : "opacity-75",
      )}
      style={{
        background: "#0f172a",
        borderColor: active ? color : "#1e293b",
        boxShadow: active ? `0 0 22px ${color}55` : undefined,
        minWidth: 132,
      }}
    >
      <span
        className="flex h-8 w-8 items-center justify-center rounded-full text-[11px] font-black"
        style={{ background: `${color}2a`, color, border: `1px solid ${color}66` }}
      >
        {short}
      </span>
      <div className="leading-tight">
        <div className="text-xs font-semibold text-slate-100">{label}</div>
        <div className="text-[10px]" style={{ color: active ? color : "#475569" }}>
          {active ? "● active" : "idle"}
        </div>
      </div>
      <Handle type="target" position={Position.Top} className="!bg-slate-600" />
      <Handle type="source" position={Position.Bottom} className="!bg-slate-600" />
    </div>
  );
}

const nodeTypes = { agent: AgentNode };

const AGENT_ROW = ["tech_lead", "dev", "qa", "tester", "designer"];

export function WorkflowGraph({ activeNode }: { activeNode: string | null }) {
  const activeAgent = nodeToAgent(activeNode);

  const nodes = useMemo<Node<NodeData>[]>(() => {
    const list: Node<NodeData>[] = [
      {
        id: "user",
        type: "agent",
        position: { x: 300, y: 0 },
        data: {
          label: "You",
          short: "YOU",
          color: AGENT_META.user.color,
          active: activeAgent === "user",
        },
      },
      {
        id: "supervisor",
        type: "agent",
        position: { x: 282, y: 120 },
        data: {
          label: "Supervisor",
          short: "SUP",
          color: AGENT_META.supervisor.color,
          active: activeAgent === "supervisor",
        },
      },
    ];
    AGENT_ROW.forEach((key, i) => {
      const meta = AGENT_META[key];
      list.push({
        id: key,
        type: "agent",
        position: { x: 10 + i * 155, y: 260 },
        data: { label: meta.label, short: meta.short, color: meta.color, active: activeAgent === key },
      });
    });
    return list;
  }, [activeAgent]);

  const edges = useMemo<Edge[]>(() => {
    const list: Edge[] = [
      { id: "u-s", source: "user", target: "supervisor", animated: activeAgent === "supervisor" },
    ];
    AGENT_ROW.forEach((key) => {
      list.push({
        id: `s-${key}`,
        source: "supervisor",
        target: key,
        animated: activeAgent === key,
        style: { stroke: activeAgent === key ? AGENT_META[key].color : "#334155" },
      });
    });
    return list;
  }, [activeAgent]);

  return (
    <div className="h-full w-full">
      <ReactFlow
        nodes={nodes}
        edges={edges}
        nodeTypes={nodeTypes}
        fitView
        fitViewOptions={{ padding: 0.25 }}
        nodesDraggable={false}
        nodesConnectable={false}
        elementsSelectable={false}
        proOptions={{ hideAttribution: true }}
        forceColorMode="dark"
        zoomOnScroll={false}
        preventScrolling
      >
        <Background gap={22} color="#162032" />
        <Controls showInteractive={false} position="bottom-right" />
      </ReactFlow>
    </div>
  );
}
