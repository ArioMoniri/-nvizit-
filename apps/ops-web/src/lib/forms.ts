import { fmtNumber } from "@onvizit/ui/format";
import type { Sentence } from "./sentence";

/** Shapes of `/admin/v1/forms` (department examination forms, owner decisions 88, 89, 91). Ids and counts only. */
export type FormVersion = {
  version: string;
  created_at: string;
  created_by: string;
  form_sha256: string;
  summary: { fields: number; own_fields: number; history_fields: number; diagnosis: "list" | "popup"; skipped: Record<string, number> };
};
export type FormService = { service_code: string; service_name: string; department: string | null; active: string | null; versions: FormVersion[] };
/** A code or a name of the appointment service and the pack it is routed to (admin aliases). */
export type RouteAlias = { match_key: string; label: string; department: string; source?: "admin" | "auto"; updated_at: string };
/** A department the appointment service named in a lookup (code and name only), with its suggested pack. */
export type Discovered = {
  match_key: string;
  code: string;
  name: string;
  first_seen: string;
  last_seen: string;
  count: number;
  suggested: string | null;
  suggestion: "exact" | "alias" | "partial" | "none";
  state: "new" | "routed" | "auto" | "mapped" | "reverted";
  routed_to: string | null;
  via: string;
};
/** A department that matched no route, alias or pack in the last 7 days (interviewed with the general pack). */
export type Unmapped = { match_key: string; code: string; name: string; count: number; last_seen: string };
export type FormsPage = {
  services: FormService[];
  aliases?: RouteAlias[];
  unmapped?: Unmapped[];
  discovered?: Discovered[];
  packs: { code: string; name: string }[];
  last_import: { at: string; by: string; summary: { departments: number; fields: number } } | null;
};
export type MediaPlan = {
  department: string;
  kind: "voice" | "video";
  state: string;
  quote?: { provider: string; paid: boolean; item_count: number; characters: number; confirm_token: string | null };
  job?: { id: string };
};
export type ImportResult = {
  departments: number;
  fields: number;
  created: string[];
  unchanged: number;
  activated: { service_code: string; version: string; department: string }[];
  media: MediaPlan[];
};

const KIND: Record<MediaPlan["kind"], string> = { voice: "Ses", video: "Video" };
const STATES: Record<string, string> = {
  queued: "kuyruğa alındı (ücretsiz sağlayıcı)",
  needs_confirm: "fiyat alındı; üretim için onayınız gerekiyor",
  over_cap: "günlük harcama sınırını aşıyor; sınır artırılmadan üretilmez",
  provider_unavailable: "bağlı sağlayıcı yok",
  nothing_to_render: "eksik klip yok",
};

/** One line of what the activation planned for a pack's clips. */
export function mediaLine(m: MediaPlan): string {
  const quote = m.quote ? ` — ${fmtNumber(m.quote.item_count)} satır${m.quote.characters ? `, ${fmtNumber(m.quote.characters)} karakter` : ""}` : "";
  return `${KIND[m.kind]} (${m.department}): ${STATES[m.state] ?? m.state}${quote}`;
}

export function versionLine(v: FormVersion): string {
  const s = v.summary;
  const history = s.history_fields ? `, ${fmtNumber(s.history_fields)} öykü alanı` : "";
  const diagnosis = s.diagnosis === "list" ? "tanı listesi (ICD-10 + ICD-11 öneri)" : "genel tanı bloğu";
  return `${fmtNumber(s.fields)} alan (${fmtNumber(s.own_fields)} bölüme özel${history}); ${diagnosis}`;
}

export function formsSentence(page: FormsPage): Sentence {
  const active = page.services.filter((s) => s.active).length;
  if (!page.services.length) return ["Bölüm formu yüklenmedi; her bölüm genel muayene formuyla yazılır."];
  return [
    `${fmtNumber(page.services.length)} hizmet kodundan `,
    { text: `${fmtNumber(active)}`, tone: "accent" },
    " tanesinin kendi formu etkin; diğerleri genel muayene formuyla yazılır.",
  ];
}

const SUGGESTION: Record<Discovered["suggestion"], string> = {
  exact: "adı aynı",
  alias: "bilinen diğer adı",
  partial: "adında geçiyor",
  none: "",
};

/** The department as the service sends it: "code (name)", or the name alone. */
export function departmentLabel(d: { code: string; name: string }): string {
  return d.code ? `${d.code}${d.name ? ` (${d.name})` : ""}` : d.name;
}

/** Seen departments that no route, alias or pack matches yet (they get the general set). */
export function newDepartments(page: FormsPage): Discovered[] {
  return (page.discovered ?? []).filter((d) => d.routed_to === null);
}

/** Departments routed by an automatic alias, which the admin can take back. */
export function autoRouted(page: FormsPage): Discovered[] {
  return (page.discovered ?? []).filter((d) => d.state === "auto" && d.routed_to !== null);
}

/** "Öneri: Dahiliye (İç Hastalıkları) — bilinen diğer adı", or "" when nothing is suggested. */
export function suggestionText(d: Discovered, packs: FormsPage["packs"]): string {
  if (!d.suggested || d.suggestion === "none") return "";
  const name = packs.find((p) => p.code === d.suggested)?.name ?? d.suggested;
  return `Öneri: ${name} — ${SUGGESTION[d.suggestion]}`;
}

export function seenLine(d: Discovered): string {
  return `${fmtNumber(d.count)} aramada görüldü, son ${d.last_seen}`;
}
