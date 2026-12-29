"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import {
  Mic,
  Square,
  Upload,
  FileAudio,
  CheckCircle2,
  AlertTriangle,
  Building2,
  MapPin,
  Languages,
  Printer,
} from "lucide-react";
import { api } from "@/lib/api";
import type {
  ConfirmDraftResponse,
  Department,
  GrievanceCategory,
  TextIntakeResponse,
  VoiceIntakeResponse,
} from "@/lib/types";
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
  const [audioPreviewUrl, setAudioPreviewUrl] = useState<string | null>(null);
  const [consent, setConsent] = useState(false);
  const [categories, setCategories] = useState<GrievanceCategory[]>([]);
  const [departments, setDepartments] = useState<Department[]>([]);

  // Live microphone recording state
  const [isRecording, setIsRecording] = useState(false);
  const [recordingSeconds, setRecordingSeconds] = useState(0);
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const timerRef = useRef<ReturnType<typeof setInterval> | null>(null);

  const [draftId, setDraftId] = useState<string | null>(null);
  const [voiceMeta, setVoiceMeta] = useState<VoiceIntakeResponse | null>(null);
  const [intake, setIntake] = useState<TextIntakeResponse | null>(null);
  const [categoryId, setCategoryId] = useState("");
  const [taluka, setTaluka] = useState("");
  const [locality, setLocality] = useState("");
  const [confirmed, setConfirmed] = useState<ConfirmDraftResponse | null>(null);

  const [loading, setLoading] = useState(false);
  const [voiceLoading, setVoiceLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([api.categories(), api.departments().catch(() => [])])
      .then(([rows, depts]) => {
        setCategories(rows);
        setDepartments(depts);
        if (rows.length === 0) {
          setError(
            "No categories are loaded in PostgreSQL yet. Import data/grievance_category_master.csv to populate categories."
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

    return () => {
      if (timerRef.current) clearInterval(timerRef.current);
      if (audioPreviewUrl) URL.revokeObjectURL(audioPreviewUrl);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function setSelectedAudio(file: File | null) {
    if (audioPreviewUrl) {
      URL.revokeObjectURL(audioPreviewUrl);
      setAudioPreviewUrl(null);
    }
    setVoiceFile(file);
    if (file) {
      setAudioPreviewUrl(URL.createObjectURL(file));
    }
  }

  async function startRecording() {
    setError(null);
    if (typeof navigator === "undefined" || !navigator.mediaDevices?.getUserMedia) {
      setError("Microphone recording is not supported in this browser. Please upload an audio file instead.");
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const preferredMime = MediaRecorder.isTypeSupported("audio/webm;codecs=opus")
        ? "audio/webm;codecs=opus"
        : MediaRecorder.isTypeSupported("audio/webm")
          ? "audio/webm"
          : "";
      const recorder = preferredMime
        ? new MediaRecorder(stream, { mimeType: preferredMime })
        : new MediaRecorder(stream);

      chunksRef.current = [];
      recorder.ondataavailable = (ev) => {
        if (ev.data && ev.data.size > 0) chunksRef.current.push(ev.data);
      };
      recorder.onstop = () => {
        const mime = recorder.mimeType || "audio/webm";
        const ext = mime.includes("ogg") ? ".ogg" : ".webm";
        const blob = new Blob(chunksRef.current, { type: mime.split(";")[0] });
        const recordedFile = new File([blob], `voice-complaint-${Date.now()}${ext}`, {
          type: mime.split(";")[0],
        });
        setSelectedAudio(recordedFile);
        stream.getTracks().forEach((track) => track.stop());
      };

      mediaRecorderRef.current = recorder;
      recorder.start();
      setIsRecording(true);
      setRecordingSeconds(0);
      timerRef.current = setInterval(() => {
        setRecordingSeconds((prev) => prev + 1);
      }, 1000);
    } catch (err) {
      setError(
        err instanceof Error
          ? `Could not access microphone: ${err.message}`
          : "Microphone permission denied."
      );
    }
  }

  function stopRecording() {
    if (mediaRecorderRef.current && mediaRecorderRef.current.state !== "inactive") {
      mediaRecorderRef.current.stop();
    }
    if (timerRef.current) {
      clearInterval(timerRef.current);
      timerRef.current = null;
    }
    setIsRecording(false);
  }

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

  async function handleVoiceExtract() {
    if (!voiceFile) {
      setError("Please record your complaint or upload an audio file first.");
      return;
    }
    if (!consent) {
      setError("Please check the audio processing consent box before transcribing.");
      return;
    }
    setError(null);
    setVoiceLoading(true);
    try {
      const draft = draftId ? { id: draftId } : await api.createDraft({});
      setDraftId(draft.id);
      const res = await api.intakeVoice(voiceFile, consent, draft.id);
      setVoiceMeta(res);
      setText(res.transcription);
      if (res.intake) {
        setIntake(res.intake);
        setCategoryId(res.intake.suggested_category_id || "");
        setLocality(res.intake.suggested_location || "");
      }
      if (!res.transcription) {
        setError("No speech was detected in the recording. Please try speaking clearly and re-recording.");
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Voice transcription and extraction failed.");
    } finally {
      setVoiceLoading(false);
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

  const selectedCategoryObj = categories.find((c) => c.category_id === categoryId) || null;

  if (confirmed) {
    const deptId = selectedCategoryObj?.department_id || null;
    const deptObj = deptId ? departments.find((d) => d.department_id === deptId) || null : null;
    const submittedLangCode =
      voiceMeta?.detected_language || intake?.detected_language || lang || "en";
    const langDisplayName =
      submittedLangCode === "mr"
        ? "Marathi (मराठी)"
        : submittedLangCode === "hi"
          ? "Hindi (हिन्दी)"
          : submittedLangCode === "mixed"
            ? "Mixed Language"
            : "English";
    const englishReport = intake?.normalized_description || text;

    return (
      <div className="mx-auto max-w-3xl space-y-6">
        <div className="rounded-xl border border-emerald-200 bg-white p-8 shadow-sm space-y-6">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <div className="flex items-center gap-2">
                <CheckCircle2 className="h-6 w-6 text-emerald-600" />
                <StatusBadge value={confirmed.status} />
              </div>
              <h1 className="mt-2 text-2xl font-bold text-navy-800">
                Final Grievance Submission Summary
              </h1>
              <p className="mt-1 text-sm text-slate-600">
                Your grievance has been officially registered. Save this summary for tracking.
              </p>
            </div>
            <button
              type="button"
              onClick={() => window.print()}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-navy-800 hover:bg-slate-50 print:hidden"
            >
              <Printer className="h-4 w-4" />
              Print Summary
            </button>
          </div>

          {/* IDs & Reference */}
          <div className="grid gap-4 rounded-lg border border-slate-200 bg-slate-50 p-4 sm:grid-cols-2">
            <div>
              <span className="block text-xs font-medium uppercase text-slate-500">
                Reference Number
              </span>
              <span className="mt-1 block font-mono text-lg font-bold text-navy-800">
                {confirmed.reference_number}
              </span>
            </div>
            <div>
              <span className="block text-xs font-medium uppercase text-slate-500">
                Grievance ID
              </span>
              <span className="mt-1 block break-all font-mono text-xs font-semibold text-slate-700">
                {confirmed.grievance_id}
              </span>
            </div>
          </div>

          {/* Department & Address */}
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="rounded-lg border border-slate-200 p-4 space-y-1">
              <div className="flex items-center gap-1.5 text-xs font-semibold uppercase text-slate-500">
                <Building2 className="h-4 w-4 text-civic-600" />
                Assigned Department
              </div>
              <div className="text-sm font-bold text-navy-800">
                {deptObj ? `${deptObj.department_name} (${deptObj.department_id})` : deptId || "Pending Assignment"}
              </div>
              {selectedCategoryObj && (
                <div className="text-xs text-slate-600">
                  {selectedCategoryObj.category} / {selectedCategoryObj.subcategory}
                </div>
              )}
              {selectedCategoryObj?.default_assignee && (
                <div className="text-xs text-slate-500">
                  Assignee: {selectedCategoryObj.default_assignee}
                </div>
              )}
              {selectedCategoryObj && (
                <div className="text-xs text-slate-500">
                  SLA Target: {selectedCategoryObj.sla_days} day(s)
                </div>
              )}
            </div>

            <div className="rounded-lg border border-slate-200 p-4 space-y-1">
              <div className="flex items-center gap-1.5 text-xs font-semibold uppercase text-slate-500">
                <MapPin className="h-4 w-4 text-civic-600" />
                Address of Situation
              </div>
              <div className="text-sm font-bold text-navy-800">{locality}</div>
              <div className="text-xs text-slate-600">Taluka: {taluka}</div>
              {intake?.suggested_location && intake.suggested_location !== locality && (
                <div className="text-xs text-slate-500">
                  Mentioned Location: {intake.suggested_location}
                </div>
              )}
            </div>
          </div>

          {/* Bilingual Report: Submitted Language & English */}
          <div className="space-y-3">
            <div className="flex items-center gap-1.5 text-xs font-semibold uppercase text-slate-500">
              <Languages className="h-4 w-4 text-civic-600" />
              Submitted Complaint Report (Bilingual)
            </div>
            <div className="grid gap-4 sm:grid-cols-2">
              <div className="rounded-lg border border-slate-200 bg-slate-50 p-4">
                <div className="text-xs font-semibold text-navy-800">
                  Submitted Language ({langDisplayName})
                </div>
                <p className="mt-2 whitespace-pre-wrap text-sm text-slate-700">{text}</p>
              </div>
              <div className="rounded-lg border border-blue-200 bg-blue-50/40 p-4">
                <div className="text-xs font-semibold text-navy-800">English Report</div>
                <p className="mt-2 whitespace-pre-wrap text-sm text-slate-700">{englishReport}</p>
              </div>
            </div>
          </div>

          {selectedCategoryObj &&
            (selectedCategoryObj.sensitive || selectedCategoryObj.identity_hiding) && (
              <div className="flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 p-3 text-xs text-red-800">
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
                <div>
                  <strong>Protected Case:</strong> This grievance is flagged for confidential human
                  review and will never be automatically closed by AI.
                </div>
              </div>
            )}

          <div className="flex flex-wrap gap-3 pt-2 print:hidden">
            <Link
              href="/citizen/track"
              className="rounded-lg bg-navy-800 px-4 py-2 text-sm font-semibold text-white hover:bg-navy-700"
            >
              Track Grievance Status
            </Link>
            <button
              type="button"
              onClick={() => {
                setConfirmed(null);
                setDraftId(null);
                setText("");
                setVoiceMeta(null);
                setIntake(null);
                setCategoryId("");
                setTaluka("");
                setLocality("");
                setSelectedAudio(null);
                setConsent(false);
              }}
              className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50"
            >
              Submit Another Grievance
            </button>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-navy-800">Submit a Grievance</h1>
        <p className="mt-1 text-sm text-slate-600">
          Type your complaint or speak in Marathi, Hindi, or English. Your original words are
          preserved, and nothing is submitted until you explicitly confirm below.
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

      {/* VOICE COMPLAINT SECTION (Record in browser OR Upload file) */}
      <section className="rounded-xl border border-blue-200 bg-gradient-to-br from-blue-50/60 to-white p-6 shadow-sm space-y-4">
        <div className="flex items-start justify-between gap-3">
          <div>
            <h2 className="flex items-center gap-2 text-base font-semibold text-navy-800">
              <FileAudio className="h-5 w-5 text-civic-600" />
              Voice Complaint (Marathi / Hindi / English)
            </h2>
            <p className="mt-0.5 text-xs text-slate-600">
              Record directly with your microphone or upload an audio file. We transcribe it with
              Sarvam AI and extract a structured noted form for your review.
            </p>
          </div>
          {isRecording && (
            <span className="inline-flex items-center gap-1.5 rounded-full bg-red-100 px-3 py-1 text-xs font-semibold text-red-700">
              <span className="h-2 w-2 animate-pulse rounded-full bg-red-600" />
              Recording {recordingSeconds}s
            </span>
          )}
        </div>

        <div className="grid gap-3 sm:grid-cols-2">
          {/* Option 1: Record Live */}
          <div className="rounded-lg border border-slate-200 bg-white p-4 space-y-2">
            <div className="text-xs font-semibold uppercase text-slate-500">Option 1: Record Now</div>
            {!isRecording ? (
              <button
                type="button"
                onClick={startRecording}
                disabled={voiceLoading || loading}
                className="inline-flex w-full items-center justify-center gap-2 rounded-lg bg-navy-800 px-4 py-2 text-xs font-semibold text-white hover:bg-navy-700 disabled:opacity-50"
              >
                <Mic className="h-4 w-4" />
                Start Recording
              </button>
            ) : (
              <button
                type="button"
                onClick={stopRecording}
                className="inline-flex w-full items-center justify-center gap-2 rounded-lg bg-red-600 px-4 py-2 text-xs font-semibold text-white hover:bg-red-700"
              >
                <Square className="h-4 w-4" />
                Stop Recording ({recordingSeconds}s)
              </button>
            )}
          </div>

          {/* Option 2: Upload Audio File */}
          <div className="rounded-lg border border-slate-200 bg-white p-4 space-y-2">
            <div className="flex items-center gap-1.5 text-xs font-semibold uppercase text-slate-500">
              <Upload className="h-3.5 w-3.5" />
              Option 2: Upload Audio File
            </div>
            <input
              type="file"
              accept=".wav,.mp3,.m4a,.ogg,.webm,audio/*"
              onChange={(e) => setSelectedAudio(e.target.files?.[0] || null)}
              className="block w-full text-xs text-slate-600"
            />
          </div>
        </div>

        {voiceFile && audioPreviewUrl && (
          <div className="rounded-lg border border-slate-200 bg-white p-3 space-y-2">
            <div className="flex items-center justify-between text-xs text-slate-600">
              <span className="font-medium text-navy-800">{voiceFile.name}</span>
              <span>{(voiceFile.size / 1024).toFixed(1)} KB</span>
            </div>
            <audio controls src={audioPreviewUrl} className="h-9 w-full" />
          </div>
        )}

        <label className="flex items-start gap-2 text-xs text-slate-700">
          <input
            type="checkbox"
            checked={consent}
            onChange={(e) => setConsent(e.target.checked)}
            className="mt-0.5"
          />
          <span>
            I consent to temporary audio processing for speech-to-text transcription. Raw audio is
            discarded immediately after transcription.
          </span>
        </label>

        <button
          type="button"
          onClick={handleVoiceExtract}
          disabled={!voiceFile || !consent || voiceLoading || isRecording}
          className="inline-flex items-center gap-2 rounded-lg bg-civic-600 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-50"
        >
          {voiceLoading ? "Transcribing & Extracting Form..." : "Transcribe & Convert to Noted Form"}
        </button>
      </section>

      {/* TEXT COMPLAINT SECTION */}
      <form
        onSubmit={handleAnalyzeText}
        className="space-y-4 rounded-xl border border-slate-200 bg-white p-6 shadow-sm"
      >
        <div className="flex items-center justify-between">
          <label className="block text-sm font-medium text-slate-800" htmlFor="complaint-text">
            Original Complaint Text {voiceMeta ? "(Populated from Voice — Editable)" : ""}
          </label>
          {voiceMeta && (
            <span className="text-xs font-medium text-emerald-700">
              Transcribed via {voiceMeta.transcription_provider}
            </span>
          )}
        </div>
        <textarea
          id="complaint-text"
          rows={4}
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder={activePlaceholder}
          className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-civic-500 focus:outline-none"
          required
        />
        <button
          type="submit"
          disabled={loading || voiceLoading}
          className="rounded-lg bg-navy-800 px-4 py-2 text-sm font-semibold text-white hover:bg-navy-700 disabled:opacity-50"
        >
          {loading ? "Processing..." : "Extract & Preview Noted Form"}
        </button>
      </form>

      {/* NOTED FORM (Extracted structured summary from voice/text) */}
      {(voiceMeta || intake) && (
        <section className="rounded-xl border border-emerald-200 bg-white p-6 shadow-sm space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="flex items-center gap-2 text-lg font-semibold text-navy-800">
              <CheckCircle2 className="h-5 w-5 text-emerald-600" />
              Noted Complaint Form (AI Extracted)
            </h2>
            {intake && <StatusBadge value={intake.route_policy.decision_status} />}
          </div>

          <div className="grid gap-3 rounded-lg bg-slate-50 p-4 text-xs sm:grid-cols-2">
            <div>
              <span className="block text-slate-500">Input Source</span>
              <span className="font-semibold text-navy-800">
                {voiceMeta ? `Voice (${voiceMeta.transcription_provider})` : "Typed Text"}
              </span>
            </div>
            <div>
              <span className="block text-slate-500">Detected Language</span>
              <span className="font-semibold uppercase text-navy-800">
                {voiceMeta?.detected_language || intake?.detected_language || "unknown"}
              </span>
            </div>
            {intake && (
              <>
                <div>
                  <span className="block text-slate-500">Suggested Category</span>
                  <span className="font-semibold text-navy-800">
                    {intake.suggested_category_id || "Needs selection"}
                  </span>
                </div>
                <div>
                  <span className="block text-slate-500">Suggested Urgency</span>
                  <span className="font-semibold text-navy-800">
                    {intake.suggested_urgency || "MEDIUM"}
                  </span>
                </div>
                <div>
                  <span className="block text-slate-500">Classification Confidence</span>
                  <span className="font-semibold text-navy-800">
                    {intake.classification_confidence !== null
                      ? `${Math.round(intake.classification_confidence * 100)}%`
                      : "Not available"}
                  </span>
                </div>
                <div>
                  <span className="block text-slate-500">Suggested Location</span>
                  <span className="font-semibold text-navy-800">
                    {intake.suggested_location || "Not mentioned"}
                  </span>
                </div>
                {intake.normalized_description && (
                  <div className="sm:col-span-2">
                    <span className="block text-slate-500">Normalized Summary (English)</span>
                    <span className="font-medium text-slate-800">
                      {intake.normalized_description}
                    </span>
                  </div>
                )}
              </>
            )}
          </div>

          {intake && (intake.sensitive || intake.identity_hiding) && (
            <div className="flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 p-3 text-xs text-red-800">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
              <div>
                <strong>Protected Case:</strong> This category is marked{" "}
                {intake.sensitive ? "Sensitive" : ""}{" "}
                {intake.identity_hiding ? "and Identity-Hiding" : ""}. It requires mandatory human
                review and can never be auto-closed by AI.
              </div>
            </div>
          )}

          {intake && intake.clarification_questions.length > 0 && (
            <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900">
              <div className="font-semibold">Clarification Requested</div>
              <ul className="mt-1 list-disc pl-5 text-xs space-y-1">
                {intake.clarification_questions.map((q) => (
                  <li key={q}>{q}</li>
                ))}
              </ul>
            </div>
          )}
        </section>
      )}

      {/* EDITABLE REVIEW & EXPLICIT CONFIRMATION */}
      <section className="space-y-4 rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <h2 className="text-lg font-semibold text-navy-800">Review &amp; Explicit Confirmation</h2>
        <p className="text-xs text-slate-500">
          You can correct any field below before confirming your submission.
        </p>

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
            {selectedCategoryObj && (
              <p className="mt-1 text-[11px] text-slate-500">
                SLA: {selectedCategoryObj.sla_days} day(s) • Assignee:{" "}
                {selectedCategoryObj.default_assignee || "Duty Officer"}
              </p>
            )}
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
          disabled={loading || voiceLoading || !draftId}
          className="rounded-lg bg-civic-600 px-5 py-2.5 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-50"
        >
          Confirm &amp; Submit Grievance
        </button>
      </section>
    </div>
  );
}
