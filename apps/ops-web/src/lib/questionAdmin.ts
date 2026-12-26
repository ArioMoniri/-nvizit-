/**
 * Question management of the admin panel (`/admin/v1/catalogue/...`, on-prem profile only): the question
 * tree of a department, structure revisions signed by a clinician, clip kits and the alerts.
 */

export type ClipState = "current" | "outdated" | "missing";
export type Clip = { state: ClipState; voice: string; speaker?: string | null; video: string; needs_video: boolean; live_tts: boolean; clip_sha256: string };
export type TreeLine = {
  key: string;
  field: string;
  part: string;
  text: string;
  signed_text: string;
  text_sha256: string;
  signed_sha256: string;
  state: "signed" | "overlay";
  approved_sha256: string | null;
  signoff: { action: string; role: string; at: string } | null;
  draft: boolean;
  clip: Clip;
};
export type TreeItem = {
  item_id: string;
  label: string;
  kind: string;
  tier: string;
  section: string;
  module: string | null;
  red_flag: boolean;
  lock: string | null;
  deactivated: boolean;
  not_asked: boolean;
  text: string;
  opened_by: string[];
  reads: string[];
  lines: TreeLine[];
  match: boolean;
};
export type TreeTrigger = { trigger_id: string; when: unknown; reads: string[]; opens: string[]; modules: string[]; items: string[]; lock: string | null; state: "signed" | "edited" | "off" };
export type Tree = {
  department: { code: string; name: string; pack_hash: string; signed_pack_hash: string; signed_status: "signed" | "pending" | "unsigned"; revision_sha256: string | null };
  language: string;
  languages: string[];
  sections: { section_id: string; title: string }[];
  modules: { module_id: string; title: string; opened_by: string[] }[];
  items: TreeItem[];
  triggers: TreeTrigger[];
  rules: { red: { rule_id: string; when: unknown; reads: string[]; script_id: string; script_text: string; locked: boolean }[]; non_red: { rule_id: string; name: string; when: unknown; reads: string[] }[] };
  counts: { items: number; red_flags: number; deactivated: number; outdated_clips: number; drafts: number; matches: number };
};

export type Changes = { deactivate_items: string[]; deactivate_triggers: string[]; trigger_edits: Record<string, { when?: unknown; activate_items?: string[]; activate_modules?: string[] }> };
export type DiffLine = { change: "item_off" | "item_on" | "followup_off" | "followup_on" | "followup_edit" | "followup_edit_undone"; id: string; label: string; before?: Record<string, unknown>; after?: Record<string, unknown> };
export type StructureSignoff = { id: number; action: "sign" | "rollback"; approved_sha256: string; base_pack_hash: string; pack_hash: string; signer_role: string; author_role: string | null; decided_at: string; changes: Changes; empty: boolean };
export type StructureDraft = { id: string; revision_sha256: string; base_pack_hash: string; author_role: string; updated_at: string; changes: Changes; diff: DiffLine[]; problems: string[]; signable: boolean };
export type Structure = { department: string; signed_pack_hash: string; pack_hash: string; active: StructureSignoff | null; active_applies: boolean; draft: StructureDraft | null; history: StructureSignoff[]; can_rollback: boolean };

export type AlertCounts = { drafts: number; signed_since_kit: number; outdated_clips: number; deactivated: number; check_failures: number; unrouted: number };
export type Alerts = {
  counts: AlertCounts;
  total: number;
  last_kit: { at: string; lines: number; file_sha256: string } | null;
  drafts: ({ kind: "wording"; department: string; language: string; key: string; item_id: string | null; label: string; red_flag: boolean; author_role: string; updated_at: string } | { kind: "structure"; department: string; revision_sha256: string; changes: number; author_role: string; updated_at: string; signable: boolean })[];
  signed_since_kit: { kind: "wording" | "structure"; department: string; language?: string; key?: string; action: string; role: string; at: string }[];
  outdated_clips: { department: string; language: string; key: string; item_id: string; label: string; red_flag: boolean; clip: Clip }[];
  deactivated: { kind: "item" | "followup"; department: string; id: string; label: string }[];
  check_failures: { department: string; where: "draft" | "active"; problems: string[] }[];
  unrouted: { match_key: string; code: string; name: string; count: number; last_seen: string }[];
};

export type OutdatedLine = { department: string; language: string; key: string; item_id: string; label: string; red_flag: boolean; clip: Clip };
export type Clips = {
  outdated: OutdatedLine[];
  count: number;
  kits: { id: string; direction: "export" | "import"; request_id: string | null; lines: number; accepted: number; file_sha256: string; role: string; at: string }[];
  voice: { voice_id: string | null; model_id: string | null; settings_sha: string | null; output_format: string };
};
/** The media banners (GET clips/gaps; ONVIZIT_MEDIA_BANNERS): ``enabled`` false, nothing else. */
export type GapLine = { department: string; language: string; key: string; line_id: string; label: string; red_flag: boolean };
export type MediaGaps =
  | { enabled: false }
  | {
      enabled: true;
      /** What is being made now (ONVIZIT_MEDIA_MAKING): the pending banner's sentence above the counts. */
      making?: "tr_urgent" | "none";
      lipsync: { languages: { language: "en" | "ar" | "ru"; missing: number; fallback: number }[]; count: number; lines: (GapLine & { fallback: boolean })[] };
      /** The Turkish lines still waiting: no lip-sync video of their own, no voice clip; older pods send none. */
      turkish?: { video_missing: number; video_clarify?: number; voice_missing: number };
      upgrade: {
        quality: string;
        count: number;
        /** The re-renders per language (tr first, zeros left out); older pods send none. */
        languages?: { language: "tr" | "en" | "ar" | "ru"; count: number }[];
        lines: (GapLine & { quality: string | null })[];
      };
    };
export type DeltaResult = { kit_id: string; accepted: number; refused: number; results: { line_id: string | null; kind: string | null; key: string | null; status: string; reason: string | null }[] };

export const EMPTY_CHANGES: Changes = { deactivate_items: [], deactivate_triggers: [], trigger_edits: {} };

export const CLIP_TR: Record<ClipState, string> = { current: "Klip güncel", outdated: "Klip güncel değil", missing: "Klip yok" };
export const SIGNED_TR: Record<Tree["department"]["signed_status"], string> = { signed: "İmzalı paket", pending: "İmza bekleyen paket", unsigned: "İmzasız paket" };
export const LOCK_TR: Record<string, string> = {
  red_flag_locked: "Kırmızı bayrak: kapatılamaz",
  red_rule_input_locked: "RED kuralı bu soruyu okur: kapatılamaz",
  rule_input_locked: "Bir kural bu soruyu okur: kapatılamaz",
  core_item_locked: "Temel soru: kapatılamaz",
  red_core_locked: "RED çekirdeğinin sorusu: kapatılamaz",
  derived_item: "Sorulmaz, yanıttan çıkarılır",
  not_asked: "Bu bölümde doktor tamamlar",
  red_flag_trigger_locked: "Kırmızı bayrak sorusu açar: değiştirilemez",
};
export const lockTr = (lock: string | null) => (lock ? (LOCK_TR[lock] ?? lock) : "");
export const TRIGGER_STATE_TR: Record<TreeTrigger["state"], string> = { signed: "İmzalı", edited: "Değiştirildi", off: "Kapalı" };
export const CHANGE_TR: Record<DiffLine["change"], string> = {
  item_off: "Soru kapatılıyor",
  item_on: "Soru yeniden açılıyor",
  followup_off: "Ek soru kuralı kapatılıyor",
  followup_on: "Ek soru kuralı yeniden açılıyor",
  followup_edit: "Ek soru kuralı değişiyor",
  followup_edit_undone: "Ek soru kuralı imzalı haline dönüyor",
};
const PROBLEM_TR: Record<string, string> = {
  red_flag_unreachable: "P10: bu kırmızı bayrak artık sorulamaz",
  red_flag_locked: "Kırmızı bayrak kapatılamaz",
  red_rule_input_locked: "RED kuralının okuduğu soru kapatılamaz",
  rule_input_locked: "Bir kuralın okuduğu soru kapatılamaz",
  core_item_locked: "Temel soru kapatılamaz",
  red_core_locked: "RED çekirdeğinin sorusu kapatılamaz",
  red_flag_trigger_locked: "Kırmızı bayrak sorusu açan kural değiştirilemez",
  unknown_item: "Böyle bir soru yok",
  unknown_trigger: "Böyle bir kural yok",
  trigger_both_off_and_changed: "Bir kural aynı anda kapatılıp değiştirilemez",
  compile_error: "Paket bu değişiklikle derlenmiyor",
  invalid_condition: "Koşul geçersiz",
  signed_pack_changed: "İmzalı paket değişti: taslağı yeniden yazın",
  no_change: "Yürürlükteki revizyonla aynı",
  signed_revision_not_applied: "İmzalı revizyon artık uygulanmıyor (paket yeniden imzalandı)",
  not_asked: "Bu soru zaten sorulmuyor",
  derived_item: "Türetilen soru kapatılamaz",
};
/** A closed problem code (`red_flag_unreachable:coughing_blood`) in Turkish, with its id. */
export function problemTr(problem: string): string {
  const [code, ...rest] = problem.split(":");
  const detail = rest.join(":");
  const text = PROBLEM_TR[code ?? ""] ?? code ?? problem;
  return detail ? `${text} (${detail})` : text;
}
export const WORDING_PROBLEM_TR: Record<string, string> = {
  sen_form: "Hasta metni “siz” ile yazılmalı (“sen” kullanılmış).",
  siz_form: "Çocuğa söylenen satır “sen” ile yazılmalı.",
  diagnosis_language: "Tanı ya da tedavi dili kullanılmamalı.",
  several_questions: "Bir ekranda en çok bir soru olmalı.",
  empty: "Metin boş olamaz.",
  too_long: "Metin 600 karakteri geçemez.",
  bad_characters: "Metinde satır sonu, işaretleme ya da yer tutucu olamaz.",
};
export const ALERT_TR: Record<keyof AlertCounts, string> = {
  drafts: "İmza bekleyen taslak",
  signed_since_kit: "Son klip kitinden beri imzalanan değişiklik",
  outdated_clips: "Klibi güncel olmayan satır",
  deactivated: "Kapatılan soru ve kural",
  check_failures: "Protokol denetiminden geçmeyen",
  unrouted: "Yönlendirmesi olmayan bölüm",
};

/** The change set with one question or follow-up switched (off or back on). */
export function toggled(changes: Changes, field: "deactivate_items" | "deactivate_triggers", id: string): Changes {
  const list = changes[field].includes(id) ? changes[field].filter((x) => x !== id) : [...changes[field], id].sort();
  return { ...changes, [field]: list };
}
