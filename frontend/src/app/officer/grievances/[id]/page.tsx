"use client";

import { use, useEffect, useState } from "react";
import { api } from "@/lib/api";
import type {
  ActionExecutionItem,
  AuditLogItem,
  GrievanceCategory,
  OperationalGrievance,
  RagSearchResponse,
  SLAAssessment,
  StatusHistoryItem,
} from "@/lib/types";
import { StatusBadge } from "@/components/StatusBadge";

export default function OfficerGrievanceDetailPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = use(params);
  const [grievance, setGrievance] = useState<OperationalGrievance | null>(null);
  const [categoryInfo, setCategoryInfo] = useState<GrievanceCategory | null>(null);
  const [history, setHistory] = useState<StatusHistoryItem[]>([]);
  const [sla, setSla] = useState<SLAAssessment | null>(null);
  const [audits, setAudits] = useState<AuditLogItem[]>([]);
  const [actions, setActions] = useState<ActionExecutionItem[]>([]);
  const [rag, setRag] = useState<RagSearchResponse | null>(null);
  const [ragBusy, setRagBusy] = useState(false);
  const [wfMsg, setWfMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([
      api.getGrievance(id),
      api.getGrievanceHistory(id),
      api.slaForGrievance(id),
      api.listAuditLogs(id),
      api.categories(),
      api.listActionsForGrievance(id).catch(() => []),
    ])
      .then(([g, h, s, a, cats, acts]) => {
        setGrievance(g);
        setHistory(h);
        setSla(s);
        setAudits(a);
        setCategoryInfo(cats.find((c) => c.category_id === g.category_id) || null);
        setActions(acts);
      })
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load grievance."));
  }, [id]);

  async function handleRunWorkflow() {
    setWfMsg(null);
    setError(null);
    try {
      const res = await api.runWorkflow(id);
      setWfMsg(`LangGraph 11-node workflow executed: status=${String(res.status)}`);
      const [g, h, a, acts] = await Promise.all([
        api.getGrievance(id),
        api.getGrievanceHistory(id),
        api.listAuditLogs(id),
        api.listActionsForGrievance(id).catch(() => []),
      ]);
      setGrievance(g);
      setHistory(h);
      setAudits(a);
      setActions(acts);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Workflow execution failed.");
    }
  }

  async function handleRagSearch() {
    if (!grievance) return;
    setRagBusy(true);
    setError(null);
    try {
      const res = await api.ragSearch(grievance.complaint_text, grievance.category_id);
      setRag(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Historical evidence search failed.");
    } finally {
      setRagBusy(false);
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
          {categoryInfo && (
            <p className="mt-1 text-xs text-slate-600">
              Default Assignee:{" "}
              <strong>{categoryInfo.default_assignee || "Unassigned (Human triage)"}</strong> •
              Auto-Resolution Allowed:{" "}
              <strong>{categoryInfo.ai_auto_close_allowed ? "Yes" : "No (Mandatory Human Review)"}</strong>
            </p>
          )}
        </div>
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            disabled={ragBusy}
            onClick={handleRagSearch}
            className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-xs font-semibold text-navy-800 hover:bg-slate-50 disabled:opacity-50"
          >
            {ragBusy ? "Searching RAG..." : "Retrieve Historical Evidence"}
          </button>
          <button
            type="button"
            onClick={handleRunWorkflow}
            className="rounded-lg bg-navy-800 px-4 py-2 text-xs font-semibold text-white hover:bg-navy-700"
          >
            Run LangGraph Workflow
          </button>
        </div>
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

      <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <h2 className="text-base font-semibold text-navy-800">
          Centralized Action Executions (Policy-Checked)
        </h2>
        {actions.length === 0 ? (
          <p className="mt-2 text-xs text-slate-500">
            No action execution records yet. Run the LangGraph workflow to execute policy-checked actions.
          </p>
        ) : (
          <ul className="mt-3 space-y-2 text-xs">
            {actions.map((act) => (
              <li key={act.id} className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-2">
                <span>
                  <strong className="text-navy-800">{act.action_type}</strong> ({act.actor_type}) •
                  Policy: {act.policy_decision} • Auth: {act.authorization_result}
                </span>
                <StatusBadge value={act.execution_status} />
              </li>
            ))}
          </ul>
        )}
      </div>

      {rag && (
        <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold text-navy-800">
              Historical Evidence (RAG — Supporting Evidence Only)
            </h2>
            <StatusBadge value={rag.retrieval_quality} />
          </div>
          {rag.evidence_summary?.weak_evidence_warning && (
            <div className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800">
              {rag.evidence_summary.weak_evidence_warning}
            </div>
          )}
          <p className="text-xs text-slate-500 italic">
            {rag.evidence_summary?.non_authoritative_note}
          </p>
          {rag.evidence_summary?.historical_facts?.length > 0 && (
            <ul className="list-disc pl-5 space-y-1 text-xs text-slate-700">
              {rag.evidence_summary.historical_facts.map((fact, idx) => (
                <li key={idx}>{fact}</li>
              ))}
            </ul>
          )}
          {rag.retrieved_cases.length > 0 && (
            <ul className="mt-3 space-y-2 text-xs">
              {rag.retrieved_cases.map((c) => (
                <li key={c.grievance_id} className="rounded-lg bg-slate-50 p-3">
                  <div className="flex items-center justify-between font-mono font-semibold text-navy-800">
                    <span>{c.grievance_id} ({c.category_id})</span>
                    <span>Similarity: {Number(c.similarity_score ?? 0).toFixed(3)}</span>
                  </div>
                  <p className="mt-1 text-slate-700">{c.complaint_text}</p>
                  {c.resolution_text && (
                    <p className="mt-1 text-slate-500">Resolution: {c.resolution_text}</p>
                  )}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}
