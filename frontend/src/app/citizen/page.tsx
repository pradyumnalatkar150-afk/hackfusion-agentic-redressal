import Link from "next/link";
import { FilePlus2, Search } from "lucide-react";

export default function CitizenDashboardPage() {
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-navy-800">Citizen Portal</h1>
        <p className="mt-1 text-sm text-slate-600">
          Submit a new grievance in Marathi, Hindi, or English, or track an existing reference.
        </p>
      </div>
      <div className="grid gap-5 sm:grid-cols-2">
        <Link
          href="/citizen/submit"
          className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm hover:border-civic-500"
        >
          <FilePlus2 className="h-7 w-7 text-civic-600" />
          <h2 className="mt-3 text-lg font-semibold text-navy-800">Submit New Grievance</h2>
          <p className="mt-1 text-sm text-slate-600">
            Type or upload voice audio. You review and explicitly confirm every detail before
            submission.
          </p>
        </Link>
        <Link
          href="/citizen/track"
          className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm hover:border-civic-500"
        >
          <Search className="h-7 w-7 text-civic-600" />
          <h2 className="mt-3 text-lg font-semibold text-navy-800">Track Grievance Status</h2>
          <p className="mt-1 text-sm text-slate-600">
            View live status history and citizen-safe notifications by grievance ID.
          </p>
        </Link>
      </div>
    </div>
  );
}
