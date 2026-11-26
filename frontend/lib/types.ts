// Types mirroring the FastAPI backend responses.

export interface Project {
  id: string;
  name: string;
  workspace_path: string;
  workspace_mode: "managed" | "linked";
  created_at: string;
  backend?: string;
  run_count?: number;
  latest_status?: RunStatus | null;
  runs?: Run[];
}

export type RunStatus = "running" | "awaiting_approval" | "completed" | "error";

export interface Run {
  id: string;
  project_id: string;
  goal: string;
  status: RunStatus;
  error: string | null;
  created_at: string;
  updated_at: string;
}

export type MessageKind = "message" | "plan" | "action" | "tool_result" | "error";

export interface Message {
  id: number;
  run_id: string;
  agent: string;
  kind: MessageKind;
  content: string;
  meta: Record<string, unknown> | null;
  created_at: string;
  color?: string;
}

export type ApprovalType =
  | "plan"
  | "file_write"
  | "file_delete"
  | "command"
  | "question"
  | "tool_grant"
  | "scope"
  | "fallback";

/**
 * Heterogeneous JSON values (approval payloads, settings values, WS event data).
 * Deliberately loose: each consumer narrows its own shape.
 */
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export type Json = any;

export interface Approval {
  id: string;
  run_id: string;
  type: ApprovalType;
  status: "pending" | "approved" | "rejected" | "expired";
  summary: string;
  payload: Record<string, Json>;
  decision: Record<string, Json> | null;
  batch: string | null;
  created_at: string;
  decided_at: string | null;
}

export interface Task {
  id: string;
  run_id: string;
  title: string;
  assignee: string | null;
  status: "todo" | "in_progress" | "done";
  created_at: string;
}

export interface Notification {
  id: number;
  level: "error" | "warning" | "info" | "success";
  title: string;
  body: string;
  meta: Record<string, unknown> | null;
  read: number;
  created_at: string;
}

export interface BackendInfo {
  name: string;
  label: string;
  available: boolean;
  detail: string;
  capabilities: string[];
}

export interface ProviderInfo {
  provider: string;
  env: string;
  configured: boolean;
}

export interface ModelInfo {
  provider: string;
  model: string;  // LiteLLM identifier ready to paste into a model field
}

export interface ModelCatalog {
  models: ModelInfo[];
  warnings: string[];
}

export interface RunDetail {
  run: Run;
  messages: Message[];
  approvals: Approval[];
  tasks: Task[];
}

export interface ServerEvent {
  type: string;
  data: Json;
}

export interface Decision {
  action: "approve" | "reject" | "approve_always" | "answer" | "use_model" | "retry" | "abort";
  answer?: string;
  model?: string;
  reason?: string;
  feedback?: string;
}
