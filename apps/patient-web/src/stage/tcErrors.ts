import type { Dict, Lang } from "@/i18n";
import { ApiError } from "@/lib/api";

/**
 * Every outcome of the T.C. entry, the lookup (onprem-v1 section 5.3) and the session start from it (section
 * 5.4), mapped to one state the patient can act on: a short title, one sentence on what to do next, the
 * actions that make sense, and whether the typed digits are kept for a correction. The api's code is never
 * shown: it goes to the booth event log and the "Sorun bildir" data (lib/boothEvents.ts).
 *
 * The api answers "no such number", "no appointment today", "service down" and "certificate refused" with
 * one `404 lookup_no_result` on purpose (the screen must not tell which); the booth cannot and does not
 * tell them apart either.
 */
export const TC_DIGITS = 11;

/**
 * Every line of `boothErrors` and the owner decision that signed it (2026-12-23, clinician role; en/ar/ru on the
 * AI-draft basis of decision 144; docs/review/signoff-162-tc-mic.md). Decision 162 signed the sign-off list as
 * drafted; decision 166 the two lines the PR had added beyond it. A line that is not here is a draft and is
 * never shown (`boothErrorSigned`); tests/unit/tcErrors.test.tsx fails on a dictionary key missing here.
 */
const D162 = 162;
const D166 = 166;
export const BOOTH_ERRORS_SIGNED: Readonly<Record<string, number>> = {
  ...Object.fromEntries(
    ["short", "checksum", "notFound", "rateLimited", "network", "server", "kiosk", "expired", "gone", "department", "elsewhere", "startFailed"].map((k) => [`tc.${k}`, D162]),
  ),
  ...Object.fromEntries(["notFoundHint", "rateLimitedNow", "childFound", "childMine", "childNotMine", "fix", "retry", "clear", "again"].map((k) => [`tc.${k}`, D162])),
  ...Object.fromEntries(["denied", "noDevice", "busy", "consent", "relay", "type", "retry"].map((k) => [`mic.${k}`, D162])),
  "tc.masked": D166,
  "mic.noSpeech": D166,
};

/** Whether the `boothErrors` line at `key` ("tc.notFound", "mic.noSpeech") is signed and may be shown. */
export function boothErrorSigned(key: string): boolean {
  return Object.hasOwn(BOOTH_ERRORS_SIGNED, key);
}

export type TcOutcome =
  | "short"
  | "checksum"
  | "notFound"
  | "rateLimited"
  | "network"
  | "server"
  | "kiosk"
  | "expired"
  | "gone"
  | "department"
  | "elsewhere"
  | "startFailed";

export type TcAction = "fix" | "retry" | "clear" | "again";

export interface TcState {
  outcome: TcOutcome;
  /** The closed code for the log and the report (the api's code, or the booth's own). Never shown. */
  code: string;
  title: string;
  body: string;
  /** A second, smaller line (the child's number). */
  hint: string | null;
  actions: TcAction[];
  /** The digits stay (masked) so the patient corrects them instead of typing all eleven again. */
  keep: boolean;
  /** "Tekrar dene" waits this many seconds (429 Retry-After). */
  wait: number | null;
}

/** The two check digits of a T.C. number (as services/api/onvizit_api/tc.py checks them). */
export function tcChecksumOk(value: string): boolean {
  if (!/^\d{11}$/.test(value) || value[0] === "0") return false;
  const d = [...value].map(Number);
  const odd = d[0]! + d[2]! + d[4]! + d[6]! + d[8]!;
  const even = d[1]! + d[3]! + d[5]! + d[7]!;
  const tenth = (((odd * 7 - even) % 10) + 10) % 10;
  const eleventh = (d.slice(0, 9).reduce((a, b) => a + b, 0) + tenth) % 10;
  return d[9] === tenth && d[10] === eleventh;
}

/** Dots for every digit but the last two: "•••••••••46". Shorter input shows dots only. */
export function maskTc(digits: string): string {
  if (digits.length < TC_DIGITS) return "•".repeat(digits.length);
  return "•".repeat(digits.length - 2) + digits.slice(-2);
}

const codeOf = (e: unknown): { code: string; status: number } =>
  e instanceof ApiError ? { code: e.code, status: e.status } : { code: "client_error", status: 0 };

/** The lookup's refusal → its outcome. */
export function lookupOutcome(e: unknown): { outcome: TcOutcome; code: string; status: number } {
  const { code, status } = codeOf(e);
  if (code === "tc_invalid") return { outcome: "checksum", code, status };
  if (code === "lookup_rate_limited" || status === 429) return { outcome: "rateLimited", code, status };
  if (code === "lookup_no_result" || status === 404) return { outcome: "notFound", code, status };
  if (code === "network" || status === 0) return { outcome: "network", code, status };
  if (status === 401 || status === 403) return { outcome: "kiosk", code, status };
  return { outcome: "server", code, status };
}

/** The session start's refusal → its outcome; `exists` is not an error (the screen offers a restart). */
export function startOutcome(e: unknown): { outcome: TcOutcome | "exists"; code: string; status: number } {
  const { code, status } = codeOf(e);
  if (code === "previsit_exists") return { outcome: "exists", code, status };
  if (code === "lookup_expired" || status === 410) return { outcome: "expired", code, status };
  if (code === "choice_unknown" || code === "not_found") return { outcome: "gone", code, status };
  if (code === "department_unavailable") return { outcome: "department", code, status };
  if (code === "previsit_busy") return { outcome: "elsewhere", code, status };
  if (status === 401 || status === 403) return { outcome: "kiosk", code, status };
  return { outcome: "startFailed", code, status };
}

/** Outcomes of the session start that go back to the number (the lookup ticket is spent or useless). */
export const BACK_TO_NUMBER: ReadonlySet<TcOutcome> = new Set(["expired", "gone", "department", "elsewhere", "kiosk"]);

const ACTIONS: Record<TcOutcome, TcAction[]> = {
  short: ["fix"],
  checksum: ["fix", "clear"],
  notFound: ["fix", "retry"],
  rateLimited: ["retry", "fix"],
  network: ["retry", "fix"],
  server: ["retry", "fix"],
  kiosk: ["again"],
  expired: ["again"],
  gone: ["again"],
  department: ["again"],
  elsewhere: ["again"],
  startFailed: ["retry"],
};
const KEEP: ReadonlySet<TcOutcome> = new Set(["short", "checksum", "notFound", "rateLimited", "network", "server"]);

/** The state of one outcome in the screen's language. `n`: digits typed (short); `wait`: seconds (429). */
export function tcState(outcome: TcOutcome, code: string, t: Dict, opts: { n?: number; wait?: number | null } = {}): TcState {
  const e = t.boothErrors.tc;
  const wait = outcome === "rateLimited" ? Math.max(1, Math.round(opts.wait ?? 30)) : null;
  const pick = e[outcome];
  const body = typeof pick.body === "function" ? (outcome === "short" ? pick.body(opts.n ?? 0) : pick.body(wait ?? 30)) : pick.body;
  return { outcome, code, title: pick.title, body, hint: outcome === "notFound" ? e.notFoundHint : null, actions: ACTIONS[outcome], keep: KEEP.has(outcome), wait };
}

/**
 * Owner decision 168 (2026-12-23): every failure the patient cannot fix — too many attempts, connection,
 * server or start failure, another department, open on another screen, kiosk not available, anything unknown
 * (it reads as `server` or `startFailed`) — shows one calm screen instead of its own notice: "Şu anda devam
 * edemiyoruz." / "Lütfen bir görevliye başvurun.", a large "Başa dön", a small "Kod: {kod}" line with the
 * reference code the admin panel finds it by ("Kiosk hataları"), and a return to the start after 30 s. The
 * signed T.C. notices stay where the patient can act (short, checksum, notFound, expired, gone).
 */
export const HALT: ReadonlySet<TcOutcome> = new Set(["rateLimited", "network", "server", "kiosk", "department", "elsewhere", "startFailed"]);
export const HALT_RETURN_S = 30;

/** Decision 168 signed the Turkish lines; decision 188 (2026-12-23) signed the en/ar/ru lines as drafted. */
const D168 = 168;
export const BOOTH_ERRORS_SIGNED_168: Readonly<Record<string, number>> = {
  "halt.title": D168,
  "halt.body": D168,
  "halt.home": D168,
  "halt.code": D168,
  completed: D168,
};
export const SIGNED_168_LANGS: ReadonlySet<Lang> = new Set<Lang>(["tr", "en", "ar", "ru"]);

/** Whether a decision 168 line may be shown in `lang` (Turkish: decision 168; en/ar/ru: decision 188). */
export function haltSigned(key: string, lang: Lang): boolean {
  return SIGNED_168_LANGS.has(lang) && Object.hasOwn(BOOTH_ERRORS_SIGNED_168, key);
}

export interface HaltLines {
  title: string;
  body: string;
  home: string;
  code: (k: string) => string;
}

/**
 * The calm screen's lines in `lang`, each language its own signed lines. A language not signed for them
 * would show the signed lines of decision 162 closest in meaning (the kiosk notice, "Enter the number
 * again", the code alone); since decision 188 every booth language is signed.
 */
export function haltLines(t: Dict, lang: Lang): HaltLines {
  const h = t.boothErrors.halt;
  if (["title", "body", "home", "code"].every((k) => haltSigned(`halt.${k}`, lang))) return h;
  const e = t.boothErrors.tc;
  return { title: e.kiosk.title, body: e.kiosk.body, home: e.again, code: (k) => k };
}

/** A completed pre-visit for the same appointment: decision 168's line where it is signed, else the signed `exists` line. */
export function completedLine(t: Dict, lang: Lang): string {
  return haltSigned("completed", lang) ? t.boothErrors.completed : t.stage.onboarding.exists;
}

/** What the booth reports itself when no server answer carried a reference (`POST /booth/errors`). */
export function reportClass(code: string): "network" | "client" {
  return code === "network" ? "network" : "client";
}
