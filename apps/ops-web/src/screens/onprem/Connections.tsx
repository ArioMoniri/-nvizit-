"use client";
/**
 * The connection pages of the on-prem admin panel (RB-38):
 * - `SecretsCard` and `ProbeCard` on the Settings page: write-only keys (`/admin/v1/secrets`) and the
 *   "test connection" probe of each endpoint (`/admin/v1/probe/{target}`);
 * - `ConnectionsScreen` ("Bağlantılar"), in tabs: telemetry of every endpoint (`/admin/v1/telemetry/endpoints`),
 *   `CallsCard`, the drill-down of each endpoint's recent calls (`/admin/v1/endpoints/calls`), and the certificates;
 * - `SloScreen` ("Hizmet hedefleri"): the lanes' error and latency burn over 1 h and 6 h (`/admin/v1/telemetry/slo`,
 *   the same report as `onvizitctl slo`);
 * - `EvalRunsScreen` ("Değerlendirme çalıştırmaları"): the last `onvizitctl eval` run of each lane (`/admin/v1/eval-runs`);
 * - `AccessLinksScreen` ("Erişim adresleri"): booth and admin links per pod address (`/admin/v1/access`);
 * - `useMissingMedia` and `MediaNotice`: "Ses/video eksik: N satır" while any question line has no clip or
 *   lip-synced video, shown in the panel's notifications.
 * - `OutageBanner`: a red line on every page while a core endpoint has failed for more than 5 minutes (site N7).
 * No key is ever shown or kept here: a key field is cleared as soon as it is sent.
 */
import { Card, InlineError, PageHeader, SegmentedControl, Skeleton, StatusBadge, type Status } from "@onvizit/ui";
import { NavIcon } from "@/components/NavIcon";
import { Button, Glass, Tabs } from "@/components/ui";
import { callsPath, shapeText, type CallsDoc, type EndpointCall } from "@/lib/monitoring";
import { fmtDateTime, fmtNumber, fmtTime } from "@onvizit/ui/format";
import { useCallback, useEffect, useId, useMemo, useRef, useState, type FormEvent } from "react";
import { TimeSeries } from "@onvizit/ui/charts/TimeSeries";
import { useAdminSession } from "@/onprem/session";
import { PodHealthSection } from "@/screens/onprem/PodHealth";
import { adminRequest, isAdminApiError, type SettingValue } from "@/lib/adminApi";
import { describeDetail, detectedSettings, type ProbeDetail } from "@/onprem/probeDetail";
import { UPGRADE_TR, type MissingVideos, type Quote } from "@/lib/catalogue";
import { QuoteDialog } from "@/screens/QuoteDialog";
import { SETTINGS_WRITERS } from "@/onprem/nav";

type Load<T> = { status: "loading" } | { status: "error"; text: string } | { status: "ready"; data: T; at?: Date };

export const failText = (e: unknown) => (isAdminApiError(e) ? (e.serverMessage ?? e.code) : "İşlem yapılamadı.");

export function useAdmin<T>(path: string): [Load<T>, () => void] {
  const [load, setLoad] = useState<Load<T>>({ status: "loading" });
  const [n, setN] = useState(0);
  useEffect(() => {
    const ctrl = new AbortController();
    adminRequest<T>("GET", path, { signal: ctrl.signal })
      .then((data) => setLoad({ status: "ready", data, at: new Date() }))
      .catch((e: unknown) => {
        if ((e as { name?: string }).name === "AbortError" || (isAdminApiError(e) && e.status === 401)) return;
        setLoad({ status: "error", text: failText(e) });
      });
    return () => ctrl.abort();
  }, [path, n]);
  return [load, useCallback(() => setN((x) => x + 1), [])];
}

// --- secrets -----------------------------------------------------------------------------------------------

type SecretItem = { name: string; used_by: string; paired: boolean; set: boolean; fingerprint: string | null; updated_at: string | null; version: number };

export const SECRET_TR: Record<string, string> = {
  "appointments.api_key": "Randevu hizmeti anahtarı",
  "model.api_key": "Model uç noktası anahtarı",
  "stt.api_key": "Konuşmayı yazıya çevirme (STT) anahtarı",
  "tts.api_key": "Yazıyı konuşmaya çevirme (TTS) anahtarı",
  "mascot.generator_key": "Kurum içi video üretici anahtarı",
  "elevenlabs.api_key": "Bulut ses sağlayıcısı (ElevenLabs) anahtarı",
  "higgsfield.api_key": "Bulut video sağlayıcısı (Higgsfield) anahtarı",
};

export function SecretsCard({ canWrite }: { canWrite: boolean }) {
  const [load, reload] = useAdmin<{ items: SecretItem[] }>("/secrets");
  const [draft, setDraft] = useState<Record<string, string>>({});
  const [notice, setNotice] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);

  const act = async (name: string, value: string | null) => {
    setBusy(true);
    setNotice(null);
    try {
      if (value === null) await adminRequest("DELETE", `/secrets/${name}`);
      else await adminRequest("PUT", `/secrets/${name}`, { body: { value } });
      setNotice({ ok: true, text: `${SECRET_TR[name] ?? name} ${value === null ? "silindi" : "kaydedildi"}. 15 saniye içinde kullanılır.` });
      reload();
    } catch (e) {
      setNotice({ ok: false, text: failText(e) });
    } finally {
      setDraft((d) => ({ ...d, [name]: "" }));
      setBusy(false);
    }
  };

  return (
    <Card as="section" className="ops-card glass-thick onp-group" id="anahtarlar" aria-labelledby="anahtarlar-h">
      <h2 className="onp-group__title" id="anahtarlar-h">
        Anahtarlar
      </h2>
      <p className="ops-sub">Anahtarlar yalnızca yazılır: kaydedildikten sonra hiçbir yerde gösterilmez. Yeniden başlatma gerekmez.</p>
      {notice ? (
        <p className={notice.ok ? "onp-ok" : "onp-alert"} role={notice.ok ? "status" : "alert"}>
          {notice.text}
        </p>
      ) : null}
      {load.status === "loading" ? <Skeleton variant="row" label="Anahtarlar yükleniyor" /> : null}
      {load.status === "error" ? <InlineError reason={load.text} onRetry={reload} /> : null}
      {load.status === "ready" ? (
        <ul className="onp-fields onp-secrets">
          {load.data.items.map((s) => {
            const label = SECRET_TR[s.name] ?? s.name;
            const submit = (ev: FormEvent) => {
              ev.preventDefault();
              if (draft[s.name]) void act(s.name, draft[s.name]!);
            };
            return (
              <li key={s.name} className="onp-field">
                <form onSubmit={submit} aria-label={label}>
                  <label htmlFor={`secret-${s.name}`} className="onp-field__label">
                    {label}
                  </label>
                  <p className="ops-sub">
                    <StatusBadge status={s.set ? "ok" : "neutral"} label={s.set ? "Bağlı" : "Girilmedi"} size="sm" />
                    {s.set && s.fingerprint ? ` · parmak izi ${s.fingerprint} · ${s.updated_at ? fmtDateTime(s.updated_at) : ""}` : ""}
                  </p>
                  {canWrite ? (
                    <div className="ops-actions">
                      <input
                        id={`secret-${s.name}`}
                        className="ov-input"
                        type="password"
                        autoComplete="off"
                        spellCheck={false}
                        placeholder={s.paired ? "anahtar-kimliği:anahtar-gizlisi" : s.set ? "Yeni anahtar" : "Anahtar"}
                        value={draft[s.name] ?? ""}
                        onChange={(e) => setDraft((d) => ({ ...d, [s.name]: e.target.value }))}
                      />
                      <Button type="submit" variant="secondary" disabled={busy || !draft[s.name]}>
                        {s.set ? "Değiştir" : "Kaydet"}
                      </Button>
                      {s.set ? (
                        <Button variant="tertiary" disabled={busy} onClick={() => void act(s.name, null)}>
                          Sil
                        </Button>
                      ) : null}
                    </div>
                  ) : null}
                </form>
              </li>
            );
          })}
        </ul>
      ) : null}
    </Card>
  );
}

// --- probes ------------------------------------------------------------------------------------------------

type ProbeResult = { target: string; ok: boolean; latency_ms: number | null; code: string | null; checked_at: string; detail?: ProbeDetail };

export const ENDPOINT_TR: Record<string, string> = {
  api: "Önvizit API (kendi yolları)",
  appointments: "Randevu hizmeti",
  database: "Veritabanı",
  inference: "Konuşma ve model hizmeti",
  who_map: "WHO ICD eşleme indirmesi",
  tsa: "Zaman damgası hizmeti",
  model: "Model uç noktası",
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
  other: "Diğer",
};

export const PROBE_CODE_TR: Record<string, string> = {
  unreachable: "ulaşılamadı",
  timeout: "zaman aşımı",
  http_4xx: "istek reddedildi",
  http_5xx: "sunucu hatası",
  bad_response: "beklenmeyen yanıt",
  not_audio: "ses dönmedi",
  language_unavailable: "dil desteklenmiyor",
  quota: "kota doldu",
  unauthorized: "anahtar reddedildi",
  not_configured: "ayarlanmadı",
  model_unknown: "anahtar geçerli; dudak eşleme modelinin yolu henüz bilinmiyor (Ayarlar › Sorular ve medya)",
};

export const PROBE_TARGETS = ["model", "stt", "tts", "tts_secondary", "deid", "appointments", "database", "elevenlabs", "higgsfield", "mascot_generator"];
/** The endpoints of "Bağlantılar" a "Test et" can probe (the speech and model service's readiness besides the rest). */
const ROW_PROBES = new Set([...PROBE_TARGETS, "inference"]);
/** What the "Test et" of an endpoint sends: nothing a patient said, no T.C. number, nothing paid. */
export const PROBE_WHAT_TR: Record<string, string> = {
  appointments: "GET /health (T.C. numarası gönderilmez)",
  inference: "hazır olma denetimi",
  model: "sabit, içeriksiz bir istem",
  stt: "1 saniyelik sessizlik",
  tts: "tek bir sabit sözcük",
  tts_secondary: "tek bir sabit sözcük",
  database: "tek bir sorgu",
  deid: "sabit, kişisiz bir metin",
  elevenlabs: "abonelik bilgisi (ücretsiz)",
  higgsfield: "var olmayan bir işin durumu (ücretsiz)",
  mascot_generator: "var olmayan bir işin durumu",
};

/** "Çalışıyor 41 ms" or the closed reason, for a probe's answer. */
function probeLine(r: ProbeResult): string {
  const label = r.ok ? "Çalışıyor" : (PROBE_CODE_TR[r.code ?? ""] ?? "Hata");
  return `${label}${r.latency_ms !== null ? ` · ${fmtNumber(r.latency_ms)} ms` : ""}`;
}

/** "Test et" in a row of "Bağlantılar": the endpoint's safe probe, audited by the api (`endpoint.probed`). */
function RowProbe({ target }: { target: string }) {
  const [result, setResult] = useState<ProbeResult | string | null>(null);
  const [busy, setBusy] = useState(false);
  const run = async () => {
    setBusy(true);
    try {
      setResult(await adminRequest<ProbeResult>("POST", `/probe/${target}`));
    } catch (e) {
      setResult(failText(e));
    } finally {
      setBusy(false);
    }
  };
  const name = ENDPOINT_TR[target] ?? target;
  return (
    <div className="ops-actions">
      <Button variant="secondary" disabled={busy} onClick={() => void run()} aria-label={`Test et: ${name}`} title={PROBE_WHAT_TR[target]}>
        {busy ? "Deneniyor…" : "Test et"}
      </Button>
      {typeof result === "string" ? <span role="alert">{result}</span> : null}
      {result && typeof result !== "string" ? (
        <span role="status">
          <StatusBadge status={result.ok ? "ok" : "alarm"} label={probeLine(result)} size="sm" />
        </span>
      ) : null}
    </div>
  );
}

/**
 * `onUse` saves the settings a probe found (the request shape, the transcript or audio field) when the
 * administrator presses "Bunu kullan"; it answers whether every one was saved.
 */
export function ProbeCard({ canWrite, onUse }: { canWrite: boolean; onUse?: (values: Record<string, SettingValue>) => Promise<boolean> }) {
  const [results, setResults] = useState<Record<string, ProbeResult | string>>({});
  const [running, setRunning] = useState<string | null>(null);
  const [kept, setKept] = useState<Record<string, boolean>>({});
  const keepIt = async (target: string, values: Record<string, SettingValue>) => {
    if (!onUse) return;
    const ok = await onUse(values);
    setKept((x) => ({ ...x, [target]: ok }));
  };
  const run = async (target: string) => {
    setRunning(target);
    try {
      const r = await adminRequest<ProbeResult>("POST", `/probe/${target}`);
      setResults((x) => ({ ...x, [target]: r }));
      setKept((x) => ({ ...x, [target]: false }));
    } catch (e) {
      setResults((x) => ({ ...x, [target]: failText(e) }));
    } finally {
      setRunning(null);
    }
  };
  return (
    <Card as="section" className="ops-card glass-thick onp-group" id="baglanti-testi" aria-labelledby="baglanti-testi-h">
      <h2 className="onp-group__title" id="baglanti-testi-h">
        Bağlantı testi
      </h2>
      <p className="ops-sub">Her uç noktaya hasta bilgisi içermeyen sabit bir istek gönderilir; ücretli bir üretim yapılmaz.</p>
      <ul className="onp-fields">
        {PROBE_TARGETS.map((target) => {
          const r = results[target];
          const found = r && typeof r !== "string" && r.detail ? r.detail : undefined;
          const keep = found ? detectedSettings(target, found) : null;
          return (
            <li key={target} className="onp-field ops-actions" data-search-anchor={`probe:${target}`}>
              <span className="onp-field__label">{ENDPOINT_TR[target]}</span>
              {canWrite ? (
                <Button variant="secondary" disabled={running !== null} onClick={() => void run(target)}>
                  {running === target ? "Deneniyor…" : "Bağlantıyı dene"}
                </Button>
              ) : null}
              {typeof r === "string" ? <span role="alert">{r}</span> : null}
              {r && typeof r !== "string" ? (
                <span role="status">
                  <StatusBadge status={r.ok ? "ok" : "alarm"} label={r.ok ? "Çalışıyor" : PROBE_CODE_TR[r.code ?? ""] ?? "Hata"} size="sm" />
                  {r.latency_ms !== null ? ` ${fmtNumber(r.latency_ms)} ms` : ""}
                </span>
              ) : null}
              {found ? <span className="onp-hint">{describeDetail(found, (n) => fmtNumber(n))}</span> : null}
              {keep && canWrite && onUse ? (
                kept[target] ? (
                  <span role="status">Kaydedildi: {Object.keys(keep).join(", ")}</span>
                ) : (
                  <Button variant="secondary" onClick={() => void keepIt(target, keep)} aria-label={`Bunu kullan: ${Object.keys(keep).join(", ")}`}>
                    Bunu kullan
                  </Button>
                )
              ) : null}
            </li>
          );
        })}
      </ul>
    </Card>
  );
}

// --- telemetry ---------------------------------------------------------------------------------------------

type Call = { at: string; route: string; status: string; ms: number };
type EndpointRow = {
  service: string;
  endpoint: string;
  state: "up" | "degraded" | "down" | "unknown";
  /** The window the state was judged over (seconds: 300, 3600 or 86400) and the share of its calls that succeeded. */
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
  /** Site N7: since when its latest calls have all failed, for how long (seconds) and the code of the latest failure. */
  down_since?: string | null;
  down_for_s?: number | null;
  down_code?: string | null;
  /** What the service says of the endpoint besides its calls (`standby`: a fallback, used only when the first fails). */
  availability?: { mode: string; reason: string } | null;
};
type Telemetry = { inference_reachable: boolean; endpoints: EndpointRow[] };

/** The state is the failed share of the last five minutes (down above 50 %, degraded above 10 %), never the last call alone. */
const STATE: Record<EndpointRow["state"], [Status, string]> = {
  up: ["ok", "Çalışıyor"],
  degraded: ["waiting", "Kısmen hatalı"],
  down: ["alarm", "Hata"],
  unknown: ["neutral", "Çağrı yok"],
};
/** The badge of an endpoint with no call that the service marks: off on purpose or not set, never "Çağrı yok". */
const MODE_TR: Record<string, string> = {
  standby: "Yedek (kullanılmadı)",
  off_onprem: "Kapalı (kurum içi)",
  not_configured: "Yapılandırılmadı",
  off: "Kapalı",
  on_demand: "İstek üzerine",
};
/** One line on why (the service's closed reason). */
export const AVAILABILITY_REASON_TR: Record<string, string> = {
  secondary_fallback: "Yalnızca ilk seslendirme sunucusu yanıt vermediğinde kullanılır.",
  secondary_not_set: "İkinci seslendirme sunucusunun adresi girilmedi (Ayarlar › Ses).",
  paid_cloud: "Ücretli bulut hizmeti; kurum içi kurulumda kullanılmaz.",
  video_not_set: "Kurum içi video üreticinin adresi girilmedi; hazır videolar kullanılır.",
  store_not_set: "Nesne deposu bu kurulumda yok; dosyalar sunucunun diskinde tutulur.",
  vault_not_set: "Anahtar kasası bu kurulumda yok; anahtarlar şifreli olarak veritabanında tutulur.",
  managed_gpu_cloud: "Yönetilen GPU yalnızca bulut kurulumunda vardır.",
  icd_disabled: "ICD önerileri kapalı (icd.enabled); WHO eşlemesi indirilmez.",
  who_map_on_demand: "Yalnızca ICD sayfasında WHO eşlemesi indirilirken çağrılır.",
  tsa_not_set: "Nitelikli zaman damgası hizmeti girilmedi; denetim zinciri yine her gün mühürlenir.",
  deid_off: "Kimliksizleştirme kapalı (research.deid_mode = off).",
  deid_url_not_set: "Kimliksizleştirme hizmetinin adresi girilmedi (research.deid_url).",
};
/** A marked endpoint is not probed: off on purpose, or nothing to call. */
const NOT_PROBED = new Set(["off_onprem", "not_configured", "off"]);

/** "45 dk", "2 sa 5 dk", "1 dk'dan az". */
export function outageLength(seconds: number): string {
  const minutes = Math.floor(seconds / 60);
  if (minutes < 1) return "1 dk'dan az";
  if (minutes < 60) return `${fmtNumber(minutes)} dk`;
  const rest = minutes % 60;
  return `${fmtNumber(Math.floor(minutes / 60))} sa${rest ? ` ${fmtNumber(rest)} dk` : ""}`;
}

/** Site N7: a down endpoint says how and for how long ("Ulaşılamıyor · 45 dk"), not just "Hata". */
function downLabel(e: Pick<EndpointRow, "down_for_s" | "down_code">): string {
  const how = e.down_code === "unreachable" || e.down_code === "timeout" || e.down_code === "denied" ? "Ulaşılamıyor" : "Hata";
  return e.down_for_s != null ? `${how} · ${outageLength(e.down_for_s)}` : how;
}

/** The badge of a row: its calls decide, except for an endpoint the service marks while it has none. */
export function rowState(e: Pick<EndpointRow, "state" | "calls_24h" | "availability"> & Partial<Pick<EndpointRow, "down_for_s" | "down_code">>): [Status, string] {
  const mode = e.availability?.mode;
  if (mode && MODE_TR[mode] && e.calls_24h === 0) return ["neutral", MODE_TR[mode]!];
  if (e.state === "down") return ["alarm", downLabel(e)];
  return STATE[e.state];
}
const WINDOW_TR: Record<number, string> = { 300: "son 5 dk", 3600: "son 1 sa", 86400: "son 24 sa" };
/** "p95 21.700 ms · %98,6 başarılı (son 5 dk)": next to the state, what it was judged on. */
export function stateBasis(e: Pick<EndpointRow, "p95_ms" | "success_rate" | "state_window_s">): string {
  const parts: string[] = [];
  if (e.p95_ms !== null && e.p95_ms !== undefined) parts.push(`p95 ${fmtNumber(e.p95_ms)} ms`);
  if (e.success_rate !== null && e.success_rate !== undefined) {
    const w = e.state_window_s ? WINDOW_TR[e.state_window_s] : undefined;
    parts.push(`%${fmtNumber(e.success_rate * 100, { digits: 1 })} başarılı${w ? ` (${w})` : ""}`);
  }
  return parts.join(" · ");
}
const STATUS_CLASS: Record<Status, string> = { ok: "ops-st", waiting: "ops-st ops-st--warn", alarm: "ops-st ops-st--bad", neutral: "ops-st ops-st--off" } as Record<Status, string>;
/** The status text of a row with its class (text and a dot, never colour alone). */
function StateText({ e }: { e: EndpointRow }) {
  const [status, label] = rowState(e);
  return <span className={STATUS_CLASS[status] ?? "ops-st"}>{label}</span>;
}
const pct = (v: number | null) => (v === null ? "—" : `%${fmtNumber(v * 100, { digits: 1 })}`);
const ms = (v: number | null) => (v === null ? "—" : `${fmtNumber(v)} ms`);
const when = (v: string | null) => (v ? fmtDateTime(v) : "—");
/** Short names for the dense table and the dashboard list (the id is shown beside them). */
const ENDPOINT_SHORT: Record<string, string> = { api: "Önvizit API", stt: "Konuşmayı yazıya çevirme", tts: "Yazıyı konuşmaya çevirme", tts_secondary: "İkinci seslendirme sunucusu" };
export const endpointName = (e: string) => ENDPOINT_SHORT[e] ?? ENDPOINT_TR[e] ?? e;
/** Endpoints whose calls are not kept one by one (one call per SQL statement): no strip, no drill-down. */
const UNKEPT = new Set(["database"]);
const DAY_MS = 24 * 3600_000;

type ConnTab = "uc-noktalar" | "cagrilar" | "sertifikalar";
const CONN_TABS: { value: ConnTab; label: string }[] = [
  { value: "uc-noktalar", label: "Uç noktalar" },
  { value: "cagrilar", label: "Çağrı ayrıntıları" },
  { value: "sertifikalar", label: "Sertifikalar" },
];

function initialTab(): ConnTab {
  if (typeof window === "undefined") return "uc-noktalar";
  const v = new URLSearchParams(window.location.search).get("sekme");
  return CONN_TABS.some((t) => t.value === v) ? (v as ConnTab) : "uc-noktalar";
}

export function ConnectionsScreen() {
  const { roles } = useAdminSession();
  const [tab, setTab] = useState<ConnTab>(initialTab);
  const [drill, setDrill] = useState<string | undefined>(() =>
    typeof window === "undefined" ? undefined : (new URLSearchParams(window.location.search).get("uc") ?? undefined),
  );
  // Read on demand, never polled: a poll would keep an unattended session alive.
  const [load, reload] = useAdmin<Telemetry>("/telemetry/endpoints");
  const readAt = load.status === "ready" ? (load.at ?? null) : null;
  const choose = (t: ConnTab, endpoint?: string) => {
    setTab(t);
    if (endpoint !== undefined) setDrill(endpoint);
    const q = new URLSearchParams(window.location.search);
    q.set("sekme", t);
    if (endpoint) q.set("uc", endpoint);
    window.history.replaceState(null, "", `${window.location.pathname}?${q.toString()}`);
  };
  const count = load.status === "ready" ? String(load.data.endpoints.length) : undefined;
  const tabs = CONN_TABS.map((t) => (t.value === "uc-noktalar" && count ? { ...t, count } : t));
  return (
    <>
      <PageHeader
        className="ops-header"
        module="ops"
        title="Bağlantılar"
        subtitle="Uç noktaların durumu ve gecikmesi · sayılar süreç yeniden başlayınca sıfırlanır, çağrılar 7 gün saklanır"
        primaryAction={
          <div className="onp-head-tools">
            {readAt ? <span className="ops-mono ops-muted">güncellendi {fmtTime(readAt, { seconds: true })}</span> : null}
            <Button variant="secondary" icon={<NavIcon id="yenile" size={14} />} onClick={reload}>
              Yenile
            </Button>
          </div>
        }
      />
      <div className="onp-page onp-page--wide">
        <Tabs label="Bağlantılar bölümleri" items={tabs} value={tab} onChange={(t) => choose(t)}>
          {tab === "uc-noktalar" ? (
            <>
              <PodHealthSection roles={roles} />
              <EndpointsCard load={load} reload={reload} onDrill={(e) => choose("cagrilar", e)} />
              <BackfillCard />
            </>
          ) : null}
          {tab === "cagrilar" ? <CallsCard key={drill ?? ""} initialEndpoint={drill} /> : null}
          {tab === "sertifikalar" ? <CertificatesCard /> : null}
        </Tabs>
        <p className="ops-foot ops-muted">İçerik ve hasta bilgisi tutulmaz. Çağrı ayrıntılarında gövdelerin yalnızca alan adları ve türleri görünür.</p>
      </div>
    </>
  );
}

/** The last 24 hours of each endpoint's kept calls: its timeline (15 minutes a point) and its latest calls. */
function useEndpointDays(endpoints: ReadonlyArray<string>, nonce: unknown): Record<string, Load<CallsDoc>> {
  const [days, setDays] = useState<Record<string, Load<CallsDoc>>>({});
  const key = endpoints.join(",");
  useEffect(() => {
    const ctrl = new AbortController();
    const to = new Date();
    const from = new Date(to.getTime() - DAY_MS);
    for (const endpoint of endpoints) {
      if (UNKEPT.has(endpoint)) continue;
      adminRequest<CallsDoc>("GET", callsPath({ endpoint, from, to, limit: 4 }), { signal: ctrl.signal })
        .then((data) => setDays((d) => ({ ...d, [endpoint]: { status: "ready", data, at: new Date() } })))
        .catch((e: unknown) => {
          if ((e as { name?: string }).name === "AbortError" || (isAdminApiError(e) && e.status === 401)) return;
          setDays((d) => ({ ...d, [endpoint]: { status: "error", text: failText(e) } }));
        });
    }
    return () => ctrl.abort();
    // `key` stands for the list; a new `nonce` reads again.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, nonce]);
  return days;
}

type Tick = { t: string; calls: number; errors: number; state: "ok" | "warn" | "bad" | "off" };
/** 48 half-hour ticks from the 15-minute timeline: red past 5 % errors, amber for any error, grey without calls. */
export function halfHourTicks(points: CallsDoc["timeline"]["points"], step: number): Tick[] {
  const per = Math.max(1, Math.round(1800 / step));
  const out: Tick[] = [];
  for (let i = Math.max(0, points.length - per * 48); i < points.length; i += per) {
    const part = points.slice(i, i + per);
    const calls = part.reduce((a, p) => a + p.calls, 0);
    const errors = part.reduce((a, p) => a + p.errors, 0);
    out.push({ t: part[0]!.t, calls, errors, state: calls === 0 ? "off" : errors === 0 ? "ok" : errors / calls > 0.05 ? "bad" : "warn" });
  }
  return out;
}

function DayStrip({ name, load }: { name: string; load: Load<CallsDoc> | undefined }) {
  if (!load) return <span className="ops-muted onp-strip__none">—</span>;
  if (load.status !== "ready") return <span className="ops-muted onp-strip__none">{load.status === "loading" ? "…" : "okunamadı"}</span>;
  const ticks = halfHourTicks(load.data.timeline.points, load.data.timeline.step);
  const n = (s: Tick["state"]) => ticks.filter((t) => t.state === s).length;
  const label = `${name}, son 24 saat: ${n("ok")} yarım saat hatasız, ${n("warn") + n("bad")} yarım saat hatalı, ${n("off")} yarım saat çağrı yok`;
  return (
    <span className="onp-ticks" role="img" aria-label={label}>
      {ticks.map((t) => (
        <i key={t.t} data-state={t.state} />
      ))}
    </span>
  );
}

function EndpointsCard({ load, reload, onDrill }: { load: Load<Telemetry>; reload: () => void; onDrill: (endpoint: string) => void }) {
  const [service, setService] = useState("");
  const [open, setOpen] = useState<string | null>(null);
  const canProbe = useAdminSession().can(...SETTINGS_WRITERS);
  const triggers = useRef<Record<string, HTMLButtonElement | null>>({});
  const rows = load.status === "ready" ? load.data.endpoints : [];
  // Read again with every read of the telemetry (its answer is a new object each time).
  const days = useEndpointDays(
    rows.map((e) => e.endpoint),
    load.status === "ready" ? load.data : null,
  );
  const shown = rows.filter((e) => !service || e.service === service);
  const up = rows.filter((e) => e.state === "up").length;
  const down = rows.filter((e) => e.state === "down").length;
  const current = open ? rows.find((e) => `${e.service}:${e.endpoint}` === open) : undefined;
  const close = () => {
    const back = open;
    setOpen(null);
    if (back) triggers.current[back]?.focus();
  };
  return (
    <>
      {load.status === "loading" ? <Skeleton variant="card" label="Bağlantılar yükleniyor" /> : null}
      {load.status === "error" ? <InlineError reason={load.text} onRetry={reload} /> : null}
      {load.status === "ready" ? (
        <div className={current ? "onp-split has-drawer" : "onp-split"}>
          <Card as="section" className="ops-card onp-epcard" aria-labelledby="baglantilar-h">
            <div className="ops-cardhead">
              <h2 className="ops-cardhead__title" id="baglantilar-h">
                {fmtNumber(rows.length)} uç nokta
              </h2>
              <span className="ops-st">{fmtNumber(up)} çalışıyor</span>
              {down ? <span className="ops-st ops-st--bad">{fmtNumber(down)} hata</span> : null}
              <label className="ops-cardhead__end">
                <span className="ov-sr-only">Hizmet</span>
                <select className="ov-input" value={service} onChange={(e) => setService(e.currentTarget.value)}>
                  <option value="">Tüm hizmetler</option>
                  <option value="api">Önvizit API</option>
                  <option value="inference">Konuşma ve model hizmeti</option>
                </select>
              </label>
            </div>
            {load.data.inference_reachable ? null : (
              <p className="onp-alert onp-epcard__alert" role="alert">
                Konuşma ve model hizmetine ulaşılamadı; onun uç noktaları gösterilemiyor.
              </p>
            )}
            <div className="ops-table-scroll">
              <table className="ops-table onp-eptable">
                <caption className="ov-sr-only">Uç noktalar</caption>
                <thead>
                  <tr>
                    <th scope="col">Uç nokta</th>
                    <th scope="col" className="onp-eptable__id">
                      Kimlik
                    </th>
                    <th scope="col">Durum</th>
                    <th scope="col">Son 24 saat</th>
                    <th scope="col" className="num">
                      p50 / p95 ms
                    </th>
                    <th scope="col" className="num">
                      Hata 1 sa
                    </th>
                    <th scope="col" className="num">
                      Çağrı 24 sa
                    </th>
                    <th scope="col">Son hata</th>
                    {canProbe ? <th scope="col">Deneme</th> : null}
                    <th scope="col">
                      <span className="ov-sr-only">Ayrıntılar</span>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {shown.map((e) => {
                    const id = `${e.service}:${e.endpoint}`;
                    const name = endpointName(e.endpoint);
                    const bad = (e.error_rate_1h ?? 0) > 0;
                    return (
                      <tr key={id} className={open === id ? "is-open" : undefined} onClick={() => setOpen(id)}>
                        <th scope="row">{name}</th>
                        <td className="onp-eptable__id">
                          <span className="ops-mono ops-muted">
                            {e.service}/{e.endpoint}
                          </span>
                        </td>
                        <td>
                          <StateText e={e} />
                          {e.state === "down" && e.down_since ? <span className="onp-hint"> {fmtDateTime(e.down_since)} beri</span> : null}
                          {stateBasis(e) ? <span className="onp-hint"> {stateBasis(e)}</span> : null}
                          {e.availability && AVAILABILITY_REASON_TR[e.availability.reason] ? <span className="onp-hint"> {AVAILABILITY_REASON_TR[e.availability.reason]}</span> : null}
                        </td>
                        <td>{UNKEPT.has(e.endpoint) ? <span className="ops-muted onp-strip__none">tek tek tutulmaz</span> : <DayStrip name={name} load={days[e.endpoint]} />}</td>
                        <td className="ops-num">
                          {e.p50_ms === null ? "—" : fmtNumber(e.p50_ms)} / {e.p95_ms === null ? "—" : fmtNumber(e.p95_ms)}
                        </td>
                        <td className={bad ? "ops-num onp-bad" : "ops-num"}>{pct(e.error_rate_1h)}</td>
                        <td className="ops-num">{fmtNumber(e.calls_24h)}</td>
                        <td>{e.last_error_code ? <span className="ops-mono onp-bad">{`${e.last_error_code} · ${e.last_error_at ? fmtTime(e.last_error_at) : "—"}`}</span> : <span className="ops-muted">—</span>}</td>
                        {canProbe ? (
                          <td onClick={(ev) => ev.stopPropagation()}>{ROW_PROBES.has(e.endpoint) && !NOT_PROBED.has(e.availability?.mode ?? "") ? <RowProbe target={e.endpoint} /> : "—"}</td>
                        ) : null}
                        <td className="onp-eptable__go">
                          <button
                            type="button"
                            className="onp-chev"
                            ref={(el) => {
                              triggers.current[id] = el;
                            }}
                            aria-label={`Ayrıntılar: ${name}`}
                            aria-expanded={open === id}
                            aria-controls={open === id ? "onp-ep-drawer" : undefined}
                            onClick={(ev) => {
                              ev.stopPropagation();
                              setOpen(open === id ? null : id);
                            }}
                          >
                            <NavIcon id="ileri" size={14} />
                          </button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </Card>
          {current ? <EndpointDrawer row={current} day={days[current.endpoint]} onClose={close} onDrill={() => onDrill(current.endpoint)} /> : null}
        </div>
      ) : null}
    </>
  );
}

/**
 * One endpoint beside the table (a glass drawer that pushes the table on a wide screen): its figures on a
 * plate, the last 24 hours at 15 minutes a bar with errors in red, its latest calls, and the way to all its
 * calls. Not modal: the table stays usable; Escape or "Kapat" closes it and focus goes back to its row.
 */
function EndpointDrawer({ row, day, onClose, onDrill }: { row: EndpointRow; day: Load<CallsDoc> | undefined; onClose: () => void; onDrill: () => void }) {
  const ref = useRef<HTMLElement>(null);
  const title = useId();
  const name = endpointName(row.endpoint);
  useEffect(() => {
    ref.current?.querySelector<HTMLElement>("button")?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
    // A new row moves focus into the drawer again.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [row.endpoint]);
  const doc = day?.status === "ready" ? day.data : null;
  const points = doc?.timeline.points ?? [];
  const max = Math.max(1, ...points.map((p) => p.calls));
  const errors = points.reduce((a, p) => a + p.errors, 0);
  const calls = doc ? doc.calls.slice(0, 4).map((c) => ({ at: c.at, route: c.route, status: c.status, ms: c.ms, ok: c.ok })) : row.recent.slice(0, 4).map((c) => ({ ...c, ok: c.status.startsWith("2") }));
  return (
    <Glass as="aside" ref={ref} id="onp-ep-drawer" className="onp-drawer" role="dialog" aria-labelledby={title}>
      <div className="onp-drawer__head">
        <div>
          <p className="ops-mono ops-muted">
            {row.service}/{row.endpoint}
          </p>
          <h2 id={title} className="onp-drawer__title">
            {name}
          </h2>
        </div>
        <button type="button" className="onp-iconbtn onp-drawer__close" aria-label="Kapat" onClick={onClose}>
          <NavIcon id="kapat" size={16} />
        </button>
      </div>
      <dl className="ops-plate onp-kv">
        <div>
          <dt>Durum</dt>
          <dd>
            <StateText e={row} />
          </dd>
        </div>
        <div>
          <dt>p50 / p95</dt>
          <dd className="ops-mono">
            {ms(row.p50_ms)} / {ms(row.p95_ms)}
          </dd>
        </div>
        <div>
          <dt>Hata oranı 1 sa / 24 sa</dt>
          <dd className="ops-mono">
            {pct(row.error_rate_1h)} / {pct(row.error_rate_24h)}
          </dd>
        </div>
        <div>
          <dt>Çağrı 1 sa / 24 sa</dt>
          <dd className="ops-mono">
            {fmtNumber(row.calls_1h)} / {fmtNumber(row.calls_24h)}
          </dd>
        </div>
        <div>
          <dt>Son başarılı</dt>
          <dd className="ops-mono">{when(row.last_success_at)}</dd>
        </div>
        <div>
          <dt>Son hata</dt>
          <dd className={row.last_error_code ? "ops-mono onp-bad" : "ops-mono"}>{row.last_error_code ? `${row.last_error_code} · ${when(row.last_error_at)}` : "—"}</dd>
        </div>
      </dl>
      {UNKEPT.has(row.endpoint) ? (
        <p className="ops-sub">Bu uç noktanın çağrıları tek tek tutulmaz (her SQL komutu bir çağrı); son çağrılar bu süreçten.</p>
      ) : (
        <>
          <p className="onp-drawer__sec">Son 24 saat, 15 dakikada bir</p>
          <div className="ops-plate onp-minibars" role="img" aria-label={doc ? `${name}, son 24 saat: ${fmtNumber(points.reduce((a, p) => a + p.calls, 0))} çağrı, ${fmtNumber(errors)} hatalı` : `${name}, son 24 saat okunuyor`}>
            {points.map((p) => (
              <i key={p.t} data-error={p.errors > 0 || undefined} style={{ height: `${Math.max(4, (p.calls / max) * 100)}%` }} />
            ))}
          </div>
        </>
      )}
      <p className="onp-drawer__sec">Son çağrılar</p>
      {calls.length ? (
        <ul className="ops-plate onp-lastcalls" aria-label={`${name}: son çağrılar`}>
          {calls.map((c, i) => (
            <li key={i}>
              <span className="ops-mono ops-muted">{fmtTime(c.at, { seconds: true })}</span>
              <span className="ops-mono onp-lastcalls__route">{c.route}</span>
              <span className={c.ok ? "ops-mono" : "ops-mono onp-bad"}>{c.status}</span>
              <span className="ops-num">{fmtNumber(c.ms)} ms</span>
            </li>
          ))}
        </ul>
      ) : (
        <p className="ops-sub">Son 24 saatte çağrı yok.</p>
      )}
      {UNKEPT.has(row.endpoint) ? null : (
        <div className="onp-drawer__foot">
          <span className="ops-muted">7 gün saklanır</span>
          <Button variant="secondary" onClick={onDrill}>
            Tüm çağrılar
          </Button>
        </div>
      )}
    </Glass>
  );
}

const CALL_RANGES = [
  { value: "1h", label: "1 saat" },
  { value: "24h", label: "24 saat" },
  { value: "7d", label: "7 gün" },
] as const;
type CallRange = (typeof CALL_RANGES)[number]["value"];
const CALL_RANGE_MS: Record<CallRange, number> = { "1h": 3600_000, "24h": 86400_000, "7d": 7 * 86400_000 };
const STATUS_TR: Record<string, string> = { "": "Tümü", ok: "Başarılı", error: "Hatalı", "2xx": "2xx", "4xx": "4xx", "5xx": "5xx", timeout: "Zaman aşımı", unreachable: "Ulaşılamadı" };

/**
 * The drill-down of every endpoint's recent calls (`/admin/v1/endpoints/calls`): filters for the endpoint, the
 * status, a part of the route and the time range; the filtered calls' timeline (calls, errors, p95); and each
 * call with its method, route, parameter names, status, length, size, retry, the lane or step that called, and
 * the error code and body shapes (field names and kinds only).
 */
export function CallsCard({ initialEndpoint }: { initialEndpoint?: string }) {
  const [endpoint, setEndpoint] = useState(initialEndpoint ?? "");
  const [status, setStatus] = useState("");
  const [route, setRoute] = useState("");
  const [routeDraft, setRouteDraft] = useState("");
  const [range, setRange] = useState<CallRange>("24h");
  const [n, setN] = useState(0);
  const [load, setLoad] = useState<Load<CallsDoc>>({ status: "loading" });
  const [pages, setMore] = useState<{ path: string; calls: EndpointCall[]; next: number | null } | null>(null);
  const path = useMemo(() => {
    const to = new Date();
    return callsPath({ endpoint, status, route, from: new Date(to.getTime() - CALL_RANGE_MS[range]), to, limit: 100 });
    // `n` reads again with a fresh "now".
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [endpoint, status, route, range, n]);
  useEffect(() => {
    const ctrl = new AbortController();
    adminRequest<CallsDoc>("GET", path, { signal: ctrl.signal })
      .then((data) => setLoad({ status: "ready", data }))
      .catch((e: unknown) => {
        if ((e as { name?: string }).name === "AbortError" || (isAdminApiError(e) && e.status === 401)) return;
        setLoad({ status: "error", text: failText(e) });
      });
    return () => ctrl.abort();
  }, [path]);
  const loadMore = async (before: number) => {
    const doc = await adminRequest<CallsDoc>("GET", `${path}&before_id=${before}`);
    setMore((m) => ({ path, calls: [...(m && m.path === path ? m.calls : []), ...doc.calls], next: doc.next_before_id }));
  };
  // Older pages belong to the filters they were read with.
  const more = pages && pages.path === path ? pages : null;
  const doc = load.status === "ready" ? load.data : null;
  const calls = doc ? [...doc.calls, ...(more?.calls ?? [])] : [];
  const next = more ? more.next : (doc?.next_before_id ?? null);
  const names = doc ? [...new Set(doc.endpoints.map((e) => e.endpoint))] : [];
  if (endpoint && !names.includes(endpoint)) names.push(endpoint);
  const label = (e: string) => ENDPOINT_TR[e] ?? e;
  return (
    <Card as="section" className="ops-card glass-thick" aria-labelledby="cagrilar-h">
      <div className="ops-actions">
        <h2 className="onp-group__title" id="cagrilar-h">
          Çağrı ayrıntıları
        </h2>
        <Button variant="secondary" onClick={() => setN((x) => x + 1)}>
          Yenile
        </Button>
      </div>
      <form
        className="onp-filters"
        aria-label="Çağrı süzgeçleri"
        onSubmit={(e) => {
          e.preventDefault();
          setRoute(routeDraft.trim());
        }}
      >
        <label>
          <span>Uç nokta</span>
          <select className="ov-input" value={endpoint} onChange={(e) => setEndpoint(e.currentTarget.value)}>
            <option value="">Tümü</option>
            {names.map((e) => (
              <option key={e} value={e}>
                {label(e)}
              </option>
            ))}
          </select>
        </label>
        <label>
          <span>Durum</span>
          <select className="ov-input" value={status} onChange={(e) => setStatus(e.currentTarget.value)}>
            {Object.entries(STATUS_TR).map(([v, t]) => (
              <option key={v} value={v}>
                {t}
              </option>
            ))}
          </select>
        </label>
        <label>
          <span>Yol içinde</span>
          <input className="ov-input" value={routeDraft} onChange={(e) => setRouteDraft(e.currentTarget.value)} placeholder="/lookup" maxLength={96} />
        </label>
        <Button type="submit" variant="secondary">
          Süz
        </Button>
        <div className="ops-range glass-pill">
          <SegmentedControl<CallRange> label="Çağrı aralığı" options={CALL_RANGES} value={range} onChange={setRange} />
        </div>
      </form>
      {load.status === "loading" ? <Skeleton variant="card" label="Çağrılar yükleniyor" /> : null}
      {load.status === "error" ? <InlineError reason={load.text} onRetry={() => setN((x) => x + 1)} /> : null}
      {doc ? (
        <>
          <TimeSeries
            ariaLabel={`${endpoint ? label(endpoint) : "Tüm uç noktalar"}: çağrı ve hata sayısı`}
            series={[
              { key: "calls", label: "Çağrı", role: "indigo", points: doc.timeline.points.map((p) => ({ t: p.t, value: p.calls })) },
              { key: "errors", label: "Hata", role: "orange", points: doc.timeline.points.map((p) => ({ t: p.t, value: p.errors })) },
            ]}
            formatValue={(v) => fmtNumber(Math.round(v))}
            height={180}
            empty={{ title: "Bu süzgeçle çağrı yok", description: "Süzgeçleri genişletin ya da aralığı büyütün." }}
          />
          <TimeSeries
            ariaLabel={`${endpoint ? label(endpoint) : "Tüm uç noktalar"}: gecikme p50 ve p95`}
            series={[
              { key: "p50", label: "p50", role: "green", points: doc.timeline.points.map((p) => ({ t: p.t, value: p.p50_ms })) },
              { key: "p95", label: "p95", role: "indigo", points: doc.timeline.points.map((p) => ({ t: p.t, value: p.p95_ms })) },
            ]}
            formatValue={(v) => `${fmtNumber(Math.round(v))} ms`}
            height={160}
            empty={{ title: "Bu süzgeçle çağrı yok", description: "Gecikme, çağrı oldukça çizilir." }}
          />
          <p className="ops-sub" role="status">
            {fmtNumber(calls.length)} çağrı gösteriliyor{next ? " (daha fazlası var)" : ""}.
          </p>
          {calls.length ? (
            <div className="ops-table-wrap">
              <table className="ops-table">
                <caption className="ov-sr-only">Çağrılar, yeniden eskiye</caption>
                <thead>
                  <tr>
                    <th scope="col">Zaman</th>
                    <th scope="col">Uç nokta</th>
                    <th scope="col">İstek</th>
                    <th scope="col">Durum</th>
                    <th scope="col">Süre</th>
                    <th scope="col">Boyut</th>
                    <th scope="col">Yeniden deneme</th>
                    <th scope="col">Çağıran</th>
                    <th scope="col">Hata</th>
                    <th scope="col">Gövde biçimi</th>
                  </tr>
                </thead>
                <tbody>
                  {calls.map((c) => (
                    <tr key={c.id}>
                      <td>{fmtDateTime(c.at)}</td>
                      <td>{label(c.endpoint)}</td>
                      <td>
                        <code className="onp-shape">
                          {c.route}
                          {c.query ? `?${c.query}` : ""}
                        </code>
                      </td>
                      <td className={c.ok ? "onp-call-ok" : "onp-call-bad"}>{c.status}</td>
                      <td>{fmtNumber(c.ms)} ms</td>
                      <td>{c.bytes === null ? "—" : `${fmtNumber(c.bytes)} B`}</td>
                      <td>{fmtNumber(c.retries)}</td>
                      <td>{c.caller ?? "—"}</td>
                      <td>
                        {c.error_code ?? (c.ok ? "—" : "")}
                        {c.error_shape ? <div className="onp-shape">{shapeText(c.error_shape)}</div> : null}
                      </td>
                      <td className="onp-shape">{shapeText(c.request_shape)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}
          {next ? (
            <Button variant="secondary" onClick={() => void loadMore(next)}>
              Daha eski çağrılar
            </Button>
          ) : null}
        </>
      ) : null}
    </Card>
  );
}

/** "Hizmet hedefleri": its own page of the İzleme group. */
export function SloScreen() {
  return (
    <>
      <PageHeader className="ops-header" module="ops" meta="İzleme" title="Hizmet hedefleri" />
      <div className="onp-page">
        <SloCard />
      </div>
    </>
  );
}

/** "Değerlendirme çalıştırmaları": the test group's page of the model evaluations. */
export function EvalRunsScreen() {
  return (
    <>
      <PageHeader className="ops-header" module="ops" meta="Test ve kabul" title="Değerlendirme çalıştırmaları" />
      <div className="onp-page">
        <ModelEvalCard />
      </div>
    </>
  );
}

// --- certificates of the hospital's endpoints ------------------------------------------------------------

type CertEntry = {
  endpoint: string;
  status: "ok" | "warn" | "fail" | "unknown";
  code: string;
  pinned: boolean;
  days_left?: number;
  not_after?: string;
  spki_sha256?: string;
};
type CertDoc = { warn_days: number[]; endpoints: CertEntry[] };

const CERT_ENDPOINT_TR: Record<string, string> = {
  model: "Model uç noktası",
  stt: "Konuşmayı yazıya çevirme (STT)",
  tts: "Yazıyı konuşmaya çevirme (TTS)",
  tts_secondary: "TTS ikinci adresi",
  appointments: "Randevu hizmeti",
};
const CERT_STATUS: Record<CertEntry["status"], Status> = { ok: "ok", warn: "waiting", fail: "alarm", unknown: "neutral" };

/** What a certificate's state means for the booth, in one line. */
export function certLine(c: CertEntry): string {
  const days = c.days_left ?? 0;
  switch (c.code) {
    case "valid":
      return `Geçerli; ${fmtNumber(days)} gün kaldı.`;
    case "expires_21d":
    case "expires_7d":
    case "expires_1d":
      return `Sertifikanın süresi ${fmtNumber(Math.max(days, 0))} gün içinde doluyor. Hastaneden yenisini isteyin; dolarsa bağlantı kesilir (sabitleme yoksa).`;
    case "expired_pinned":
      return "Süresi doldu; sabitlenen anahtarla kullanılmaya devam ediyor. Yenisi gelince sabitlemeyi kaldırın.";
    case "expired":
      return "Süresi doldu; bağlantı kullanılmıyor. Konuşma kapalıysa kabin yazarak devam eder. Bu anahtarı sabitlemek için aşağıdaki değeri ayarlara girin.";
    case "pin_mismatch":
      return "Süresi doldu ve sunduğu anahtar sabitlenen değil; bağlantı kullanılmıyor.";
    default:
      return "Sertifika okunamadı (uç noktaya ulaşılamadı).";
  }
}

/** Read on demand: each https endpoint's certificate, with warnings 21, 7 and 1 days before it expires. */
export function CertificatesCard() {
  const [load, reload] = useAdmin<CertDoc>("/telemetry/certificates");
  return (
    <Card as="section" className="ops-card glass-thick" aria-labelledby="sertifikalar-h">
      <div className="ops-actions">
        <h2 className="onp-group__title" id="sertifikalar-h">
          Uç nokta sertifikaları
        </h2>
        <Button variant="tertiary" onClick={reload}>
          Yenile
        </Button>
      </div>
      <p className="ops-lead">Hastanenin HTTPS uç noktalarının sertifikaları: bitmesine 21, 7 ve 1 gün kala uyarılır. Süresi dolan bir sertifika, yalnızca bir yönetici o anahtarı ayarlarda sabitlediyse (`…tls_pin_sha256`) kullanılmaya devam eder; ad ve zincir yine denetlenir. Sunucuda `onvizitctl health` aynı uyarıyı verir.</p>
      {load.status === "loading" ? <Skeleton variant="card" label="Sertifikalar yükleniyor" /> : null}
      {load.status === "error" ? <InlineError reason={load.text} onRetry={reload} /> : null}
      {load.status === "ready" && !load.data.endpoints.length ? <p className="ops-sub">HTTPS adresli uç nokta yok.</p> : null}
      {load.status === "ready" && load.data.endpoints.length ? (
        <ul className="onp-fields" aria-label="Sertifikalar">
          {load.data.endpoints.map((c) => (
            <li key={c.endpoint} className={c.status === "ok" ? undefined : "onp-alert"}>
              <strong>{CERT_ENDPOINT_TR[c.endpoint] ?? c.endpoint}</strong>{" "}
              <StatusBadge status={CERT_STATUS[c.status]} label={c.pinned ? "Sabitlendi" : c.status === "ok" ? "Geçerli" : c.status === "unknown" ? "Okunamadı" : "Dikkat"} size="sm" />{" "}
              <span role={c.status === "fail" ? "alert" : undefined}>
                {certLine(c)}
                {c.status === "fail" && c.spki_sha256 ? (
                  <>
                    {" "}
                    Anahtar: <code>{c.spki_sha256}</code>
                  </>
                ) : null}
              </span>
            </li>
          ))}
        </ul>
      ) : null}
    </Card>
  );
}

// --- service-level burn (issue 15) ------------------------------------------------------------------------

type SloWindow = { window: string; calls: number; bad: number; burn: number | null; page_at: number; status: "ok" | "burning" | "no_data" };
type Slo = { name: string; kind: string; objective: number; threshold_ms: number | null; status: "pass" | "fail" | "no_data"; windows: SloWindow[] };
type SloDoc = { status: "pass" | "fail" | "no_data"; min_calls: number; slos: Slo[] };

const SLO_TR: Record<string, string> = {
  "ranker-fallback": "Soru sıralama (yedek sıraya düşmeden)",
  "ranker-latency": "Soru sıralama 800 ms içinde",
  "model-availability": "Model görevleri",
  "stt-availability": "Konuşmayı yazıya çevirme (STT)",
};
const SLO_STATE: Record<Slo["status"], [Status, string]> = { pass: ["ok", "Hedefte"], fail: ["alarm", "Bütçe hızla tükeniyor"], no_data: ["neutral", "Yeterli çağrı yok"] };
const burnText = (w: SloWindow) => `${w.window}: ${fmtNumber(w.bad)}/${fmtNumber(w.calls)} · hız ${w.burn === null ? "—" : fmtNumber(w.burn, { digits: 1 })} (sınır ${fmtNumber(w.page_at, { digits: 1 })})`;

/** Read-only: error and latency budget burn of the model and speech lanes over 1 h and 6 h, from MEDLOG. */
export function SloCard() {
  const [load, reload] = useAdmin<SloDoc>("/telemetry/slo");
  return (
    <Card as="section" className="ops-card glass-thick" aria-labelledby="slo-h">
      <div className="ops-actions">
        <h2 className="onp-group__title" id="slo-h">
          Hizmet hedefleri
        </h2>
        <Button variant="secondary" onClick={reload}>
          Yenile
        </Button>
      </div>
      <p className="ops-lead">Model ve konuşma görevlerinin hata ve gecikme bütçesinin son 1 ve 6 saatteki tükenme hızı (kayıt defterinden; yeniden başlatmada sıfırlanmaz). Sınırı aşan hedef kırmızı görünür. Sunucuda `onvizitctl slo` aynı raporu verir.</p>
      {load.status === "loading" ? <Skeleton variant="card" label="Hizmet hedefleri yükleniyor" /> : null}
      {load.status === "error" ? <InlineError reason={load.text} onRetry={reload} /> : null}
      {load.status === "ready" ? (
        <div className="ops-table-wrap">
          <table className="ops-table">
            <caption className="ov-sr-only">Hizmet hedefleri</caption>
            <thead>
              <tr>
                <th scope="col">Hedef</th>
                <th scope="col">Durum</th>
                <th scope="col">Hedef oranı</th>
                <th scope="col">Kötü / çağrı · tükenme hızı</th>
              </tr>
            </thead>
            <tbody>
              {load.data.slos.map((s) => {
                const [status, label] = SLO_STATE[s.status];
                return (
                  <tr key={s.name}>
                    <th scope="row">{SLO_TR[s.name] ?? s.name}</th>
                    <td>
                      <StatusBadge status={status} label={label} size="sm" />
                    </td>
                    <td>%{fmtNumber(s.objective, { digits: 1 })}</td>
                    <td>
                      <ul className="onp-calls" aria-label={`${SLO_TR[s.name] ?? s.name}: pencereler`}>
                        {s.windows.map((w) => (
                          <li key={w.window}>{burnText(w)}</li>
                        ))}
                      </ul>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : null}
    </Card>
  );
}

// --- model evaluation (RB-40) --------------------------------------------------------------------------------

type EvalMetric = { metric: string; value: number | null; op: "min" | "max"; bound: number; passed: boolean };
type EvalRun = {
  lane: string;
  passed: boolean;
  ran_at: string;
  metrics: EvalMetric[];
  telemetry: { cases?: number; errors?: number; latency_p95_ms?: number; duration_ms?: number };
};
type EvalRuns = { lanes: string[]; runs: EvalRun[] };

const LANE_TR: Record<string, string> = { extraction: "Bilgi çıkarma", interpret: "Cevap yorumlama", side_reply: "Yan soru cevabı", followup: "Ek soru" };
const num = (v: number | null | undefined) => (v === null || v === undefined ? "—" : fmtNumber(v, { digits: 2 }));
const count = (v: number | undefined) => (v === undefined ? "—" : fmtNumber(v));
const bound = (m: EvalMetric) => `${m.op === "min" ? "≥" : "≤"} ${num(m.bound)}`;

/** Read-only: the last `onvizitctl eval --lane` run of each model lane against `evals/thresholds.yaml`. */
export function ModelEvalCard() {
  const [load, reload] = useAdmin<EvalRuns>("/eval-runs");
  return (
    <Card as="section" className="ops-card glass-thick" aria-labelledby="model-eval-h">
      <div className="ops-actions">
        <h2 className="onp-group__title" id="model-eval-h">
          Model değerlendirmesi
        </h2>
        <Button variant="secondary" onClick={reload}>
          Yenile
        </Button>
      </div>
      <p className="ops-lead">Her model görevinin değerlendirme setiyle son çalıştırması ve eşikleri. Eşiğin altında kalan görev kapalı kalır; kabin imzalı şablon ve sorularla devam eder. Sunucuda `onvizitctl eval --lane all` ile çalıştırılır.</p>
      {load.status === "loading" ? <Skeleton variant="card" label="Değerlendirme yükleniyor" /> : null}
      {load.status === "error" ? <InlineError reason={load.text} onRetry={reload} /> : null}
      {load.status === "ready" && load.data.runs.length === 0 ? <p>Henüz çalıştırılmadı.</p> : null}
      {load.status === "ready" && load.data.runs.length > 0 ? (
        <div className="ops-table-wrap">
          <table className="ops-table">
            <caption className="ops-sr">Model değerlendirmesi</caption>
            <thead>
              <tr>
                <th scope="col">Görev</th>
                <th scope="col">Sonuç</th>
                <th scope="col">Ölçüler (değer / eşik)</th>
                <th scope="col">Örnek / hata</th>
                <th scope="col">p95</th>
                <th scope="col">Süre</th>
                <th scope="col">Çalıştırma</th>
              </tr>
            </thead>
            <tbody>
              {load.data.runs.map((r) => (
                <tr key={r.lane}>
                  <th scope="row">{LANE_TR[r.lane] ?? r.lane}</th>
                  <td>
                    <StatusBadge status={r.passed ? "ok" : "alarm"} label={r.passed ? "Geçti" : "Eşik altında"} size="sm" />
                  </td>
                  <td>
                    <ul className="onp-calls" aria-label={`${LANE_TR[r.lane] ?? r.lane}: ölçüler`}>
                      {r.metrics.map((m) => (
                        <li key={m.metric}>
                          {m.passed ? "✓" : "✗"} {m.metric}: {num(m.value)} ({bound(m)})
                        </li>
                      ))}
                    </ul>
                  </td>
                  <td>
                    {count(r.telemetry.cases)} / {count(r.telemetry.errors)}
                  </td>
                  <td>{ms(r.telemetry.latency_p95_ms ?? null)}</td>
                  <td>{ms(r.telemetry.duration_ms ?? null)}</td>
                  <td>{fmtDateTime(r.ran_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
    </Card>
  );
}

// --- access links ------------------------------------------------------------------------------------------

type Links = { links: { public_host?: string; booth_url: string; admin_url: string }[]; kiosk_command: string | null };

export function AccessLinksScreen() {
  const [load, reload] = useAdmin<Links>("/access");
  return (
    <>
      <PageHeader className="ops-header" module="ops" meta="Kabin ve panel bağlantıları" title="Erişim adresleri" />
      <div className="onp-page">
        <p className="ops-lead">Kurulum aracının bu sunucunun her ağ adresi için yazdığı bağlantılar. Kiosk tarayıcısı Chrome&apos;dur; aşağıdaki komutla başlatılır.</p>
        {load.status === "loading" ? <Skeleton variant="card" label="Bağlantılar yükleniyor" /> : null}
        {load.status === "error" ? <InlineError reason={load.text} onRetry={reload} /> : null}
        {load.status === "ready" ? (
          <Card as="section" className="ops-card glass-thick" aria-labelledby="erisim-h">
            <h2 className="onp-group__title" id="erisim-h">
              Bağlantılar
            </h2>
            <ul className="onp-fields">
              {load.data.links.map((l) => (
                <li key={l.booth_url} className="onp-field">
                  <p>
                    Hasta kabini: <code>{l.booth_url}</code>
                  </p>
                  <p>
                    Yönetim paneli: <code>{l.admin_url}</code>
                  </p>
                </li>
              ))}
            </ul>
            {load.data.kiosk_command ? (
              <>
                <h3 className="onp-group__title">Kiosk (Chrome) başlatma komutu</h3>
                <pre className="onp-code">{load.data.kiosk_command}</pre>
              </>
            ) : null}
          </Card>
        ) : null}
      </div>
    </>
  );
}

// --- media banner ------------------------------------------------------------------------------------------

/**
 * Shown on every page while any line meant for Viva lacks its cloud voice clip or its lip-sync video (owner
 * decisions 93, 106), with what completing costs and the providers' balance where known. "Kalanları tamamla" is
 * greyed out while a known balance is below the quote. Until completed, such a line is said by Vela (voice) or
 * by Viva without lip-sync (owner decision 103). Owner decision 110: lines whose lip-sync video was made from a
 * clip since regenerated are flagged "video yeniden gerekli", and every clip made below the chosen quality can be
 * regenerated higher from here, after its quote and the admin's confirm.
 */
/** The missing clips and videos of the catalogue (`GET /catalogue/media/missing`); null until known or when none. */
export function useMissingMedia(): MissingVideos | null {
  const [missing, setMissing] = useState<MissingVideos | null>(null);
  useEffect(() => {
    const ctrl = new AbortController();
    adminRequest<MissingVideos>("GET", "/catalogue/media/missing", { signal: ctrl.signal })
      .then(setMissing)
      .catch(() => undefined); // a reminder; the Sorular page shows the details
    return () => ctrl.abort();
  }, []);
  const lines = missing ? (missing.lines ?? missing.total) : 0;
  return missing && lines > 0 ? missing : null;
}

/** The notification of {@link useMissingMedia}, in the panel's notifications area (session.tsx). */
export function MediaNotice({ missing }: { missing: MissingVideos }) {
  const [quote, setQuote] = useState<Quote | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const askUpgrade = async () => {
    setNote(null);
    try {
      setQuote(await adminRequest<Quote>("POST", "/catalogue/media/quote", { body: { kind: "voice", language: "tr", upgrade: true } }));
    } catch (e) {
      setNote(isAdminApiError(e) && e.code === "nothing_to_render" ? "Tüm ses kayıtları seçili kalitede." : "Fiyat alınamadı.");
    }
  };
  const confirmUpgrade = async () => {
    const token = quote?.confirm_token;
    setQuote(null);
    if (!token) return;
    try {
      await adminRequest("POST", "/catalogue/media/regenerate", { body: { confirm_token: token } });
      setNote("Yeniden üretim başlatıldı; durumu Sorular sayfasından izleyebilirsiniz.");
    } catch {
      setNote("Yeniden üretim başlatılamadı.");
    }
  };
  const lines = missing.lines ?? missing.total;
  const upgrade = (
    <>
      <Button variant="secondary" onClick={() => void askUpgrade()}>
        Tümünü: {UPGRADE_TR.toLocaleLowerCase("tr")}
      </Button>
      {note ? <span role="status"> {note}</span> : null}
      {quote ? <QuoteDialog quote={quote} onConfirm={() => void confirmUpgrade()} onCancel={() => setQuote(null)} /> : null}
    </>
  );
  const voice = missing.voice;
  const left = missing.balance?.voice_characters ?? null;
  const credits = missing.balance?.video_credits ?? null;
  const short = missing.affordable?.voice === false || missing.affordable?.video === false;
  return (
    <div role="note" aria-label="Eksik ses ve videolar">
      <p>
        Ses/video eksik: {fmtNumber(lines)} satır — kredi olduğunda tamamlayın.{" "}
        {voice?.lines ? (
          <>
            ElevenLabs: {fmtNumber(voice.characters)} karakter{left !== null ? ` (kalan ${fmtNumber(left)} karakter)` : ""}.{" "}
          </>
        ) : null}
        {missing.total ? (
          <>
            Higgsfield lip-sync: {fmtNumber(missing.credits, { digits: 2 })} kredi{credits !== null ? ` (kalan ${fmtNumber(credits, { digits: 2 })} kredi)` : ""}.{" "}
          </>
        ) : null}
        {missing.video_redo ? <>Video yeniden gerekli: {fmtNumber(missing.video_redo)} satır (ses daha yüksek kalitede yeniden üretildi; video eski sese ait). </> : null}
        Tamamlanana kadar bu satırları Vela söyler ya da Viva dudak hareketi olmadan dinler.{" "}
        {short ? (
          <span className="onp-link" aria-disabled="true" title="Bakiye bu iş için yetmiyor" style={{ opacity: 0.5, cursor: "not-allowed" }}>
            Kalanları tamamla
          </span>
        ) : (
          <a className="onp-link" href="/sorular/">
            Kalanları tamamla
          </a>
        )}{" "}
        {upgrade}
      </p>
    </div>
  );
}

// --- outages of the core endpoints (site N7) ---------------------------------------------------------------

type Outage = { endpoint: string; code: string | null; since: string | null; for_s: number };

/** What an outage means for the visits, in one line. */
export function outageLine(o: Outage): string {
  const length = outageLength(o.for_s);
  if (o.endpoint === "model") return `Model hizmetine ulaşılamıyor: görüşmeler özet ve not olmadan tamamlanıyor (${length}).`;
  if (o.endpoint === "inference") return `Konuşma ve model hizmetine ulaşılamıyor: görüşmeler sesli konuşma, özet ve not olmadan sürüyor (${length}).`;
  if (o.endpoint === "appointments") return `Randevu hizmetine ulaşılamıyor: hastalar T.C. numarasıyla randevusunu bulamıyor (${length}).`;
  if (o.endpoint === "database") return `Veritabanına ulaşılamıyor (${length}).`;
  return `${ENDPOINT_TR[o.endpoint] ?? o.endpoint} ulaşılamıyor (${length}).`;
}

/** A red line on every page while a core endpoint has failed for more than 5 minutes. Read when the page loads,
 * never polled (a poll would keep an unattended session alive). */
export function OutageBanner() {
  const [outages, setOutages] = useState<Outage[]>([]);
  useEffect(() => {
    const ctrl = new AbortController();
    adminRequest<{ outages: Outage[] }>("GET", "/telemetry/alerts", { signal: ctrl.signal })
      .then((d) => setOutages(d.outages ?? []))
      .catch(() => undefined); // the banner is a reminder; "Bağlantılar" shows every endpoint
    return () => ctrl.abort();
  }, []);
  if (outages.length === 0) return null;
  return (
    <div className="onp-alert" role="alert" aria-label="Kesinti">
      {outages.map((o) => (
        <p key={o.endpoint}>
          {outageLine(o)}{" "}
          <a className="onp-link" href="/baglantilar/">
            Bağlantılar
          </a>
        </p>
      ))}
    </div>
  );
}

// --- visits completed without the model: the backfill (site N7) -------------------------------------------

type Backfill = { pending: number; skipped: number; done: number; last_round_at: string | null; last_outcome: string };

const BACKFILL_OUTCOME_TR: Record<string, string> = {
  ok: "model yanıt verdi",
  model_unavailable: "model hâlâ yanıt vermiyor",
  error: "bir görüşme yazılamadı",
  none: "bekleyen yoktu",
};

/** Visits completed while the model did not answer: how many wait for its note and story, how many were written
 *  once it was back, and the last round. Shown only when there is something to say. */
export function BackfillCard() {
  const [load, reload] = useAdmin<Backfill>("/telemetry/backfill");
  if (load.status !== "ready") return null;
  const b = load.data;
  if (!b.pending && !b.skipped && !b.done) return null;
  return (
    <Card as="section" className="ops-card glass-thick" aria-labelledby="backfill-h">
      <div className="ops-actions">
        <h2 className="onp-group__title" id="backfill-h">
          Model olmadan tamamlanan görüşmeler
        </h2>
        <Button variant="secondary" onClick={reload}>
          Yenile
        </Button>
      </div>
      <p role="status">
        {fmtNumber(b.pending)} bekliyor · {fmtNumber(b.done)} tamamlandı
        {b.skipped ? ` · ${fmtNumber(b.skipped)} atlandı (personel açtı ya da randevu saati geldi)` : ""}
      </p>
      <p className="ops-sub">
        Model yeniden yanıt verince not ve öykü bu görüşmeler için sırayla, dakikada en fazla birkaç görüşme yazılır; hasta onayı yeni öyküye geçmez.
        {b.last_round_at ? ` Son deneme: ${fmtDateTime(b.last_round_at)} (${BACKFILL_OUTCOME_TR[b.last_outcome] ?? b.last_outcome}).` : ""}
      </p>
    </Card>
  );
}
