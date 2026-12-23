"use client";
/**
 * "Gösterge paneli": the pod's monitoring without a monitoring server. Every figure reads
 * `/admin/v1/metrics/series` (per-minute rollups the API writes itself: counts and durations only, kept 90
 * days). A time range (1 sa, 24 sa, 7 gün, 30 gün or a custom one) and an auto-refresh (off, 30 s, 1 min,
 * 5 min) apply to the whole page. Auto-refresh pauses after 5 minutes without a key, pointer or scroll, so an
 * unattended panel still signs out.
 *
 * Owner decision 150: one strip of four figures, each with what it is compared to (the same series read
 * again for the period just before; nothing is compared when that read has nothing); one main chart (visits,
 * this period against the previous one) beside the endpoints (`/admin/v1/telemetry/endpoints`) and the latest
 * events (endpoint errors and red visits from those same reads); secondary data as ranked lists.
 */
import { InlineError, PageHeader, Skeleton } from "@onvizit/ui";
import { fmtNumber } from "@onvizit/ui/format";
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { NavIcon } from "@/components/NavIcon";
import { TrendChart, type TrendPoint } from "@/components/TrendChart";
import { Button, Card } from "@/components/ui";
import { Segments } from "@/components/ui/Segments";
import { adminRequest, isAdminApiError } from "@/lib/adminApi";
import {
  COMPARISON,
  COMPLETION_TR,
  countChange,
  dropOffRate,
  fromLocalInput,
  IDLE_PAUSE_MS,
  LANE_TR,
  lastNonZero,
  previousRange,
  QUEUE_TR,
  RANGE_PRESETS,
  rangeOf,
  REFRESH_MS,
  REFRESH_OPTIONS,
  seriesPath,
  stepFor,
  toLocalInput,
  validRange,
  visitStep,
  type RangePreset,
  type Refresh,
  type SeriesDoc,
  type TimeRange,
} from "@/lib/monitoring";
import { endpointName, useAdmin } from "./Connections";

type Load = { status: "loading" } | { status: "error"; text: string } | { status: "ready"; doc: SeriesDoc };

const pct = new Intl.NumberFormat("tr-TR", { style: "percent", maximumFractionDigits: 1 });
const msText = (v: number) => `${fmtNumber(Math.round(v))} ms`;
const countText = (v: number) => fmtNumber(Math.round(v * 10) / 10);

function stepText(step: number): string {
  if (step < 3600) return `${step / 60} dakikada bir`;
  if (step < 86400) return step === 3600 ? "saatte bir" : `${step / 3600} saatte bir`;
  return "günde bir";
}

/** One series read for the page's range; read again on every refresh tick. */
function useSeries(metric: string, range: TimeRange, step: number, tick: number): Load {
  const [load, setLoad] = useState<Load>({ status: "loading" });
  const path = seriesPath(metric, range, step);
  useEffect(() => {
    const ctrl = new AbortController();
    adminRequest<SeriesDoc>("GET", path, { signal: ctrl.signal })
      .then((doc) => setLoad({ status: "ready", doc }))
      .catch((e: unknown) => {
        if ((e as { name?: string }).name === "AbortError" || (isAdminApiError(e) && e.status === 401)) return;
        setLoad({ status: "error", text: isAdminApiError(e) ? (e.serverMessage ?? e.code) : "Okunamadı." });
      });
    return () => ctrl.abort();
  }, [path, tick]); // `tick` reads the same path again
  return load;
}

/** Ticks every `everyMs` while the person has used the page in the last {@link IDLE_PAUSE_MS}. */
function useAutoRefresh(everyMs: number | null, onTick: () => void, now: () => number = Date.now): { paused: boolean } {
  const lastInput = useRef(now());
  const [paused, setPaused] = useState(false);
  useEffect(() => {
    const mark = () => {
      lastInput.current = now();
      setPaused(false);
    };
    const events = ["pointerdown", "keydown", "wheel", "pointermove", "touchstart"] as const;
    for (const e of events) window.addEventListener(e, mark, { passive: true });
    return () => {
      for (const e of events) window.removeEventListener(e, mark);
    };
  }, [now]);
  useEffect(() => {
    if (everyMs === null) return;
    const id = window.setInterval(() => {
      if (now() - lastInput.current > IDLE_PAUSE_MS) {
        setPaused(true);
        return;
      }
      onTick();
    }, everyMs);
    return () => window.clearInterval(id);
  }, [everyMs, onTick, now]);
  return { paused: everyMs !== null && paused };
}

type Line = { key: string; label: string; points: SeriesDoc["series"][number]["points"] };

const dayHour = new Intl.DateTimeFormat("tr-TR", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "Europe/Istanbul" });
const hourOnly = new Intl.DateTimeFormat("tr-TR", { hour: "2-digit", minute: "2-digit", timeZone: "Europe/Istanbul" });
const dayOnly = new Intl.DateTimeFormat("tr-TR", { day: "numeric", month: "short", timeZone: "Europe/Istanbul" });
const toPoints = (pts: Line["points"]): TrendPoint[] => pts.map((p) => ({ t: Date.parse(p.t), v: p.value }));
/** The previous period on the current times, bucket by bucket. */
const aligned = (cur: TrendPoint[], prev: Line["points"] | undefined): TrendPoint[] | null => (prev ? cur.map((c, i) => ({ t: c.t, v: prev[i]?.value ?? null })) : null);

/** A card with a title, a one-line meta and tools at the end; its body follows the load. */
function Block({ id, title, meta, tools, load, children, className }: { id: string; title: string; meta?: string; tools?: ReactNode; load: Load | null; children: (doc: SeriesDoc) => ReactNode; className?: string }) {
  return (
    <Card as="section" className={["onp-block", className].filter(Boolean).join(" ")} aria-labelledby={`${id}-h`}>
      <div className="ops-cardhead">
        <h2 className="ops-cardhead__title" id={`${id}-h`}>
          {title}
        </h2>
        {meta ? <span className="ops-cardhead__meta">{meta}</span> : null}
        {tools ? <div className="ops-cardhead__end">{tools}</div> : null}
      </div>
      {load?.status === "loading" ? <Skeleton variant="row" label={`${title} yükleniyor`} /> : null}
      {load?.status === "error" ? <InlineError reason={load.text} /> : null}
      {load?.status === "ready" ? children(load.doc) : null}
    </Card>
  );
}

type Ranked = { key: string; label: string; value: number; text: string; tone?: "lead" | "bad" };
/** A ranked list with thin bars (owner decision 150: secondary data as lists, not a second chart). */
function RankedList({ label, items, max, empty }: { label: string; items: ReadonlyArray<Ranked>; max?: number; empty: string }) {
  if (!items.length) return <p className="ops-sub onp-block__empty">{empty}</p>;
  const top = max ?? Math.max(...items.map((i) => i.value), 1e-9);
  return (
    <ul className="onp-ranked" aria-label={label}>
      {items.map((i) => (
        <li key={i.key}>
          <span className="onp-ranked__name">{i.label}</span>
          <span className="onp-bar" aria-hidden="true">
            <i data-tone={i.tone} style={{ width: `${Math.max(2, Math.min(100, (i.value / top) * 100))}%` }} />
          </span>
          <span className={i.tone === "bad" ? "ops-num onp-bad" : "ops-num"}>{i.text}</span>
        </li>
      ))}
    </ul>
  );
}

const errorLabel = (key: string) => {
  const [kind, name = ""] = [key.slice(0, key.indexOf(":")), key.slice(key.indexOf(":") + 1)];
  if (kind === "lane") return `Görev: ${LANE_TR[name] ?? name}`;
  if (kind === "endpoint") return endpointName(name);
  return name;
};

type EndpointRow = { service: string; endpoint: string; state: "up" | "down" | "unknown"; p95_ms: number | null; last_error_at: string | null; last_error_code: string | null };
type Event = { at: number; text: ReactNode; key: string };

export function MonitoringScreen({ now = () => Date.now() }: { now?: () => number }) {
  const [preset, setPreset] = useState<RangePreset>("24h");
  const [custom, setCustom] = useState<TimeRange | null>(null);
  const [draft, setDraft] = useState<{ from: string; to: string }>(() => {
    const t = new Date(now());
    return { from: toLocalInput(new Date(t.getTime() - 24 * 3600_000)), to: toLocalInput(t) };
  });
  const [customError, setCustomError] = useState(false);
  const [refresh, setRefresh] = useState<Refresh>("off");
  const [tick, setTick] = useState(0);
  const [at, setAt] = useState(() => new Date(now()));
  const [stat, setStat] = useState<"p50" | "p95">("p95");
  const [view, setView] = useState<Record<string, "chart" | "table">>({});
  const viewOf = (k: string) => view[k] ?? "chart";
  const flip = (k: string) => setView((v) => ({ ...v, [k]: viewOf(k) === "chart" ? "table" : "chart" }));

  const bump = useCallback(() => {
    setAt(new Date(now()));
    setTick((n) => n + 1);
  }, [now]);
  const { paused } = useAutoRefresh(REFRESH_MS[refresh], bump, now);
  const range = useMemo(() => rangeOf(preset, at, custom), [preset, at, custom]);
  const before = useMemo(() => previousRange(range), [range]);
  const span = range.to.getTime() - range.from.getTime();
  const step = stepFor(span);
  const vStep = visitStep(span);
  const cmp = COMPARISON[preset];

  const visits = useSeries("visits", range, vStep, tick);
  const completion = useSeries("completion", range, vStep, tick);
  const lanes = useSeries("lane_latency", range, step, tick);
  const answer = useSeries("answer_next", range, step, tick);
  const errors = useSeries("errors", range, step, tick);
  const red = useSeries("red", range, vStep, tick);
  // Issue 396 (#353): the booth's hearing prompts, per hour (or coarser over a long range).
  const hStep = Math.max(3600, vStep);
  const hearing = useSeries("hearing", range, hStep, tick);
  const health = useSeries("endpoint_health", range, step, tick);
  const queue = useSeries("media_queue", range, step, tick);
  // The previous period, for the comparisons and the dashed line: the same series, read again.
  const visitsBefore = useSeries("visits", before, vStep, tick);
  const completionBefore = useSeries("completion", before, vStep, tick);
  const answerBefore = useSeries("answer_next", before, step, tick);
  const [telemetry, readTelemetry] = useAdmin<{ endpoints: EndpointRow[] }>("/telemetry/endpoints");
  const firstTick = useRef(tick);
  useEffect(() => {
    if (tick !== firstTick.current) readTelemetry();
  }, [tick, readTelemetry]);

  const choosePreset = (p: RangePreset) => {
    setPreset(p);
    if (p !== "custom") {
      setCustom(null);
      bump();
    }
  };
  const applyCustom = () => {
    const r = { from: fromLocalInput(draft.from), to: fromLocalInput(draft.to) };
    const next = r.from && r.to ? { from: r.from, to: r.to } : null;
    if (!validRange(next)) {
      setCustomError(true);
      return;
    }
    setCustomError(false);
    setCustom(next);
    bump();
  };

  const summary = (load: Load, key: string) => (load.status === "ready" ? (load.doc.series.find((s) => s.key === key)?.summary ?? null) : null);
  const visitsTotal = summary(visits, "started");
  const visitsPrev = summary(visitsBefore, "started");
  const redTotal = summary(red, "red");
  const drop = completion.status === "ready" ? dropOffRate(completion.doc) : null;
  const dropPrev = completionBefore.status === "ready" ? dropOffRate(completionBefore.doc) : null;
  const answerP95 = summary(answer, "all:p95");
  const answerPrev = summary(answerBefore, "all:p95");
  const dash = "—";
  const windowText = `son ${RANGE_PRESETS.find((r) => r.value === preset)?.label ?? ""}`;
  const redPoints = red.status === "ready" ? (red.doc.series.find((s) => s.key === "red")?.points ?? []) : [];
  const lastRed = lastNonZero(redPoints);
  const timeText = (t: number) => (span > 26 * 3600_000 ? dayHour.format(t) : hourOnly.format(t));
  const bucketText = (stepS: number) => (t: number) => (stepS >= 86400 ? dayOnly.format(t) : `${timeText(t)}–${hourOnly.format(t + stepS * 1000)}`);
  // An event of another day says which day.
  const eventTime = (t: number) => (dayOnly.format(t) === dayOnly.format(range.to) ? hourOnly.format(t) : dayHour.format(t));
  const tickText = (t: number) => (span > 26 * 3600_000 ? dayOnly.format(t) : hourOnly.format(t));

  const visitsCur = visits.status === "ready" ? toPoints(visits.doc.series.find((s) => s.key === "started")?.points ?? []) : [];
  const visitsPrevPts = aligned(visitsCur, visitsBefore.status === "ready" ? visitsBefore.doc.series.find((s) => s.key === "started")?.points : undefined);

  const endpoints = telemetry.status === "ready" ? telemetry.data.endpoints : [];
  const events: Event[] = [
    ...endpoints
      .filter((e) => e.last_error_at && Date.parse(e.last_error_at) >= range.from.getTime())
      .map((e) => ({
        key: `e-${e.service}-${e.endpoint}`,
        at: Date.parse(e.last_error_at!),
        text: (
          <>
            <span className="ops-st ops-st--bad">{endpointName(e.endpoint)}</span> {e.last_error_code ?? "hata"} döndü
          </>
        ),
      })),
    ...redPoints
      .filter((p) => (p.value ?? 0) > 0)
      .map((p) => ({
        key: `r-${p.t}`,
        at: Date.parse(p.t),
        text: (
          <>
            <span className="ops-redsq" aria-hidden="true" /> {fmtNumber(p.value ?? 0)} kırmızı işaretli ziyaret
          </>
        ),
      })),
  ]
    .sort((a, b) => b.at - a.at)
    .slice(0, 5);

  return (
    <>
      <PageHeader
        className="ops-header"
        module="ops"
        title="Gösterge paneli"
        subtitle={
          <span className="onp-monitor__at" aria-live="polite">
            {dayHour.format(range.from)} – {dayHour.format(range.to)} · {stepText(step)}, dakikalık toplamlar, hasta bilgisi yok
            {paused ? " · otomatik yenileme duraklatıldı (5 dakikadır işlem yok)" : ""}
          </span>
        }
        primaryAction={
          <div className="onp-monitor__bar" role="group" aria-label="Zaman aralığı ve yenileme">
            <Segments<RangePreset> label="Zaman aralığı" options={RANGE_PRESETS} value={preset} onChange={choosePreset} />
            <select className="ov-input onp-monitor__refresh" aria-label="Otomatik yenile" value={refresh} onChange={(e) => setRefresh(e.currentTarget.value as Refresh)}>
              {REFRESH_OPTIONS.map((o) => (
                <option key={o.value} value={o.value}>
                  Yenileme: {o.label.toLocaleLowerCase("tr")}
                </option>
              ))}
            </select>
            <button type="button" className="ops-btn ops-btn--secondary ops-iconbtn" aria-label="Yenile" title="Yenile" onClick={bump}>
              <NavIcon id="yenile" size={14} />
            </button>
          </div>
        }
      />
      <div className="onp-page onp-page--wide onp-monitor">
        {preset === "custom" ? (
          <form
            className="onp-monitor__custom"
            onSubmit={(e) => {
              e.preventDefault();
              applyCustom();
            }}
            aria-label="Özel aralık"
          >
            <label>
              <span>Başlangıç</span>
              <input className="ov-input" type="datetime-local" value={draft.from} onChange={(e) => {
                  const from = e.currentTarget.value;
                  setDraft((d) => ({ ...d, from }));
                }} aria-invalid={customError || undefined} />
            </label>
            <label>
              <span>Bitiş</span>
              <input className="ov-input" type="datetime-local" value={draft.to} onChange={(e) => {
                  const to = e.currentTarget.value;
                  setDraft((d) => ({ ...d, to }));
                }} aria-invalid={customError || undefined} />
            </label>
            <Button type="submit" variant="primary">
              Uygula
            </Button>
            {customError ? (
              <p className="onp-alert" role="alert">
                Başlangıç bitişten önce olmalı; aralık en çok 366 gün.
              </p>
            ) : null}
          </form>
        ) : null}

        <ul className="ops-card ops-stat-strip" aria-label="Özet">
          <li className="ops-stat">
            <span className="ops-stat__l">Ziyaret</span>
            <span className="ops-stat__v">{visitsTotal === null ? dash : fmtNumber(visitsTotal)}</span>
            <span className="ops-stat__d">{visitsTotal !== null && visitsPrev !== null ? countChange(visitsTotal, visitsPrev, cmp, (n) => fmtNumber(n)) : windowText}</span>
          </li>
          <li className="ops-stat">
            <span className="ops-stat__l">Yarıda bırakma</span>
            <span className="ops-stat__v">{drop === null ? dash : pct.format(drop)}</span>
            <span className="ops-stat__d">{dropPrev !== null ? `${cmp.name} ${pct.format(dropPrev)}` : "biten ziyaretler içinde"}</span>
          </li>
          <li className="ops-stat">
            <span className="ops-stat__l">Kırmızı</span>
            <span className="ops-stat__v">
              {redTotal ? <span className="ops-redsq" aria-hidden="true" /> : null}
              {redTotal === null ? dash : fmtNumber(redTotal)}
            </span>
            <span className="ops-stat__d">{red.status !== "ready" ? windowText : lastRed ? `son ${timeText(Date.parse(lastRed.t))}` : "bu aralıkta yok"}</span>
          </li>
          <li className="ops-stat">
            <span className="ops-stat__l">Cevaptan sonraki soruya, p95</span>
            <span className="ops-stat__v">
              {answerP95 === null ? dash : fmtNumber(Math.round(answerP95))}
              {answerP95 === null ? null : <small> ms</small>}
            </span>
            <span className="ops-stat__d">{answerPrev !== null ? `${cmp.name} ${fmtNumber(Math.round(answerPrev))} ms` : windowText}</span>
          </li>
        </ul>

        <div className="onp-main-grid">
          <Block
            id="m-visits"
            title="Ziyaretler"
            meta={`başlatılan önvizit, ${stepText(vStep)}`}
            load={visits}
            className="onp-chartcard"
            tools={
              <>
                <span className="onp-legend">
                  <i className="ops-key" /> {cmp.current}
                </span>
                {visitsPrevPts ? (
                  <span className="onp-legend">
                    <i className="ops-key ops-key--prev" /> {cmp.previous}
                  </span>
                ) : null}
                <button type="button" className="ops-linkbtn" onClick={() => flip("visits")}>
                  {viewOf("visits") === "chart" ? "Tablo" : "Grafik"}
                </button>
              </>
            }
          >
            {() => (
              <TrendChart
                ariaLabel="Başlatılan önvizit sayısı"
                current={{ label: cmp.current, points: visitsCur }}
                previous={visitsPrevPts ? { label: cmp.previous, points: visitsPrevPts } : null}
                format={countText}
                timeText={bucketText(vStep)}
                tickText={tickText}
                view={viewOf("visits")}
                height="fill"
                empty={<EmptyNote title="Bu aralıkta ziyaret yok" text="Hastalar önvizit başlattıkça burada sayılır." />}
              />
            )}
          </Block>

          <Card as="section" className="onp-block onp-side" aria-labelledby="m-ep-h">
            <div className="ops-cardhead">
              <h2 className="ops-cardhead__title" id="m-ep-h">
                Uç noktalar
              </h2>
              <span className="ops-cardhead__meta">p95, son 1 sa</span>
              <div className="ops-cardhead__end">
                <a className="ops-linkbtn" href="/baglantilar/">
                  Bağlantılar
                </a>
              </div>
            </div>
            {telemetry.status === "loading" ? <Skeleton variant="row" label="Uç noktalar yükleniyor" /> : null}
            {telemetry.status === "error" ? <InlineError reason={telemetry.text} /> : null}
            {telemetry.status === "ready" ? (
              <ul className="onp-eplist" aria-label="Uç noktalar, p95">
                {endpoints.map((e) => (
                  <li key={`${e.service}:${e.endpoint}`}>
                    <span className={e.state === "down" ? "ops-st ops-st--bad" : e.state === "unknown" ? "ops-st ops-st--off" : "ops-st"}>
                      {endpointName(e.endpoint)}
                      {e.state !== "up" ? <span className="ov-sr-only"> ({e.state === "down" ? "Hata" : "Çağrı yok"})</span> : null}
                    </span>
                    <span className="ops-num">{e.p95_ms === null ? "—" : `${fmtNumber(e.p95_ms)} ms`}</span>
                  </li>
                ))}
              </ul>
            ) : null}
            <div className="ops-cardhead onp-side__sec">
              <h2 className="ops-cardhead__title">Son olaylar</h2>
            </div>
            {events.length ? (
              <ol className="onp-events" aria-label="Son olaylar">
                {events.map((e) => (
                  <li key={e.key}>
                    <time className="ops-mono ops-muted" dateTime={new Date(e.at).toISOString()}>
                      {eventTime(e.at)}
                    </time>
                    <span>{e.text}</span>
                  </li>
                ))}
              </ol>
            ) : (
              <p className="ops-sub onp-block__empty">Bu aralıkta olay yok.</p>
            )}
          </Card>
        </div>

        <div className="onp-blocks">
          <Block
            id="m-lanes"
            title="Model gecikmesi"
            meta={`${stat}, görev başına`}
            load={lanes}
            tools={<Segments<"p50" | "p95"> label="Yüzdelik" options={[{ value: "p50", label: "p50" }, { value: "p95", label: "p95" }]} value={stat} onChange={setStat} />}
          >
            {(d) => {
              const items = d.series
                .filter((s) => s.stat === stat && s.summary !== null)
                .sort((a, b) => (b.summary ?? 0) - (a.summary ?? 0))
                .map((s, i) => ({ key: s.series, label: LANE_TR[s.series] ?? s.series, value: s.summary ?? 0, text: msText(s.summary ?? 0), tone: i === 0 ? ("lead" as const) : undefined }));
              return (
                <figure className="onp-figure" aria-label={`Görev başına model gecikmesi, ${stat}`}>
                  <RankedList label={`Görevler, ${stat}`} items={items} empty="Bu aralıkta model çağrısı yok." />
                </figure>
              );
            }}
          </Block>
          <Block id="m-errors" title="Hata oranları" meta="en kötü 5, aralık ortalaması" load={errors}>
            {(d) => {
              const items = d.series
                .filter((s) => s.summary !== null)
                .sort((a, b) => (b.summary ?? 0) - (a.summary ?? 0))
                .slice(0, 5)
                .map((s) => ({ key: s.key, label: errorLabel(s.key), value: s.summary ?? 0, text: pct.format(s.summary ?? 0), tone: (s.summary ?? 0) > 0.02 ? ("bad" as const) : undefined }));
              return <RankedList label="Hata oranları, en kötüden" items={items} empty="Bu aralıkta çağrı yok; oran hesaplanamaz." />;
            }}
          </Block>
          <Block id="m-completion" title="Tamamlama" meta={(() => {
              const done = completion.status === "ready" ? (summary(completion, "completed") ?? 0) + (summary(completion, "dropped") ?? 0) : null;
              return done === null ? undefined : `biten ${fmtNumber(done)} ziyaret`;
            })()} load={completion}>
            {(d) => {
              const get = (k: string) => d.series.find((s) => s.key === k)?.summary ?? 0;
              const done = get("completed");
              const dropped = get("dropped");
              const all = done + dropped;
              if (!all) return <p className="ops-sub onp-block__empty">Bu aralıkta biten ziyaret yok.</p>;
              return (
                <>
                  <div className="onp-split-bar" role="img" aria-label={`Tamamlanan ${fmtNumber(done)}, yarıda bırakılan ${fmtNumber(dropped)}`}>
                    <i style={{ flexGrow: done }} />
                    <i className="is-b" style={{ flexGrow: dropped }} />
                  </div>
                  <ul className="onp-ranked onp-ranked--plain" aria-label="Tamamlama">
                    <li>
                      <span className="onp-ranked__name">
                        <i className="ops-key" /> {COMPLETION_TR.completed}
                      </span>
                      <span className="ops-num">{fmtNumber(done)}</span>
                    </li>
                    <li>
                      <span className="onp-ranked__name">
                        <i className="ops-key ops-key--prev" /> {COMPLETION_TR.dropped}
                      </span>
                      <span className="ops-num">{fmtNumber(dropped)}</span>
                    </li>
                  </ul>
                </>
              );
            }}
          </Block>
        </div>

        <div className="onp-blocks onp-blocks--4">
          <Block
            id="m-answer"
            title="Cevaptan sonraki soruya"
            meta="p95 ve p50"
            load={answer}
            tools={
              <button type="button" className="ops-linkbtn" onClick={() => flip("answer")}>
                {viewOf("answer") === "chart" ? "Tablo" : "Grafik"}
              </button>
            }
          >
            {(d) => {
              const p95 = toPoints(d.series.find((s) => s.stat === "p95")?.points ?? []);
              const p50 = aligned(p95, d.series.find((s) => s.stat === "p50")?.points);
              return (
                <TrendChart
                  ariaLabel="Cevaptan sonraki soruya geçen süre, p95 ve p50"
                  current={{ label: "p95", points: p95 }}
                  previous={p50 ? { label: "p50", points: p50 } : null}
                  format={msText}
                  timeText={bucketText(step)}
                  tickText={tickText}
                  view={viewOf("answer")}
                  height={168}
                  fill={false}
                  empty={<EmptyNote title="Bu aralıkta cevap yok" text="Hastalar cevap verdikçe süre burada çizilir." />}
                />
              );
            }}
          </Block>
          <Block id="m-red" title="Kırmızı" meta={`klinik önemi kırmızı, ${stepText(vStep)}`} load={red}>
            {(d) => {
              const pts = d.series.find((s) => s.key === "red")?.points ?? [];
              const max = Math.max(1, ...pts.map((p) => p.value ?? 0));
              const total = pts.reduce((a, p) => a + (p.value ?? 0), 0);
              return (
                <div className="onp-minibars onp-minibars--red" role="img" aria-label={`Kırmızı işaretli ziyaretler: ${fmtNumber(total)}${lastRed ? `, son ${timeText(Date.parse(lastRed.t))}` : ""}`}>
                  {pts.map((p) => (
                    <i key={p.t} data-error={(p.value ?? 0) > 0 || undefined} style={{ height: `${(p.value ?? 0) > 0 ? Math.max(12, ((p.value ?? 0) / max) * 100) : 4}%` }} />
                  ))}
                </div>
              );
            }}
          </Block>
          <Block id="m-hearing" title="Duyma uyarıları" meta={`kioskun gösterdiği yaklaşın, uzaklaşın, gürültü ve anlaşılmadı uyarıları, ${stepText(hStep)}`} load={hearing}>
            {(d) => {
              const kinds = HEARING_KINDS.map((k) => ({ k, pts: d.series.find((s) => s.series === k)?.points ?? [] }));
              const times = kinds[0]?.pts.map((p) => p.t) ?? [];
              const perHour = times.map((t, i) => ({ t, n: kinds.reduce((a, x) => a + (x.pts[i]?.value ?? 0), 0) }));
              const max = Math.max(1, ...perHour.map((p) => p.n));
              const total = perHour.reduce((a, p) => a + p.n, 0);
              const byKind = kinds.map(({ k, pts }) => ({ key: k, label: HEARING_TR[k] ?? k, value: pts.reduce((a, p) => a + (p.value ?? 0), 0) }));
              const kiosks = new Map<string, number>();
              for (const s of d.series) {
                const [, kiosk] = s.series.split("|");
                if (kiosk) kiosks.set(kiosk, (kiosks.get(kiosk) ?? 0) + (s.summary ?? 0));
              }
              const byKiosk = [...kiosks].sort((a, b) => b[1] - a[1]).map(([k, n]) => ({ key: k, label: `Kiosk ${k}`, value: n, text: fmtNumber(n) }));
              return (
                <>
                  <div className="onp-minibars" role="img" aria-label={`Duyma uyarıları: ${fmtNumber(total)}, ${byKind.map((x) => `${x.label} ${fmtNumber(x.value)}`).join(", ")}`}>
                    {perHour.map((p) => (
                      <i key={p.t} style={{ height: `${p.n > 0 ? Math.max(12, (p.n / max) * 100) : 4}%` }} title={`${bucketText(hStep)(Date.parse(p.t))}: ${fmtNumber(p.n)}`} />
                    ))}
                  </div>
                  <RankedList label="Duyma uyarıları, türe göre" items={byKind.map((x) => ({ ...x, text: fmtNumber(x.value) }))} max={Math.max(1, ...byKind.map((x) => x.value))} empty="Bu aralıkta duyma uyarısı yok." />
                  {byKiosk.length ? <RankedList label="Duyma uyarıları, kioska göre" items={byKiosk} max={Math.max(1, ...byKiosk.map((x) => x.value))} empty="" /> : null}
                </>
              );
            }}
          </Block>
          <Block id="m-health" title="Uç nokta sağlığı" meta="başarılı çağrı oranı, en kötüden" load={health}>
            {(d) => {
              const items = d.series
                .filter((s) => s.summary !== null)
                .sort((a, b) => (a.summary ?? 0) - (b.summary ?? 0))
                .map((s) => ({ key: s.key, label: endpointName(s.key), value: s.summary ?? 0, text: pct.format(s.summary ?? 0), tone: (s.summary ?? 1) < 0.95 ? ("bad" as const) : undefined }));
              return <RankedList label="Uç nokta sağlığı" items={items} max={1} empty="Bu aralıkta çağrı yok." />;
            }}
          </Block>
          <Block id="m-queue" title="Medya üretim kuyruğu" meta="son ölçüm" load={queue}>
            {(d) => {
              const latest = (k: string) => {
                const pts = d.series.find((s) => s.key === k)?.points ?? [];
                for (let i = pts.length - 1; i >= 0; i--) if (pts[i]!.value !== null) return pts[i]!.value!;
                return null;
              };
              const items = ["queued", "running"].map((k) => ({ key: k, label: QUEUE_TR[k] ?? k, value: latest(k) ?? 0, text: latest(k) === null ? "—" : fmtNumber(Math.round(latest(k)!)) }));
              return <RankedList label="Medya üretim kuyruğu" items={items} max={Math.max(1, ...items.map((i) => i.value))} empty="Kuyruk ölçülmedi." />;
            }}
          </Block>
        </div>
      </div>
    </>
  );
}

/** #353: the hearing prompts the booth shows (series of the rollup metric `hearing`). */
const HEARING_KINDS = ["far", "close", "noisy", "unclear"] as const;
const HEARING_TR: Record<string, string> = { far: "Yaklaşın", close: "Biraz uzaklaşın", noisy: "Ortam gürültülü", unclear: "Anlaşılmadı" };

function EmptyNote({ title, text }: { title: string; text: string }) {
  return (
    <div className="onp-emptynote">
      <p className="ops-cardhead__title">{title}</p>
      <p className="ops-sub">{text}</p>
    </div>
  );
}
