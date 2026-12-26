"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { HumanReviewItem } from "@/lib/types";
import { StatusBadge } from "@/components/StatusBadge";

export default function OfficerReviewsPage() {
  const [reviews, setReviews] = useState<HumanReviewItem[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .listReviews()
      .then(setReviews)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load reviews."));
  }, []);

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-bold text-navy-800">Human Review Queue</h1>
      {error && (
        <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
          {error}
        </div>
      )}
      {reviews.length === 0 ? (
        <p className="text-sm text-slate-500">No human review requests in the queue.</p>
      ) : (
        <div className="space-y-3">
          {reviews.map((r) => (
            <div key={r.id} className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <Link
                  href={`/officer/grievances/${r.grievance_id}`}
                  className="font-mono text-xs font-semibold text-civic-600"
                >
                  {r.grievance_id}
                </Link>
                <StatusBadge value={r.decision} />
              </div>
              <p className="mt-2 text-sm text-slate-700">{r.review_reason}</p>
              <p className="mt-1 text-xs text-slate-400">
                Requested {new Date(r.requested_at).toLocaleString()}
              </p>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
