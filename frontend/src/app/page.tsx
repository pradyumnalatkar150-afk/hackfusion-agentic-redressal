import Link from "next/link";
import { ArrowRight, ClipboardList, FlaskConical, ShieldCheck, UserCheck } from "lucide-react";

export default function HomePage() {
  return (
    <div className="space-y-10">
      <section className="rounded-2xl bg-navy-800 px-6 py-12 text-white shadow-sm sm:px-10">
        <div className="max-w-3xl space-y-4">
          <div className="inline-flex items-center gap-2 rounded-full bg-white/10 px-3 py-1 text-xs font-medium text-blue-100">
            <ShieldCheck className="h-4 w-4" />
            Deterministic Policy-Gated • Marathi, Hindi &amp; English
          </div>
          <h1 className="text-3xl font-bold tracking-tight sm:text-4xl">
            GrievAI Civic Grievance Redressal
          </h1>
          <p className="text-base text-slate-200 sm:text-lg">
            Submit grievances by text or voice, review AI-structured details with full transparency,
            and route cases under non-overridable safety policies with complete audit trails.
          </p>
          <div className="flex flex-wrap gap-3 pt-2">
            <Link
              href="/citizen/submit"
              className="inline-flex items-center gap-2 rounded-lg bg-civic-500 px-5 py-2.5 text-sm font-semibold text-white hover:bg-blue-600"
            >
              Submit a Grievance <ArrowRight className="h-4 w-4" />
            </Link>
            <Link
              href="/officer"
              className="inline-flex items-center gap-2 rounded-lg bg-white/10 px-5 py-2.5 text-sm font-semibold text-white hover:bg-white/20"
            >
              Officer Dashboard
            </Link>
          </div>
        </div>
      </section>

      <section className="grid gap-5 md:grid-cols-3">
        <Link
          href="/citizen"
          className="group rounded-xl border border-slate-200 bg-white p-6 shadow-sm transition hover:border-civic-500"
        >
          <ClipboardList className="h-7 w-7 text-civic-600" />
          <h2 className="mt-4 text-lg font-semibold text-navy-800">Citizen Portal</h2>
          <p className="mt-1.5 text-sm text-slate-600">
            File complaints in Marathi, Hindi, or English, upload voice notes, review &amp; confirm
            before submission, and track status history.
          </p>
        </Link>
        <Link
          href="/officer"
          className="group rounded-xl border border-slate-200 bg-white p-6 shadow-sm transition hover:border-civic-500"
        >
          <UserCheck className="h-7 w-7 text-civic-600" />
          <h2 className="mt-4 text-lg font-semibold text-navy-800">Officer Dashboard</h2>
          <p className="mt-1.5 text-sm text-slate-600">
            Monitor live metrics, SLA risks, historical evidence citations, human review queues,
            audit logs, and simulated notifications.
          </p>
        </Link>
        <Link
          href="/demo"
          className="group rounded-xl border border-slate-200 bg-white p-6 shadow-sm transition hover:border-civic-500"
        >
          <FlaskConical className="h-7 w-7 text-civic-600" />
          <h2 className="mt-4 text-lg font-semibold text-navy-800">Judge Demo Centre</h2>
          <p className="mt-1.5 text-sm text-slate-600">
            Execute all five repeatable synthetic scenarios, inspect sanitized traces, and reset
            demo records safely.
          </p>
        </Link>
      </section>
    </div>
  );
}
