"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { SLAAssessment } from "@/lib/types";
import { StatusBadge } from "@/components/StatusBadge";

export default function OfficerSLAPage() {
  const [items, setItems] = useState<SLAAssessment[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .slaAtRisk("LOW")
      .then(setItems)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load SLA data."));
  }, []);

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-bold text-navy-800">SLA Intelligence</h1>
      {error && (
        <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
          {error}
        </div>
      )}
      {items.length === 0 ? (
        <p className="text-sm text-slate-500">No active operational grievances assessed yet.</p>
      ) : (
        <div className="space-y-3">
          {items.map((a) => (
            <div key={a.grievance_id} className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <Link
                  href={`/officer/grievances/${a.grievance_id}`}
                  className="font-mono text-sm font-semibold text-civic-600"
                >
                  {a.reference_number}
                </Link>
                <div className="flex gap-2">
                  <StatusBadge value={a.sla_state} />
                  <StatusBadge value={a.risk_level} />
                </div>
              </div>
              <p className="mt-2 text-xs text-slate-600">
                Score: <strong>{a.risk_score}</strong> ({a.risk_score_type}) • Intervention:{" "}
                {a.recommended_intervention}
              </p>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
