import { apiUrl, credentialsMode } from "@onvizit/ui/runtime";
import { readError, type OpsError } from "./useOps";

/** The question catalogue of the admin panel (`/admin/v1/catalogue`, on-prem profile only). */

export type TextState = "signed" | "overlay";
export type VoiceState = "ready" | "stale" | "missing";
export type VideoState = "lip_sync" | "plate";
export type Filter = "stale_media" | "drafts_pending" | "no_video";
export type MediaKind = "voice" | "video";

export type DepartmentRow = { code: string; name: string; questions: number; drafts_pending: number; overlays: number };
export type Departments = { departments: DepartmentRow[]; languages: string[]; filters: Filter[] };

export type QuestionRow = {
  item_id: string;
  label: string;
  kind: string;
  tier: string;
  section: string;
  module: string | null;
  red_flag: boolean;
  text: string;
  texts: number;
  overlays: number;
  drafts_pending: number;
  stale_media: number;
  voice: VoiceState;
  video: VideoState;
  followups: number;
  live_followups: boolean;
};
export type QuestionTable = { department: { code: string; name: string; pack_hash: string }; language: string; languages: string[]; items: QuestionRow[] };

export type Voice = {
  state: VoiceState;
  clip_sha256: string;
  source?: "regenerated" | "shipped";
  provider?: string;
  fingerprint?: string | null;
  bytes?: number | null;
  duration_ms?: number | null;
  rendered_at?: string | null;
};
export type Video = { state: VideoState; clip_sha256: string; plate?: string; eligible?: boolean; provider?: string; duration_ms?: number | null; rendered_at?: string | null };
export type Draft = { id: string; text: string; text_sha256: string; author_role: string; updated_at: string; stale: boolean };
export type Signoff = { action: "approve" | "rollback"; approver_role: string; author_role: string | null; decided_at: string };
export type TextEntry = {
  key: string;
  field: "text" | "help" | "why" | "simple" | "proxy" | "variant" | "option" | "clarify";
  part: string;
  signed_text: string;
  signed_sha256: string;
  text: string;
  text_sha256: string;
  state: TextState;
  draft: Draft | null;
  signoff: Signoff | null;
  voice: Voice;
  video: Video;
};
export type SignedFollowup = { trigger_id: string; when: unknown; modules: string[]; items: { item_id: string; label: string; text: string; red_flag: boolean }[] };
export type QuestionDetail = {
  department: string;
  language: string;
  languages: string[];
  item: { item_id: string; label: string; kind: string; tier: string; section: string; module: string | null; red_flag: boolean; options: string[] };
  texts: TextEntry[];
  followups: { signed: SignedFollowup[]; live: { enabled: boolean; allowed: boolean; recent: string[]; records_available: boolean } };
};

export type Cap = { limit: number; used: number; remaining: number };
export type ProviderKind = { choice: string; selected: string; cloud: { connected: boolean; needs_vendor_details?: boolean }; on_prem: { configured: boolean }; cap: Cap };
export type Providers = { reachable: boolean; voice: ProviderKind; video: ProviderKind };
export type Quote = { kind: MediaKind; provider: string; paid: boolean; item_count: number; characters: number; cap: Cap | null; within_cap: boolean; confirm_token: string | null; expires_at: string | null };
export type JobItem = { department: string; language: string; key: string; clip_sha256: string; status: string; reason: string | null };
export type Job = {
  id: string;
  kind: MediaKind;
  provider: string;
  paid: boolean;
  status: "queued" | "running" | "done" | "failed";
  failure_reason: string | null;
  item_count: number;
  done_count: number;
  failed_count: number;
  characters: number;
  created_at: string;
  items: JobItem[];
};
export type Session = { roles: string[]; csrf_token: string };

const BASE = "/admin/v1";
export const catalogueUrl = (path: string) => apiUrl(`${BASE}/catalogue/${path}`);
/** What the panel's player loads: the clip or the video of a wording, by its clip key. */
export const mediaUrl = (kind: MediaKind, clipSha256: string) => catalogueUrl(`media/file/${kind}/${clipSha256}`);

const credentials = (): Pick<RequestInit, "credentials"> => ({ credentials: credentialsMode() });

async function parse<T>(r: Response): Promise<T> {
  if (!r.ok) throw await readError(r);
  return r.status === 204 ? (undefined as T) : ((await r.json()) as T);
}

/** The signed-in admin: roles decide which actions the page offers; the token goes on every change. */
export async function readSession(): Promise<Session> {
  return parse<Session>(await fetch(apiUrl(`${BASE}/auth/session`), { cache: "no-store", headers: { Accept: "application/json" }, ...credentials() }));
}

export async function readCatalogue<T>(path: string, query: Record<string, string | undefined> = {}): Promise<T> {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(query)) if (v) q.set(k, v);
  const s = q.toString();
  return parse<T>(await fetch(catalogueUrl(path) + (s ? `?${s}` : ""), { cache: "no-store", headers: { Accept: "application/json" }, ...credentials() }));
}

export async function changeCatalogue<T>(csrf: string, method: "PUT" | "POST" | "DELETE", path: string, body?: unknown): Promise<T> {
  return parse<T>(
    await fetch(catalogueUrl(path), {
      method,
      headers: { "Content-Type": "application/json", Accept: "application/json", "X-CSRF": csrf },
      body: body === undefined ? undefined : JSON.stringify(body),
      ...credentials(),
    }),
  );
}

export const messageOf = (e: unknown): string => (e as OpsError).message ?? "İşlem yapılamadı.";
export const codeOf = (e: unknown): string => (e as OpsError).code ?? "";

export const can = {
  edit: (roles: string[]) => roles.includes("content_author") || roles.includes("platform_operator"),
  approve: (roles: string[]) => roles.includes("clinical_approver"),
  regenerate: (roles: string[]) => roles.includes("content_author") || roles.includes("platform_operator"),
  switchFollowups: (roles: string[]) => roles.includes("clinical_approver") || roles.includes("platform_operator"),
};

export const LANGUAGE_TR: Record<string, string> = { tr: "Türkçe", en: "İngilizce", ar: "Arapça", ru: "Rusça" };
export const FILTER_TR: Record<Filter | "all", string> = { all: "Tümü", drafts_pending: "Taslak bekleyen", stale_media: "Sesi eski", no_video: "Videosu yok" };
export const VOICE_TR: Record<VoiceState, string> = { ready: "Ses hazır", stale: "Ses eski", missing: "Ses yok" };
export const VIDEO_TR: Record<VideoState, string> = { lip_sync: "Dudak eşlemeli video", plate: "Genel görüntü" };
export const PROVIDER_TR: Record<string, string> = { cloud: "Bulut sağlayıcı", on_prem: "Kurum içi uç nokta", voice_only: "Yalnızca ses", off: "Kapalı", unavailable: "Bağlı sağlayıcı yok" };
export const JOB_TR: Record<Job["status"], string> = { queued: "Sırada", running: "Çalışıyor", done: "Bitti", failed: "Başarısız" };
const REASON_TR: Record<string, string> = {
  provider_unavailable: "Sağlayıcı bağlı değil",
  text_changed: "Metin bu arada değişti",
  unreachable: "Sağlayıcıya ulaşılamadı",
  timeout: "Sağlayıcı zamanında yanıt vermedi",
  quota: "Sağlayıcının kotası doldu",
  rejected: "Sağlayıcı isteği kabul etmedi",
  bad_response: "Sağlayıcının yanıtı kullanılamadı",
  language_unavailable: "Bu dil sunulmuyor",
  no_voice_clip: "Önce ses kaydı gerekli",
  no_plate: "Genel görüntü dosyası yok",
  qc_failed: "Video denetimden geçmedi",
  interrupted: "Servis yeniden başladı",
  internal: "Beklenmeyen hata",
};
export const reasonTr = (reason: string | null) => (reason ? (REASON_TR[reason] ?? reason) : "");

export function fieldTr(t: Pick<TextEntry, "field" | "part">): string {
  switch (t.field) {
    case "text":
      return "Soru metni";
    case "help":
      return "Yardım metni";
    case "why":
      return "Neden soruyoruz";
    case "simple":
      return "Sade anlatım";
    case "proxy":
      return "Hasta yakını için";
    case "clarify":
      return "Yeniden sorma metni";
    case "variant":
      return `Koşullu metin ${Number(t.part) + 1}`;
    case "option":
      return `Seçenek: ${t.part}`;
  }
}

/** A signed rule condition in one line, ids and codes as the pack writes them. Read-only. */
export function conditionTr(when: unknown): string {
  if (typeof when !== "object" || when === null) return "";
  const w = when as Record<string, unknown>;
  if (Array.isArray(w.all)) return w.all.map(conditionTr).join(" ve ");
  if (Array.isArray(w.any)) return `(${w.any.map(conditionTr).join(" veya ")})`;
  if (w.not) return `değil: ${conditionTr(w.not)}`;
  const [op, value] = Object.entries(w).find(([k]) => k !== "item") ?? ["", ""];
  const shown = Array.isArray(value) ? value.join(", ") : String(value);
  const sign: Record<string, string> = { eq: "=", ne: "≠", in: "şunlardan biri:", contains: "içeriyor:", gte: "≥", gt: ">", lte: "≤", lt: "<", answered: "yanıtlandı:" };
  return `${String(w.item)} ${sign[op] ?? op} ${shown}`;
}
