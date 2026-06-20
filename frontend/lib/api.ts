// Typed client for the Aegis Agents backend.
export const API_BASE =
  process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8000/api/v1";

const ACCESS_KEY = "aegis_access";
const REFRESH_KEY = "aegis_refresh";

export function getAccessToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(ACCESS_KEY);
}

export function setTokens(access: string, refresh: string) {
  window.localStorage.setItem(ACCESS_KEY, access);
  window.localStorage.setItem(REFRESH_KEY, refresh);
}

export function clearTokens() {
  window.localStorage.removeItem(ACCESS_KEY);
  window.localStorage.removeItem(REFRESH_KEY);
}

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(options.headers as Record<string, string>),
  };
  const token = getAccessToken();
  if (token) headers["Authorization"] = `Bearer ${token}`;

  const res = await fetch(`${API_BASE}${path}`, { ...options, headers });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch {
      /* ignore */
    }
    throw new ApiError(res.status, detail);
  }
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

// --- Types ---
export interface Tokens {
  access_token: string;
  refresh_token: string;
  token_type: string;
  expires_in: number;
}
export interface User {
  id: string;
  email: string;
  full_name: string;
  is_active: boolean;
}
export interface Agent {
  id: string;
  name: string;
  slug: string;
  description: string;
  status: string;
  visibility: string;
  latest_version_id: string | null;
  created_at: string;
}
export interface Tool {
  id: string;
  key: string;
  name: string;
  description: string;
  category: string;
  risk_level: string;
  is_active: boolean;
}
export interface RunStep {
  id: string;
  step_order: number;
  step_type: string;
  status: string;
  output_payload: Record<string, unknown> | null;
  latency_ms: number | null;
  error_message: string | null;
}
export interface Run {
  id: string;
  agent_id: string;
  status: string;
  input_payload: Record<string, unknown>;
  output_payload: Record<string, unknown> | null;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
  steps?: RunStep[];
}

// --- API surface ---
export const api = {
  register: (email: string, password: string, full_name: string) =>
    request<User>("/auth/register", {
      method: "POST",
      body: JSON.stringify({ email, password, full_name }),
    }),
  login: (email: string, password: string) =>
    request<Tokens>("/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),
  me: () => request<User>("/auth/me"),
  listTools: () => request<Tool[]>("/tools"),
  listAgents: () => request<Agent[]>("/agents"),
  createAgent: (payload: {
    name: string;
    description?: string;
    system_prompt?: string;
    tool_keys?: string[];
  }) => request<Agent>("/agents", { method: "POST", body: JSON.stringify(payload) }),
  listRuns: () => request<Run[]>("/runs"),
  getRun: (id: string) => request<Run>(`/runs/${id}`),
  createRun: (payload: {
    agent_id: string;
    input_payload?: Record<string, unknown>;
    steps?: { type: string; input: Record<string, unknown> }[];
  }) => request<Run>("/runs", { method: "POST", body: JSON.stringify(payload) }),
  soulDisclosure: () => request<SoulDisclosure>("/soul/disclosure"),
  listApprovals: (runId: string) => request<Approval[]>(`/runs/${runId}/approvals`),
  decideApproval: (approvalId: string, decision: "approve" | "reject", reason?: string) =>
    request<Approval>(`/approvals/${approvalId}/decide`, {
      method: "POST",
      body: JSON.stringify({ decision, reason }),
    }),
};

export interface Approval {
  id: string;
  run_id: string;
  tool_key: string;
  payload_summary: Record<string, unknown>;
  status: string;
  reason: string | null;
  result: Record<string, unknown> | null;
  created_at: string;
}

export interface SoulDisclosure {
  exists: boolean;
  editable_by_user: boolean;
  sealed: boolean;
  fingerprint: string;
  guarantees: string[];
}
