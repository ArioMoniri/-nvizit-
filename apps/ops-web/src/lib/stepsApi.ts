import { adminRequest } from "./adminApi";

/**
 * "Hata kaynağı" (`/admin/v1/steps/*`, docs/contracts/onprem-v1.md section 17): error groups by the step a
 * trace broke at, and one trace's waterfall. Spans hold closed step names, check ids and numbers only.
 */
export type StepGroup = {
  fingerprint: string;
  origin_step: string;
  origin_label: string;
  check: string | null;
  check_label: string | null;
  error_class: string | null;
  error_code: string | null;
  count: number;
  first_seen: string;
  last_seen: string;
  example_trace_id: string;
  timeline: Array<{ day: string; count: number }>;
};
export type StepGroups = { days: number; groups: StepGroup[]; steps: Record<string, string>; checks: Record<string, string>; retention_days: number };
export type WaterfallBar = {
  span_id: string;
  parent_id: string | null;
  service: string;
  step: string;
  label: string;
  depth: number;
  offset_ms: number;
  duration_ms: number;
  status: "ok" | "error";
  check: string | null;
  error_class: string | null;
  error_code: string | null;
  origin: boolean;
  links: string[];
  attrs: Record<string, string | number>;
};
export type TraceExplanation = {
  trace_id: string;
  status: "ok" | "failed";
  origin_step: string | null;
  origin_label: string | null;
  surfaced_step: string | null;
  check: string | null;
  check_label: string | null;
  error_class: string | null;
  error_code: string | null;
  fingerprint: string | null;
  chain: string[];
  downstream: string[];
  waterfall: WaterfallBar[];
};

export const stepsApi = {
  groups: (days: number, signal?: AbortSignal) => adminRequest<StepGroups>("GET", `/steps/groups?days=${days}`, { signal }),
  trace: (traceId: string, signal?: AbortSignal) => adminRequest<TraceExplanation>("GET", `/steps/traces/${encodeURIComponent(traceId)}`, { signal }),
};
