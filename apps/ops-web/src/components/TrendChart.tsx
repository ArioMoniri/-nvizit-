"use client";
/**
 * The panel's main chart (owner decision 150): one series in the accent with a faint fill, the previous period as
 * a dashed neutral line, axis labels in HTML (mono, muted, 11 px, so they never scale with the drawing), a glass
 * tooltip, and a table view with the same numbers. The plot takes focus: arrow keys move along the times, Home
 * and End go to the ends, Escape leaves; what the tooltip shows is also read out.
 */
import { useEffect, useId, useMemo, useRef, useState, type KeyboardEvent, type PointerEvent, type ReactNode, type RefObject } from "react";
import { Glass } from "@/components/ui";

export type TrendPoint = { t: number; v: number | null };
export type TrendLine = { label: string; points: ReadonlyArray<TrendPoint> };

type Props = {
  ariaLabel: string;
  current: TrendLine;
  /** The previous period, already moved onto the current times. */
  previous?: TrendLine | null;
  format: (v: number) => string;
  /** The tooltip's and the table's time ("20:00–21:00"). */
  timeText: (t: number) => string;
  /** An axis label ("21:00", "22 Ara"). */
  tickText: (t: number) => string;
  view: "chart" | "table";
  /** Pixels, or "fill": the height of its box (at least 296 px; the main chart beside a taller list). */
  height?: number | "fill";
  tone?: "accent" | "bad";
  fill?: boolean;
  empty?: ReactNode;
};

const PAD = { top: 10, right: 44, bottom: 26, left: 0 };

/** Nice ticks from 0 to at least `max`: 1, 2, 2.5 or 5 times a power of ten. */
export function niceTicks(max: number, count = 3): number[] {
  if (!(max > 0)) return [0, 1];
  const raw = max / count;
  const pow = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * pow).find((s) => s >= raw) ?? raw;
  const top = Math.ceil(max / step) * step;
  const out: number[] = [];
  for (let v = 0; v <= top + step / 2; v += step) out.push(Math.round(v * 1e6) / 1e6);
  return out;
}

/** A monotone cubic path through the points (no overshoot), broken where a value is missing. */
export function monotonePath(pts: ReadonlyArray<{ x: number; y: number | null }>): string {
  const runs: Array<Array<{ x: number; y: number }>> = [];
  let run: Array<{ x: number; y: number }> = [];
  for (const p of pts) {
    if (p.y === null) {
      if (run.length) runs.push(run);
      run = [];
    } else run.push({ x: p.x, y: p.y });
  }
  if (run.length) runs.push(run);
  return runs
    .map((r) => {
      if (r.length === 1) return `M${r[0]!.x},${r[0]!.y}h0.01`;
      const n = r.length;
      const d: number[] = [];
      const m: number[] = [];
      for (let i = 0; i < n - 1; i++) d.push((r[i + 1]!.y - r[i]!.y) / (r[i + 1]!.x - r[i]!.x || 1));
      m.push(d[0]!);
      for (let i = 1; i < n - 1; i++) m.push(d[i - 1]! * d[i]! <= 0 ? 0 : (d[i - 1]! + d[i]!) / 2);
      m.push(d[n - 2]!);
      for (let i = 0; i < n - 1; i++) {
        if (d[i] === 0) {
          m[i] = 0;
          m[i + 1] = 0;
          continue;
        }
        const a = m[i]! / d[i]!;
        const b = m[i + 1]! / d[i]!;
        const h = a * a + b * b;
        if (h > 9) {
          const k = 3 / Math.sqrt(h);
          m[i] = k * a * d[i]!;
          m[i + 1] = k * b * d[i]!;
        }
      }
      let path = `M${r[0]!.x},${r[0]!.y}`;
      for (let i = 0; i < n - 1; i++) {
        const p0 = r[i]!;
        const p1 = r[i + 1]!;
        const dx = (p1.x - p0.x) / 3;
        path += `C${p0.x + dx},${p0.y + m[i]! * dx},${p1.x - dx},${p1.y - m[i + 1]! * dx},${p1.x},${p1.y}`;
      }
      return path;
    })
    .join("");
}

function useSize<T extends HTMLElement>(): [RefObject<T | null>, number, number] {
  const ref = useRef<T>(null);
  const [size, setSize] = useState({ w: 640, h: 296 });
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const read = () => setSize({ w: Math.max(120, el.clientWidth), h: el.clientHeight });
    read();
    if (typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(read);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return [ref, size.w, size.h];
}

export function TrendChart({ ariaLabel, current, previous, format, timeText, tickText, view, height: wanted = 296, tone = "accent", fill = true, empty }: Props) {
  const [ref, width, measured] = useSize<HTMLDivElement>();
  const height = wanted === "fill" ? Math.max(296, measured) : wanted;
  const [hover, setHover] = useState<number | null>(null);
  const [keyed, setKeyed] = useState(false);
  const live = useId();
  const pts = current.points;
  const prev = useMemo(() => previous?.points ?? [], [previous]);
  const hasData = pts.some((p) => p.v !== null) || prev.some((p) => p.v !== null);

  const geo = useMemo(() => {
    const iw = Math.max(40, width - PAD.left - PAD.right);
    const ih = Math.max(40, height - PAD.top - PAD.bottom);
    const n = Math.max(1, pts.length - 1);
    const max = Math.max(0, ...pts.map((p) => p.v ?? 0), ...prev.map((p) => p.v ?? 0));
    const ticks = niceTicks(max);
    const top = ticks[ticks.length - 1]! || 1;
    const x = (i: number) => PAD.left + (i / n) * iw;
    const y = (v: number) => PAD.top + ih - (v / top) * ih;
    const every = Math.max(1, Math.ceil(pts.length / Math.max(2, Math.floor(iw / 96))));
    return { iw, ih, x, y, ticks, every };
  }, [width, height, pts, prev]);

  if (!hasData) return <div className="ops-trend__empty">{empty}</div>;

  const prevAt = (t: number) => prev.find((p) => p.t === t)?.v ?? null;
  const line = monotonePath(pts.map((p, i) => ({ x: geo.x(i), y: p.v === null ? null : geo.y(p.v) })));
  const prevLine = prev.length ? monotonePath(pts.map((p, i) => ({ x: geo.x(i), y: ((v) => (v === null ? null : geo.y(v)))(prevAt(p.t)) }))) : "";
  const base = geo.y(0);
  const firstDef = pts.findIndex((p) => p.v !== null);
  const lastDef = pts.length - 1 - [...pts].reverse().findIndex((p) => p.v !== null);
  const area = fill && firstDef >= 0 ? `${line}L${geo.x(lastDef)},${base}L${geo.x(firstDef)},${base}Z` : "";
  const h = hover === null ? null : Math.min(Math.max(0, hover), pts.length - 1);
  const hp = h === null ? null : pts[h]!;
  const tipText = hp ? [timeText(hp.t), `${current.label} ${hp.v === null ? "—" : format(hp.v)}`, previous ? `${previous.label} ${((v) => (v === null ? "—" : format(v)))(prevAt(hp.t))}` : ""].filter(Boolean).join(", ") : "";

  if (view === "table") {
    return (
      <div className="ops-trend__table ops-table-scroll" role="region" aria-label={`${ariaLabel}, tablo`} tabIndex={0}>
        <table className="ops-table">
          <caption className="ov-sr-only">{ariaLabel}</caption>
          <thead>
            <tr>
              <th scope="col">Zaman</th>
              <th scope="col" className="num">
                {current.label}
              </th>
              {previous ? (
                <th scope="col" className="num">
                  {previous.label}
                </th>
              ) : null}
            </tr>
          </thead>
          <tbody>
            {pts.map((p) => (
              <tr key={p.t}>
                <th scope="row" className="ops-mono">
                  {timeText(p.t)}
                </th>
                <td className="num ops-mono">{p.v === null ? "—" : format(p.v)}</td>
                {previous ? <td className="num ops-mono">{((v) => (v === null ? "—" : format(v)))(prevAt(p.t))}</td> : null}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    );
  }

  const pick = (e: PointerEvent<HTMLDivElement>) => {
    const box = e.currentTarget.getBoundingClientRect();
    const px = e.clientX - box.left - PAD.left;
    setKeyed(false);
    setHover(Math.round((Math.min(geo.iw, Math.max(0, px)) / geo.iw) * (pts.length - 1)));
  };
  const onKey = (e: KeyboardEvent<HTMLDivElement>) => {
    const at = h ?? pts.length - 1;
    let next: number | null | undefined;
    if (e.key === "ArrowRight" || e.key === "ArrowUp") next = Math.min(pts.length - 1, h === null ? at : at + 1);
    else if (e.key === "ArrowLeft" || e.key === "ArrowDown") next = Math.max(0, h === null ? at : at - 1);
    else if (e.key === "Home") next = 0;
    else if (e.key === "End") next = pts.length - 1;
    else if (e.key === "Escape") next = null;
    if (next === undefined) return;
    e.preventDefault();
    setKeyed(true);
    setHover(next);
  };
  const tipLeft = h === null ? 0 : geo.x(h);
  const flip = tipLeft > geo.iw * 0.62;

  return (
    <div
      ref={ref}
      className={`ops-trend ops-trend--${tone}${wanted === "fill" ? " ops-trend--fill" : ""}`}
      style={wanted === "fill" ? undefined : { height }}
      role="group"
      aria-label={`${ariaLabel}. Zamanlar arasında ok tuşlarıyla gezilir.`}
      aria-describedby={live}
      tabIndex={0}
      onPointerMove={pick}
      onPointerLeave={() => !keyed && setHover(null)}
      onKeyDown={onKey}
      onBlur={() => keyed && setHover(null)}
    >
      <svg className="ops-trend__svg" width={width} height={height} aria-hidden="true" focusable="false">
        {geo.ticks.map((v) => (
          <line key={v} className="ops-trend__grid" x1={PAD.left} x2={PAD.left + geo.iw} y1={geo.y(v)} y2={geo.y(v)} />
        ))}
        {area ? <path className="ops-trend__area" d={area} /> : null}
        {prevLine ? <path className="ops-trend__prev" d={prevLine} /> : null}
        <path className="ops-trend__line" d={line} />
        {h !== null ? <line className="ops-trend__cross" x1={geo.x(h)} x2={geo.x(h)} y1={PAD.top} y2={PAD.top + geo.ih} /> : null}
      </svg>
      {geo.ticks.map((v) => (
        <span key={v} className="ops-trend__y" style={{ top: geo.y(v), left: PAD.left + geo.iw + 10 }} aria-hidden="true">
          {format(v)}
        </span>
      ))}
      {pts.map((p, i) =>
        i % geo.every === 0 && i > 0 && i < pts.length - 1 ? (
          <span key={p.t} className="ops-trend__x" style={{ left: geo.x(i), top: PAD.top + geo.ih + 8 }} aria-hidden="true">
            {tickText(p.t)}
          </span>
        ) : null,
      )}
      {hp && hp.v !== null ? <span className="ops-trend__dot" style={{ left: geo.x(h!), top: geo.y(hp.v) }} aria-hidden="true" /> : null}
      {hp ? (
        <Glass className="ops-trend__tip" style={flip ? { right: width - tipLeft + 12 } : { left: tipLeft + 12 }} aria-hidden="true">
          <span className="ops-trend__tip-t">{timeText(hp.t)}</span>
          <span className="ops-trend__tip-row">
            <i className="ops-key" /> {current.label} <b>{hp.v === null ? "—" : format(hp.v)}</b>
          </span>
          {previous ? (
            <span className="ops-trend__tip-row">
              <i className="ops-key ops-key--prev" /> {previous.label} <b>{((v) => (v === null ? "—" : format(v)))(prevAt(hp.t))}</b>
            </span>
          ) : null}
        </Glass>
      ) : null}
      <span id={live} className="ov-sr-only" aria-live="polite">
        {keyed ? tipText : ""}
      </span>
    </div>
  );
}
