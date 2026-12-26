"use client";

import { use, useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { AuditLogItem, OperationalGrievance, SLAAssessment, StatusHistoryItem } from "@/lib/types";
import { StatusBadge } from "@/components/StatusBadge";

export default function OfficerGrievanceDetailPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = use(params);
  const [grievance, setGrievance] = useState<OperationalGrievance | null>(null);
  const [history, setHistory] = useState<StatusHistoryItem[]>([]);
  const [sla, setSla] = useState<SLAAssessment | null>(null);
  const [audits, setAudits] = useState<AuditLogItem[]>([]);
  const [wfMsg, setWfMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([
      api.getGrievance(id),
      api.getGrievanceHistory(id),
      api.slaForGrievance(id),
      api.listAuditLogs(id),
    ])
      .then(([g, h, s, a]) => {
        setGrievance(g);
        setHistory(h);
        setSla(s);
        setAudits(a);
      })
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load grievance."));
  }, [id]);

  async function handleRunWorkflow() {
    setWfMsg(null);
    setError(null);
    try {
      const res = await api.runWorkflow(id);
      setWfMsg(`Workflow executed: status=${String(res.status)}`);
      const [g, h, a] = await Promise.all([
        api.getGrievance(id),
        api.getGrievanceHistory(id),
        api.listAuditLogs(id),
      ]);
      setGrievance(g);
      setHistory(h);
      setAudits(a);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Workflow execution failed.");
    }
  }

  if (error) {
    return (
      <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
        {error}
      </div>
    );
  }
  if (!grievance) return <p className="text-sm text-slate-500">Loading grievance...</p>;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4 rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <div>
          <div className="flex items-center gap-3">
            <h1 className="font-mono text-xl font-bold text-navy-800">{grievance.reference_number}</h1>
            <StatusBadge value={grievance.status} />
            {grievance.sensitive && <StatusBadge value="SENSITIVE" />}
          </div>
          <p className="mt-2 text-sm text-slate-700">{grievance.complaint_text}</p>
          <p className="mt-2 text-xs text-slate-500">
            Category {grievance.category_id} • Dept {grievance.department_id} •{" "}
            {grievance.broad_location_locality}, {grievance.broad_location_taluka}
          </p>
        </div>
        <button
          type="button"
          onClick={handleRunWorkflow}
          className="rounded-lg bg-navy-800 px-4 py-2 text-xs font-semibold text-white hover:bg-navy-700"
        >
          Run Agentic Workflow
        </button>
      </div>

      {wfMsg && (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">
          {wfMsg}
        </div>
      )}

      {sla && (
        <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold text-navy-800">SLA Risk Assessment</h2>
            <StatusBadge value={sla.risk_level} />
          </div>
          <p className="mt-2 text-xs text-slate-600">
            State: <strong>{sla.sla_state}</strong> • Rule-based score: <strong>{sla.risk_score}</strong>{" "}
            ({sla.model_version})
          </p>
          <ul className="mt-2 list-disc pl-5 text-xs text-slate-600">
            {sla.contributing_factors.map((f) => (
              <li key={f}>{f}</li>
            ))}
          </ul>
        </div>
      )}

      <div className="grid gap-5 md:grid-cols-2">
        <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
          <h2 className="text-base font-semibold text-navy-800">Status History</h2>
          <ul className="mt-3 space-y-2 text-xs">
            {history.map((h) => (
              <li key={h.id} className="border-b border-slate-100 pb-2">
                <StatusBadge value={h.to_status} />{" "}
                <span className="ml-2 text-slate-600">{h.reason}</span>
              </li>
            ))}
          </ul>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
          <h2 className="text-base font-semibold text-navy-800">Audit Logs</h2>
          <ul className="mt-3 space-y-2 text-xs">
            {audits.map((a) => (
              <li key={a.id} className="border-b border-slate-100 pb-2">
                <span className="font-semibold text-navy-800">{a.action}</span> ({a.actor_type})
                <div className="text-slate-500">{a.policy_reason}</div>
              </li>
            ))}
          </ul>
        </div>
      </div>
    </div>
  );
}
