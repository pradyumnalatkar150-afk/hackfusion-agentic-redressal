"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { AuditLogItem, NotificationItem } from "@/lib/types";
import { StatusBadge } from "@/components/StatusBadge";

export default function OfficerAuditPage() {
  const [audits, setAudits] = useState<AuditLogItem[]>([]);
  const [notifications, setNotifications] = useState<NotificationItem[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([api.listAuditLogs(), api.listNotifications()])
      .then(([a, n]) => {
        setAudits(a);
        setNotifications(n);
      })
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load logs."));
  }, []);

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-bold text-navy-800">Audit Logs &amp; Simulated Notifications</h1>
      {error && (
        <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
          {error}
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-2">
        <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
          <h2 className="text-base font-semibold text-navy-800">Recent Audit Logs</h2>
          <ul className="mt-3 space-y-2 text-xs">
            {audits.map((a) => (
              <li key={a.id} className="border-b border-slate-100 pb-2">
                <div className="font-semibold text-navy-800">
                  {a.action} <span className="font-normal text-slate-500">({a.actor_type})</span>
                </div>
                <div className="text-slate-600">{a.policy_reason}</div>
                <div className="text-slate-400">{new Date(a.created_at).toLocaleString()}</div>
              </li>
            ))}
          </ul>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
          <h2 className="text-base font-semibold text-navy-800">Simulated Notifications</h2>
          <ul className="mt-3 space-y-2 text-xs">
            {notifications.map((n) => (
              <li key={n.id} className="rounded-lg bg-slate-50 p-3">
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-navy-800">{n.channel}</span>
                  <StatusBadge value={n.status} />
                </div>
                <div className="mt-1 text-slate-600">{n.payload_preview}</div>
                <div className="mt-1 text-slate-400">{n.recipient_demo}</div>
              </li>
            ))}
          </ul>
        </div>
      </div>
    </div>
  );
}
