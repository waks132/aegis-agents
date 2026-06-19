"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { api, ApiError, Run } from "@/lib/api";

const STATUS_COLORS: Record<string, string> = {
  completed: "bg-green-100 text-green-700",
  failed: "bg-red-100 text-red-700",
  running: "bg-blue-100 text-blue-700",
  queued: "bg-slate-100 text-slate-600",
};

export default function RunDetailPage({ params }: { params: { id: string } }) {
  const [run, setRun] = useState<Run | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .getRun(params.id)
      .then(setRun)
      .catch((err) => setError(err instanceof ApiError ? err.message : "Failed to load run"));
  }, [params.id]);

  if (error) return <p className="text-sm text-red-600">{error}</p>;
  if (!run) return <p className="text-slate-500">Loading…</p>;

  return (
    <div>
      <Link href="/dashboard/runs" className="text-sm text-aegis hover:underline">
        ← Back to runs
      </Link>
      <div className="mt-4 mb-6 flex items-center gap-3">
        <h1 className="font-mono text-xl">{run.id.slice(0, 8)}</h1>
        <span className={`badge ${STATUS_COLORS[run.status] ?? "bg-slate-100"}`}>{run.status}</span>
      </div>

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
            {step.error_message && (
              <p className="text-sm text-red-600">{step.error_message}</p>
            )}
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
