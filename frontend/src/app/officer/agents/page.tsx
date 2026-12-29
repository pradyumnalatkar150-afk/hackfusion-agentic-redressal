"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { ObservabilityTrace } from "@/lib/types";
import { StatusBadge } from "@/components/StatusBadge";

const LANGGRAPH_NODES = [
  "1. intake_validation_node",
  "2. classification_node",
  "3. category_master_lookup_node",
  "4. rag_evidence_retrieval_node",
  "5. duplicate_detection_node",
  "6. policy_evaluation_node",
  "7. sla_assessment_node",
  "8. department_routing_node",
  "9. action_authorization_node",
  "10. human_review_node (pause/resume)",
  "11. audit_and_response_node",
];

export default function AgentIntelligenceCenterPage() {
  const [obsStatus, setObsStatus] = useState<Record<string, unknown> | null>(null);
  const [traces, setTraces] = useState<ObservabilityTrace[]>([]);
  const [error, setError] = useState<string | null>(null);

  async function refresh() {
    setError(null);
    try {
      const [status, list] = await Promise.all([
        api.observabilityStatus(),
        api.observabilityTraces(20).catch(() => []),
      ]);
      setObsStatus(status);
      setTraces(list);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load agent intelligence status.");
    }
  }

  useEffect(() => {
    refresh();
  }, []);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-navy-800">Agent Intelligence Center</h1>
          <p className="text-sm text-slate-600">
            Real 11-node LangGraph StateGraph architecture, live observability status, and PII-redacted traces.
          </p>
        </div>
        <button
          type="button"
          onClick={refresh}
          className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-navy-800 hover:bg-slate-50"
        >
          Refresh Traces
        </button>
      </div>

      {error && (
        <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
          {error}
        </div>
      )}

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="text-xs font-medium text-slate-500">Observability Provider</div>
          <div className="mt-1 text-lg font-bold text-navy-800">
            {String(obsStatus?.provider ?? "langfuse")}
          </div>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="text-xs font-medium text-slate-500">Export Status</div>
          <div className="mt-2">
            <StatusBadge value={String(obsStatus?.status ?? "unknown")} />
          </div>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="text-xs font-medium text-slate-500">PII &amp; Secret Redaction</div>
          <div className="mt-1 text-lg font-bold text-emerald-700">
            {obsStatus?.pii_redaction_enabled ? "ON (Centralized)" : "OFF"}
          </div>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="text-xs font-medium text-slate-500">Sanitized Local Traces</div>
          <div className="mt-1 text-lg font-bold text-navy-800">
            {String(obsStatus?.local_sanitized_trace_count ?? 0)}
          </div>
        </div>
      </div>

      <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <h2 className="text-base font-semibold text-navy-800">
          LangGraph StateGraph Pipeline (11 Nodes)
        </h2>
        <div className="mt-4 grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
          {LANGGRAPH_NODES.map((node) => (
            <div
              key={node}
              className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 font-mono text-xs text-navy-800"
            >
              {node}
            </div>
          ))}
        </div>
      </div>

      <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <h2 className="text-base font-semibold text-navy-800">Recent Sanitized Workflow Traces</h2>
        {traces.length === 0 ? (
          <p className="mt-2 text-sm text-slate-500">
            No traces captured yet. Run a LangGraph workflow from an Officer Grievance detail page
            or execute a scenario in the Demo Centre.
          </p>
        ) : (
          <div className="mt-4 space-y-4">
            {traces.map((t) => (
              <div key={t.trace_id} className="rounded-lg border border-slate-200 p-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="font-mono text-xs font-bold text-navy-800">
                    {t.trace_id} • {t.name}
                  </div>
                  <div className="flex items-center gap-2">
                    <StatusBadge value={t.status} />
                    <span className="text-[11px] text-slate-500">
                      {t.exported_to_langfuse ? "Exported to Langfuse" : "Local sanitized buffer"}
                    </span>
                  </div>
                </div>
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {t.spans.map((sp) => (
                    <span
                      key={sp.span_id}
                      className="rounded bg-blue-50 px-2 py-0.5 font-mono text-[11px] text-blue-800"
                    >
                      {sp.stage_name}
                    </span>
                  ))}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
