/**
 * What the "Bağlantılar" page says, as pure functions (no React): each endpoint's group (Hata / Kontrol
 * edilmeli / Çalışıyor / Bilerek kapalı), its owner, one plain sentence of what is happening, what the kiosk
 * does meanwhile and what to do; the patient-facing impact of an outage; the 24 hourly bars; the message for
 * the responsible team (never a host, an address or a key); and the plain lines of the service objectives.
 * Every number uses the Turkish format of `@onvizit/ui/format` with one precision per kind.
 */
import { fmtNumber, fmtTime } from "@onvizit/ui/format";

export type Call = { at: string; route: string; status: string; ms: number };
export type Hour = { hour: string; ok: number; bad: number; client_error: number; disabled: number };
export type EndpointRow = {
  service: string;
  endpoint: string;
  /** "changed": its address or request shape was set again in the panel and no call has come since. */
  state: "up" | "degraded" | "down" | "unknown" | "changed";
  /** When the endpoint was last set again (the panel), and what its calls since then did. */
  changed_at?: string | null;
  since_change?: { calls: number; error_rate: number | null; last_success_at: string | null; last_error_at: string | null } | null;
  state_window_s?: number | null;
  success_rate?: number | null;
  last_success_at: string | null;
  last_error_at: string | null;
  last_error_code: string | null;
  p50_ms: number | null;
  p95_ms: number | null;
  calls_1h: number;
  calls_24h: number;
  error_rate_1h: number | null;
  error_rate_24h: number | null;
  recent: Call[];
  down_since?: string | null;
  down_for_s?: number | null;
  down_code?: string | null;
  availability?: { mode: string; reason: string } | null;
  /** The persisted history (24 clock hours, oldest first) and since when the store has the endpoint. */
  hours?: Hour[];
  history_since?: string | null;
  process_started_at?: string | null;
  client_errors_24h?: number;
  server_errors_24h?: number;
};
export type Telemetry = { inference_reachable: boolean; endpoints: EndpointRow[] };

export type Group = "hata" | "kontrol" | "calisiyor" | "kapali";
export const GROUPS: Group[] = ["hata", "kontrol", "calisiyor", "kapali"];
export const GROUP_TR: Record<Group, string> = { hata: "Hata", kontrol: "Kontrol edilmeli", calisiyor: "Çalışıyor", kapali: "Bilerek kapalı" };

export const ENDPOINT_NAME_TR: Record<string, string> = {
  appointments: "Randevu hizmeti",
  database: "Veritabanı",
  inference: "Konuşma ve model hizmeti",
  api: "Önvizit API (konuşma hizmetinin istekleri)",
  who_map: "WHO ICD eşleme indirmesi",
  tsa: "Zaman damgası hizmeti",
  model: "Model sunucusu",
  stt: "Konuşmayı yazıya çevirme (STT)",
  tts: "Yazıyı konuşmaya çevirme (TTS)",
  tts_secondary: "İkinci seslendirme sunucusu (TTS)",
  deid: "Kimliksizleştirme hizmeti",
  elevenlabs: "Bulut ses sağlayıcısı (ElevenLabs)",
  higgsfield: "Bulut video sağlayıcısı (Higgsfield)",
  mascot_generator: "Kurum içi video üretici",
  object_store: "Nesne deposu",
  lambda: "Yönetilen GPU",
  openbao: "Anahtar kasası",
};
export const nameOf = (e: Pick<EndpointRow, "endpoint">) => ENDPOINT_NAME_TR[e.endpoint] ?? e.endpoint;

/** Who answers for an endpoint: the hospital's teams or us. */
export const OWNER_TR: Record<string, string> = {
  model: "Hastane model ekibi",
  stt: "Hastane BT · ses sunucusu",
  tts: "Hastane BT · ses sunucusu",
  tts_secondary: "Hastane BT · ses sunucusu",
  appointments: "Hastane BT · randevu",
  deid: "Hastane BT · araştırma",
  mascot_generator: "Hastane BT · video üretici",
  tsa: "Zaman damgası sağlayıcısı",
  who_map: "WHO (dış kaynak)",
  elevenlabs: "Bulut sağlayıcı (ücretli)",
  higgsfield: "Bulut sağlayıcı (ücretli)",
};
export const ownerOf = (e: Pick<EndpointRow, "endpoint">) => OWNER_TR[e.endpoint] ?? "Önvizit (bizim)";
const ours = (e: Pick<EndpointRow, "endpoint">) => !(e.endpoint in OWNER_TR);

/** Marked off on purpose or not set on this install (never "Çağrı yok"). */
const DELIBERATE = new Set(["off_onprem", "not_configured", "off", "not_applicable"]);
export const AVAILABILITY_REASON_TR: Record<string, string> = {
  // The model guard (#414): no model call is made while one of these stands; the kiosk goes on by its rules.
  model_not_allowed: "Model izinli değil: model adı İzinli modeller listesinde yok; model çağrılmıyor, kiosk kurallarla sürüyor.",
  model_name_not_set: "Model adı girilmedi; model çağrılmıyor, kiosk kurallarla sürüyor.",
  secondary_fallback: "Yedek; yalnızca ilk seslendirme sunucusu yanıt vermediğinde kullanılır.",
  secondary_not_set: "İkinci seslendirme sunucusunun adresi girilmedi (Ayarlar › Ses).",
  paid_cloud: "Ücretli bulut hizmeti; kurum içi kurulumda kullanılmaz.",
  video_not_set: "Kurum içi video üreticinin adresi girilmedi; hazır videolar kullanılır.",
  store_not_set: "Nesne deposu bu kurulumda yok; dosyalar sunucunun diskinde tutulur.",
  vault_not_set: "Anahtar kasası bu kurulumda yok; anahtarlar şifreli olarak veritabanında tutulur.",
  managed_gpu_cloud: "Yönetilen GPU yalnızca bulut kurulumunda vardır.",
  icd_disabled: "ICD önerileri kapalı; WHO eşlemesi indirilmez.",
  who_map_on_demand: "Yalnızca ICD sayfasında WHO eşlemesi indirilirken çağrılır.",
  tsa_not_set: "Nitelikli zaman damgası hizmeti girilmedi; denetim zinciri yine her gün mühürlenir.",
  deid_off: "Kimliksizleştirme kapalı.",
  deid_url_not_set: "Kimliksizleştirme hizmetinin adresi girilmedi.",
};
/** The setting behind a reason: shown in a tooltip, never in the row's text. */
export const AVAILABILITY_KEY: Record<string, string> = {
  icd_disabled: "icd.enabled",
  deid_off: "research.deid_mode = off",
  deid_url_not_set: "research.deid_url",
  secondary_not_set: "tts.secondary_url",
  video_not_set: "mascot.generator_url",
};

const callsOf = (e: EndpointRow) => (e.hours?.length ? e.hours.reduce((n, h) => n + h.ok + h.bad + h.disabled, 0) : e.calls_24h);

export function groupOf(e: EndpointRow): Group {
  const mode = e.availability?.mode;
  // The model guard (#414): a name off the allow list is an error whatever the earlier calls; no name is "set up".
  if (e.availability?.reason === "model_not_allowed") return "hata";
  if (e.availability?.reason === "model_name_not_set") return "kapali";
  if (mode && DELIBERATE.has(mode) && callsOf(e) === 0) return "kapali";
  if (e.state === "down") return "hata";
  // Set again in the panel and not called since: waiting for its next call, never failing (its old errors).
  if (e.state === "changed") return "kontrol";
  if (e.state === "degraded" || e.state === "unknown") return mode === "standby" || mode === "on_demand" ? "calisiyor" : "kontrol";
  return "calisiyor";
}

/** "45 dk", "2 sa 5 dk", "1 dk'dan az". */
export function outageLength(seconds: number): string {
  const minutes = Math.floor(seconds / 60);
  if (minutes < 1) return "1 dk'dan az";
  if (minutes < 60) return `${fmtNumber(minutes)} dk`;
  const rest = minutes % 60;
  return `${fmtNumber(Math.floor(minutes / 60))} sa${rest ? ` ${fmtNumber(rest)} dk` : ""}`;
}

/** How a failing endpoint fails, in words ("bağlantıyı reddediyor"). */
export function failingHow(code: string | null | undefined): string {
  if (code === "denied") return "bağlantıyı reddediyor";
  if (code === "unreachable") return "ulaşılamıyor";
  if (code === "timeout") return "zamanında yanıt vermiyor";
  if (code === "401" || code === "403") return "anahtarı kabul etmiyor";
  if (code === "429") return "istek sınırına ulaştı";
  if (code && /^5\d\d$/.test(code)) return `sunucu hatası veriyor (${code})`;
  if (code && /^4\d\d$/.test(code)) return `isteği reddediyor (${code})`;
  return "hata veriyor";
}

const pct = (v: number) => `%${fmtNumber(v * 100, { digits: 1 })}`;

/** "Ne oluyor": one plain sentence. */
export function whatHappens(e: EndpointRow): string {
  const group = groupOf(e);
  if (group === "kapali") return AVAILABILITY_REASON_TR[e.availability?.reason ?? ""] ?? "Bu kurulumda kapalı.";
  if (e.state === "down") {
    const since = e.down_since ? `${fmtTime(e.down_since)}'dan beri ` : "";
    const length = e.down_for_s != null ? ` (${outageLength(e.down_for_s)})` : "";
    return `${since}${failingHow(e.down_code ?? e.last_error_code)}${length}.`;
  }
  if (e.state === "changed") return "Ayar değişti · çağrı bekleniyor";
  if (e.state === "degraded") return `Çağrıların ${pct(1 - (e.success_rate ?? 1))} kadarı başarısız; izleyin.`;
  if (e.state === "unknown") {
    if (e.availability?.mode === "standby") return AVAILABILITY_REASON_TR.secondary_fallback!;
    if (e.availability?.mode === "on_demand") return AVAILABILITY_REASON_TR.who_map_on_demand!;
    return "Son 24 saatte çağrı yok; durumu bilinmiyor. Test et ile deneyin.";
  }
  const client = e.client_errors_24h ?? 0;
  const server = e.server_errors_24h ?? 0;
  if (client || server) {
    const parts = [client ? `${fmtNumber(client)} istek doğrulamadan geçmedi (4xx)` : "", server ? `${fmtNumber(server)} başka hata` : ""].filter(Boolean);
    return `Çalışıyor; son 24 saatte ${parts.join(", ")}.`;
  }
  return "Çalışıyor.";
}

/** "Kiosk ne yapıyor" while the endpoint fails; null when the kiosk is not affected. */
export const KIOSK_WHILE_DOWN: Record<string, string> = {
  model: "Sorular yedek sırayla soruluyor; not ve öykü özetsiz. Model dönünce bekleyen görüşmelerin notu kendiliğinden yazılır.",
  inference: "Görüşmeler sesli konuşma, özet ve not olmadan, yazarak sürüyor.",
  stt: "Hasta konuşarak yanıt veremiyor; yazarak devam ediyor.",
  tts: "Sorular ekranda yazılı; seslendirme yapılamıyor.",
  appointments: "Hasta T.C. numarasıyla randevusunu bulamıyor; görüşmeyi personel başlatabilir.",
  database: "Yeni görüşme başlatılamıyor.",
};
export function kioskDoes(e: EndpointRow): string {
  const group = groupOf(e);
  if (group === "kapali") return "Etkilenmiyor; bu hizmet bu kurulumda kullanılmıyor.";
  if (group === "hata") return KIOSK_WHILE_DOWN[e.endpoint] ?? "Etkilenmiyor; bu hizmet hasta görüşmesinde kullanılmıyor.";
  return "Normal çalışıyor.";
}

/** "Ne yapmalı": the concrete next step. */
export function nextStep(e: EndpointRow): string {
  const group = groupOf(e);
  if (group === "kapali") return "Bir şey yapmanız gerekmiyor. Açmak isterseniz Ayarlar sayfasını kullanın.";
  if (group === "calisiyor") return "Bir şey yapmanız gerekmiyor.";
  if (e.state === "unknown") return "“Test et” ile bir deneme gönderin; deneme istatistiğe katılmaz.";
  if (e.state === "degraded") return "Birkaç dakika izleyin; sürerse sorumluya bildirin.";
  const code = e.down_code ?? e.last_error_code;
  if (e.endpoint === "model") return "Hastane model ekibine haber verin (“Ekip için mesajı kopyala”). Bizim tarafta yapılacak bir şey yok; yeniden kurulum gerekmez.";
  if (code === "401" || code === "403") return "Hastane BT'den anahtarın geçerli olduğunu doğrulamasını isteyin; yeni anahtarı Ayarlar › Anahtarlar'a girin.";
  if (ours(e)) return "Sunucuda `onvizitctl health` çalıştırın; sorun sürerse Önvizit desteğine yazın.";
  return `${ownerOf(e)} sorumlusuna haber verin (“Ekip için mesajı kopyala”).`;
}

/** The patient-facing impact of a failing core endpoint, headline first. */
export const IMPACT_HEADLINE: Record<string, string> = {
  model: "Kiosk yedek soru sırasıyla çalışıyor",
  inference: "Kiosk sesli konuşma olmadan, yazarak çalışıyor",
  stt: "Kiosk konuşmayı yazıya çeviremiyor; hastalar yazarak yanıtlıyor",
  tts: "Kiosk soruları sesli okuyamıyor",
  appointments: "Hastalar randevusunu T.C. numarasıyla bulamıyor",
  database: "Kiosk yeni görüşme başlatamıyor",
};
export const IMPACT_NOTICED: Record<string, string> = {
  model: "Hastalar ve hekimler: sorular sabit sırayla, not özetsiz.",
  inference: "Hastalar: sesli konuşma yok. Hekimler: not özetsiz.",
  stt: "Hastalar: konuşarak yanıt veremiyor.",
  tts: "Hastalar: soruları ekrandan okuyor.",
  appointments: "Hastalar: personel görüşmeyi başlatana kadar bekliyor.",
  database: "Hastalar ve hekimler: yeni görüşme yok.",
};
/** Core endpoints in the order their impact is told; a failure shorter than this is no impact yet. */
export const IMPACT_ORDER = ["database", "inference", "model", "appointments", "stt", "tts"];
export const IMPACT_AFTER_S = 300;

export type Impact = { row: EndpointRow; headline: string; cause: string; since: string; noticed: string; owner: string };

export function impacts(rows: EndpointRow[]): Impact[] {
  const out: Impact[] = [];
  for (const name of IMPACT_ORDER) {
    const row = rows.find((r) => r.endpoint === name && groupOf(r) === "hata" && (r.down_for_s ?? 0) >= IMPACT_AFTER_S);
    if (!row) continue;
    out.push({ row, headline: IMPACT_HEADLINE[name]!, cause: impactCause(row), since: impactSince(row), noticed: IMPACT_NOTICED[name]!, owner: ownerOf(row) });
  }
  return out;
}

/** "Neden: hastanenin model sunucusu ~6 sa 54 dk yanıt vermiyor" (the duration from the outage start). */
export function impactCause(row: EndpointRow): string {
  const length = row.down_for_s != null ? ` ~${outageLength(row.down_for_s)}` : "";
  const name = nameOf(row).toLocaleLowerCase("tr");
  const what = row.endpoint === "model" ? "hastanenin model sunucusu" : ours(row) ? name : `hastanenin ${name}`;
  return `Neden: ${what}${length} yanıt vermiyor`;
}

/** "02:56'dan beri (6 sa 54 dk) bağlantıyı reddediyor." */
export function impactSince(row: EndpointRow): string {
  const since = row.down_since ? `${fmtTime(row.down_since)}'dan beri ` : "";
  const length = row.down_for_s != null ? `(${outageLength(row.down_for_s)}) ` : "";
  const how = failingHow(row.down_code ?? row.last_error_code);
  return `${since}${length}${how}.`.replace(/^./, (c) => c.toLocaleUpperCase("tr"));
}

/** Whether every endpoint of ours answers (the banner's "Bizim hizmetlerimiz çalışıyor"). */
export const oursWork = (rows: EndpointRow[]) => rows.filter((r) => ours(r) && groupOf(r) !== "kapali").every((r) => groupOf(r) !== "hata");

/** The message for the responsible team: what, since when, what patients notice. No host, address or key. */
export function teamMessage(impact: Impact, ourSideOk: boolean): string {
  const row = impact.row;
  const lines = [
    `Önvizit kiosk: ${nameOf(row).toLocaleLowerCase("tr")} ${row.down_since ? `${fmtTime(row.down_since)}'dan beri ` : ""}${row.down_for_s != null ? `(${outageLength(row.down_for_s)}) ` : ""}${failingHow(row.down_code ?? row.last_error_code)}.`,
    `Etkisi: ${impact.headline.toLocaleLowerCase("tr")}. ${impact.noticed}`,
    ourSideOk ? "Önvizit hizmetleri çalışıyor; yeniden kurulum gerekmez." : "Önvizit tarafında da bir hata var; inceleniyor.",
    `Sorumlu: ${impact.owner}. Lütfen hizmeti kontrol edin.`,
  ];
  return lines.join("\n");
}

/** One hourly bar: green ok, amber partial, dark red error, grey no calls. */
export type Bar = "ok" | "partial" | "error" | "none";
export function barOf(h: Hour): Bar {
  const counted = h.ok + h.bad;
  if (counted === 0) return h.disabled ? "ok" : "none";
  const failed = h.bad / counted;
  return failed > 0.5 ? "error" : failed > 0 ? "partial" : "ok";
}
export const BAR_TR: Record<Bar, string> = { ok: "çalıştı", partial: "kısmen hatalı", error: "hatalı", none: "çağrı yok" };
export function barTitle(h: Hour): string {
  const calls = h.ok + h.bad + h.disabled;
  return `${fmtTime(h.hour)} · ${calls ? `${fmtNumber(calls)} çağrı${h.bad ? `, ${fmtNumber(h.bad)} hata` : ""}` : "çağrı yok"}`;
}
/** "Son 24 saat: 7 saat hatalı, 2 saat kısmen hatalı, 15 saat çağrı yok" (the strip's text alternative). */
export function stripLabel(hours: Hour[]): string {
  const n: Record<Bar, number> = { ok: 0, partial: 0, error: 0, none: 0 };
  for (const h of hours) n[barOf(h)] += 1;
  const parts = (["error", "partial", "ok", "none"] as Bar[]).filter((b) => n[b]).map((b) => `${fmtNumber(n[b])} saat ${BAR_TR[b]}`);
  return `Son 24 saat: ${parts.join(", ")}`;
}

/** The window label of the 24 h figures: "son 24 sa", or since when they are counted. */
export function windowLabel(e: EndpointRow, now: Date): string {
  const day = now.getTime() - 24 * 3600 * 1000;
  if (e.history_since) return Date.parse(e.history_since) > day ? `kayıt başladığından beri (${fmtTime(e.history_since)})` : "son 24 sa";
  if (e.process_started_at && Date.parse(e.process_started_at) > day) return "yeniden başlatmadan beri";
  return "son 24 sa";
}

/** Rows in the page's order: hata, kontrol edilmeli, çalışıyor, bilerek kapalı; by name inside a group. */
export function sortRows(rows: EndpointRow[]): EndpointRow[] {
  return [...rows].sort((a, b) => GROUPS.indexOf(groupOf(a)) - GROUPS.indexOf(groupOf(b)) || nameOf(a).localeCompare(nameOf(b), "tr"));
}

// --- service objectives in plain words ---------------------------------------------------------------------

export type SloWindow = { window: string; calls: number; bad: number; burn: number | null; page_at: number; status: "ok" | "burning" | "no_data" };
export type Slo = { name: string; kind: string; objective: number; threshold_ms: number | null; status: "pass" | "fail" | "no_data"; windows: SloWindow[] };
export type SloDoc = { status: "pass" | "fail" | "no_data"; min_calls: number; slos: Slo[] };

export const SLO_NAME_TR: Record<string, string> = {
  "ranker-fallback": "Soru sıralama",
  "ranker-latency": "Soru sıralama hızı",
  "model-availability": "Model görevleri",
  "stt-availability": "STT",
};
const SLO_UNIT: Record<string, [string, string]> = {
  "ranker-fallback": ["oturumdan", "yedek sırada"],
  "ranker-latency": ["sıralamadan", "800 ms'yi aştı"],
  "model-availability": ["istekten", "yanıtsız kaldı"],
  "stt-availability": ["istekten", "yanıtsız kaldı"],
};
export const SLO_STATE_TR: Record<Slo["status"], string> = { pass: "Karşılanıyor", fail: "Karşılanmıyor", no_data: "Henüz ölçülemiyor" };

/** "Karşılanmıyor · Soru sıralama: son 1 saatte oturumların tamamı yedek sırada. Neden: model erişilemiyor."
 *  / "Henüz ölçülemiyor · STT 12/10 asgari". */
export function sloLine(s: Slo, minCalls: number, modelDown: boolean): string {
  const name = SLO_NAME_TR[s.name] ?? s.name;
  const w = s.windows.find((x) => x.status === "burning") ?? s.windows[0];
  if (s.status === "no_data" || !w) {
    const calls = Math.max(0, ...s.windows.map((x) => x.calls));
    return `${SLO_STATE_TR.no_data} · ${name} ${fmtNumber(calls)}/${fmtNumber(minCalls)} asgari`;
  }
  const span = w.window === "1h" ? "son 1 saatte" : "son 6 saatte";
  const [from, what] = SLO_UNIT[s.name] ?? ["çağrıdan", "kötü"];
  const share = w.calls && w.bad === w.calls ? (s.name === "ranker-fallback" ? `oturumların tamamı ${what}` : `isteklerin tamamı ${what}`) : `${fmtNumber(w.calls)} ${from} ${fmtNumber(w.bad)} tanesi ${what}`;
  const cause = s.status === "fail" && modelDown && s.name !== "stt-availability" ? " Neden: model erişilemiyor." : "";
  return `${SLO_STATE_TR[s.status]} · ${name}: ${span} ${share} (hedef %${fmtNumber(s.objective, { digits: 1 })}).${cause}`;
}
