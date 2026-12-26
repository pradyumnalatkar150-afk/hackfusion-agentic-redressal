"use client";

import { useState } from "react";
import { api } from "@/lib/api";
import type { NotificationItem, OperationalGrievance, StatusHistoryItem } from "@/lib/types";
import { StatusBadge } from "@/components/StatusBadge";

export default function TrackGrievancePage() {
  const [grievanceId, setGrievanceId] = useState("");
  const [grievance, setGrievance] = useState<OperationalGrievance | null>(null);
  const [history, setHistory] = useState<StatusHistoryItem[]>([]);
  const [notifications, setNotifications] = useState<NotificationItem[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function handleLookup(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const id = grievanceId.trim();
      const [g, h, n] = await Promise.all([
        api.getGrievance(id),
        api.getGrievanceHistory(id),
        api.listNotifications(id),
      ]);
      setGrievance(g);
      setHistory(h);
      setNotifications(n);
    } catch (err) {
      setGrievance(null);
      setError(err instanceof Error ? err.message : "Grievance not found.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <h1 className="text-2xl font-bold text-navy-800">Track Grievance</h1>
      <form onSubmit={handleLookup} className="flex gap-2">
        <input
          value={grievanceId}
          onChange={(e) => setGrievanceId(e.target.value)}
          placeholder="Enter Grievance UUID"
          className="flex-1 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
          suppressHydrationWarning
          required
        />
        <button
          type="submit"
          disabled={loading}
          suppressHydrationWarning
          className="rounded-lg bg-navy-800 px-4 py-2 text-sm font-semibold text-white"
        >
          {loading ? "Searching..." : "Track"}
        </button>
      </form>

      {error && (
        <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
          {error}
        </div>
      )}

      {grievance && (
        <div className="space-y-5">
          <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="font-mono text-lg font-bold text-navy-800">
                {grievance.reference_number}
              </div>
              <StatusBadge value={grievance.status} />
            </div>
            <p className="mt-2 text-sm text-slate-700">{grievance.complaint_text}</p>
            <div className="mt-3 text-xs text-slate-500">
              {grievance.broad_location_locality}, {grievance.broad_location_taluka} • Department{" "}
              {grievance.department_id} • SLA {grievance.sla_days} days
            </div>
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
            <h2 className="text-base font-semibold text-navy-800">Status History</h2>
            <ul className="mt-3 space-y-2 text-sm">
              {history.map((h) => (
                <li key={h.id} className="flex items-center justify-between border-b border-slate-100 pb-2">
                  <span>
                    <StatusBadge value={h.to_status} />{" "}
                    <span className="ml-2 text-slate-600">{h.reason || "Status updated"}</span>
                  </span>
                  <span className="text-xs text-slate-400">
                    {new Date(h.created_at).toLocaleString()}
                  </span>
                </li>
              ))}
            </ul>
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
            <h2 className="text-base font-semibold text-navy-800">Notifications (Simulated)</h2>
            {notifications.length === 0 ? (
              <p className="mt-2 text-sm text-slate-500">No notifications recorded yet.</p>
            ) : (
              <ul className="mt-3 space-y-2 text-sm">
                {notifications.map((n) => (
                  <li key={n.id} className="rounded-lg bg-slate-50 p-3">
                    <div className="flex items-center justify-between">
                      <span className="font-medium text-navy-800">{n.channel}</span>
                      <StatusBadge value={n.status} />
                    </div>
                    <p className="mt-1 text-xs text-slate-600">{n.payload_preview}</p>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
