"use client";
/**
 * The connection pages of the on-prem admin panel (RB-38):
 * - `SecretsCard` and `ProbeCard` on the Settings page: write-only keys (`/admin/v1/secrets`) and the
 *   "test connection" probe of each endpoint (`/admin/v1/probe/{target}`);
 * - the "Bağlantılar" page itself is `ConnectionsBoard.tsx` (its words in `connectionsModel.ts`);
 * - `AccessLinksScreen` ("Erişim adresleri"): booth and admin links per pod address (`/admin/v1/access`);
 * - `MediaBanner`: "Ses/video eksik: N satır" while any question line has no clip or lip-synced video; with both
 *   paid providers off (the pod) only the on-prem line, with no credits and no generate button;
 * - `OutageBanner`: a red line on every page while a core endpoint has failed for more than 5 minutes (site N7).
 * No key is ever shown or kept here: a key field is cleared as soon as it is sent.
 */
import { Card, InlineError, PageHeader, Skeleton, StatusBadge } from "@onvizit/ui";
import { Button } from "@/components/ui";
import { fmtDateTime, fmtNumber } from "@onvizit/ui/format";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import { adminRequest, isAdminApiError, type SettingValue } from "@/lib/adminApi";
import { describeDetail, detectedSettings, type ProbeDetail } from "@/onprem/probeDetail";
import { CLOUD_OFF_TR, UPGRADE_TR, type MissingVideos, type Quote } from "@/lib/catalogue";
import { QuoteDialog } from "@/screens/QuoteDialog";
import { outageLength } from "@/screens/onprem/connectionsModel";

export type Load<T> = { status: "loading" } | { status: "error"; text: string } | { status: "ready"; data: T; at?: Date };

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

const PROBE_TARGETS = ["model", "stt", "tts", "tts_secondary", "deid", "appointments", "database", "elevenlabs", "higgsfield", "mascot_generator"];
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
            <li key={target} className="onp-field ops-actions">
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

// --- telemetry: the page itself is `ConnectionsBoard` --------------------------------------------------

export { outageLength };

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
export function MediaBanner() {
  const [missing, setMissing] = useState<MissingVideos | null>(null);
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
  useEffect(() => {
    const ctrl = new AbortController();
    adminRequest<MissingVideos>("GET", "/catalogue/media/missing", { signal: ctrl.signal })
      .then(setMissing)
      .catch(() => undefined); // the banner is a reminder; the Sorular page shows the details
    return () => ctrl.abort();
  }, []);
  const lines = missing ? (missing.lines ?? missing.total) : 0;
  if (!missing || lines === 0) return null;
  if (missing.cloud_generation === "off") {
    // Site review P0: both paid providers are off here; no credits, no generate button (the api refuses).
    return (
      <div className="onp-notice" role="note" aria-label="Eksik ses ve videolar">
        <p>{CLOUD_OFF_TR}</p>
      </div>
    );
  }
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
    <div className="onp-warning" role="note" aria-label="Eksik ses ve videolar">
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
