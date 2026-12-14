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
  inference: "Yapay zekâ servisi",
  metrics: "İzleme servisi",
  "ops-web": "İzleme merkezi (tarayıcı bağlantısı)",
  build_info: "Derleme bilgisi",
};
