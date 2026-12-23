"use client";
import { useEffect, useId, useMemo, useReducer, useRef, useState, type CSSProperties, type KeyboardEvent } from "react";
import type { LocaliseRegion } from "@/lib/schemas";
import { Ico } from "./icons";
import { VIEWS, shotOf, viewsOf, type Block, type DrawnView, type Face, type Rect, type Side } from "./bodyMapShapes";
import { PHASE_MS, initialZoom, zoomReducer, type Camera } from "./bodyMapZoom";

/**
 * RB-59: the body map. Line art on an accurate open-source outline (react-body-map, MIT, ./vendor): regions
 * separated by dashed lines inside the outline, the chosen ones a solid accent fill, plenty of white space,
 * a segmented "Ön | Arka" pill under the figure. Tapping the head, the abdomen, an arm or a leg zooms the
 * camera in from that point (the hand and the foot from there); "Bütün vücut resmi" zooms back out. Every
 * region has a large invisible hit area (role checkbox; Tab, then Enter or Space). Several may be picked; a
 * pick eases its fill in and its plain name is read back (shown and announced). Motion is transform and
 * opacity only and none under reduced motion. Every word is the server's (the signed overlay): `ui`,
 * `regions[].label`.
 */
export function BodyMap({
  regions,
  view: start,
  picked,
  ui,
  onToggle,
  onSet,
}: {
  regions: readonly LocaliseRegion[];
  view: string;
  picked: readonly string[];
  ui: Readonly<Record<string, string>>;
  onToggle: (code: string) => void;
  /** Kramer mode (regions carry a `zone`): a tap fills its zone and every zone above it at once. */
  onSet?: (codes: string[]) => void;
}) {
  const uid = useId().replace(/[^A-Za-z0-9_-]/g, "");
  const offered = useMemo(() => new Map(regions.map((r) => [r.code, r])), [regions]);
  const first = (start === "back" ? "front" : start) as DrawnView;
  const firstSide = regions.some((r) => r.side === "sag") || !regions.some((r) => r.side === "sol") ? "sag" : "sol";
  const [z, move] = useReducer(zoomReducer, initialZoom(first in VIEWS ? first : "front", start === "back" ? "back" : "front", firstSide));
  const [said, setSaid] = useState<{ text: string; n: number } | null>(null);
  const reduced = useReducedMotion();
  useEffect(() => {
    if (z.phase === "idle" || !z.motion) return;
    const ms = reduced ? 0 : PHASE_MS[z.motion];
    const t = window.setTimeout(() => move({ type: z.phase === "leaving" ? "swap" : "settle" }), ms);
    return () => window.clearTimeout(t);
  }, [z.phase, z.motion, reduced]);

  const { cam } = z;
  const box = useRef<HTMLDivElement>(null);
  // A new view starts at its top (the way back in sight).
  useEffect(() => {
    if (box.current) box.current.scrollTop = 0;
  }, [cam.view, cam.side]);
  const shot = shotOf(cam.view, cam.face, cam.side) ?? shotOf(cam.view, "front", cam.side)!;
  const label = (k: string) => ui[k] ?? "";
  const name = (code: string) => offered.get(code)?.label ?? code;
  const has = (view: DrawnView, side?: Side | null) => regions.some((r) => viewsOf(r.code).includes(view) && (!side || r.code.endsWith(`_${side}`)));
  const zoomable = (b: Block) => !!b.zoom && has(b.zoom.view, b.zoom.side ?? null);
  const usable = (face: Face) => {
    const s = shotOf(cam.view, face, cam.side);
    return !!s && s.blocks.some((b) => (b.code && offered.has(b.code)) || zoomable(b));
  };
  const turnable = usable("front") && usable("back");
  const loose = regions.filter((r) => viewsOf(r.code).length === 0);
  const toggle = (code: string) => {
    const on = !picked.includes(code);
    const zone = offered.get(code)?.zone;
    if (zone && onSet) {
      // The yellow colour spreads from the head down: the lowest place tapped sets how far it goes.
      const top = Math.max(0, ...picked.map((c) => offered.get(c)?.zone ?? 0));
      onSet(on || zone !== top ? regions.filter((r) => (r.zone ?? 9) <= zone).map((r) => r.code) : []);
    } else onToggle(code);
    setSaid({ text: (on ? ui.picked : ui.unpicked)?.replace("{region}", name(code)) ?? name(code), n: (said?.n ?? 0) + 1 });
  };
  const crop = shot.crop;
  const pad = crop.w * 0.03;
  const centreOf = (q: Rect) => ({ x: (q.x + q.w / 2 - crop.x) / crop.w, y: (q.y + q.h / 2 - crop.y) / crop.h });
  const go = (to: Camera, from?: Rect) => move({ type: "zoom", to, ...(from ? { origin: centreOf(from) } : {}) });
  const open = (b: Block) => b.zoom && go({ view: b.zoom.view, face: b.zoom.view === "abdomen" || b.zoom.view === "arm" || b.zoom.view === "leg" ? "front" : cam.face, side: b.zoom.side ?? null }, b);
  const keyed = (fn: () => void) => (e: KeyboardEvent) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      fn();
    }
  };
  // From an arm the hand, from a leg the foot: one level deeper, same side.
  const deeper: { view: DrawnView; key: string } | null = cam.view === "arm" ? { view: "hand", key: "view_hand" } : cam.view === "leg" ? { view: "foot", key: "view_foot" } : null;
  const sides = cam.view === "head" && offered.has("bas_yan_sag") && offered.has("bas_yan_sol");
  const setSides = (want: readonly string[]) => {
    for (const code of ["bas_yan_sag", "bas_yan_sol"]) if (picked.includes(code) !== want.includes(code)) toggle(code);
  };
  const clip = `bm-${uid}-${cam.view}-${cam.face}-${cam.side ?? "x"}`;
  const style = { "--ox": `${z.origin.x * 100}%`, "--oy": `${z.origin.y * 100}%`, "--min": `${VIEWS[cam.view].minWidth}px` } as CSSProperties;
  return (
    <div className="sg-bm" dir="ltr" ref={box}>
      {cam.view !== "front" || (deeper && has(deeper.view, cam.side)) ? (
        <div className="sg-bm-bar" dir="auto">
          {cam.view !== "front" ? (
            <button type="button" className="sg-key sg-key--quiet sg-bm-tab" onClick={() => move({ type: "out" })}>
              <Ico name="go" className="sg-ico sg-bm-back" />
              {label("whole_figure")}
            </button>
          ) : null}
          {deeper && has(deeper.view, cam.side) ? (
            <button type="button" className="sg-key sg-key--quiet sg-bm-tab" onClick={() => go({ view: deeper.view, face: "front", side: cam.side })}>
              {label(deeper.key)}
            </button>
          ) : null}
        </div>
      ) : null}
      <div className="sg-bm-sides" aria-hidden="true">
        <span>{label(shot.right === "left" ? "your_right" : "your_left")}</span>
        <span>{label(shot.right === "left" ? "your_left" : "your_right")}</span>
      </div>
      <div className="sg-bm-stage" style={style} data-phase={z.phase} data-motion={z.motion ?? undefined}>
        <svg className="sg-bm-fig" viewBox={`${crop.x - pad} ${crop.y - pad} ${crop.w + 2 * pad} ${crop.h + 2 * pad}`} role="group" aria-label={label("map_label")} data-view={cam.view} data-face={cam.face}>
          <defs>
            <clipPath id={clip}>
              {shot.outline.map((d, n) => (
                <path key={n} d={d} />
              ))}
            </clipPath>
          </defs>
          <g className="sg-bm-line" aria-hidden="true">
            {shot.outline.map((d, n) => (
              <path key={n} d={d} vectorEffect="non-scaling-stroke" />
            ))}
          </g>
          {shot.blocks.map((b, n) => {
            const v = b.vis ?? b;
            const area = <rect className="sg-bm-area" x={v.x} y={v.y} width={v.w} height={v.h} clipPath={`url(#${clip})`} vectorEffect="non-scaling-stroke" />;
            const hit = <rect className="sg-bm-hit" x={b.x} y={b.y} width={b.w} height={b.h} />;
            if (b.zoom) {
              if (!zoomable(b)) return null;
              const c = { x: b.x + b.w / 2, y: b.y + b.h / 2 };
              const k = crop.w / 24;
              return (
                <g key={`z${n}`} role="button" tabIndex={0} className="sg-bm-zoom" aria-label={label(`view_${b.zoom.view}`)} onClick={() => open(b)} onKeyDown={keyed(() => open(b))}>
                  {area}
                  {hit}
                  <circle className="sg-bm-lens" cx={c.x} cy={c.y} r={k} vectorEffect="non-scaling-stroke" />
                  <path className="sg-bm-plus" d={`M${c.x - k / 2} ${c.y}h${k}M${c.x} ${c.y - k / 2}v${k}`} vectorEffect="non-scaling-stroke" />
                </g>
              );
            }
            const region = b.code ? offered.get(b.code) : undefined;
            if (!region) return null;
            const on = picked.includes(region.code);
            return (
              <g key={region.code} role="checkbox" aria-checked={on} aria-label={region.label} tabIndex={0} className={on ? "sg-bm-r is-on" : "sg-bm-r"} data-code={region.code} onClick={() => toggle(region.code)} onKeyDown={keyed(() => toggle(region.code))}>
                {area}
                {hit}
              </g>
            );
          })}
        </svg>
      </div>
      {turnable ? (
        <div className="sg-bm-seg" role="group" dir="auto" data-on={cam.face}>
          <span className="sg-bm-thumb" aria-hidden="true" />
          {(["front", "back"] as const).map((f) => (
            <button key={f} type="button" aria-pressed={cam.face === f} onClick={() => move({ type: "turn", face: f })}>
              {label(f)}
            </button>
          ))}
        </div>
      ) : null}
      {sides ? (
        <div className="sg-row sg-bm-loose" dir="auto" role="group">
          {(
            [
              ["side_right", ["bas_yan_sag"]],
              ["side_left", ["bas_yan_sol"]],
              ["side_both", ["bas_yan_sag", "bas_yan_sol"]],
            ] as const
          ).map(([key, want]) => {
            const now = ["bas_yan_sag", "bas_yan_sol"].filter((c) => picked.includes(c));
            const pressed = now.length === want.length && want.every((c) => now.includes(c));
            return (
              <button key={key} type="button" aria-pressed={pressed} className="sg-key sg-key--quiet sg-grow sg-bm-whole" onClick={() => setSides(pressed ? [] : want)}>
                {label(key)}
              </button>
            );
          })}
        </div>
      ) : null}
      {loose.length ? (
        <div className="sg-row sg-bm-loose" dir="auto">
          {loose.map((r) => (
            <button key={r.code} type="button" role="checkbox" aria-checked={picked.includes(r.code)} className="sg-key sg-key--quiet sg-grow sg-bm-whole" onClick={() => toggle(r.code)}>
              {r.label}
            </button>
          ))}
        </div>
      ) : null}
      <p className="sg-bm-said" dir="auto" aria-live="polite" key={said?.n ?? 0}>
        {said?.text ?? (picked.length ? picked.map(name).join(", ") : label("none_yet"))}
      </p>
    </div>
  );
}

const motionQuery = () => (typeof window !== "undefined" && window.matchMedia ? window.matchMedia("(prefers-reduced-motion: reduce)") : null);

function useReducedMotion(): boolean {
  const [reduced, setReduced] = useState(() => motionQuery()?.matches ?? false);
  useEffect(() => {
    const m = motionQuery();
    if (!m) return;
    const on = () => setReduced(m.matches);
    m.addEventListener?.("change", on);
    return () => m.removeEventListener?.("change", on);
  }, []);
  return reduced;
}
