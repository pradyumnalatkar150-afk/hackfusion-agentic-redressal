"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { DemoScenario } from "@/lib/types";
import { StatusBadge } from "@/components/StatusBadge";

export default function DemoCentrePage() {
  const [scenarios, setScenarios] = useState<DemoScenario[]>([]);
  const [runningId, setRunningId] = useState<string | null>(null);
  const [results, setResults] = useState<Record<string, Record<string, unknown>>>({});
  const [obsStatus, setObsStatus] = useState<Record<string, unknown> | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([api.demoScenarios(), api.observabilityStatus()])
      .then(([s, o]) => {
        setScenarios(s);
        setObsStatus(o);
      })
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load demo centre."));
  }, []);

  async function handleRun(scenarioId: string) {
    setError(null);
    setMessage(null);
    setRunningId(scenarioId);
    try {
      const res = await api.runDemoScenario(scenarioId);
      setResults((prev) => ({ ...prev, [scenarioId]: res }));
      setObsStatus(await api.observabilityStatus());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to execute scenario.");
    } finally {
      setRunningId(null);
    }
  }

  async function handleReset() {
    setError(null);
    setMessage(null);
    try {
      const report = await api.resetDemo();
      setResults({});
      setMessage(
        `Reset complete: deleted ${report.deleted_demo_grievances ?? 0} synthetic DEMO- grievance(s). Real data untouched.`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Reset failed.");
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-navy-800">GrievAI Judge Demo Centre</h1>
          <p className="mt-1 text-sm text-slate-600">
            Execute real backend workflows using synthetic DEMO- records only.
          </p>
        </div>
        <button
          type="button"
          onClick={handleReset}
          className="rounded-lg border border-red-300 bg-white px-4 py-2 text-sm font-semibold text-red-700 hover:bg-red-50"
        >
          Reset Demo Data
        </button>
      </div>

      {obsStatus && (
        <div className="rounded-lg border border-slate-200 bg-white px-4 py-3 text-xs text-slate-700">
          Observability: <strong>{String(obsStatus.provider)}</strong> • Status:{" "}
          <StatusBadge value={String(obsStatus.status)} /> • PII Redaction:{" "}
          <strong>{obsStatus.pii_redaction_enabled ? "ON" : "OFF"}</strong> • Sanitized Local Traces:{" "}
          <strong>{String(obsStatus.local_sanitized_trace_count ?? 0)}</strong>
        </div>
      )}

      {message && (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">
          {message}
        </div>
      )}
      {error && (
        <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
          {error}
        </div>
      )}

      <div className="grid gap-5 md:grid-cols-2">
        {scenarios.map((s) => {
          const res = results[s.id];
          return (
            <div key={s.id} className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm space-y-3">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <span className="text-xs font-semibold uppercase text-civic-600">
                    Scenario {s.code}
                  </span>
                  <h2 className="text-lg font-semibold text-navy-800">{s.title}</h2>
                </div>
                {res && <StatusBadge value={String(res.status || "OK")} />}
              </div>
              <p className="text-sm text-slate-600">{s.description}</p>
              <p className="text-xs text-slate-500">Expected: {s.expected_outcome}</p>
              <button
                type="button"
                onClick={() => handleRun(s.id)}
                disabled={runningId !== null}
                className="rounded-lg bg-navy-800 px-4 py-2 text-xs font-semibold text-white hover:bg-navy-700 disabled:opacity-50"
              >
                {runningId === s.id ? "Running..." : `Run Scenario ${s.code}`}
              </button>
              {res && (
                <div className="mt-3 rounded-lg bg-slate-50 p-3 text-xs font-mono text-slate-700 space-y-1">
                  <div>Run ID: {String(res.run_id)}</div>
                  <div>Trace ID: {String(res.trace_id)}</div>
                  <div>Human Review Required: {String(res.human_review_required)}</div>
                  {Array.isArray(res.reference_numbers) && res.reference_numbers.length > 0 && (
                    <div>Refs: {(res.reference_numbers as string[]).join(", ")}</div>
                  )}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
