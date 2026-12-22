/** Turkish display labels for codes that the backend returns. Unknown codes are shown as-is. */

const DEPARTMENTS: Record<string, string> = {
  kardiyoloji: "Kardiyoloji",
  dahiliye: "Dahiliye",
  noroloji: "Nöroloji",
  ortopedi: "Ortopedi",
  gogus: "Göğüs Hastalıkları",
  kbb: "KBB",
  genel_cerrahi: "Genel Cerrahi",
  uroloji: "Üroloji",
  endokrinoloji: "Endokrinoloji",
  gastroenteroloji: "Gastroenteroloji",
};

const MODES: Record<string, string> = { voice: "Sesli", typed: "Yazılı", all: "Tümü", unknown: "Belirtilmemiş" };

const FUNNEL_STEPS: Record<string, string> = {
  link_opened: "Bağlantı açıldı",
  consent: "Onam",
  narrative: "Anlatım",
  core: "Temel sorular",
  explore: "Ek sorular",
  review: "Gözden geçirme",
  approved: "Onaylandı",
};

const LANES: Record<string, string> = {
  ranker: "Sıralayıcı",
  planner: "Planlayıcı",
  extraction: "Çıkarım",
  summary: "Özet",
  stt: "Ses tanıma",
  tts: "Seslendirme",
  triage: "Triyaj",
};

const PIPELINE: Record<string, string> = {
  author: "Yazım",
  second_review: "İkinci inceleme",
  goldens: "Altın testler",
  sign: "İmza",
  canary: "Kanarya",
  active: "Etkin",
};

const ROLES: Record<string, string> = {
  platform_operator: "Platform operatörü",
  content_author: "İçerik yazarı",
  content_reviewer: "İçerik denetçisi",
  auditor: "Denetçi",
  clinical_approver: "Klinik onaylayıcı",
};

const DIMENSIONS: Record<string, string> = {
  department: "Bölüm",
  question: "Soru",
  previous_questions: "Önceki soru sayısı",
  triage: "Triyaj",
  mode: "Yöntem",
  age_band: "Yaş grubu",
};

const pick = (map: Record<string, string>, code: string | null | undefined) => (code ? (map[code] ?? code) : "—");

export const departmentLabel = (c: string | null | undefined) => pick(DEPARTMENTS, c);
export const modeLabel = (c: string | null | undefined) => pick(MODES, c);
export const stepLabel = (c: string | null | undefined) => pick(FUNNEL_STEPS, c);
export const laneLabel = (c: string | null | undefined) => pick(LANES, c);
export const pipelineLabel = (c: string | null | undefined) => pick(PIPELINE, c);
export const roleLabel = (c: string | null | undefined) => pick(ROLES, c);
export const dimensionLabel = (c: string | null | undefined) => pick(DIMENSIONS, c);

export const SOURCE_LABEL: Record<string, string> = {
  prometheus: "Prometheus",
  loki: "Loki",
  tempo: "Tempo",
  event_store: "Olay deposu",
  medlog: "MEDLOG",
  openbao: "OpenBao",
  glitchtip: "GlitchTip",
  keycloak_admin: "Keycloak yönetim arayüzü",
  keycloak: "Keycloak",
  api: "API",
  audit: "Denetim kaydı",
  inference: "Yapay zekâ servisi",
  metrics: "İzleme servisi",
  "ops-web": "İzleme merkezi (tarayıcı bağlantısı)",
  build_info: "Derleme bilgisi",
};

const LANGUAGES: Record<string, string> = { tr: "Türkçe", en: "İngilizce", ar: "Arapça", ru: "Rusça" };
export const languageLabel = (c: string | null | undefined) => pick(LANGUAGES, c);

/** Anonymisation rules of services/api anonymise.RULES: counts are shown, never the matched text. */
const REDACTIONS: Record<string, string> = {
  patient_identifier: "Hasta kimliği",
  birth_date: "Doğum tarihi",
  date: "Tarih",
  address: "Adres",
  email: "E-posta",
  tc_kimlik: "TC kimlik no",
  phone: "Telefon",
  name_like: "Ad benzeri",
  long_number: "Uzun numara",
};
export const redactionLabel = (c: string | null | undefined) => pick(REDACTIONS, c);

/** Voice conversion outcome of a research record. */
const VOICE: Record<string, string> = {
  converted: "Ses dönüştürüldü",
  no_recordings: "Ses kaydı yok",
  voice_anonymiser_unavailable: "Ses saklanmadı (dönüştürücü yok)",
  voice_anonymiser_failed: "Ses saklanmadı (dönüştürme başarısız)",
  unknown: "Ses durumu bilinmiyor",
};
export const voiceLabel = (c: string | null | undefined) => pick(VOICE, c);
