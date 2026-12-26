"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { ConfirmDraftResponse, GrievanceCategory, TextIntakeResponse } from "@/lib/types";
import { StatusBadge } from "@/components/StatusBadge";

const LANG_OPTIONS = [
  { code: "en", label: "English", placeholder: "Describe the civic issue and location..." },
  { code: "mr", label: "मराठी", placeholder: "तुमची तक्रार आणि ठिकाण लिहा..." },
  { code: "hi", label: "हिन्दी", placeholder: "अपनी शिकायत और स्थान लिखें..." },
];

export default function SubmitGrievancePage() {
  const [lang, setLang] = useState("en");
  const [text, setText] = useState("");
  const [voiceFile, setVoiceFile] = useState<File | null>(null);
  const [consent, setConsent] = useState(false);
  const [categories, setCategories] = useState<GrievanceCategory[]>([]);

  const [draftId, setDraftId] = useState<string | null>(null);
  const [intake, setIntake] = useState<TextIntakeResponse | null>(null);
  const [categoryId, setCategoryId] = useState("");
  const [taluka, setTaluka] = useState("");
  const [locality, setLocality] = useState("");
  const [confirmed, setConfirmed] = useState<ConfirmDraftResponse | null>(null);

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .categories()
      .then((rows) => {
        setCategories(rows);
        if (rows.length === 0) {
          setError(
            "No categories are loaded in PostgreSQL yet. Run a Demo Scenario on /demo (or import data/grievance_category_master.csv) to populate categories."
          );
        }
      })
      .catch((err) => {
        setError(
          err instanceof Error
            ? `Could not load categories from backend: ${err.message}`
            : "Could not load categories from backend."
        );
      });
  }, []);

  async function handleAnalyzeText(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const draft = draftId ? { id: draftId } : await api.createDraft({ complaint_text: text });
      setDraftId(draft.id);
      const res = await api.intakeText(text, draft.id);
      setIntake(res);
      setCategoryId(res.suggested_category_id || "");
      setLocality(res.suggested_location || "");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to analyze complaint.");
    } finally {
      setLoading(false);
    }
  }

  async function handleVoiceUpload() {
    if (!voiceFile) return;
    if (!consent) {
      setError("Please provide audio processing consent first.");
      return;
    }
    setError(null);
    setLoading(true);
    try {
      const draft = draftId ? { id: draftId } : await api.createDraft({});
      setDraftId(draft.id);
      const res = await api.intakeVoice(voiceFile, consent, draft.id);
      setText(res.transcription);
      if (res.intake) {
        setIntake(res.intake);
        setCategoryId(res.intake.suggested_category_id || "");
        setLocality(res.intake.suggested_location || "");
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Voice transcription failed.");
    } finally {
      setLoading(false);
    }
  }

  async function handleConfirmSubmit() {
    if (!draftId) return;
    if (!categoryId || !taluka.trim() || !locality.trim() || !text.trim()) {
      setError("Please complete complaint text, category, taluka, and locality before confirming.");
      return;
    }
    setError(null);
    setLoading(true);
    try {
      await api.updateDraft(draftId, {
        complaint_text: text,
        category_id: categoryId,
        broad_location_taluka: taluka,
        broad_location_locality: locality,
      });
      const res = await api.confirmDraft(draftId);
      setConfirmed(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Submission failed.");
    } finally {
      setLoading(false);
    }
  }

  const activePlaceholder =
    LANG_OPTIONS.find((l) => l.code === lang)?.placeholder || LANG_OPTIONS[0].placeholder;

  if (confirmed) {
    return (
      <div className="mx-auto max-w-2xl rounded-xl border border-emerald-200 bg-white p-8 shadow-sm">
        <StatusBadge value={confirmed.status} />
        <h1 className="mt-3 text-2xl font-bold text-navy-800">Grievance Confirmed &amp; Submitted</h1>
        <p className="mt-2 text-sm text-slate-600">
          Save your reference number to track status updates:
        </p>
        <div className="mt-4 rounded-lg bg-slate-50 p-4 font-mono text-lg font-semibold text-navy-800">
          {confirmed.reference_number}
        </div>
        <p className="mt-2 text-xs text-slate-500">Grievance ID: {confirmed.grievance_id}</p>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-navy-800">Submit a Grievance</h1>
        <p className="mt-1 text-sm text-slate-600">
          Your original complaint text is preserved. Nothing is submitted until you explicitly
          confirm below.
        </p>
      </div>

      <div className="flex gap-2">
        {LANG_OPTIONS.map((opt) => (
          <button
            key={opt.code}
            type="button"
            onClick={() => setLang(opt.code)}
            className={`rounded-md border px-3 py-1.5 text-sm font-medium ${
              lang === opt.code
                ? "border-navy-800 bg-navy-800 text-white"
                : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
            }`}
          >
            {opt.label}
          </button>
        ))}
      </div>

      {error && (
        <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
          {error}
        </div>
      )}

      <form onSubmit={handleAnalyzeText} className="space-y-4 rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <label className="block text-sm font-medium text-slate-800" htmlFor="complaint-text">
          Complaint Description
        </label>
        <textarea
          id="complaint-text"
          rows={4}
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder={activePlaceholder}
          className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-civic-500 focus:outline-none"
          required
        />

        <div className="rounded-lg border border-dashed border-slate-300 bg-slate-50 p-4 space-y-3">
          <div className="text-sm font-medium text-slate-800">Optional: Voice Upload (MR / HI / EN)</div>
          <input
            type="file"
            accept=".wav,.mp3,.m4a,.ogg,.webm"
            onChange={(e) => setVoiceFile(e.target.files?.[0] || null)}
            className="block w-full text-xs text-slate-600"
          />
          <label className="flex items-start gap-2 text-xs text-slate-600">
            <input
              type="checkbox"
              checked={consent}
              onChange={(e) => setConsent(e.target.checked)}
              className="mt-0.5"
            />
            I consent to temporary audio processing for transcription. Raw audio is not retained.
          </label>
          <button
            type="button"
            onClick={handleVoiceUpload}
            disabled={!voiceFile || loading}
            className="rounded-md border border-civic-600 px-3 py-1.5 text-xs font-semibold text-civic-600 disabled:opacity-50"
          >
            Transcribe Voice
          </button>
        </div>

        <button
          type="submit"
          disabled={loading}
          className="rounded-lg bg-navy-800 px-4 py-2 text-sm font-semibold text-white hover:bg-navy-700 disabled:opacity-50"
        >
          {loading ? "Processing..." : "Extract & Preview Details"}
        </button>
      </form>

      <section className="space-y-4 rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <div className="flex items-center justify-between">
          <h2 className="text-lg font-semibold text-navy-800">Review &amp; Explicit Confirmation</h2>
          {intake && <StatusBadge value={intake.route_policy.decision_status} />}
        </div>

        {intake && intake.clarification_questions.length > 0 && (
          <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900">
            <div className="font-semibold">Clarification Requested</div>
            <ul className="mt-1 list-disc pl-5">
              {intake.clarification_questions.map((q) => (
                <li key={q}>{q}</li>
              ))}
            </ul>
          </div>
        )}

        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <label className="block text-xs font-medium text-slate-600" htmlFor="cat-select">
              Category
            </label>
            <select
              id="cat-select"
              value={categoryId}
              onChange={(e) => setCategoryId(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            >
              <option value="">Select category...</option>
              {categories.map((c) => (
                <option key={c.category_id} value={c.category_id}>
                  {c.category_id} — {c.category} / {c.subcategory}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-600" htmlFor="taluka">
              Taluka
            </label>
            <input
              id="taluka"
              value={taluka}
              onChange={(e) => setTaluka(e.target.value)}
              placeholder="e.g. Nanded"
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div className="sm:col-span-2">
            <label className="block text-xs font-medium text-slate-600" htmlFor="locality">
              Locality
            </label>
            <input
              id="locality"
              value={locality}
              onChange={(e) => setLocality(e.target.value)}
              placeholder="e.g. Shivaji Nagar"
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
        </div>

        <button
          type="button"
          onClick={handleConfirmSubmit}
          disabled={loading || !draftId}
          className="rounded-lg bg-civic-600 px-5 py-2.5 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-50"
        >
          Confirm &amp; Submit Grievance
        </button>
      </section>
    </div>
  );
}
