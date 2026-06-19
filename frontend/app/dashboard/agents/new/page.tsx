"use client";

import { FormEvent, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { api, ApiError, Tool } from "@/lib/api";

export default function NewAgentPage() {
  const router = useRouter();
  const [tools, setTools] = useState<Tool[]>([]);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [systemPrompt, setSystemPrompt] = useState("You are a helpful autonomous agent.");
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    api.listTools().then(setTools).catch(() => setTools([]));
  }, []);

  function toggle(key: string) {
    setSelected((prev) => {
      const next = new Set(prev);
      next.has(key) ? next.delete(key) : next.add(key);
      return next;
    });
  }

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      await api.createAgent({
        name,
        description,
        system_prompt: systemPrompt,
        tool_keys: Array.from(selected),
      });
      router.push("/dashboard");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to create agent");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="max-w-xl">
      <h1 className="mb-6 text-2xl font-semibold">New agent</h1>
      <form onSubmit={onSubmit} className="card space-y-4">
        <label className="block">
          <span className="mb-1 block text-sm font-medium">Name</span>
          <input className="input" value={name} onChange={(e) => setName(e.target.value)} required />
        </label>
        <label className="block">
          <span className="mb-1 block text-sm font-medium">Description</span>
          <input
            className="input"
            value={description}
            onChange={(e) => setDescription(e.target.value)}
          />
        </label>
        <label className="block">
          <span className="mb-1 block text-sm font-medium">System prompt</span>
          <textarea
            className="input min-h-[100px]"
            value={systemPrompt}
            onChange={(e) => setSystemPrompt(e.target.value)}
          />
        </label>

        <div>
          <span className="mb-2 block text-sm font-medium">Tools</span>
          {tools.length === 0 ? (
            <p className="text-sm text-slate-500">
              No tools available. Seed them with <code>python -m app.seed</code>.
            </p>
          ) : (
            <div className="space-y-2">
              {tools.map((tool) => (
                <label key={tool.id} className="flex items-center gap-2 text-sm">
                  <input
                    type="checkbox"
                    checked={selected.has(tool.key)}
                    onChange={() => toggle(tool.key)}
                  />
                  <span className="font-medium">{tool.name}</span>
                  <span className="badge bg-slate-100 text-slate-600">{tool.risk_level}</span>
                </label>
              ))}
            </div>
          )}
        </div>

        {error && <p className="text-sm text-red-600">{error}</p>}

        <div className="flex gap-3">
          <button className="btn" disabled={loading}>
            {loading ? "Creating…" : "Create agent"}
          </button>
          <button type="button" className="btn-secondary" onClick={() => router.back()}>
            Cancel
          </button>
        </div>
      </form>
    </div>
  );
}
