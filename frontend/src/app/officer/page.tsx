"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Bar, BarChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "@/lib/api";
import type { MetricsResponse, OperationalGrievance, SLAOverview } from "@/lib/types";
import { StatusBadge } from "@/components/StatusBadge";

export default function OfficerDashboardPage() {
  const [metrics, setMetrics] = useState<MetricsResponse | null>(null);
  const [sla, setSla] = useState<SLAOverview | null>(null);
  const [grievances, setGrievances] = useState<OperationalGrievance[]>([]);
  const [statusFilter, setStatusFilter] = useState("");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([
      api.metrics(),
      api.slaOverview(),
      api.listGrievances(statusFilter ? `?status=${statusFilter}&page_size=20` : "?page_size=20"),
    ])
      .then(([m, s, g]) => {
        setMetrics(m);
        setSla(s);
        setGrievances(g.items);
      })
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load dashboard."));
  }, [statusFilter]);

  const deptChartData = metrics
    ? Object.entries(metrics.by_department)
        .slice(0, 8)
        .map(([dept, count]) => ({ dept, count }))
    : [];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-navy-800">Officer Dashboard</h1>
          <p className="text-sm text-slate-600">Live PostgreSQL metrics, SLA risks, and active cases.</p>
        </div>
        <div className="flex flex-wrap gap-2 text-xs font-semibold">
          <Link href="/officer/reviews" className="rounded-lg border border-slate-200 bg-white px-3 py-2 hover:bg-slate-50">
            Human Review Queue
          </Link>
          <Link href="/officer/sla" className="rounded-lg border border-slate-200 bg-white px-3 py-2 hover:bg-slate-50">
            SLA Intelligence
          </Link>
          <Link href="/officer/audit" className="rounded-lg border border-slate-200 bg-white px-3 py-2 hover:bg-slate-50">
            Audit &amp; Notifications
          </Link>
        </div>
      </div>

      {error && (
        <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
          {error}
        </div>
      )}

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="text-xs font-medium text-slate-500">Operational Grievances</div>
          <div className="mt-1 text-2xl font-bold text-navy-800">{sla?.total_operational ?? "—"}</div>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="text-xs font-medium text-slate-500">Historical Records</div>
          <div className="mt-1 text-2xl font-bold text-navy-800">
            {metrics?.total_historical_grievances ?? "—"}
          </div>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="text-xs font-medium text-slate-500">SLA Breached</div>
          <div className="mt-1 text-2xl font-bold text-red-700">{sla?.breached ?? "—"}</div>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="text-xs font-medium text-slate-500">Open SLA Alerts</div>
          <div className="mt-1 text-2xl font-bold text-amber-700">{sla?.open_alerts ?? "—"}</div>
        </div>
      </div>

      {deptChartData.length > 0 && (
        <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
          <h2 className="text-base font-semibold text-navy-800">Historical Volume by Department</h2>
          <div className="mt-4 h-56 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={deptChartData}>
                <XAxis dataKey="dept" tick={{ fontSize: 12 }} />
                <YAxis tick={{ fontSize: 12 }} />
                <Tooltip />
                <Bar dataKey="count" fill="#1d4ed8" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      )}

      <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-base font-semibold text-navy-800">Recent Operational Grievances</h2>
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded-md border border-slate-300 px-2.5 py-1 text-xs"
          >
            <option value="">All Statuses</option>
            <option value="SUBMITTED">SUBMITTED</option>
            <option value="UNDER_REVIEW">UNDER_REVIEW</option>
            <option value="IN_PROGRESS">IN_PROGRESS</option>
            <option value="ESCALATED">ESCALATED</option>
            <option value="RESOLVED">RESOLVED</option>
          </select>
        </div>

        {grievances.length === 0 ? (
          <p className="mt-4 text-sm text-slate-500">
            No operational grievances found. Submit one via the Citizen Portal or run a scenario in
            the Demo Centre.
          </p>
        ) : (
          <div className="mt-4 overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-slate-200 text-xs uppercase text-slate-500">
                <tr>
                  <th className="py-2 pr-4">Reference</th>
                  <th className="py-2 pr-4">Category</th>
                  <th className="py-2 pr-4">Dept</th>
                  <th className="py-2 pr-4">Priority</th>
                  <th className="py-2 pr-4">Status</th>
                  <th className="py-2">Sensitive</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {grievances.map((g) => (
                  <tr key={g.id} className="hover:bg-slate-50">
                    <td className="py-2.5 pr-4 font-mono text-xs font-semibold text-civic-600">
                      <Link href={`/officer/grievances/${g.id}`}>{g.reference_number}</Link>
                    </td>
                    <td className="py-2.5 pr-4 text-xs">{g.category_id}</td>
                    <td className="py-2.5 pr-4 text-xs">{g.department_id}</td>
                    <td className="py-2.5 pr-4">
                      <StatusBadge value={g.priority} />
                    </td>
                    <td className="py-2.5 pr-4">
                      <StatusBadge value={g.status} />
                    </td>
                    <td className="py-2.5 text-xs">{g.sensitive ? "Yes (Protected)" : "No"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
