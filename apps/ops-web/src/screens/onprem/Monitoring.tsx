"use client";
/**
 * "Gösterge paneli": the pod's monitoring without a monitoring server. Every chart reads
 * `/admin/v1/metrics/series` (per-minute rollups the API writes itself: counts and durations only, kept 90
 * days). A time range (1 saat, 24 saat, 7 gün, 30 gün or a custom one) and an auto-refresh (off, 30 s, 1 min,
 * 5 min) apply to the whole page. Auto-refresh pauses after 5 minutes without a key, pointer or scroll, so an
 * unattended panel still signs out. Charts: one categorical order (lib/monitoring CHART_ROLES), a legend, a
 * tooltip and a table view each (ChartFrame).
 */
import { InlineError, PageHeader, SegmentedControl, Skeleton, type ColorRole } from "@onvizit/ui";
import { TimeSeries } from "@onvizit/ui/charts/TimeSeries";
import { fmtDateTime, fmtNumber } from "@onvizit/ui/format";
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Button, Card, Tabs } from "@/components/ui";
import { adminRequest, isAdminApiError } from "@/lib/adminApi";
import {
  COMPLETION_TR,
  dropOffRate,
  fromLocalInput,
  IDLE_PAUSE_MS,
  LANE_TR,
  QUEUE_TR,
  RANGE_PRESETS,
  rangeOf,
  REFRESH_MS,
  REFRESH_OPTIONS,
  rolesFor,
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
import { ENDPOINT_TR } from "./Connections";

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

function ChartCard({ id, title, meta, load, children, action }: { id: string; title: string; meta: string; load: Load; children: (doc: SeriesDoc) => ReactNode; action?: ReactNode }) {
  return (
    <Card as="section" className="glass-thick onp-chart" aria-labelledby={`${id}-h`}>
      <div className="onp-chart__head">
        <div>
          <h2 className="onp-group__title" id={`${id}-h`}>
            {title}
          </h2>
          <p className="ops-sub">{meta}</p>
        </div>
        {action}
      </div>
      {load.status === "loading" ? <Skeleton variant="card" label={`${title} yükleniyor`} /> : null}
      {load.status === "error" ? <InlineError reason={load.text} /> : null}
      {load.status === "ready" ? children(load.doc) : null}
    </Card>
  );
}

type Line = { key: string; label: string; points: SeriesDoc["series"][number]["points"] };

function Chart({ lines, aria, format, area = false, roles, empty, yMax }: { lines: Line[]; aria: string; format: (v: number) => string; area?: boolean; roles?: Record<string, ColorRole>; empty: { title: string; description: string }; yMax?: number }) {
  const r = roles ?? rolesFor(lines.map((l) => l.key));
  return (
    <TimeSeries
      ariaLabel={aria}
      series={lines.map((l) => ({ key: l.key, label: l.label, role: r[l.key], points: l.points }))}
      area={area}
      formatValue={format}
      height={220}
      empty={empty}
      yMax={yMax}
    />
  );
}

function Tile({ label, value, context }: { label: string; value: string; context: string }) {
  return (
    <li className="onp-tile">
      <span className="onp-tile__label">{label}</span>
      <span className="onp-tile__value">{value}</span>
      <span className="onp-tile__context">{context}</span>
    </li>
  );
}

const errorLabel = (key: string) => {
  const [kind, name = ""] = [key.slice(0, key.indexOf(":")), key.slice(key.indexOf(":") + 1)];
  if (kind === "lane") return `Görev: ${LANE_TR[name] ?? name}`;
  if (kind === "endpoint") return `Uç nokta: ${ENDPOINT_TR[name] ?? name}`;
  return `API: ${name}`;
};

type ErrorKind = "lane" | "endpoint" | "route";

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
  const [errorKind, setErrorKind] = useState<ErrorKind>("lane");

  const bump = useCallback(() => {
    setAt(new Date(now()));
    setTick((n) => n + 1);
  }, [now]);
  const { paused } = useAutoRefresh(REFRESH_MS[refresh], bump, now);
  const range = useMemo(() => rangeOf(preset, at, custom), [preset, at, custom]);
  const span = range.to.getTime() - range.from.getTime();
  const step = stepFor(span);
  const vStep = visitStep(span);

  const visits = useSeries("visits", range, vStep, tick);
  const completion = useSeries("completion", range, vStep, tick);
  const lanes = useSeries("lane_latency", range, step, tick);
  const answer = useSeries("answer_next", range, step, tick);
  const errors = useSeries("errors", range, step, tick);
  const red = useSeries("red", range, vStep, tick);
  const health = useSeries("endpoint_health", range, step, tick);
  const queue = useSeries("media_queue", range, step, tick);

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
  const redTotal = summary(red, "red");
  const drop = completion.status === "ready" ? dropOffRate(completion.doc) : null;
  const answerP95 = summary(answer, "all:p95");
  const dash = "—";

  return (
    <>
      <PageHeader className="ops-header" module="ops" meta="İzleme" title="Gösterge paneli" />
      <div className="onp-page onp-monitor">
        <p className="ops-lead">Ziyaretler, tamamlama, model ve cevap gecikmeleri, hata oranları, kırmızı sayısı, uç nokta sağlığı ve medya kuyruğu; dakikalık toplamlardan (yalnızca sayı ve süre, hasta bilgisi yok, 90 gün saklanır).</p>
        <div className="onp-monitor__bar" role="group" aria-label="Zaman aralığı ve yenileme">
          <div className="ops-range glass-pill">
            <SegmentedControl<RangePreset> label="Zaman aralığı" options={RANGE_PRESETS} value={preset} onChange={choosePreset} />
          </div>
          <label className="onp-monitor__refresh">
            <span>Otomatik yenile</span>
            <select className="ov-input" value={refresh} onChange={(e) => setRefresh(e.currentTarget.value as Refresh)}>
              {REFRESH_OPTIONS.map((o) => (
                <option key={o.value} value={o.value}>
                  {o.label}
                </option>
              ))}
            </select>
          </label>
          <Button variant="secondary" onClick={bump}>
            Yenile
          </Button>
          <p className="ops-sub onp-monitor__at" aria-live="polite">
            {fmtDateTime(range.from.toISOString())} – {fmtDateTime(range.to.toISOString())} · {stepText(step)}
            {paused ? " · Otomatik yenileme duraklatıldı (5 dakikadır işlem yok)" : ""}
          </p>
        </div>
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
                  // Read now: the event is gone by the time React runs the update.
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

        <ul className="onp-tiles" aria-label="Özet">
          <Tile label="Ziyaret" value={visitsTotal === null ? dash : fmtNumber(visitsTotal)} context="başlatılan önvizit" />
          <Tile label="Yarıda bırakma" value={drop === null ? dash : pct.format(drop)} context="biten ziyaretler içinde" />
          <Tile label="Kırmızı" value={redTotal === null ? dash : fmtNumber(redTotal)} context="klinik önem: kırmızı" />
          <Tile label="Cevap → sonraki soru" value={answerP95 === null ? dash : msText(answerP95)} context="p95" />
        </ul>

        <div className="onp-charts">
          <ChartCard id="m-visits" title="Ziyaretler" meta={`Başlatılan önvizit sayısı, ${stepText(vStep)}`} load={visits}>
            {(d) => (
              <Chart
                aria="Başlatılan önvizit sayısı"
                lines={d.series.map((s) => ({ key: s.key, label: "Ziyaret", points: s.points }))}
                roles={{ started: "indigo" }}
                area
                format={countText}
                empty={{ title: "Bu aralıkta ziyaret yok", description: "Hastalar önvizit başlattıkça burada sayılır." }}
              />
            )}
          </ChartCard>
          <ChartCard id="m-completion" title="Tamamlama ve yarıda bırakma" meta={`Biten ziyaretler, ${stepText(vStep)}`} load={completion}>
            {(d) => (
              <Chart
                aria="Tamamlanan ve yarıda bırakılan ziyaretler"
                lines={d.series.map((s) => ({ key: s.key, label: COMPLETION_TR[s.key] ?? s.key, points: s.points }))}
                format={countText}
                empty={{ title: "Bu aralıkta biten ziyaret yok", description: "Bir ziyaret bitince ya da yarıda kalınca burada sayılır." }}
              />
            )}
          </ChartCard>
          <ChartCard
            id="m-lanes"
            title="Model gecikmesi"
            meta={`Görev başına model çağrısı süresi, ${stat}, milisaniye`}
            load={lanes}
            action={<SegmentedControl<"p50" | "p95"> label="Yüzdelik" options={[{ value: "p50", label: "p50" }, { value: "p95", label: "p95" }]} value={stat} onChange={setStat} />}
          >
            {(d) => {
              const lines = d.series.filter((s) => s.stat === stat).map((s) => ({ key: s.series, label: LANE_TR[s.series] ?? s.series, points: s.points }));
              return <Chart aria={`Görev başına model gecikmesi, ${stat}`} lines={lines} format={msText} empty={{ title: "Bu aralıkta model çağrısı yok", description: "Model görevleri çalıştıkça süreleri burada çizilir." }} />;
            }}
          </ChartCard>
          <ChartCard id="m-answer" title="Cevap → sonraki soru" meta="Cevabın gelmesinden sonraki sorunun hazır olmasına, p50 ve p95, milisaniye" load={answer}>
            {(d) => (
              <Chart
                aria="Cevaptan sonraki soruya geçen süre, p50 ve p95"
                lines={d.series.map((s) => ({ key: s.stat, label: s.stat, points: s.points }))}
                format={msText}
                empty={{ title: "Bu aralıkta cevap yok", description: "Hastalar cevap verdikçe süre burada çizilir." }}
              />
            )}
          </ChartCard>
          <ChartCard
            id="m-errors"
            title="Hata oranları"
            meta="Görev, uç nokta ya da API yolu başına hatalı çağrıların oranı (en kötüler)"
            load={errors}
          >
            {(d) => {
              const kinds: { value: ErrorKind; label: string }[] = [
                { value: "lane", label: "Görevler" },
                { value: "endpoint", label: "Uç noktalar" },
                { value: "route", label: "API yolları" },
              ];
              const lines = d.series
                .filter((s) => s.key.startsWith(`${errorKind}:`))
                .slice(0, 5)
                .map((s) => ({ key: s.key, label: errorLabel(s.key), points: s.points }));
              return (
                <Tabs label="Hata oranı türü" items={kinds} value={errorKind} onChange={setErrorKind}>
                  <Chart aria="Hatalı çağrıların oranı" lines={lines} format={(v) => pct.format(v)} yMax={0.05} empty={{ title: "Bu aralıkta çağrı yok", description: "Çağrı olmadan oran hesaplanamaz." }} />
                </Tabs>
              );
            }}
          </ChartCard>
          <ChartCard id="m-red" title="Kırmızı" meta={`Klinik önemi kırmızı olan ziyaretler, ${stepText(vStep)}`} load={red}>
            {(d) => (
              <Chart
                aria="Klinik önemi kırmızı olan ziyaret sayısı"
                lines={d.series.map((s) => ({ key: s.key, label: "Kırmızı", points: s.points }))}
                roles={{ red: "red" }}
                format={countText}
                empty={{ title: "Bu aralıkta kırmızı yok", description: "Bir ziyarette kırmızı kural tuttuğunda burada sayılır." }}
              />
            )}
          </ChartCard>
          <ChartCard id="m-health" title="Uç nokta sağlığı" meta="Başarılı çağrıların oranı: model, STT, TTS, randevu hizmeti" load={health}>
            {(d) => (
              <Chart
                aria="Uç nokta başına başarılı çağrıların oranı"
                lines={d.series.map((s) => ({ key: s.key, label: ENDPOINT_TR[s.key] ?? s.key, points: s.points }))}
                format={(v) => pct.format(v)}
                yMax={1}
                empty={{ title: "Bu aralıkta çağrı yok", description: "Uç noktalar çağrıldıkça sağlıkları burada çizilir." }}
              />
            )}
          </ChartCard>
          <ChartCard id="m-queue" title="Medya üretim kuyruğu" meta="Sırada bekleyen ve üretilen ses/video işleri (dakikalık ortalama)" load={queue}>
            {(d) => (
              <Chart
                aria="Medya üretim kuyruğundaki işler"
                lines={d.series.map((s) => ({ key: s.key, label: QUEUE_TR[s.key] ?? s.key, points: s.points }))}
                format={countText}
                empty={{ title: "Bu aralıkta kuyruk ölçülmedi", description: "API çalıştıkça her dakika ölçülür." }}
              />
            )}
          </ChartCard>
        </div>
      </div>
    </>
  );
}
