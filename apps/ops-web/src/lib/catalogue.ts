import { apiUrl } from "@onvizit/ui/runtime";
import { ADMIN_BASE, adminApi, adminRequest, isAdminApiError } from "./adminApi";
import { WORDING_PROBLEM_TR } from "./questionAdmin";

/** The question catalogue of the admin panel (`/admin/v1/catalogue`, on-prem profile only). */

export type TextState = "signed" | "overlay";
export type VoiceState = "ready" | "stale" | "missing";
export type VideoState = "lip_sync" | "redo" | "plate";
export type Filter = "stale_media" | "drafts_pending" | "no_video" | "no_voice" | "red_flag";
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
/** `counts`: the rows of each filter among the searched rows, before the filter (an older api has none). */
export type QuestionTable = { department: { code: string; name: string; pack_hash: string }; language: string; languages: string[]; items: QuestionRow[]; counts?: Record<Filter | "all", number> };

export type Voice = {
  state: VoiceState;
  clip_sha256: string;
  source?: "regenerated" | "shipped";
  /** Owner decisions 103, 104: whose voice the clip is; a wording with no clip is said live by Vela. */
  speaker?: Speaker;
  provider?: string;
  fingerprint?: string | null;
  bytes?: number | null;
  duration_ms?: number | null;
  rendered_at?: string | null;
  /** Owner decision 110: the quality its master was made at (null: before it was recorded) and the master. */
  quality?: string | null;
  master?: Master | null;
};
/** A master kept next to the playback copy (owner decision 110); `object_key` and `sha256` name it. */
export type Master = { object_key: string; sha256: string; format?: string | null; sample_rate?: number | null; bitrate?: number | null; bytes?: number | null };
export type Video = { state: VideoState; clip_sha256: string; plate?: string; eligible?: boolean; provider?: string; duration_ms?: number | null; rendered_at?: string | null; quality?: string | null; master?: Master | null };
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
/**
 * `GET /catalogue/media/missing` (owner decisions 93, 106): lines meant for Viva with no lip-sync video
 * (`total`, `credits`) or no clip of her cloud voice (`voice`), the providers' balance where known and whether
 * it covers the quote. The voice fields are absent on an older api.
 */
export type MissingVideos = {
  total: number;
  credits_per_line: number;
  credits: number;
  lines?: number;
  voice?: { lines: number; characters: number; booth_lines: number };
  balance?: { voice_characters: number | null; video_credits: number | null };
  affordable?: { voice: boolean | null; video: boolean | null };
  /** Owner decision 110: of `total`, lines whose lip-sync video was made from a clip since regenerated. */
  video_redo?: number;
  departments: { department: string; missing: number; voice_missing?: number }[];
  /** Whether a paid cloud provider is connected (presence only); absent from an older api: none. */
  paid_connected?: { voice: boolean; video: boolean };
  /** "off": both paid providers are off (the pod); no credits, no generate button (site review P0). */
  cloud_generation?: "on" | "off";
};
/** `GET /catalogue/media/failed`: lines whose last render failed and that still have no media. */
export type FailedGroup = { kind: MediaKind; department: string; language: string; count: number; keys: string[]; reasons: Record<string, number>; last_job_at: string | null };
export type FailedLines = { total: number; groups: FailedGroup[] };
/** What the panel says instead of the credit banner while cloud generation is off. */
export const CLOUD_OFF_TR =
  "Eksik ses/video satırları kurum içi seslendirmeyle karşılanıyor; tam kit birleşik paketi getirir. Bulut üretimi bu kurulumda kapalıdır.";
/** Who speaks a line (owner decisions 103, 104): Viva and Vida in their cloud voices, Vela off screen on the pod. */
export type Speaker = "viva" | "vida" | "vela";
export const SPEAKER_TR: Record<Speaker, string> = { viva: "Viva", vida: "Vida", vela: "Vela" };
/** The quoted lines that are Vela's while the cloud voice stays off (keys only, the first 50). */
export type VelaLines = { count: number; keys: string[] };
export type Quote = {
  kind: MediaKind;
  provider: string;
  paid: boolean;
  item_count: number;
  characters: number;
  credits: number | null;
  cap: Cap | null;
  within_cap: boolean;
  confirm_token: string | null;
  expires_at: string | null;
  vela_lines?: VelaLines;
  /** Owner decision 110: the master's quality, whether it re-renders media made lower, lines left out. */
  quality?: string;
  upgrade?: boolean;
  other_speaker?: number;
  more?: number;
};
export type JobItem = { department: string; language: string; key: string; clip_sha256: string; status: string; reason: string | null; attempts?: number };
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
const catalogueUrl = (path: string) => apiUrl(`${ADMIN_BASE}/catalogue/${path}`);
/** What the panel's player loads: the clip or the video of a wording, by its clip key. */
export const mediaUrl = (kind: MediaKind, clipSha256: string) => catalogueUrl(`media/file/${kind}/${clipSha256}`);

/** A read of `/admin/v1/catalogue/<path>` through the panel's one client. */
export function readCatalogue<T>(path: string, query: Record<string, string | undefined> = {}, signal?: AbortSignal): Promise<T> {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(query)) if (v) q.set(k, v);
  const s = q.toString();
  return adminApi.get<T>(`/catalogue/${path}${s ? `?${s}` : ""}`, signal);
}

/** A change under `/admin/v1/catalogue/<path>`; the client adds the session's CSRF value. */
export function changeCatalogue<T>(method: "PUT" | "POST" | "DELETE", path: string, body?: unknown): Promise<T> {
  return adminRequest<T>(method, `/catalogue/${path}`, method === "DELETE" ? {} : { body: body ?? {} });
}

export const messageOf = (e: unknown): string => {
  if (!isAdminApiError(e)) return "İşlem yapılamadı.";
  // A wording refused by the signed-template checks says which rule it broke ("siz", diagnosis words …).
  const why = e.code === "invalid_text" && e.detail ? WORDING_PROBLEM_TR[e.detail] : undefined;
  return [e.serverMessage ?? e.code, why].filter(Boolean).join(" ");
};
export const codeOf = (e: unknown): string => (isAdminApiError(e) ? e.code : "");

export const can = {
  edit: (roles: string[]) => roles.includes("content_author") || roles.includes("platform_operator"),
  approve: (roles: string[]) => roles.includes("clinical_approver"),
  regenerate: (roles: string[]) => roles.includes("content_author") || roles.includes("platform_operator"),
  switchFollowups: (roles: string[]) => roles.includes("clinical_approver") || roles.includes("platform_operator"),
};

export const SECTION_TR: Record<string, string> = { complaint: "Şikâyet", details: "Ayrıntı", warning_signs: "Uyarı belirtisi", history: "Öykü", medications: "İlaç", medication: "İlaç", pain: "Ağrı", abrupt: "Ani başlangıç", family: "Aile", allergy: "Alerji" };
export const KIND_TR: Record<string, string> = { yes_no: "Evet / hayır", number: "Sayı", single_choice: "Tek seçim", single: "Tek seçim", multi_choice: "Çoklu seçim", free_text: "Serbest metin", text: "Metin", pain: "Ağrı ölçeği", scale: "Ölçek", instruction: "Yönerge", acknowledgement: "Onay" };
export const LANGUAGE_TR: Record<string, string> = { tr: "Türkçe", en: "İngilizce", ar: "Arapça", ru: "Rusça" };
export const FILTER_TR: Record<Filter | "all", string> = { all: "Tümü", no_voice: "Sesi eksik", red_flag: "Kırmızı bayraklı", drafts_pending: "İmzasız değişiklik", stale_media: "Sesi eski", no_video: "Videosu yok" };
export const VOICE_TR: Record<VoiceState, string> = { ready: "Ses hazır", stale: "Ses eski", missing: "Ses yok" };
export const VIDEO_TR: Record<VideoState, string> = { lip_sync: "Dudak eşlemeli video", redo: "Video yeniden gerekli", plate: "Genel görüntü" };
export const QUALITY_TR: Record<string, string> = {
  standard: "standart (MP3 128 kbit/s)",
  high: "yüksek (MP3 192 kbit/s)",
  studio: "stüdyo (44,1 kHz WAV)",
  "720": "720 piksel",
  "1080": "1080 piksel",
  original: "sağlayıcının özgün dosyası",
};
export const UPGRADE_TR = "Daha yüksek kalitede yeniden üret";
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
  server_error: "Sağlayıcı sunucu hatası verdi (tekrar denendi)",
  language_unavailable: "Bu dil sunulmuyor",
  no_voice_clip: "Önce ses kaydı gerekli",
  no_plate: "Genel görüntü dosyası yok",
  qc_failed: "Video denetimden geçmedi",
  interrupted: "Servis yeniden başladı",
  internal: "Beklenmeyen hata",
};
export const reasonTr = (reason: string | null) => (reason ? (REASON_TR[reason] ?? reason) : "");

/** "12 satır · Sağlayıcı sunucu hatası verdi (tekrar denendi) 10, Sağlayıcıya ulaşılamadı 2". */
export function failedLine(g: Pick<FailedGroup, "count" | "reasons">): string {
  const why = Object.entries(g.reasons)
    .sort((a, b) => b[1] - a[1])
    .map(([r, n]) => `${reasonTr(r)} ${n}`)
    .join(", ");
  return `${g.count} satır${why ? ` · ${why}` : ""}`;
}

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
