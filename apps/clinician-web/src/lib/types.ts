/**
 * Shapes the clinician app reads from services/api (docs/contracts/api.md, Clinician section).
 * PreVisitNote mirrors `onvizit_schemas.PreVisitNote`; fields marked optional are tolerated as
 * absent so that the UI renders what the API actually sends and never invents values.
 */

export type TriageLevel = "GREEN" | "YELLOW" | "RED";
export type AnswerMode = "voice" | "typed" | "mixed";
export type ItemStatus = "answered" | "not_asked" | "unknown" | "skipped";

export interface ApiError {
  error: { code: string; message_tr: string; retryable: boolean };
}

export interface WorklistEntry {
  session_id: string;
  patient_display: string;
  protocol_no: string;
  triage: TriageLevel;
  status: string;
  completed_at: string | null;
  duration_s?: number | null;
  mode?: AnswerMode | null;
  not_asked_count?: number | null;
  routed_to_staff?: boolean | null;
}

/** Envelope every BFF route returns, so the UI can show source and data age. */
export interface BffEnvelope<T> {
  source: "event_store";
  updated_at: string;
  data: T;
}

export interface WorklistPayload {
  range: { kind: "day" | "week"; from: string; to: string };
  department: { code: string; name_tr: string } | null;
  entries: WorklistEntry[];
}

export type Evidence =
  | { kind: "answer"; ref: string }
  | { kind: "narrative_span"; ref: string; start: number; end: number }
  | { kind: "audio_segment"; ref: string; start_ms: number; end_ms: number };

export interface ItemReview {
  action: "accept" | "edit" | "reject";
  reason: string | null;
  value_tr: string | null;
  reviewed_at: string;
}

export interface Quantity {
  value: number;
  unit_tr: string;
}

export interface NoteItem {
  item_id: string;
  label_tr: string;
  value_tr: string | null;
  quantity?: Quantity | null;
  status: ItemStatus;
  evidence: Evidence[];
  review?: ItemReview | null;
}

export interface NoteSection {
  section_id: string;
  title_tr: string;
  items: NoteItem[];
}

export interface FiredRule {
  rule_id: string;
  level: "YELLOW" | "RED";
  explanation_tr: string | null;
  evidence: Evidence[];
}

export interface YellowReviewCandidate {
  candidate_id: string;
  item_id: string;
  label_tr: string;
  value_tr: string;
  evidence: Evidence[];
  review?: ItemReview | null;
}

export interface AnswerEvent {
  event_id: string;
  item_id: string;
  question_text_tr: string;
  value_tr: string;
  presented_at: string;
  answered_at: string;
  mode: "voice" | "typed";
}

export interface Transcript {
  transcript_id: string;
  kind: "narrative" | "readback";
  text_tr: string;
  recording_id: string | null;
}

export interface Recording {
  recording_id: string;
  kind: "narrative" | "readback";
  duration_ms: number;
}

export interface SignedDocument {
  signed_document_id: string;
  document_hash: string;
  key_id: string;
  signed_at: string;
  server_signature: string;
}

export interface PreVisitNote {
  session_id: string;
  protocol_no: string;
  patient_display: string;
  department: { code: string; name_tr: string };
  started_at: string;
  completed_at: string | null;
  duration_s: number | null;
  mode: AnswerMode | null;
  chief_complaint_tr: string | null;
  triage: { level: TriageLevel; fired_rules: FiredRule[]; routed_to_staff: boolean | null };
  sections: NoteSection[];
  yellow_review_candidates: YellowReviewCandidate[];
  answers: AnswerEvent[];
  transcripts: Transcript[];
  recordings: Recording[];
  signed_document: SignedDocument | null;
  generated_at: string;
}

export interface SignatureVerification {
  valid: boolean;
  document_hash: string;
  key_id: string;
  checked_at: string;
}

export type ReviewAction = "accept" | "edit" | "reject";

export interface ReviewRequest {
  action: ReviewAction;
  item_id: string | null;
  value: unknown;
  reason: string | null;
}
