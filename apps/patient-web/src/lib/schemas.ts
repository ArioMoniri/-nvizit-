import { z } from "zod";

/** Schemas mirror docs/contracts/api.md (API contract v1). */

export const Department = z.object({
  code: z.string(),
  name_tr: z.string(),
});
export type Department = z.infer<typeof Department>;

export const QuestionKind = z.enum([
  "yes_no",
  "single_choice",
  "multi_choice",
  "free_text",
  "number",
  "scale",
]);
export type QuestionKind = z.infer<typeof QuestionKind>;

export const Question = z.object({
  item_id: z.string(),
  kind: QuestionKind,
  text_tr: z.string(),
  help_tr: z.string().nullable().optional().default(null),
  options: z.array(z.object({ code: z.string(), text_tr: z.string() })).default([]),
  unit: z.object({ code: z.string(), text_tr: z.string() }).nullable().optional().default(null),
  allow_skip: z.boolean().default(false),
  allow_unknown: z.boolean().default(true),
  tier: z.enum(["T0", "T1", "T2"]),
  clip_url: z.string().nullable().optional().default(null),
  group_id: z.string().nullable().optional().default(null),
  /** Plausible range for number questions (engine question dict); null when the item has none. */
  min: z.number().nullable().optional().default(null),
  max: z.number().nullable().optional().default(null),
});
export type Question = z.infer<typeof Question>;

export const Span = z.object({ start: z.number().int(), end: z.number().int() });
export type Span = z.infer<typeof Span>;

export const ExtractedFact = z.object({
  fact_id: z.string(),
  item_id: z.string(),
  label_tr: z.string(),
  value_tr: z.string(),
  value: z.unknown().optional(),
  spans: z.array(Span).default([]),
  source_text_ref: z.string().optional(),
});
export type ExtractedFact = z.infer<typeof ExtractedFact>;

export const Screen = z.enum([
  "consent",
  "department",
  "narrative",
  "confirm",
  "question",
  "red",
  "summary",
  "readback",
  "research",
  "done",
]);
export type Screen = z.infer<typeof Screen>;

export const Mode = z.enum(["voice", "typed"]);
export type Mode = z.infer<typeof Mode>;

export const RedScript = z.object({
  script_id: z.string(),
  text_tr: z.string(),
  clip_url: z.string().nullable().optional().default(null),
});
export type RedScript = z.infer<typeof RedScript>;

export const SessionState = z.object({
  session_id: z.string(),
  screen: Screen,
  department: Department.nullable().optional().default(null),
  booked_department: Department.nullable().optional().default(null),
  progress: z.object({
    answered: z.number(),
    estimated_total: z.number(),
    fraction: z.number().min(0).max(1),
  }),
  time_left_s: z.number().nullable().optional().default(null),
  mode: Mode,
  question: Question.nullable().optional().default(null),
  red: RedScript.nullable().optional().default(null),
  pending_confirmations: z.array(ExtractedFact).default([]),
  can_finish_early: z.boolean().default(false),
  /** Scopes granted on this session (server truth, survives a cookie resume). */
  consents: z.array(z.string()).default([]),
});
export type SessionState = z.infer<typeof SessionState>;

export const StartSessionResponse = z.object({
  session_id: z.string(),
  resume_until: z.string(),
  state: SessionState,
});
export type StartSessionResponse = z.infer<typeof StartSessionResponse>;

export const SummaryItemStatus = z.enum(["answered", "not_asked", "unknown", "skipped"]);
export type SummaryItemStatus = z.infer<typeof SummaryItemStatus>;

export const SummaryItem = z.object({
  item_id: z.string(),
  label_tr: z.string(),
  value_tr: z.string(),
  status: SummaryItemStatus,
  evidence: z.array(z.object({ kind: z.string(), ref: z.string() })).default([]),
});
export type SummaryItem = z.infer<typeof SummaryItem>;

export const SummarySection = z.object({
  section_id: z.string(),
  title_tr: z.string(),
  items: z.array(SummaryItem),
  approved: z.boolean(),
  clip_url: z.string().nullable().optional().default(null),
});
export type SummarySection = z.infer<typeof SummarySection>;

export const TriageLevel = z.enum(["GREEN", "YELLOW", "RED"]);
export type TriageLevel = z.infer<typeof TriageLevel>;

export const PatientSummary = z.object({
  sections: z.array(SummarySection),
  readback_text_tr: z.string(),
  triage: z.object({ level: TriageLevel, patient_text_tr: z.string() }),
  document_hash: z.string(),
});
export type PatientSummary = z.infer<typeof PatientSummary>;

export const ReadbackResponse = z.object({
  recording_id: z.string(),
  transcript_match: z.number().min(0).max(1),
});
export type ReadbackResponse = z.infer<typeof ReadbackResponse>;

export const IntakeRecordingResponse = z.object({ recording_id: z.string() });
export type IntakeRecordingResponse = z.infer<typeof IntakeRecordingResponse>;

export const SignatureResponse = z.object({
  signed_document_id: z.string(),
  server_signature: z.string(),
  key_id: z.string(),
});
export type SignatureResponse = z.infer<typeof SignatureResponse>;

export const ResearchResponse = z.object({ withdrawal_code: z.string().nullable() });
export type ResearchResponse = z.infer<typeof ResearchResponse>;

export const DoneInfo = z.object({
  visit_time: z.string().nullable(),
  location_tr: z.string().nullable(),
});
export type DoneInfo = z.infer<typeof DoneInfo>;

export const SttMessage = z.object({
  type: z.enum(["partial", "final"]),
  text: z.string(),
  words: z
    .array(z.object({ w: z.string(), start_ms: z.number(), end_ms: z.number() }))
    .default([]),
  stt_run_id: z.string(),
});
export type SttMessage = z.infer<typeof SttMessage>;

export const TtsResponse = z.object({ clip_url: z.string() });

export const ApiErrorBody = z.object({
  error: z.object({
    code: z.string(),
    message_tr: z.string(),
    retryable: z.boolean(),
  }),
});

/** BFF-only: who is at the booth right now. Not part of services/api. */
export const BoothContext = z.object({
  staff: z.object({ display_name: z.string() }).nullable(),
  session_id: z.string().nullable(),
  features: z.object({ research_enabled: z.boolean() }),
  terms_version: z.string(),
  departments: z.array(Department).default([]),
});
export type BoothContext = z.infer<typeof BoothContext>;

export const CONSENT_SCOPES = ["health_data_processing", "ai_processing_cross_border", "voice_recording", "research"] as const;
export type ConsentScope = (typeof CONSENT_SCOPES)[number];
export type Attestation = "read_aloud" | "content_correct" | "kvkk_ack";
export type YesNoValue = "yes" | "no" | "unknown" | "not_understood";
