import { fmtNumber, fmtPercent } from "@onvizit/ui/format";
import type { Status } from "@onvizit/ui";
import type { Sentence } from "./sentence";

/** Shapes of `/admin/v1/icd` (docs/contracts/onprem-v1.md, section 11.1). No code and no title is in them. */
export type IcdKind = "icd10" | "icd11" | "map";
export type IcdStatement = { publisher: string; release: string; licence: string; supplied_by: string };
export type IcdPart = { edition: string; statement: IcdStatement; counts: Record<string, number>; source_sha256: string; rows: number };
export type IcdMap = {
  pairs: number;
  links: number;
  icd10_codes: number;
  icd10_codes_with_a_link: number;
  coverage: number | null;
  icd10_not_in_list: number;
  icd11_not_in_list: number;
};
export type IcdVersion = {
  id: string;
  builtin: boolean;
  state: "active" | "ready";
  created_at: string | null;
  created_by: string | null;
  base: string | null;
  changed: IcdKind | null;
  manifest_sha256: string;
  synthetic: boolean;
  editions: Partial<Record<"icd10" | "icd11", string>>;
  rows: Partial<Record<"icd10" | "icd11", number>>;
  map: IcdMap | null;
  needs_side: { icd10: number; icd11: number };
  parts: Partial<Record<IcdKind, IcdPart>>;
};
export type IcdInference = {
  reachable: boolean;
  in_sync: boolean;
  can_enable: boolean;
  status: { tables?: string; error?: string | null; self_check?: { state: string; code: string | null } } | null;
};
export type IcdPage = {
  active: string | null;
  active_manifest_sha256: string | null;
  versions: IcdVersion[];
  enabled: boolean;
  settings_version: number;
  inference: IcdInference;
  limits: { upload_bytes: number; rows: number; versions: number };
  supplier_roles: string[];
  encodings: string[];
  columns: Record<IcdKind, string[]>;
  who: { citation: string; licence_url: string; map_url: string; map_sha256: string };
};

export const KIND_LABEL: Record<IcdKind, string> = { icd10: "ICD-10 listesi", icd11: "ICD-11 listesi", map: "ICD-10 → ICD-11 eşlemesi" };

const SUPPLIERS: Record<string, string> = {
  hospital_information_systems: "Hastane bilgi sistemleri birimi",
  medical_records_and_coding: "Tıbbi kayıt ve kodlama birimi",
  medical_officer: "Başhekimlik",
  platform_operator: "Platform operatörü",
  publisher: "Yayıncı (doğrudan)",
};
export const supplierLabel = (role: string) => SUPPLIERS[role] ?? role;

const COLUMNS: Record<string, string> = {
  code: "Kod sütunu",
  title_tr: "Türkçe başlık sütunu",
  title_en: "İngilizce başlık sütunu",
  uri: "WHO URI sütunu",
  chapter: "Bölüm sütunu",
  icd10: "ICD-10 kodu sütunu",
  icd11: "ICD-11 kodu sütunu",
};
export const columnLabel = (name: string) => COLUMNS[name] ?? name;

const ENCODINGS: Record<string, string> = {
  "utf-8-sig": "UTF-8",
  cp1254: "Windows Türkçe (cp1254)",
  "iso-8859-9": "ISO 8859-9 (Latin-5)",
  "utf-16": "UTF-16",
};
export const encodingLabel = (name: string) => ENCODINGS[name] ?? name;

/** Why a self-check failed, in plain Turkish; the code stays visible beside it. */
const CHECK_CODES: Record<string, string> = {
  tables_missing: "Tablolar çıkarım servisine yüklenmemiş.",
  model_unavailable: "Model uç noktası yanıt vermiyor ya da kapalı.",
  seats_unanswered: "Kurul üyelerinin yarısından azı yanıt verdi.",
  no_valid_code: "Modelin önerdiği kodların hiçbiri tabloda doğrulanamadı.",
};
export const checkReason = (code: string | null | undefined) => (code ? (CHECK_CODES[code] ?? code) : "");

export const versionName = (v: Pick<IcdVersion, "id" | "builtin">) => (v.builtin ? "Yerleşik (WHO ICD-11)" : v.id);

export function rowsText(v: IcdVersion, system: "icd10" | "icd11"): string {
  const n = v.rows[system];
  return n === undefined ? "yok" : `${fmtNumber(n)} kod`;
}

export function coverageText(map: IcdMap | null): string {
  if (!map) return "eşleme yok";
  if (map.coverage === null) return `${fmtNumber(map.pairs)} bağlantı bekliyor (ICD-10 listesi yok)`;
  return `${fmtPercent(map.coverage, { digits: 1 })} (${fmtNumber(map.icd10_codes_with_a_link)}/${fmtNumber(map.icd10_codes)} ICD-10 kodu)`;
}

/** What the import kept and left out, as one line: counts only. */
export function importText(kind: IcdKind, v: IcdVersion): string {
  const part = v.parts[kind];
  if (!part) return "";
  const c = part.counts;
  if (kind === "map") {
    const m = v.map;
    const linked = m ? ` Listelerdeki kodlar arasında ${fmtNumber(m.links)} bağlantı kuruldu; kapsama: ${coverageText(m)}.` : "";
    return `${fmtNumber(part.rows)} bağlantı okundu.${linked}`;
  }
  const skipped = (c.not_a_code ?? 0) + (c.no_title ?? 0) + (c.not_stem ?? 0);
  const repeated = c.repeated ? `, ${fmtNumber(c.repeated)} yinelenen satır` : "";
  return `${fmtNumber(part.rows)} kod alındı; ${fmtNumber(skipped)} satır atlandı (kod olmayan, başlıksız ya da ek kod)${repeated}.`;
}

export function inferenceBadge(i: IcdInference, hasActive: boolean): { status: Status; label: string } {
  if (!hasActive) return { status: "neutral", label: "Tablo yok" };
  if (!i.reachable) return { status: "alarm", label: "Çıkarım servisine ulaşılamıyor" };
  if (!i.in_sync) return { status: "waiting", label: "Etkin tablolar yükleniyor" };
  return { status: "ok", label: "Etkin tablolar yüklü" };
}

export function checkBadge(i: IcdInference): { status: Status; label: string } {
  const state = i.in_sync ? i.status?.self_check?.state : undefined;
  if (state === "passed") return { status: "ok", label: "Öz denetim geçti" };
  if (state === "failed") return { status: "alarm", label: "Öz denetim başarısız" };
  return { status: "neutral", label: "Öz denetim çalıştırılmadı" };
}

/** Why the switch cannot be turned on yet; empty when it can. */
export function enableBlocker(page: IcdPage): string {
  if (page.inference.can_enable) return "";
  if (!page.active) return "Etkin bir tablo sürümü yok.";
  if (!page.inference.reachable) return "Çıkarım servisine ulaşılamıyor.";
  if (!page.inference.in_sync) return "Etkin tablolar çıkarım servisine henüz yüklenmedi; birkaç saniye sonra yenileyin.";
  if (page.inference.status?.tables === "synthetic") return "Etkin tablolar yalnızca deneme amaçlı işaretli; hekime gösterilemez.";
  return "Etkin tablolarla öz denetim geçmeli.";
}

export function icdSentence(page: IcdPage): Sentence {
  const active = page.versions.find((v) => v.id === page.active);
  if (!active) return ["Etkin bir ICD tablosu yok; önce bir ICD-11 listesi yükleyin."];
  const eleven = `ICD-11 ${rowsText(active, "icd11")}`;
  const ten = active.rows.icd10 === undefined ? "ICD-10 listesi yüklenmedi" : `ICD-10 ${rowsText(active, "icd10")}`;
  return [
    "Etkin tablo ",
    { text: versionName(active), tone: "accent" },
    `: ${eleven}, ${ten}. Öneriler `,
    { text: page.enabled ? "açık" : "kapalı", tone: page.enabled ? "green" : "orange" },
    ".",
  ];
}
