"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { Agent, api, ApiError } from "@/lib/api";

const RISK_COLORS: Record<string, string> = {
  idle: "bg-slate-100 text-slate-600",
  running: "bg-blue-100 text-blue-700",
  error: "bg-red-100 text-red-700",
};

export default function AgentsPage() {
  const router = useRouter();
  const [agents, setAgents] = useState<Agent[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setAgents(await api.listAgents());
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load agents");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function runAgent(agent: Agent) {
    setBusyId(agent.id);
    setError(null);
    try {
      const run = await api.createRun({
        agent_id: agent.id,
        input_payload: { goal: "demo run" },
        steps: [{ type: "tool", input: { tool_key: "web_search", query: agent.name } }],
      });
      router.push(`/dashboard/runs/${run.id}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Run failed");
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div>
      <div className="mb-6 flex items-center justify-between">
        <h1 className="text-2xl font-semibold">Agents</h1>
        <Link href="/dashboard/agents/new" className="btn">
          + New agent
        </Link>
      </div>

      {error && <p className="mb-4 text-sm text-red-600">{error}</p>}
      {loading ? (
        <p className="text-slate-500">Loading…</p>
      ) : agents.length === 0 ? (
        <div className="card text-center text-slate-500">
          No agents yet. Create your first one.
        </div>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2">
          {agents.map((agent) => (
            <div key={agent.id} className="card">
              <div className="mb-2 flex items-center justify-between">
                <h2 className="font-medium">{agent.name}</h2>
                <span className={`badge ${RISK_COLORS[agent.status] ?? "bg-slate-100 text-slate-600"}`}>
                  {agent.status}
                </span>
              </div>
              <p className="mb-4 text-sm text-slate-500">
                {agent.description || "No description"}
              </p>
              <button
                className="btn-secondary"
                onClick={() => runAgent(agent)}
                disabled={busyId === agent.id}
              >
                {busyId === agent.id ? "Running…" : "Run (web_search)"}
              </button>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
