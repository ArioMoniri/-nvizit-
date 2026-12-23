"use client";
/**
 * "Bağlantılar", by the patient impact (the owner's redesign after the on-site review): a header with the
 * last refresh and the outage log, an impact banner only while something patient-facing is degraded (else
 * one green line), four count cards, the endpoint table with its filters, search and 24 hourly bars, the
 * selected endpoint's detail panel, and three plain cards (service objectives, certificates, voice and video).
 *
 * Refreshed every 30 s while this tab is visible and the operator has used the page in the last five
 * minutes; otherwise it waits (a poll of an unattended page would keep its session alive). "Test et" calls
 * are kept out of every number here. No host, address or key is shown or copied.
 */
import { Card, InlineError, PageHeader, Skeleton } from "@onvizit/ui";
import { fmtDate, fmtDateTime, fmtNumber, fmtTime } from "@onvizit/ui/format";
import { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import { Button } from "@/components/ui";
import { adminRequest } from "@/lib/adminApi";
import { CLOUD_OFF_TR, type MissingVideos } from "@/lib/catalogue";
import { useAdminSession } from "@/onprem/session";
import { SETTINGS_WRITERS } from "@/onprem/nav";
import { PodHealthSection } from "@/screens/onprem/PodHealth";
import { PROBE_CODE_TR, PROBE_WHAT_TR, failText, sinceChangeText, useAdmin } from "@/screens/onprem/Connections";
import {
  AVAILABILITY_KEY,
  BAR_TR,
  GROUPS,
  GROUP_TR,
  barOf,
  barTitle,
  groupOf,
  impacts,
  kioskDoes,
  nameOf,
  nextStep,
  outageLength,
  ownerOf,
  oursWork,
  sloLine,
  sortRows,
  stripLabel,
  teamMessage,
  whatHappens,
  windowLabel,
  type Bar,
  type EndpointRow,
  type Group,
  type Hour,
  type Impact,
  type SloDoc,
  type Telemetry,
} from "@/screens/onprem/connectionsModel";

const REFRESH_MS = 30_000;
const ACTIVE_MS = 5 * 60_000;

/** Ticks every 30 s while the tab is visible and the page was used within five minutes. */
function useLiveTick(): { tick: number; live: boolean } {
  const [tick, setTick] = useState(0);
  const [live, setLive] = useState(true);
  const usedAt = useRef(0);
  useEffect(() => {
    usedAt.current = Date.now();
    const used = () => {
      usedAt.current = Date.now();
      setLive(true);
    };
    const events = ["pointerdown", "keydown", "wheel", "touchstart"] as const;
    for (const e of events) window.addEventListener(e, used, { passive: true });
    const id = window.setInterval(() => {
      const active = document.visibilityState !== "hidden" && Date.now() - usedAt.current < ACTIVE_MS;
      setLive(active);
      if (active) setTick((n) => n + 1);
    }, REFRESH_MS);
    return () => {
      window.clearInterval(id);
      for (const e of events) window.removeEventListener(e, used);
    };
  }, []);
  return { tick, live };
}

// --- small parts ---------------------------------------------------------------------------------------------

const ICON: Record<Group, string> = { hata: "✕", kontrol: "!", calisiyor: "✓", kapali: "–" };

/** Text + icon + colour, never colour alone. */
function StatusChip({ group, label }: { group: Group; label?: string }) {
  return (
    <span className={`cx-chip cx-chip--${group}`}>
      <span className="cx-chip__icon" aria-hidden="true">
        {ICON[group]}
      </span>
      {label ?? GROUP_TR[group]}
    </span>
  );
}

function Strip({ hours }: { hours: Hour[] | undefined }) {
  if (!hours?.length) return <span className="cx-muted">—</span>;
  return (
    <span className="cx-strip" role="img" aria-label={stripLabel(hours)}>
      {hours.map((h) => (
        <span key={h.hour} className={`cx-bar cx-bar--${barOf(h)}`} title={barTitle(h)} />
      ))}
    </span>
  );
}

const p95 = (e: EndpointRow) => (e.p95_ms == null ? "—" : `${fmtNumber(e.p95_ms)} ms`);

// --- header and impact -----------------------------------------------------------------------------------

function ImpactBanner({ list, ourSideOk, onOpen }: { list: Impact[]; ourSideOk: boolean; onOpen: (row: EndpointRow) => void }) {
  const [copied, setCopied] = useState<string | null>(null);
  if (!list.length) {
    return (
      <p className="cx-healthy" role="status">
        <span aria-hidden="true">✓ </span>Tüm hizmetler çalışıyor
      </p>
    );
  }
  const first = list[0]!;
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(teamMessage(first, ourSideOk));
      setCopied("Mesaj kopyalandı.");
    } catch {
      setCopied("Kopyalanamadı; metni elle seçin.");
    }
  };
  return (
    <section className="cx-impact" role="status" aria-labelledby="cx-impact-h">
      <h2 className="cx-impact__head" id="cx-impact-h">
        {first.headline}
      </h2>
      <p>
        {first.cause} (sorumlu: {first.owner.toLocaleLowerCase("tr")}).{ourSideOk ? " Bizim hizmetlerimiz çalışıyor." : ""}
      </p>
      <p>
        {first.since} {first.noticed}
      </p>
      <p className="cx-impact__meta">
        <strong>Sorumlu: {first.owner}</strong>
        {ourSideOk ? " · Bizim hizmetlerimiz çalışıyor · yeniden kurulum gerekmez" : ""}
      </p>
      {list.slice(1).map((i) => (
        <p key={i.row.endpoint} className="cx-impact__more">
          Ayrıca: {i.headline}. {i.cause}; {i.since.toLocaleLowerCase("tr")}
        </p>
      ))}
      <div className="cx-actions">
        <Button variant="primary" size="sm" onClick={() => void copy()}>
          Ekip için mesajı kopyala
        </Button>
        <Button variant="secondary" size="sm" onClick={() => onOpen(first.row)}>
          Ayrıntıyı aç
        </Button>
        {copied ? <span role="status">{copied}</span> : null}
      </div>
    </section>
  );
}

function CountCards({ rows }: { rows: EndpointRow[] }) {
  return (
    <ul className="cx-counts" aria-label="Özet">
      {GROUPS.map((g) => {
        const of = rows.filter((r) => groupOf(r) === g);
        return (
          <li key={g} className={`cx-count cx-count--${g}`}>
            <span className="cx-count__label">
              <span aria-hidden="true">{ICON[g]} </span>
              {GROUP_TR[g]}
            </span>
            <span className="cx-count__n">{fmtNumber(of.length)}</span>
            <span className="cx-count__names">{of.length ? of.map(nameOf).join(", ") : "—"}</span>
          </li>
        );
      })}
    </ul>
  );
}

type Incident = { service: string; endpoint: string; started_at: string; ended_at: string | null; code: string | null };

function IncidentLog({ onClose }: { onClose: () => void }) {
  const [load, reload] = useAdmin<{ incidents: Incident[] }>("/telemetry/incidents");
  return (
    <Card as="section" className="ops-card cx-card" aria-labelledby="cx-log-h">
      <div className="cx-card__head">
        <h2 className="cx-card__title" id="cx-log-h">
          Olay kaydı
        </h2>
        <Button variant="tertiary" size="sm" onClick={reload}>
          Yenile
        </Button>
        <Button variant="tertiary" size="sm" onClick={onClose}>
          Kapat
        </Button>
      </div>
      <p className="cx-muted">Beş dakikadan uzun süren her kesinti; başlangıcı ve ilk başarılı çağrıyla bitişi.</p>
      {load.status === "loading" ? <Skeleton variant="row" label="Olay kaydı yükleniyor" /> : null}
      {load.status === "error" ? <InlineError reason={load.text} onRetry={reload} /> : null}
      {load.status === "ready" && !load.data.incidents.length ? <p>Kayıtlı kesinti yok.</p> : null}
      {load.status === "ready" && load.data.incidents.length ? (
        <ul className="cx-log" aria-label="Kesintiler">
          {load.data.incidents.map((i) => (
            <li key={`${i.endpoint}-${i.started_at}`}>
              <span className="cx-mono">{fmtDateTime(i.started_at)}</span> · {nameOf(i)} · {i.ended_at ? `${outageLength((Date.parse(i.ended_at) - Date.parse(i.started_at)) / 1000)} sürdü` : "sürüyor"}
              {i.code ? ` · ${i.code}` : ""}
            </li>
          ))}
        </ul>
      ) : null}
    </Card>
  );
}

// --- table and detail ------------------------------------------------------------------------------------------

type Filter = "tumu" | "sorunlu" | "calisiyor" | "kapali";
const FILTER_TR: Record<Filter, string> = { tumu: "Tümü", sorunlu: "Sorunlu", calisiyor: "Çalışıyor", kapali: "Bilerek kapalı" };
const inFilter = (f: Filter, g: Group) => f === "tumu" || (f === "sorunlu" ? g === "hata" || g === "kontrol" : f === g);

function Row({ e, selected, onSelect }: { e: EndpointRow; selected: boolean; onSelect: () => void }) {
  const g = groupOf(e);
  const key = AVAILABILITY_KEY[e.availability?.reason ?? ""];
  return (
    <tr className={selected ? "cx-row is-selected" : "cx-row"} data-group={g}>
      <th scope="row">
        <button type="button" className="cx-row__btn" aria-pressed={selected} aria-controls="cx-detail" onClick={onSelect}>
          <span className="cx-row__name">{nameOf(e)}</span>
          <span className="cx-row__owner">{ownerOf(e)}</span>
        </button>
      </th>
      <td>
        <StatusChip group={g} />
      </td>
      <td className="cx-what" title={key ? `Ayar: ${key}` : undefined}>
        {whatHappens(e)}
        {/* Set again in the panel: when, and what its calls since then did. */}
        {sinceChangeText(e) ? <div className="cx-muted">{sinceChangeText(e)}</div> : null}
      </td>
      <td>
        <Strip hours={e.hours} />
      </td>
      <td className="cx-num">{p95(e)}</td>
    </tr>
  );
}

type ProbeResult = { target: string; ok: boolean; latency_ms: number | null; code: string | null; checked_at: string; via?: string; health_status?: number };
const PROBEABLE = new Set(["model", "stt", "tts", "tts_secondary", "deid", "appointments", "database", "elevenlabs", "higgsfield", "mascot_generator", "inference"]);

/** "Test et (istatistiğe katılmaz)": the endpoint's safe, audited probe. */
function Probe({ target }: { target: string }) {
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
  return (
    <div className="cx-probe">
      <Button variant="secondary" size="sm" disabled={busy} onClick={() => void run()} title={PROBE_WHAT_TR[target]} aria-label={`Test et: ${nameOf({ endpoint: target })}`}>
        {busy ? "Deneniyor…" : "Test et (istatistiğe katılmaz)"}
      </Button>
      {typeof result === "string" ? <p role="alert">{result}</p> : null}
      {result && typeof result !== "string" ? (
        <p role="status">
          <StatusChip group={result.ok ? "calisiyor" : "hata"} label={result.ok ? "Çalışıyor" : (PROBE_CODE_TR[result.code ?? ""] ?? "Hata")} />
          {result.latency_ms != null ? ` ${fmtNumber(result.latency_ms)} ms` : ""}
          {result.health_status === 401 || result.health_status === 403 ? (
            <span className="cx-note"> Sağlık adresi anahtarı kabul etmedi ({result.health_status}); gerçek sorgular ayrıca izleniyor.</span>
          ) : null}
        </p>
      ) : null}
    </div>
  );
}

function Detail({ e, canProbe, now }: { e: EndpointRow | null; canProbe: boolean; now: Date }) {
  if (!e) {
    return (
      <aside className="cx-detail" id="cx-detail" aria-label="Ayrıntı">
        <p className="cx-muted">Ayrıntı için tablodan bir hizmet seçin.</p>
      </aside>
    );
  }
  const g = groupOf(e);
  const deliberate = g === "kapali";
  return (
    <aside className="cx-detail" id="cx-detail" aria-labelledby="cx-detail-h">
      <h2 className="cx-card__title" id="cx-detail-h">
        {nameOf(e)}
      </h2>
      <dl className="cx-facts">
        <dt>Durum</dt>
        <dd>
          <StatusChip group={g} /> {whatHappens(e)}
        </dd>
        <dt>Son başarılı</dt>
        <dd>{e.last_success_at ? fmtDateTime(e.last_success_at) : "—"}</dd>
        <dt>Son hata</dt>
        <dd>{e.last_error_code ? `${e.last_error_code} · ${e.last_error_at ? fmtDateTime(e.last_error_at) : ""}` : "—"}</dd>
        <dt>Sorumlu</dt>
        <dd>{ownerOf(e)}</dd>
        <dt>Kiosk ne yapıyor</dt>
        <dd>{kioskDoes(e)}</dd>
        <dt>Çağrı ({windowLabel(e, now)})</dt>
        <dd>
          {fmtNumber(e.calls_24h)}
          {e.error_rate_24h != null ? ` · %${fmtNumber(e.error_rate_24h * 100, { digits: 1 })} hata` : ""}
          {e.client_errors_24h ? ` · ${fmtNumber(e.client_errors_24h)} istek 4xx` : ""}
        </dd>
      </dl>
      <div className="cx-todo" role="note" aria-label="Ne yapmalı">
        <strong>Ne yapmalı</strong>
        <p>{nextStep(e)}</p>
      </div>
      {e.recent.length ? (
        <>
          <h3 className="cx-sub">Son çağrılar</h3>
          <ul className="cx-calls" aria-label={`${nameOf(e)}: son çağrılar`}>
            {e.recent.slice(0, 12).map((c, i) => (
              <li key={i} className="cx-mono">
                {fmtTime(c.at, { seconds: true })} · {c.status} · {fmtNumber(c.ms)} ms
              </li>
            ))}
          </ul>
        </>
      ) : null}
      {canProbe && PROBEABLE.has(e.endpoint) && !deliberate ? <Probe key={e.endpoint} target={e.endpoint} /> : null}
    </aside>
  );
}

function EndpointsBoard({ rows, selected, onSelect, canProbe, now }: { rows: EndpointRow[]; selected: string | null; onSelect: (id: string) => void; canProbe: boolean; now: Date }) {
  const [filter, setFilter] = useState<Filter>("tumu");
  const [query, setQuery] = useState("");
  const [openOff, setOpenOff] = useState(false);
  const searchId = useId();
  const q = query.trim().toLocaleLowerCase("tr");
  const shown = sortRows(rows).filter((e) => inFilter(filter, groupOf(e)) && (!q || `${nameOf(e)} ${ownerOf(e)}`.toLocaleLowerCase("tr").includes(q)));
  const active = shown.filter((e) => groupOf(e) !== "kapali");
  const off = shown.filter((e) => groupOf(e) === "kapali");
  const idOf = (e: EndpointRow) => `${e.service}:${e.endpoint}`;
  const current = rows.find((e) => idOf(e) === selected) ?? null;
  const offOpen = openOff || filter === "kapali" || !!q;
  return (
    <div className="cx-board">
      <Card as="section" className="ops-card cx-card cx-main" aria-labelledby="cx-table-h">
        <div className="cx-card__head">
          <h2 className="cx-card__title" id="cx-table-h">
            Hizmetler
          </h2>
        </div>
        <div className="cx-tools">
          <div className="cx-filters" role="group" aria-label="Süz">
            {(Object.keys(FILTER_TR) as Filter[]).map((f) => (
              <button key={f} type="button" className="cx-filter" aria-pressed={filter === f} onClick={() => setFilter(f)}>
                {FILTER_TR[f]}
              </button>
            ))}
          </div>
          <label className="ops-visually-hidden" htmlFor={searchId}>
            Hizmet ya da sorumlu ara
          </label>
          <input id={searchId} className="cx-search" type="search" placeholder="Ara" value={query} onChange={(ev) => setQuery(ev.target.value)} />
        </div>
        <div className="cx-tablewrap">
          <table className="cx-table">
            <caption className="ops-visually-hidden">Uç noktalar</caption>
            <thead>
              <tr>
                <th scope="col">Hizmet</th>
                <th scope="col">Durum</th>
                <th scope="col">Ne oluyor</th>
                <th scope="col">Son 24 saat</th>
                <th scope="col" className="cx-num">
                  p95
                </th>
              </tr>
            </thead>
            <tbody>
              {active.map((e) => (
                <Row key={idOf(e)} e={e} selected={idOf(e) === selected} onSelect={() => onSelect(idOf(e))} />
              ))}
              {off.length ? (
                <tr className="cx-row cx-row--group">
                  <th scope="row" colSpan={5}>
                    <button type="button" className="cx-row__btn" aria-expanded={offOpen} onClick={() => setOpenOff((x) => !x)}>
                      <span aria-hidden="true">{offOpen ? "▾ " : "▸ "}</span>
                      {fmtNumber(off.length)} hizmet bilerek kapalı
                    </button>
                  </th>
                </tr>
              ) : null}
              {offOpen ? off.map((e) => <Row key={idOf(e)} e={e} selected={idOf(e) === selected} onSelect={() => onSelect(idOf(e))} />) : null}
              {!shown.length ? (
                <tr>
                  <td colSpan={5}>Bu süzgece uyan hizmet yok.</td>
                </tr>
              ) : null}
            </tbody>
          </table>
        </div>
        <p className="cx-legend">
          {(["ok", "partial", "error", "none"] as Bar[]).map((b) => (
            <span key={b} className="cx-legend__item">
              <span className={`cx-bar cx-bar--${b}`} aria-hidden="true" /> {BAR_TR[b]}
            </span>
          ))}
          <span className="cx-legend__item">Her çubuk bir saat. “Test et” çağrıları istatistiğe katılmaz.</span>
        </p>
      </Card>
      <Detail e={current} canProbe={canProbe} now={now} />
    </div>
  );
}

// --- bottom cards ----------------------------------------------------------------------------------------------

function SloSummary({ load, reload, modelDown }: { load: ReturnType<typeof useAdmin<SloDoc>>[0]; reload: () => void; modelDown: boolean }) {
  return (
    <Card as="section" className="ops-card cx-card" aria-labelledby="cx-slo-h">
      <h2 className="cx-card__title" id="cx-slo-h">
        Hizmet hedefleri
      </h2>
      {load.status === "loading" ? <Skeleton variant="row" label="Hizmet hedefleri yükleniyor" /> : null}
      {load.status === "error" ? <InlineError reason={load.text} onRetry={reload} /> : null}
      {load.status === "ready" ? (
        <ul className="cx-lines" aria-label="Hizmet hedefleri">
          {load.data.slos.map((s) => (
            <li key={s.name} data-status={s.status}>
              {sloLine(s, load.data.min_calls, modelDown)}
            </li>
          ))}
        </ul>
      ) : null}
    </Card>
  );
}

type CertEntry = { endpoint: string; status: "ok" | "warn" | "fail" | "unknown"; code: string; pinned: boolean; days_left?: number; not_after?: string; spki_sha256?: string };

function certText(c: CertEntry): string {
  const date = c.not_after ? `${fmtDate(c.not_after)} tarihinde ` : "";
  const days = c.days_left ?? 0;
  if (c.code === "valid") return `Geçerli; ${date}bitiyor (${fmtNumber(days)} gün kaldı).`;
  if (c.code.startsWith("expires_")) return `${date}bitiyor (${fmtNumber(Math.max(days, 0))} gün kaldı). Hastane BT'den yenilenmesini isteyin.`;
  if (c.code === "expired_pinned") return `Süresi doldu${c.not_after ? ` (${fmtDate(c.not_after)})` : ""}; sabitlenen anahtarla kullanılıyor. Hastane BT'den yenilenmesini isteyin.`;
  if (c.code === "expired") return `Süresi doldu${c.not_after ? ` (${fmtDate(c.not_after)})` : ""}; bağlantı kullanılmıyor. Hastane BT'den yenilenmesini isteyin.`;
  if (c.code === "pin_mismatch") return "Süresi doldu ve sunduğu anahtar sabitlenen değil; bağlantı kullanılmıyor. Hastane BT'den yenilenmesini isteyin.";
  return "Sertifika okunamadı (uç noktaya ulaşılamadı).";
}

function Certificates() {
  const [load, reload] = useAdmin<{ endpoints: CertEntry[] }>("/telemetry/certificates");
  return (
    <Card as="section" className="ops-card cx-card" aria-labelledby="cx-cert-h">
      <h2 className="cx-card__title" id="cx-cert-h">
        Sertifikalar
      </h2>
      {load.status === "loading" ? <Skeleton variant="row" label="Sertifikalar yükleniyor" /> : null}
      {load.status === "error" ? <InlineError reason={load.text} onRetry={reload} /> : null}
      {load.status === "ready" && !load.data.endpoints.length ? <p className="cx-muted">HTTPS adresli uç nokta yok.</p> : null}
      {load.status === "ready" && load.data.endpoints.length ? (
        <ul className="cx-lines" aria-label="Sertifikalar">
          {load.data.endpoints.map((c) => (
            <li key={c.endpoint} data-status={c.status}>
              <StatusChip group={c.status === "ok" ? "calisiyor" : c.status === "fail" ? "hata" : "kontrol"} label={c.pinned ? "Sabitlendi" : c.status === "ok" ? "Geçerli" : c.status === "unknown" ? "Okunamadı" : "Dikkat"} />{" "}
              <strong>{nameOf(c)}</strong>: {certText(c)}
              {c.status === "fail" && c.spki_sha256 ? (
                <>
                  {" "}
                  Sabitlemek için anahtar: <code>{c.spki_sha256}</code>
                </>
              ) : null}
            </li>
          ))}
        </ul>
      ) : null}
    </Card>
  );
}

function MediaCard() {
  const [load, reload] = useAdmin<MissingVideos>("/catalogue/media/missing");
  const lines = load.status === "ready" ? (load.data.lines ?? load.data.total) : 0;
  return (
    <Card as="section" className="ops-card cx-card" aria-labelledby="cx-media-h">
      <h2 className="cx-card__title" id="cx-media-h">
        Ses ve video
      </h2>
      {load.status === "loading" ? <Skeleton variant="row" label="Ses ve video yükleniyor" /> : null}
      {load.status === "error" ? <InlineError reason={load.text} onRetry={reload} /> : null}
      {load.status === "ready" && load.data.cloud_generation === "off" ? <p>{CLOUD_OFF_TR}</p> : null}
      {load.status === "ready" && load.data.cloud_generation !== "off" ? (
        <p>
          {lines ? `${fmtNumber(lines)} satırın sesi ya da videosu eksik; Sorular sayfasından tamamlanır.` : "Her satırın sesi ve videosu hazır."}{" "}
          {lines ? <a href="/sorular/">Sorular</a> : null}
        </p>
      ) : null}
    </Card>
  );
}

/** The clock as one small line: the measured offset and what to do, not a warning on top. */
function ClockLine({ skewS }: { skewS: number | null | undefined }) {
  if (skewS == null || Math.abs(skewS) <= 60) return null;
  const minutes = fmtNumber(Math.abs(skewS) / 60, { digits: 1 });
  return (
    <p className="cx-info" role="note">
      Sunucu saati bu bilgisayarınkinden yaklaşık {minutes} dk {skewS < 0 ? "geride" : "ileride"}; uygulama farkı ölçüp düzeltiyor; kod reddedilirse 30 sn bekleyip yeniden deneyin; kalıcı düzeltme hastane BT&apos;de.
    </p>
  );
}

// --- the page ---------------------------------------------------------------------------------------------------

export function ConnectionsScreen() {
  const session = useAdminSession();
  const canProbe = session.can(...SETTINGS_WRITERS);
  const [load, reload] = useAdmin<Telemetry>("/telemetry/endpoints");
  const [slo, reloadSlo] = useAdmin<SloDoc>("/telemetry/slo");
  const { tick, live } = useLiveTick();
  const [selected, setSelected] = useState<string | null>(null);
  const [log, setLog] = useState(false);
  const [opened] = useState(() => new Date());
  const refresh = useCallback(() => {
    reload();
    reloadSlo();
  }, [reload, reloadSlo]);
  useEffect(() => {
    if (tick) refresh();
  }, [tick, refresh]);
  const at = load.status === "ready" ? load.at : undefined;
  const now = at ?? opened;
  const rows = useMemo(() => (load.status === "ready" ? load.data.endpoints : []), [load]);
  const list = impacts(rows);
  const modelDown = rows.some((r) => r.endpoint === "model" && groupOf(r) === "hata");
  const open = (row: EndpointRow) => {
    setSelected(`${row.service}:${row.endpoint}`);
    document.getElementById("cx-detail")?.scrollIntoView?.({ block: "nearest" });
  };
  return (
    <>
      <PageHeader
        className="ops-header"
        module="ops"
        title="Bağlantılar"
        subtitle="hastaya etkisine göre"
        primaryAction={
          <div className="cx-head-tools">
            <span className="cx-muted" role="status">
              {at ? `Son güncelleme ${fmtTime(at)}` : "Yükleniyor"} · {live ? "her 30 sn yenilenir" : "otomatik yenileme duraklatıldı (sayfa kullanılmıyor)"}
            </span>
            <Button variant="secondary" size="sm" aria-expanded={log} onClick={() => setLog((x) => !x)}>
              Olay kaydı
            </Button>
            <Button variant="secondary" size="sm" onClick={refresh}>
              Şimdi yenile
            </Button>
          </div>
        }
      />
      <div className="onp-page cx-page">
        {log ? <IncidentLog onClose={() => setLog(false)} /> : null}
        {load.status === "loading" ? <Skeleton variant="card" label="Bağlantılar yükleniyor" /> : null}
        {load.status === "error" ? <InlineError reason={load.text} onRetry={reload} /> : null}
        {load.status === "ready" ? (
          <>
            <ImpactBanner list={list} ourSideOk={oursWork(rows)} onOpen={open} />
            {load.data.inference_reachable ? null : (
              <p className="cx-alert" role="alert">
                Konuşma ve model hizmetine ulaşılamadı; onun uç noktaları gösterilemiyor.
              </p>
            )}
            <CountCards rows={rows} />
            <EndpointsBoard rows={rows} selected={selected} onSelect={setSelected} canProbe={canProbe} now={now} />
          </>
        ) : null}
        <div className="cx-bottom">
          <SloSummary load={slo} reload={reloadSlo} modelDown={modelDown} />
          <Certificates />
          <MediaCard />
        </div>
        <ClockLine skewS={session.clockSkewS} />
        <BackfillCard />
        <PodHealthSection roles={session.roles} />
        <ModelEvalCard />
      </div>
    </>
  );
}

// --- visits completed without the model: the backfill (site N7) -------------------------------------------

type Backfill = { pending: number; skipped: number; done: number; last_round_at: string | null; last_outcome: string };
const BACKFILL_OUTCOME_TR: Record<string, string> = { ok: "model yanıt verdi", model_unavailable: "model hâlâ yanıt vermiyor", error: "bir görüşme yazılamadı", none: "bekleyen yoktu" };

/** Visits completed while the model did not answer: shown only when there is something to say. */
export function BackfillCard() {
  const [load, reload] = useAdmin<Backfill>("/telemetry/backfill");
  if (load.status !== "ready") return null;
  const b = load.data;
  if (!b.pending && !b.skipped && !b.done) return null;
  return (
    <Card as="section" className="ops-card cx-card" aria-labelledby="backfill-h">
      <div className="cx-card__head">
        <h2 className="cx-card__title" id="backfill-h">
          Model olmadan tamamlanan görüşmeler
        </h2>
        <Button variant="tertiary" size="sm" onClick={reload}>
          Yenile
        </Button>
      </div>
      <p role="status">
        {fmtNumber(b.pending)} bekliyor · {fmtNumber(b.done)} tamamlandı
        {b.skipped ? ` · ${fmtNumber(b.skipped)} atlandı (personel açtı ya da randevu saati geldi)` : ""}
      </p>
      <p className="cx-muted">
        Model yeniden yanıt verince not ve öykü bu görüşmeler için sırayla yazılır; hasta onayı yeni öyküye geçmez.
        {b.last_round_at ? ` Son deneme: ${fmtDateTime(b.last_round_at)} (${BACKFILL_OUTCOME_TR[b.last_outcome] ?? b.last_outcome}).` : ""}
      </p>
    </Card>
  );
}

// --- model evaluation (RB-40) --------------------------------------------------------------------------------

type EvalMetric = { metric: string; value: number | null; op: "min" | "max"; bound: number; passed: boolean };
type EvalRun = { lane: string; passed: boolean; ran_at: string; metrics: EvalMetric[]; telemetry: { cases?: number; errors?: number; latency_p95_ms?: number; duration_ms?: number } };
const LANE_TR: Record<string, string> = { extraction: "Bilgi çıkarma", interpret: "Cevap yorumlama", side_reply: "Yan soru cevabı", followup: "Ek soru" };
const two = (v: number | null | undefined) => (v == null ? "—" : fmtNumber(v, { digits: 2 }));

/** Read-only: the last `onvizitctl eval --lane` run of each model lane against `evals/thresholds.yaml`. */
export function ModelEvalCard() {
  const [load, reload] = useAdmin<{ lanes: string[]; runs: EvalRun[] }>("/eval-runs");
  return (
    <Card as="section" className="ops-card cx-card" aria-labelledby="model-eval-h">
      <div className="cx-card__head">
        <h2 className="cx-card__title" id="model-eval-h">
          Model değerlendirmesi
        </h2>
        <Button variant="tertiary" size="sm" onClick={reload}>
          Yenile
        </Button>
      </div>
      {load.status === "loading" ? <Skeleton variant="row" label="Değerlendirme yükleniyor" /> : null}
      {load.status === "error" ? <InlineError reason={load.text} onRetry={reload} /> : null}
      {load.status === "ready" && load.data.runs.length === 0 ? <p>
          Model erişilebilir olduğunda çalıştırılır (sunucuda <code>onvizitctl eval --lane all</code>).
        </p> : null}
      {load.status === "ready" && load.data.runs.length > 0 ? (
        <div className="cx-tablewrap">
          <table className="cx-table">
            <caption className="ops-visually-hidden">Model değerlendirmesi</caption>
            <thead>
              <tr>
                <th scope="col">Görev</th>
                <th scope="col">Sonuç</th>
                <th scope="col">Ölçüler (değer / eşik)</th>
                <th scope="col" className="cx-num">
                  Örnek / hata
                </th>
                <th scope="col">Çalıştırma</th>
              </tr>
            </thead>
            <tbody>
              {load.data.runs.map((r) => (
                <tr key={r.lane}>
                  <th scope="row">{LANE_TR[r.lane] ?? r.lane}</th>
                  <td>
                    <StatusChip group={r.passed ? "calisiyor" : "hata"} label={r.passed ? "Geçti" : "Eşik altında"} />
                  </td>
                  <td>
                    <ul className="cx-calls" aria-label={`${LANE_TR[r.lane] ?? r.lane}: ölçüler`}>
                      {r.metrics.map((m) => (
                        <li key={m.metric}>
                          {m.passed ? "✓" : "✗"} {m.metric}: {two(m.value)} ({m.op === "min" ? "≥" : "≤"} {two(m.bound)})
                        </li>
                      ))}
                    </ul>
                  </td>
                  <td className="cx-num">
                    {r.telemetry.cases == null ? "—" : fmtNumber(r.telemetry.cases)} / {r.telemetry.errors == null ? "—" : fmtNumber(r.telemetry.errors)}
                  </td>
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
