const BASE_URL =
  process.env.NEXT_PUBLIC_API_BASE_URL?.replace(/\/$/, "") || "http://localhost:8000";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE_URL}${path}`, {
    cache: "no-store",
    ...init,
    headers: {
      ...(init?.body instanceof FormData ? {} : { "Content-Type": "application/json" }),
      ...(init?.headers || {}),
    },
  });
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const data = await res.json();
      if (data?.detail) detail = String(data.detail);
    } catch {
      // ignore non-JSON body
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export const api = {
  health: () => request<{ status: string; database?: string }>("/api/v1/health"),
  categories: () => request<import("./types").GrievanceCategory[]>("/api/v1/categories"),
  departments: () => request<import("./types").Department[]>("/api/v1/departments"),
  metrics: () => request<import("./types").MetricsResponse>("/api/v1/metrics"),

  intakeText: (text: string, draftId?: string) =>
    request<import("./types").TextIntakeResponse>("/api/v1/intake/text", {
      method: "POST",
      body: JSON.stringify({ text, source: "text", draft_id: draftId || null }),
    }),

  intakeVoice: (file: File, consentGiven: boolean, draftId?: string) => {
    const fd = new FormData();
    fd.append("file", file);
    fd.append("consent_given", String(consentGiven));
    if (draftId) fd.append("draft_id", draftId);
    return request<import("./types").VoiceIntakeResponse>("/api/v1/intake/voice", {
      method: "POST",
      body: fd,
    });
  },

  createDraft: (payload: Record<string, unknown>) =>
    request<import("./types").DraftResponse>("/api/v1/drafts", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  updateDraft: (draftId: string, payload: Record<string, unknown>) =>
    request<import("./types").DraftResponse>(`/api/v1/drafts/${draftId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  confirmDraft: (draftId: string) =>
    request<import("./types").ConfirmDraftResponse>(`/api/v1/drafts/${draftId}/confirm`, {
      method: "POST",
    }),

  listGrievances: (params = "") =>
    request<import("./types").OperationalGrievancePage>(`/api/v1/grievances${params}`),

  getGrievance: (id: string) =>
    request<import("./types").OperationalGrievance>(`/api/v1/grievances/${id}`),

  getGrievanceHistory: (id: string) =>
    request<import("./types").StatusHistoryItem[]>(`/api/v1/grievances/${id}/history`),

  slaOverview: () => request<import("./types").SLAOverview>("/api/v1/sla/overview"),
  slaAtRisk: (minRisk = "MEDIUM") =>
    request<import("./types").SLAAssessment[]>(`/api/v1/sla/at-risk?min_risk=${minRisk}`),
  slaForGrievance: (id: string) =>
    request<import("./types").SLAAssessment>(`/api/v1/sla/grievances/${id}`),

  listReviews: () => request<import("./types").HumanReviewItem[]>("/api/v1/reviews"),
  listAuditLogs: (grievanceId?: string) =>
    request<import("./types").AuditLogItem[]>(
      grievanceId ? `/api/v1/audit-logs?grievance_id=${grievanceId}` : "/api/v1/audit-logs"
    ),
  listNotifications: (grievanceId?: string) =>
    request<import("./types").NotificationItem[]>(
      grievanceId ? `/api/v1/notifications?grievance_id=${grievanceId}` : "/api/v1/notifications"
    ),

  runWorkflow: (grievanceId: string, classificationConfidence: number | null = null) =>
    request<Record<string, unknown>>(`/api/v1/workflows/grievances/${grievanceId}/run`, {
      method: "POST",
      body: JSON.stringify({ classification_confidence: classificationConfidence }),
    }),

  listActionsForGrievance: (grievanceId: string) =>
    request<import("./types").ActionExecutionItem[]>(`/api/v1/grievances/${grievanceId}/actions`),

  confirmResolution: (grievanceId: string, reason?: string) =>
    request<import("./types").CitizenDispute>(
      `/api/v1/grievances/${grievanceId}/confirm-resolution`,
      {
        method: "POST",
        body: JSON.stringify({ reason: reason || "Citizen confirmed resolution." }),
      }
    ),

  disputeResolution: (grievanceId: string, reason: string) =>
    request<import("./types").CitizenDispute>(
      `/api/v1/grievances/${grievanceId}/dispute`,
      {
        method: "POST",
        body: JSON.stringify({ reason }),
      }
    ),

  listDisputes: (grievanceId: string) =>
    request<import("./types").CitizenDispute[]>(`/api/v1/grievances/${grievanceId}/disputes`),

  ragSearch: (query: string, categoryId?: string) =>
    request<import("./types").RagSearchResponse>("/api/v1/rag/search", {
      method: "POST",
      body: JSON.stringify({ query, category_id: categoryId || null, top_k: 5 }),
    }),

  resumeWorkflow: (
    runId: string,
    payload: { decision: "APPROVE" | "REJECT" | "MODIFY"; reviewer_id?: string; reviewer_notes?: string }
  ) =>
    request<Record<string, unknown>>(`/api/v1/workflows/${runId}/resume`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  demoScenarios: () => request<import("./types").DemoScenario[]>("/api/v1/demo/scenarios"),
  runDemoScenario: (scenarioId: string) =>
    request<Record<string, unknown>>(`/api/v1/demo/scenarios/${scenarioId}/run`, {
      method: "POST",
    }),
  resetDemo: () =>
    request<Record<string, number>>("/api/v1/demo/reset", { method: "POST" }),
  observabilityStatus: () => request<Record<string, unknown>>("/api/v1/observability/status"),
  observabilityTraces: (limit = 20) =>
    request<import("./types").ObservabilityTrace[]>(`/api/v1/observability/traces?limit=${limit}`),
};
