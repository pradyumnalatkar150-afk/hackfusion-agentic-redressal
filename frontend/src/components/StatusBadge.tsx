export function StatusBadge({ value }: { value: string }) {
  const upper = (value || "").toUpperCase();
  let cls = "bg-slate-100 text-slate-700 border-slate-200";
  if (["RESOLVED", "CLOSED", "COMPLETED", "ALLOWED", "SUCCEEDED", "OK", "LOW"].includes(upper)) {
    cls = "bg-emerald-50 text-emerald-700 border-emerald-200";
  } else if (
    ["WAITING_HUMAN_REVIEW", "APPROACHING_DEADLINE", "MEDIUM", "UNDER_REVIEW", "PENDING", "AWAITING_CITIZEN_CONFIRMATION"].includes(upper)
  ) {
    cls = "bg-amber-50 text-amber-800 border-amber-200";
  } else if (["CRITICAL", "HIGH", "BREACHED", "DENIED", "FAILED", "ERROR", "ESCALATED"].includes(upper)) {
    cls = "bg-red-50 text-red-700 border-red-200";
  } else if (["SUBMITTED", "IN_PROGRESS", "ACTIVE", "SIMULATED"].includes(upper)) {
    cls = "bg-blue-50 text-blue-700 border-blue-200";
  }
  return (
    <span className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-medium ${cls}`}>
      {value}
    </span>
  );
}
