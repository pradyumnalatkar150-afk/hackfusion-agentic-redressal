export interface Department {
  department_id: string;
  department_name: string;
  service_scope: string;
  jurisdiction_type: string;
  jurisdiction_mapping: string;
  contact_channel: string;
  is_real_contact: boolean | null;
}

export interface GrievanceCategory {
  category_id: string;
  category: string;
  subcategory: string;
  department_id: string;
  responsible_department_id?: string | null;
  default_assignee?: string | null;
  default_priority: string;
  sla_days: number;
  sensitive: boolean;
  identity_hiding: boolean;
  ai_auto_close_allowed: boolean;
  auto_resolution_allowed?: boolean | null;
  human_review_required: boolean;
}

export interface MetricsResponse {
  total_departments: number;
  total_categories: number;
  total_historical_grievances: number;
  by_status: Record<string, number>;
  by_priority: Record<string, number>;
  by_department: Record<string, number>;
  by_category: Record<string, number>;
  sensitive_count: number;
  non_sensitive_count: number;
}

export interface PolicyDecision {
  permitted_action: string;
  decision_status: string;
  reason_codes: string[];
  human_review_required: boolean;
  relevant_policy_rules: string[];
  category_id: string | null;
  confidence: number | null;
}

export interface TextIntakeResponse {
  original_text: string;
  detected_language: string | null;
  normalized_description: string | null;
  suggested_category_id: string | null;
  suggested_location: string | null;
  suggested_urgency: string | null;
  missing_information: string[];
  clarification_questions: string[];
  classification_confidence: number | null;
  sensitive: boolean;
  identity_hiding: boolean;
  human_review_required: boolean;
  route_policy: PolicyDecision;
  resolve_policy: PolicyDecision;
  draft_id: string | null;
  source: string;
  auto_submitted: boolean;
}

export interface VoiceIntakeResponse {
  transcription: string;
  detected_language: string | null;
  transcription_provider: string;
  transcription_status: string;
  confidence: number | null;
  audio_retained: boolean;
  intake: TextIntakeResponse | null;
  auto_submitted: boolean;
}

export interface DraftResponse {
  id: string;
  complaint_text: string | null;
  category_id: string | null;
  department_id: string | null;
  broad_location_taluka: string | null;
  broad_location_locality: string | null;
  is_submitted: boolean;
  submitted_grievance_id: string | null;
  created_at: string;
  updated_at: string;
}

export interface ConfirmDraftResponse {
  grievance_id: string;
  reference_number: string;
  status: string;
  idempotent_replay: boolean;
}

export interface OperationalGrievance {
  id: string;
  reference_number: string;
  complaint_text: string;
  category_id: string;
  department_id: string;
  broad_location_taluka: string;
  broad_location_locality: string;
  status: string;
  priority: string;
  sla_days: number;
  sla_due_at: string | null;
  sensitive: boolean;
  identity_hiding: boolean;
  resolution_text: string | null;
  submitted_at: string;
  created_at: string;
  updated_at: string;
}

export interface OperationalGrievancePage {
  page: number;
  page_size: number;
  total: number;
  total_pages: number;
  items: OperationalGrievance[];
}

export interface StatusHistoryItem {
  id: string;
  grievance_id: string;
  from_status: string | null;
  to_status: string;
  changed_by_actor_type: string;
  reason: string | null;
  created_at: string;
}

export interface SLAOverview {
  total_operational: number;
  active: number;
  approaching_deadline: number;
  breached: number;
  resolved_or_closed: number;
  unknown_sla: number;
  open_alerts: number;
  acknowledged_alerts: number;
  risk_breakdown: Record<string, number>;
  model_version: string;
}

export interface SLAAssessment {
  grievance_id: string;
  reference_number: string;
  sla_days: number | null;
  sla_deadline: string | null;
  sla_state: string;
  hours_remaining: number | null;
  age_hours: number | null;
  risk_score: number;
  risk_score_type: string;
  risk_level: string;
  predicted_breach: boolean;
  contributing_factors: string[];
  recommended_intervention: string;
  model_version: string;
}

export interface HumanReviewItem {
  id: string;
  grievance_id: string;
  review_reason: string;
  reviewer_role: string | null;
  reviewer_id: string | null;
  decision: string;
  reviewer_notes: string | null;
  requested_at: string;
  decided_at: string | null;
}

export interface AuditLogItem {
  id: string;
  grievance_id: string | null;
  actor_type: string;
  actor_id: string | null;
  action: string;
  confidence: number | null;
  policy_reason: string | null;
  related_entity_type: string | null;
  related_entity_id: string | null;
  created_at: string;
}

export interface NotificationItem {
  id: string;
  grievance_id: string | null;
  department_id: string | null;
  channel: string;
  recipient_demo: string;
  subject: string | null;
  payload_preview: string | null;
  status: string;
  is_simulated: boolean;
  created_at: string;
}

export interface DemoScenario {
  id: string;
  code: string;
  title: string;
  description: string;
  expected_outcome: string;
}

export interface CitizenDispute {
  id: string;
  grievance_id: string;
  outcome: string;
  reason: string | null;
  actor_id: string | null;
  created_at: string;
}

export interface ActionExecutionItem {
  id: string;
  action_type: string;
  actor_type: string;
  policy_decision: string;
  authorization_result: string;
  execution_status: string;
  error_details: string | null;
  created_at: string;
}

export interface ObservabilityTraceSpan {
  span_id: string;
  parent_trace_id: string;
  stage_name: string;
  status: string;
  started_at: string;
  duration_ms: number | null;
  metadata: Record<string, unknown>;
  error: string | null;
}

export interface ObservabilityTrace {
  trace_id: string;
  run_id: string;
  name: string;
  status: string;
  started_at: string;
  ended_at: string | null;
  exported_to_langfuse: boolean;
  spans: ObservabilityTraceSpan[];
}

export interface RagRetrievedCase {
  grievance_id: string;
  similarity_score: number;
  category_id: string;
  department_id: string;
  status: string;
  complaint_text: string;
  resolution_text: string | null;
  citizen_feedback?: string | null;
}

export interface RagEvidenceSummary {
  historical_facts: string[];
  non_authoritative_note: string;
  weak_evidence_warning?: string | null;
}

export interface RagSearchResponse {
  query: string;
  retrieval_quality: string;
  source_grievance_ids: string[];
  evidence_summary: RagEvidenceSummary;
  retrieved_cases: RagRetrievedCase[];
  authorizes_auto_closure?: boolean;
}
