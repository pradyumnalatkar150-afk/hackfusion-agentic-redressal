"use client";

import Link from "next/link";
import { ShieldCheck } from "lucide-react";

export function Navbar() {
  return (
    <header className="sticky top-0 z-30 border-b border-slate-200 bg-white/95 backdrop-blur">
      <div className="mx-auto flex max-w-7xl items-center justify-between px-4 py-3 sm:px-6">
        <Link href="/" className="flex items-center gap-2 text-navy-800">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-navy-800 text-white">
            <ShieldCheck className="h-5 w-5" />
          </div>
          <div className="leading-tight">
            <span className="block text-base font-bold tracking-tight">GrievAI</span>
            <span className="block text-[11px] font-medium text-slate-500">
              Agentic Civic Redressal
            </span>
          </div>
        </Link>
        <nav className="flex items-center gap-1 text-sm font-medium sm:gap-2">
          <Link href="/citizen" className="rounded-md px-3 py-1.5 text-slate-700 hover:bg-slate-100">
            Citizen
          </Link>
          <Link href="/officer" className="rounded-md px-3 py-1.5 text-slate-700 hover:bg-slate-100">
            Officer
          </Link>
          <Link
            href="/officer/agents"
            className="rounded-md px-3 py-1.5 text-slate-700 hover:bg-slate-100"
          >
            Agent Center
          </Link>
          <Link
            href="/demo"
            className="rounded-md bg-civic-50 px-3 py-1.5 text-civic-600 hover:bg-blue-100"
          >
            Demo Centre
          </Link>
        </nav>
      </div>
    </header>
  );
}
