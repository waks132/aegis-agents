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

export default function RunsPage() {
  const [runs, setRuns] = useState<Run[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .listRuns()
      .then(setRuns)
      .catch((err) => setError(err instanceof ApiError ? err.message : "Failed to load runs"))
      .finally(() => setLoading(false));
  }, []);

  return (
    <div>
      <h1 className="mb-6 text-2xl font-semibold">Runs</h1>
      {error && <p className="mb-4 text-sm text-red-600">{error}</p>}
      {loading ? (
        <p className="text-slate-500">Loading…</p>
      ) : runs.length === 0 ? (
        <div className="card text-center text-slate-500">No runs yet.</div>
      ) : (
        <div className="space-y-2">
          {runs.map((run) => (
            <Link
              key={run.id}
              href={`/dashboard/run?id=${run.id}`}
              className="card flex items-center justify-between hover:border-aegis"
            >
              <span className="font-mono text-sm text-slate-600">{run.id.slice(0, 8)}</span>
              <span className="text-sm text-slate-400">
                {new Date(run.created_at).toLocaleString()}
              </span>
              <span className={`badge ${STATUS_COLORS[run.status] ?? "bg-slate-100"}`}>
                {run.status}
              </span>
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}
