"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useState } from "react";
import { Approval, api, ApiError, Run } from "@/lib/api";

const STATUS_COLORS: Record<string, string> = {
  completed: "bg-green-100 text-green-700",
  failed: "bg-red-100 text-red-700",
  running: "bg-blue-100 text-blue-700",
  waiting: "bg-amber-100 text-amber-700",
  queued: "bg-slate-100 text-slate-600",
};

// Query-param route (/dashboard/run?id=...) so the app builds as a fully static export
// for the Tauri desktop bundle (no server-rendered dynamic path segments).
export default function RunDetailPage() {
  return (
    <Suspense fallback={<p className="text-slate-500">Loading…</p>}>
      <RunDetail />
    </Suspense>
  );
}

function RunDetail() {
  const runId = useSearchParams().get("id") ?? "";
  const [run, setRun] = useState<Run | null>(null);
  const [approvals, setApprovals] = useState<Approval[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!runId) return;
    try {
      const [r, a] = await Promise.all([api.getRun(runId), api.listApprovals(runId)]);
      setRun(r);
      setApprovals(a);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load run");
    }
  }, [runId]);

  useEffect(() => {
    load();
  }, [load]);

  async function decide(id: string, decision: "approve" | "reject") {
    setBusy(id);
    try {
      await api.decideApproval(id, decision);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Decision failed");
    } finally {
      setBusy(null);
    }
  }

  if (error) return <p className="text-sm text-red-600">{error}</p>;
  if (!run) return <p className="text-slate-500">Loading…</p>;

  const out = run.output_payload as Record<string, unknown> | null;
  const cost = out && typeof out.total_cost_cents === "number" ? (out.total_cost_cents as number) : null;
  const pending = approvals.filter((a) => a.status === "pending");

  return (
    <div>
      <Link href="/dashboard/runs" className="text-sm text-aegis hover:underline">
        ← Back to runs
      </Link>
      <div className="mt-4 mb-6 flex items-center gap-3">
        <h1 className="font-mono text-xl">{run.id.slice(0, 8)}</h1>
        <span className={`badge ${STATUS_COLORS[run.status] ?? "bg-slate-100"}`}>{run.status}</span>
        {cost != null && <span className="text-sm text-slate-500">est. cost: {cost.toFixed(3)} ¢</span>}
      </div>

      {pending.length > 0 && (
        <section className="mb-6 rounded-lg border border-amber-300 bg-amber-50 p-5">
          <h2 className="mb-1 font-medium text-amber-800">Human approval required</h2>
          <p className="mb-3 text-sm text-amber-700">
            The agent paused before an irreversible / side-effecting action. Review and decide.
          </p>
          {pending.map((a) => (
            <div key={a.id} className="mb-2 rounded border border-amber-200 bg-white p-3">
              <div className="mb-1 text-sm font-medium">{a.tool_key}</div>
              <pre className="mb-2 overflow-x-auto rounded bg-slate-50 p-2 text-xs">
                {JSON.stringify(a.payload_summary, null, 2)}
              </pre>
              <div className="flex gap-2">
                <button className="btn" disabled={busy === a.id} onClick={() => decide(a.id, "approve")}>
                  Approve &amp; run
                </button>
                <button
                  className="btn-secondary"
                  disabled={busy === a.id}
                  onClick={() => decide(a.id, "reject")}
                >
                  Reject
                </button>
              </div>
            </div>
          ))}
        </section>
      )}

      <section className="card mb-6">
        <h2 className="mb-2 text-sm font-medium text-slate-500">Input</h2>
        <pre className="overflow-x-auto rounded bg-slate-50 p-3 text-xs">
          {JSON.stringify(run.input_payload, null, 2)}
        </pre>
      </section>

      <h2 className="mb-3 text-lg font-semibold">Steps</h2>
      <div className="space-y-3">
        {(run.steps ?? []).map((step) => (
          <div key={step.id} className="card">
            <div className="mb-2 flex items-center justify-between">
              <span className="text-sm font-medium">
                #{step.step_order} · {step.step_type}
              </span>
              <span className={`badge ${STATUS_COLORS[step.status] ?? "bg-slate-100"}`}>
                {step.status}
                {step.latency_ms != null && ` · ${step.latency_ms}ms`}
              </span>
            </div>
            {step.error_message && <p className="text-sm text-red-600">{step.error_message}</p>}
            {step.output_payload && (
              <pre className="overflow-x-auto rounded bg-slate-50 p-3 text-xs">
                {JSON.stringify(step.output_payload, null, 2)}
              </pre>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}
