/**
 * The one client of `/admin/v1` (the API of the on-prem admin panel). Every page of the panel goes
 * through it: settings, accounts, and the pages other parts of the product add (code tables, question
 * catalogue, ...).
 *
 * - The session is the cookie the API sets (`__Host-onvizit_admin` over HTTPS, HttpOnly). Nothing here
 *   reads or stores it, and no token is kept in `localStorage` or `sessionStorage`.
 * - Every state-changing call carries the session's CSRF value in `X-CSRF`. The value comes with the
 *   sign-in answer and with `GET /auth/session`; it is kept in memory only and fetched again after a
 *   reload.
 * - A `401` means the session is over: the signed-out handler runs (by default: go to the sign-in page
 *   and remember this page) and the call rejects.
 * - A failure is an {@link AdminApiError} with the API's closed error code. Texts for the codes are in
 *   `src/onprem/i18n.tsx` (`errorText`).
 */
import { apiUrl, credentialsMode } from "@onvizit/ui/runtime";

export const ADMIN_BASE = "/admin/v1";
export const CSRF_HEADER = "X-CSRF";

export type Role = "platform_operator" | "content_author" | "content_reviewer" | "auditor" | "records_viewer" | "clinical_approver";

export class AdminApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly retryable: boolean;
  /** Seconds to wait, from `Retry-After` (sign-in throttle). */
  readonly retryAfterS: number | null;
  /** The API's own Turkish sentence for the code, when it sent one. */
  readonly serverMessage: string | null;
  /** The API's `reason` for a refusal (an importer naming the column it missed), when it sent one. */
  readonly detail: string | null;

  constructor(
    status: number,
    code: string,
    opts: { retryable?: boolean; retryAfterS?: number | null; serverMessage?: string | null; detail?: string | null } = {},
  ) {
    super(code);
    this.name = "AdminApiError";
    this.status = status;
    this.code = code;
    this.retryable = opts.retryable ?? status >= 500;
    this.retryAfterS = opts.retryAfterS ?? null;
    this.serverMessage = opts.serverMessage ?? null;
    this.detail = opts.detail ?? null;
  }
}

export const isAdminApiError = (e: unknown): e is AdminApiError => e instanceof AdminApiError;

export type SignedOutReason = "expired" | "signed_out";
type SignedOutHandler = (reason: SignedOutReason) => void;

/** `/giris/?neden=<reason>&geri=<this page>`: the sign-in page, which returns here afterwards. */
export function signInPath(reason?: "sure" | "cikis", back?: string): string {
  const q = new URLSearchParams();
  if (reason) q.set("neden", reason);
  if (back && back !== "/" && !back.startsWith("/giris")) q.set("geri", back);
  const s = q.toString();
  return `/giris/${s ? `?${s}` : ""}`;
}

const goToSignIn: SignedOutHandler = (reason) => {
  const back = window.location.pathname + window.location.search;
  window.location.assign(signInPath(reason === "expired" ? "sure" : "cikis", reason === "expired" ? back : undefined));
};

let csrfToken: string | null = null;
let signedOut: SignedOutHandler = goToSignIn;
let lastActivity = 0;

/** Replaces what happens when the API says the session is over. Returns a function that puts the default back. */
export function onSignedOut(handler: SignedOutHandler): () => void {
  signedOut = handler;
  return () => {
    signedOut = goToSignIn;
  };
}

/** When the last authenticated call succeeded (ms since the epoch); 0 before the first. The API moves the idle window on every request. */
export const lastActivityAt = () => lastActivity;

/** Test and sign-out helper: forget the in-memory CSRF value. */
export function resetAdminApi(): void {
  csrfToken = null;
  lastActivity = 0;
  signedOut = goToSignIn;
}

type Options = {
  body?: unknown;
  /** A file upload, sent as it is (multipart); takes the place of `body`. */
  form?: FormData;
  /** `If-Match` (settings: the version the change was made on). */
  ifMatch?: string | number;
  /** A call made before or without a session (sign-in, the probe): a 401 is an answer, not a lost session. */
  anonymous?: boolean;
  /** Statuses whose JSON body is an answer, not an error (the SQL explorer's 422 for a refused query). */
  accept?: ReadonlyArray<number>;
  signal?: AbortSignal;
};

function retryAfter(r: Response): number | null {
  const raw = r.headers.get("Retry-After");
  const n = raw === null ? NaN : Number(raw);
  return Number.isFinite(n) && n >= 0 ? Math.ceil(n) : null;
}

async function toError(r: Response): Promise<AdminApiError> {
  let code = `http_${r.status}`;
  let retryable: boolean | undefined;
  let serverMessage: string | null = null;
  let detail: string | null = null;
  try {
    const body = (await r.json()) as { error?: { code?: unknown; message_tr?: unknown; retryable?: unknown; reason?: unknown } };
    if (typeof body.error?.code === "string" && /^[a-z0-9_.-]{1,64}$/.test(body.error.code)) code = body.error.code;
    if (typeof body.error?.message_tr === "string") serverMessage = body.error.message_tr;
    if (typeof body.error?.retryable === "boolean") retryable = body.error.retryable;
    if (typeof body.error?.reason === "string") detail = body.error.reason.slice(0, 500);
  } catch {
    // Not JSON (a gateway error page): the status is all there is.
  }
  return new AdminApiError(r.status, code, { retryable, retryAfterS: retryAfter(r), serverMessage, detail });
}

async function send(method: string, path: string, opts: Options): Promise<Response> {
  const headers: Record<string, string> = { Accept: "application/json" };
  // A form sets its own multipart Content-Type (with the boundary).
  if (opts.body !== undefined && !opts.form) headers["Content-Type"] = "application/json";
  if (opts.ifMatch !== undefined) headers["If-Match"] = String(opts.ifMatch);
  if (method !== "GET" && csrfToken) headers[CSRF_HEADER] = csrfToken;
  try {
    return await fetch(apiUrl(`${ADMIN_BASE}${path}`), {
      method,
      headers,
      body: opts.form ?? (opts.body === undefined ? undefined : JSON.stringify(opts.body)),
      cache: "no-store",
      credentials: credentialsMode(),
      signal: opts.signal,
    });
  } catch (e) {
    if ((e as { name?: string }).name === "AbortError") throw e;
    throw new AdminApiError(0, "network", { retryable: true });
  }
}

/** One call to `/admin/v1<path>`. Resolves with the parsed JSON body (`undefined` for 204). */
export async function adminRequest<T>(method: "GET" | "POST" | "PUT" | "DELETE", path: string, opts: Options = {}): Promise<T> {
  const mutating = method !== "GET";
  // After a reload the CSRF value is gone from memory; the session endpoint hands it out again.
  if (mutating && !opts.anonymous && !csrfToken) await adminApi.session();
  let r = await send(method, path, opts);
  if (r.status === 403 && mutating && !opts.anonymous) {
    const err = await toError(r);
    if (err.code !== "csrf_failed") throw err;
    // The session was replaced in another tab (password change): take its CSRF value and try once more.
    csrfToken = null;
    await adminApi.session();
    r = await send(method, path, opts);
  }
  if (r.status === 401 && !opts.anonymous) {
    const err = await toError(r);
    csrfToken = null;
    signedOut("expired");
    throw err;
  }
  if (!r.ok && !opts.accept?.includes(r.status)) throw await toError(r);
  if (!opts.anonymous) lastActivity = Date.now();
  if (r.status === 204) return undefined as T;
  const body = (await r.json()) as T;
  const fresh = (body as { csrf_token?: unknown } | null)?.csrf_token;
  if (typeof fresh === "string" && fresh) {
    csrfToken = fresh;
    lastActivity = Date.now();
  }
  return body;
}

/** One call to `/admin/v1<path>` whose answer is a file (a chunk's audio; with `body`, a POST such as the
 * research batch zip): resolves with its bytes. */
async function adminBlob(path: string, signal?: AbortSignal, body?: unknown): Promise<Blob> {
  const method = body === undefined ? "GET" : "POST";
  if (method === "POST" && !csrfToken) await adminApi.session();
  const r = await send(method, path, { signal, body });
  if (r.status === 401) {
    const err = await toError(r);
    csrfToken = null;
    signedOut("expired");
    throw err;
  }
  if (!r.ok) throw await toError(r);
  lastActivity = Date.now();
  return r.blob();
}

// --- shapes of the API (docs/contracts/onprem-v1.md, docs/RUNBOOK-onprem.md) ---------------------------

export type Warning = { code: string; message_tr: string };
/** `clock_skew_s`: the server's clock minus this browser's, in seconds, measured when the page asked
 * (`server_time`, half the round trip allowed for); null when the server did not say its time. */
export type AuthInfo = { scheme: "https" | "http"; warnings: Warning[]; clock_skew_s?: number | null };
export type SignInStatus = "ok" | "password_change_required";
export type Opened = { status: SignInStatus; csrf_token: string };
export type Enrolment = { totp_secret: string; otpauth_uri: string };
export type SessionInfo = {
  sub: string;
  username: string;
  roles: string[];
  status: SignInStatus;
  csrf_token: string;
  idle_expires_at: string;
  expires_at: string;
  /** Seconds without a request after which the API ends the session. */
  idle_timeout_s: number;
  /** Seconds until the session ends in any case, counted from this answer. */
  expires_in_s: number;
  two_person_approval: boolean;
  scheme: "https" | "http";
  warnings: Warning[];
};

export type AccountStatus = "active" | "first_login" | "first_login_expired" | "locked" | "closed";
export type Account = {
  id: string;
  username: string;
  roles: string[];
  status: AccountStatus;
  code_enrolled: boolean;
  locked_until: string | null;
  one_time_password_expires_at: string | null;
  last_login_at: string | null;
  created_at: string;
  open_sessions: number;
};
export type PendingAccountAction = {
  action_id: string;
  kind: "account.create" | "account.reset" | "account.lock" | "account.unlock" | "account.roles";
  account_id: string | null;
  payload: { username?: string; roles?: string[] };
  status: string;
  requested_by: string;
  created_at: string;
  expires_at: string;
};
export type AccountList = { accounts: Account[]; pending: PendingAccountAction[]; roles: string[]; two_person_approval: boolean };
/** `applied`: done (a new or reset account carries its one-time password, shown once). `pending_approval`: waits for a second account. */
export type AccountChange =
  | { status: "applied"; account: Account; one_time_password?: string; one_time_password_expires_at?: string | null; action?: PendingAccountAction }
  | { status: "pending_approval"; action: PendingAccountAction }
  | { status: "expired" | "rejected"; action: PendingAccountAction };

export type JsonValue = string | number | boolean | null | JsonValue[] | { [key: string]: JsonValue };
export type SettingValue = string | number | boolean | null | string[] | Record<string, JsonValue>;
export type SettingLimits = {
  type?: string | string[];
  enum?: Array<string | number>;
  minimum?: number;
  maximum?: number;
  minLength?: number;
  maxLength?: number;
  pattern?: string;
  minItems?: number;
  maxItems?: number;
  maxProperties?: number;
  items?: { minLength?: number; maxLength?: number; pattern?: string };
  /** The values of an object setting: their JSON types (text when not given) and longest text. */
  additionalProperties?: { type?: string | string[]; maxLength?: number };
};
/** `GET /admin/v1/backups`: what `onvizitctl` wrote about its last round, and the copy folder setting. */
export type BackupRound = {
  status: "ok" | "failed";
  attempted_at?: string;
  ok_at?: string;
  file?: string;
  bytes?: number;
  tables?: number;
  kept?: number;
  seconds?: number;
  copied?: string;
  copy_source?: "settings" | "file" | "none";
  reason?: string;
};
export type BackupView = {
  available: boolean;
  last: BackupRound | null;
  copy_to: { value: string; set: boolean };
  copy: { result: "ok" | "off" | "failed" | string; code: string | null; at?: string | null; source?: string | null } | null;
};

export type SettingItem = {
  key: string;
  type: string;
  bounds: string;
  default: SettingValue;
  /** The admin page the key belongs to, as the registry names it ("Settings › Voice"). */
  page: string;
  /** "live", or what has to restart. */
  takes_effect: string;
  applied_by: string;
  editable: boolean;
  last_probe: unknown;
};
export type SettingsDoc = {
  version: number;
  values: Record<string, SettingValue>;
  changed: string[];
  items: SettingItem[];
  limits?: Record<string, SettingLimits>;
};
export type SettingSaved = { key: string; value: SettingValue; version: number };

export type PrevisitStatus = "empty" | "in_progress" | "filled";
/** One record of `GET /research`: its random id and date only, never a visit. */
export type ResearchSummary = {
  research_id: string;
  created_at: string;
  language: string;
  chunks: number;
  delete_after: string | null;
  /** RB-63: how far the story was read aloud (null for a record from before the count). */
  completion?: "complete" | "incomplete" | null;
  stopped_at_word?: number | null;
  words_total?: number | null;
  words_read?: number | null;
};
export type ResearchList = { items: ResearchSummary[]; total: number; offset: number; limit: number; retention_days: number | null };
/** `GET /research/{id}`: the sentences read aloud (anonymised when stored); `text` is null when unreadable. */
/** RB-50: one conversation trace of `GET /traces` (random id and day only, never a visit) and its counts. */
export type TraceSummary = {
  trace_id: string;
  started_on: string;
  department: string | null;
  language: string;
  red: boolean;
  closed: boolean;
  open: boolean;
  end_reason: string | null;
  questions: number;
  replies: number;
  unread: number;
  reasks: number;
  premise_denials: number;
  side_questions: number;
  model_calls: number;
  model_errors: number;
};
/** The list's filters (the page address); a flag keeps the traces whose count is above zero. */
export type TraceFilters = Partial<Record<"from" | "to" | "department" | "red" | "unread" | "reasks" | "premise_denials" | "model_errors", string>>;
export type TraceList = { items: TraceSummary[]; total: number; offset: number; limit: number; enabled: boolean; retention_days: number | null; departments: string[] };
export type TraceTop = Array<{ item_id: string; n: number }>;
export type TraceStats = { traces: number; red: number; counts: Record<string, number>; most_unread: TraceTop; most_reasked: TraceTop; most_premise_denied: TraceTop };
/** One event: de-identified text only; `t_ms` counts from the trace's start. */
export type TraceEvent = { seq: number; kind: string; t_ms: number; item_id: string | null; wording_id: string | null; speaker: "viva" | "vida" | "vela" | null; data: Record<string, unknown> };
export type TraceDetail = TraceSummary & { events: TraceEvent[] };
/** RB-57: `GET /traces/latency`: p50 / p95 per day and route, and the slowest lines. */
export type LatencyRow = { day: string; route: string; n: number; p50: number; p95: number; max: number };
export type SlowLine = { day: string; route: string; ms: number; item_id: string | null; wording_id: string | null; speaker: string | null; trace_id: string };
export type Latency = { from: string; to: string; days: LatencyRow[]; slowest: SlowLine[] };
/** RB-57: a problem reported with a line at the booth: the line and the trace id only. */
export type LineReportCategory = "no_sound" | "pronunciation" | "not_understood" | "misheard" | "slow" | "display" | "other" | "question" | "media";
export type LineReport = {
  id: string;
  trace_id: string | null;
  reported_on: string;
  /** Migration 0029: the full time, the booth screen and build, the pack's hash and the line's key. */
  reported_at: string;
  screen: string | null;
  app_version: string | null;
  kit_version: string | null;
  line_key: string;
  category: LineReportCategory;
  department: string | null;
  item_id: string | null;
  wording_id: string | null;
  clip_id: string | null;
  live: boolean;
  speaker: string | null;
  language: string;
  note: string | null;
  handled_at: string | null;
  handled_by: string | null;
};
/** RB-65: participation and drop-off (`GET /telemetry/previsit`, `/telemetry/research`), anonymised counts only. */
export type TelemetryFilters = Partial<Record<"from" | "to" | "department", string>>;
export type Bucket = { bucket: string; n: number };
export type DropItem = { item_id: string | null; n: number; minute_p50: number | null; asked_mean: number | null; answered_mean: number | null; screens: Record<string, number> };
export type StoppedTrace = { trace_id: string; day: string; department: string | null; item_id: string | null; minute: number; asked: number; answered: number; outcome: "left" | "timed_out" };
export type PrevisitTelemetry = {
  from: string;
  to: string;
  department: string | null;
  departments: string[];
  sessions: number;
  completed: number;
  left: number;
  timed_out: number;
  in_progress: number;
  churn_rate: number | null;
  stopped: { minute_histogram: Bucket[]; minute_p50: number | null; asked_mean: number | null; answered_mean: number | null; by_item: DropItem[]; recent: StoppedTrace[] };
  completion: { minute_histogram: Bucket[]; minute_p50: number | null; minute_p90: number | null; asked_mean: number | null; answered_mean: number | null };
  days: Array<{ day: string; completed: number; left: number; timed_out: number; in_progress: number }>;
};
export type ResearchTelemetry = {
  from: string;
  to: string;
  department: string | null;
  departments: string[];
  joined: number | null;
  participants: number;
  complete: number;
  stopped: number;
  churn_rate: number | null;
  recordings: number;
  minutes: number;
  words_read: number;
  words_total: number;
  words_per_minute: number | null;
  words_per_minute_p50: number | null;
  duration_p50_s: number | null;
  stop_words: Bucket[];
  stop_share: Bucket[];
  stop_word_p50: number | null;
  days: Array<{ day: string; participants: number; complete: number; minutes: number; words_read: number }>;
};
export type LineReportFilters = Partial<Record<"category" | "speaker" | "clip" | "language" | "from" | "to" | "handled", string>>;
export type LineReportList = { items: LineReport[]; total: number; offset: number; limit: number; counts: Record<string, number> };
/** The reports of one line (`line_key`), the line most reported first. */
export type LineReportLine = {
  line_key: string;
  count: number;
  open: number;
  first_at: string;
  last_at: string;
  categories: Record<string, number>;
  department: string | null;
  item_id: string | null;
  label: string | null;
  wording_id: string | null;
  clip_id: string | null;
  live: boolean;
  language: string | null;
  speaker: string | null;
  screens: string[];
  app_versions: string[];
  kit_versions: string[];
  notes: Array<{ at: string; category: string; note: string }>;
  trace_ids: string[];
};
export type LineReportLines = { items: LineReportLine[]; total: number; offset: number; limit: number };

/** A booth error ("Kiosk hataları"): its reference code, kiosk, time, class and endpoint; never patient data. */
export type KioskErrorClass = "rate_limited" | "lookup_failed" | "start_failed" | "network" | "server" | "client";
export type KioskError = {
  id: number;
  reference: string;
  at: string;
  kiosk: string;
  kiosk_label: string;
  error_class: KioskErrorClass;
  endpoint: string;
  method: string;
  code: string;
  status: number;
  correlation_id: string;
  source: "server" | "booth";
};
export type KioskErrorFilters = Partial<Record<"q" | "class" | "kiosk" | "window", string>>;
export type KioskErrorList = {
  items: KioskError[];
  total: number;
  offset: number;
  limit: number;
  counts: Record<KioskErrorClass, number>;
  kiosks: { kiosk: string; kiosk_label: string; count: number }[];
  /** Lookup-limit hits per kiosk in the window; `wait_s` > 0: the kiosk is held by the limit right now. */
  rate_limits: { kiosk: string; kiosk_label: string; hits: number; last_at: string; wait_s: number }[];
};
/** Today's figures: the menu badge and Genel bakış. */
export type KioskErrorSummary = { day: string; today: number; by_class: Record<KioskErrorClass, number>; last_24h: number; latest_at: string | null; kiosks_limited_now: number };
export type KioskLimitReset = { kiosk: string; cleared: number; reset_by: string; reset_at: string };

/** One acceptance test patient (owner decision 99); the T.C. number comes back masked only. */
export type TestPatient = {
  id: string;
  label: string;
  tc_masked: string;
  first_name: string;
  last_name: string;
  sex: "F" | "M" | null;
  age_years: number | null;
  department_code: string;
  department_name: string;
  doctor_name: string;
  appointment_time: string | null;
  appointment_id: string;
  updated_at: string;
};
export type TestPatientInput = Partial<Omit<TestPatient, "id" | "tc_masked" | "appointment_id" | "updated_at">> & { tc?: string };

/** `GET /research/readalong`: how research participants listened to each spoken line (ids, hashes, counts). */
export type ReadalongLine = {
  screen: string;
  wording_id: string | null;
  text_sha256: string | null;
  readings: number;
  participants: number;
  avg_read_ms: number | null;
  avg_played_ms: number | null;
  replays_per_reading: number | null;
  from_here_per_reading: number | null;
  pauses_per_reading: number | null;
  drop_off: number | null;
  scrolled_ahead: number | null;
  sources: { provider: number; forced: number; estimated: number; none: number };
};
export type ReadalongSummary = { readings: number; participants: number; drop_off: number | null; lines: ReadalongLine[]; retention_days: number | null };
/** `POST /research/download`: the records by id, or every record made between two days (both inclusive). */
export type ResearchSelection = { research_ids: string[] } | { from: string; to: string };
export type ResearchDetail = { research_id: string; created_at: string; language: string; delete_after: string | null; chunks: Array<{ n: number; text: string | null; audio: boolean }> };

/** One row of `GET /previsit`: no content, identity only as the TC's last two digits and the initials. */
export type PrevisitSummary = {
  id: string;
  visit_date: string;
  department: string | null;
  department_code: string | null;
  status: PrevisitStatus;
  red: boolean;
  revision: number;
  updated_at: string;
  story_approved: boolean;
  icd_present: boolean;
  /** Owner decision 221: the completion status of a written row; null while nothing is written. */
  completion_status?: "complete" | "ended_early" | "abandoned" | null;
  tc_masked: string;
  initials: string;
  /** The person's identity was erased by the documented procedure. */
  erased: boolean;
  /** An acceptance test patient's row (owner decision 99); listed only under the test filter. */
  test: boolean;
};
export type PrevisitList = {
  items: PrevisitSummary[];
  total: number;
  limit: number;
  offset: number;
  departments: Array<{ code: string; name: string | null }>;
  statuses: PrevisitStatus[];
};
export type PrevisitFilters = { day?: string; from?: string; to?: string; department?: string; red?: "true" | "false"; status?: string; limit?: number; offset?: number };
export type PrevisitCheck = { check: "history" | "form_json" | "page" | "red" | "story" | "icd"; ok: boolean; problems: string[] };
export type PrevisitRevisionInfo = { revision: number; change_kind: string; changed_parts: string[]; written_at: string; red: boolean; content_sha256: string };
/** `GET /previsit/{id}`: the latest revision of one row. `content_json` is whatever the booth wrote: read it defensively. */
export type PrevisitDetail = PrevisitSummary & {
  appointment_time: string | null;
  created_at: string;
  written_at: string | null;
  content_json: unknown;
  html: string | null;
  patient_story: string | null;
  patient_story_approved_at: string | null;
  red_detail: { value: boolean; at: string | null; rule_ids: string[] };
  icd: Record<string, unknown> | null;
  /** Owner decision 207: the model's note added after the patient approved the template texts, marked as model-written. */
  model_note?: { label_tr: string; complaint: string; oyku: string } | null;
  /** Which required parts of the content document are there (names only); null without content. */
  structure: { complete: boolean; missing: string[]; unknown: string[] } | null;
  /** What the write path checks, run again on what is stored now: codes and field paths, never values. */
  checks: PrevisitCheck[];
  revisions: PrevisitRevisionInfo[];
};
export type PrevisitIdentity = { id: string; tc: string; first_name: string; last_name: string };

const id = (s: string) => encodeURIComponent(s);

export const adminApi = {
  /** Generic calls for pages that own their part of `/admin/v1`. */
  get: <T>(path: string, signal?: AbortSignal) => adminRequest<T>("GET", path, { signal }),
  post: <T>(path: string, body?: unknown) => adminRequest<T>("POST", path, { body: body ?? {} }),
  put: <T>(path: string, body: unknown, ifMatch?: string | number) => adminRequest<T>("PUT", path, { body, ifMatch }),
  delete: <T>(path: string) => adminRequest<T>("DELETE", path),
  /** A file upload (multipart form) to a page's part of the API. */
  upload: <T>(path: string, form: FormData) => adminRequest<T>("POST", path, { form }),

  /** Answers without a session; exists only where the panel signs in against local accounts. */
  authInfo: (signal?: AbortSignal) => adminRequest<AuthInfo & { server_time?: string }>("GET", "/auth/info", { anonymous: true, signal }),
  /** The browser's time, once, for root's `onvizitctl auth clock-offset --from-browser` (its link's token). */
  clockProbe: (token: string, browserTimeMs: number) =>
    adminRequest<void>("POST", "/auth/clock-probe", { anonymous: true, body: { token, browser_time_ms: browserTimeMs } }),
  signIn: (username: string, password: string, code?: string) =>
    adminRequest<Opened>("POST", "/auth/login", { anonymous: true, body: code ? { username, password, code } : { username, password } }),
  /** Who is signed in, or `null`. Never redirects: for the sign-in page. */
  currentSession: async (signal?: AbortSignal): Promise<SessionInfo | null> => {
    try {
      return await adminRequest<SessionInfo>("GET", "/auth/session", { anonymous: true, signal });
    } catch (e) {
      if (isAdminApiError(e) && e.status === 401) return null;
      throw e;
    }
  },
  session: (signal?: AbortSignal) => adminRequest<SessionInfo>("GET", "/auth/session", { signal }),
  /** The pending authenticator secret: the same one on every call (a reload keeps the scanned QR code
   * working) unless `fresh` asks for a new one. */
  firstLoginBegin: (fresh = false) => adminRequest<Enrolment>("POST", "/auth/first-login/begin", { body: fresh ? { new: true } : {} }),
  firstLoginComplete: (new_password: string, code: string) => adminRequest<Opened>("POST", "/auth/first-login/complete", { body: { new_password, code } }),
  signOut: async (): Promise<void> => {
    try {
      // After a reload the CSRF value has to be read again; no session means there is nothing to end.
      if (!csrfToken && !(await adminApi.currentSession())) return;
      await adminRequest<void>("POST", "/auth/logout", { body: {}, anonymous: true });
    } catch (e) {
      if (!(isAdminApiError(e) && e.status === 401)) throw e;
    } finally {
      csrfToken = null;
      lastActivity = 0;
    }
  },
  changePassword: (current_password: string, code: string, new_password: string) =>
    adminRequest<Opened>("POST", "/auth/password", { body: { current_password, code, new_password } }),
  codeChangeBegin: (current_password: string, code: string) => adminRequest<Enrolment>("POST", "/auth/totp/begin", { body: { current_password, code } }),
  codeChangeComplete: (code: string) => adminRequest<Opened>("POST", "/auth/totp/complete", { body: { code } }),

  accounts: {
    list: (signal?: AbortSignal) => adminRequest<AccountList>("GET", "/accounts", { signal }),
    create: (username: string, roles: string[]) => adminRequest<AccountChange>("POST", "/accounts", { body: { username, roles } }),
    reset: (accountId: string) => adminRequest<AccountChange>("POST", `/accounts/${id(accountId)}/reset`, { body: {} }),
    close: (accountId: string) => adminRequest<AccountChange>("POST", `/accounts/${id(accountId)}/lock`, { body: {} }),
    reopen: (accountId: string) => adminRequest<AccountChange>("POST", `/accounts/${id(accountId)}/unlock`, { body: {} }),
    setRoles: (accountId: string, roles: string[]) => adminRequest<AccountChange>("PUT", `/accounts/${id(accountId)}/roles`, { body: { roles } }),
    endSessions: (accountId: string) => adminRequest<{ revoked: number }>("POST", `/accounts/${id(accountId)}/sessions/revoke`, { body: {} }),
    approve: (actionId: string) => adminRequest<AccountChange>("POST", `/accounts/approvals/${id(actionId)}/approve`, { body: {} }),
    reject: (actionId: string) => adminRequest<AccountChange>("POST", `/accounts/approvals/${id(actionId)}/reject`, { body: {} }),
  },

  /** The pre-visit rows, read-only (`platform_operator`, `records_viewer`, `auditor`). Every call is audited by the API. */
  previsit: {
    list: (filters: PrevisitFilters = {}, signal?: AbortSignal) => {
      const q = new URLSearchParams();
      for (const [k, v] of Object.entries(filters)) if (v !== undefined && v !== "") q.set(k, String(v));
      const s = q.toString();
      return adminRequest<PrevisitList>("GET", `/previsit${s ? `?${s}` : ""}`, { signal });
    },
    open: (recordId: string, signal?: AbortSignal) => adminRequest<PrevisitDetail>("GET", `/previsit/${id(recordId)}`, { signal }),
    /** Full TC and name of this one row; limited per account (`429 too_many_reveals`). */
    reveal: (recordId: string) => adminRequest<PrevisitIdentity>("POST", `/previsit/${id(recordId)}/reveal`, { body: {} }),
  },

  /** The research read-aloud records (`platform_operator` only); opening one and playing a chunk are audited by the API. */
  research: {
    list: (offset = 0, signal?: AbortSignal) => adminRequest<ResearchList>("GET", `/research${offset ? `?offset=${offset}` : ""}`, { signal }),
    open: (researchId: string, signal?: AbortSignal) => adminRequest<ResearchDetail>("GET", `/research/${id(researchId)}`, { signal }),
    /** The audio of one chunk (16 kHz mono WAV, the patient's own voice on the pod). */
    audio: (researchId: string, n: number, signal?: AbortSignal) => adminBlob(`/research/${id(researchId)}/chunks/${n}`, signal),
    /** One zip of the selected records' dated folders with a `manifest.json` (decision 55); audited by the API. */
    download: (selection: ResearchSelection) => adminBlob("/research/download", undefined, selection),
    /** The reading data per line (read-along, migration 0033); audited by the API. */
    readalong: (signal?: AbortSignal) => adminRequest<ReadalongSummary>("GET", "/research/readalong", { signal }),
    /** Every reading as one CSV file; audited by the API with the research ids it carried. */
    readalongCsv: () => adminBlob("/research/readalong.csv"),
  },

  /** RB-50: anonymised conversation traces (`platform_operator` only); opening one and exporting are audited. */
  traces: {
    list: (filters: TraceFilters & { offset?: number }, signal?: AbortSignal) => {
      const q = new URLSearchParams(Object.entries(filters).filter(([, v]) => v !== undefined && v !== "" && v !== 0).map(([k, v]) => [k, String(v)])).toString();
      return adminRequest<TraceList>("GET", `/traces${q ? `?${q}` : ""}`, { signal });
    },
    summary: (filters: TraceFilters, signal?: AbortSignal) => {
      const q = new URLSearchParams(Object.entries(filters).filter(([, v]) => v)).toString();
      return adminRequest<TraceStats>("GET", `/traces/summary${q ? `?${q}` : ""}`, { signal });
    },
    open: (traceId: string, signal?: AbortSignal) => adminRequest<TraceDetail>("GET", `/traces/${id(traceId)}`, { signal }),
    /** The filtered traces as JSON Lines, one trace with its events per line. */
    export: (filters: TraceFilters) => adminBlob("/traces/export", undefined, filters),
    /** RB-57: p50 / p95 per day and route between two days (default the last 14), and the slowest lines. */
    latency: (range: { from?: string; to?: string }, signal?: AbortSignal) => {
      const q = new URLSearchParams(Object.entries(range).filter((e): e is [string, string] => Boolean(e[1]))).toString();
      return adminRequest<Latency>("GET", `/traces/latency${q ? `?${q}` : ""}`, { signal });
    },
  },

  /** RB-65: participation and drop-off of the pre-visit and the research read-aloud (`platform_operator` only). */
  telemetry: {
    previsit: (filters: TelemetryFilters, signal?: AbortSignal) => {
      const q = new URLSearchParams(Object.entries(filters).filter((e): e is [string, string] => Boolean(e[1]))).toString();
      return adminRequest<PrevisitTelemetry>("GET", `/telemetry/previsit${q ? `?${q}` : ""}`, { signal });
    },
    research: (filters: TelemetryFilters, signal?: AbortSignal) => {
      const q = new URLSearchParams(Object.entries(filters).filter((e): e is [string, string] => Boolean(e[1]))).toString();
      return adminRequest<ResearchTelemetry>("GET", `/telemetry/research${q ? `?${q}` : ""}`, { signal });
    },
  },

  /** RB-57: line reports from the booth (`platform_operator` only); the handled mark is audited by the API. */
  lineReports: {
    list: (filters: LineReportFilters & { offset?: number }, signal?: AbortSignal) => {
      const q = new URLSearchParams(Object.entries(filters).filter(([, v]) => v !== undefined && v !== "" && v !== 0).map(([k, v]) => [k, String(v)])).toString();
      return adminRequest<LineReportList>("GET", `/line-reports${q ? `?${q}` : ""}`, { signal });
    },
    handled: (reportId: string, handled: boolean) => adminRequest<LineReport>("POST", `/line-reports/${id(reportId)}/handled`, { body: { handled } }),
    /** The same filters, grouped by line. */
    lines: (filters: LineReportFilters & { offset?: number }, signal?: AbortSignal) => {
      const q = new URLSearchParams(Object.entries(filters).filter(([, v]) => v !== undefined && v !== "" && v !== 0).map(([k, v]) => [k, String(v)])).toString();
      return adminRequest<LineReportLines>("GET", `/line-reports/lines${q ? `?${q}` : ""}`, { signal });
    },
    /** Every report of one line handled (or open again); one audit row. */
    lineHandled: (lineKey: string, handled: boolean) => adminRequest<{ line_key: string; changed: number; count: number; open: number }>("POST", `/line-reports/lines/${id(lineKey)}/handled`, { body: { handled } }),
  },

  /** Booth errors ("Kiosk hataları"): every signed-in admin reads them; the limit reset is `platform_operator`'s (audited). */
  kioskErrors: {
    list: (filters: KioskErrorFilters & { offset?: number }, signal?: AbortSignal) => {
      const q = new URLSearchParams(Object.entries(filters).filter(([, v]) => v !== undefined && v !== "" && v !== 0).map(([k, v]) => [k, String(v)])).toString();
      return adminRequest<KioskErrorList>("GET", `/kiosk-errors${q ? `?${q}` : ""}`, { signal });
    },
    summary: (signal?: AbortSignal) => adminRequest<KioskErrorSummary>("GET", "/kiosk-errors/summary", { signal }),
    resetLimit: (kiosk: string) => adminRequest<KioskLimitReset>("POST", "/kiosk-errors/reset-limit", { body: { kiosk } }),
  },

  /** Acceptance test patients (`platform_operator` only; every change is audited by the API). */
  testPatients: {
    list: (signal?: AbortSignal) => adminRequest<{ items: TestPatient[]; max: number }>("GET", "/acceptance-patients", { signal }),
    create: (body: TestPatientInput) => adminRequest<TestPatient>("POST", "/acceptance-patients", { body }),
    update: (patientId: string, body: TestPatientInput) => adminRequest<TestPatient>("PUT", `/acceptance-patients/${id(patientId)}`, { body }),
    remove: (patientId: string) => adminRequest<void>("DELETE", `/acceptance-patients/${id(patientId)}`),
    /** The whole T.C. number of one test identity, on "Göster" only; the API audits every reveal. */
    reveal: (patientId: string) => adminRequest<{ id: string; tc: string }>("POST", `/acceptance-patients/${id(patientId)}/reveal`),
  },

  /** Owner decision 186: the scheduled backups' last round and the copy folder (`backup.copy_to`, changed through `settings.write`). */
  backups: {
    read: (signal?: AbortSignal) => adminRequest<BackupView>("GET", "/backups", { signal }),
  },

  settings: {
    read: (signal?: AbortSignal) => adminRequest<SettingsDoc>("GET", "/settings", { signal }),
    /** `version` is the one the page was read at; a change made elsewhere since then is a `409 version_conflict`. */
    write: (key: string, value: SettingValue, version: number, force = false) =>
      adminRequest<SettingSaved>("PUT", `/settings/${id(key)}`, { body: force ? { value, force } : { value }, ifMatch: version }),
  },
};
