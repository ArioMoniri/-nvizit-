"use client";
import { useId, useMemo, useState, type KeyboardEvent, type ReactNode } from "react";
import type { LocaliseRegion } from "@/lib/schemas";
import { Ico } from "./icons";
import { VIEWS, viewsOf, type Block, type DrawnView, type Face, type Prim, type Shape } from "./bodyMapShapes";

/**
 * RB-59: the body map. A minimalist human figure drawn in code (front and back; zoom views for the head and
 * face, the abdomen's nine regions, an arm, a leg, the hands and the feet). The offered regions are soft
 * overlays inside the outline, each with a large invisible hit area (role checkbox, keyboard: Tab, then
 * Enter or Space). Several may be picked; a picked region fills with the accent, glows softly, pulses once,
 * shows its name and is read back (shown and announced); the patient confirms with the check key outside
 * this component. The rest of the figure stays plain. Every word comes from the server (the signed
 * overlay, owner decision 122: the patient's plain names): `ui`, `regions[].label`.
 */
export function BodyMap({
  regions,
  view: start,
  picked,
  ui,
  onToggle,
}: {
  regions: readonly LocaliseRegion[];
  view: string;
  picked: readonly string[];
  ui: Readonly<Record<string, string>>;
  onToggle: (code: string) => void;
}) {
  const uid = useId().replace(/[^A-Za-z0-9_-]/g, "");
  const offered = useMemo(() => new Map(regions.map((r) => [r.code, r])), [regions]);
  const first = (start === "back" ? "front" : start) as DrawnView;
  const [view, setView] = useState<DrawnView>(first in VIEWS ? first : "front");
  const [face, setFace] = useState<Face>(start === "back" ? "back" : "front");
  const [side, setSide] = useState<"sag" | "sol" | null>(null);
  const [said, setSaid] = useState<{ text: string; n: number } | null>(null);
  const spec = VIEWS[view];
  const onSide = (b: Block) => !(side && b.code && !b.code.endsWith(`_${side}`) && (view === "arm" || view === "leg"));
  const blocks = (spec.faces[face] ?? spec.faces.front ?? []).filter(onSide);
  const body = spec.body[face] ?? spec.body.front ?? [];
  // A zoom target is shown only when its view holds an offered region (of that side, for a limb).
  const zoomable = (b: Block) => !!b.zoom && regions.some((r) => viewsOf(r.code).includes(b.zoom!.view) && (!b.zoom!.side || r.code.endsWith(`_${b.zoom!.side}`)));
  const usable = (blocks: readonly Block[] | undefined) => (blocks ?? []).some((b) => (b.code && offered.has(b.code)) || zoomable(b));
  const hasBack = usable(spec.faces.back) && usable(spec.faces.front);
  // What the figure does not draw ("the whole head", "the whole abdomen", "the whole body"): plain keys.
  const loose = regions.filter((r) => viewsOf(r.code).length === 0);
  const name = (code: string) => offered.get(code)?.label ?? code;
  const toggle = (code: string) => {
    const on = !picked.includes(code);
    onToggle(code);
    setSaid({ text: (on ? ui.picked : ui.unpicked)?.replace("{region}", name(code)) ?? name(code), n: (said?.n ?? 0) + 1 });
  };
  const open = (b: Block) => {
    if (!b.zoom) return;
    setView(b.zoom.view);
    setSide(b.zoom.side ?? null);
    setFace("front");
  };
  const keyed = (fn: () => void) => (e: KeyboardEvent) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      fn();
    }
  };
  const label = (k: string) => ui[k] ?? "";
  const rightAt = spec.right[face] ?? "left";
  // The head's "which side" choice: the sides of the head, as one tap each.
  const sides = view === "head" && offered.has("bas_yan_sag") && offered.has("bas_yan_sol");
  const setSides = (want: readonly string[]) => {
    for (const code of ["bas_yan_sag", "bas_yan_sol"]) if (picked.includes(code) !== want.includes(code)) toggle(code);
  };
  const clip = `bm-${uid}-${view}-${face}`;
  const glow = `bm-${uid}-glow`;
  const area = (b: Block): Shape => b.vis ?? b;
  const rect = (s: Shape, cls?: string, extra?: Record<string, unknown>) => <rect className={cls} x={s.x} y={s.y} width={s.w} height={s.h} rx={s.r ?? Math.min(s.w, s.h) / 3} {...extra} />;
  const centre = (b: Block) => {
    const s = area(b);
    // The visible part of an overlay that runs past the outline: the middle of its hit area instead.
    return b.vis ? { x: b.x + b.w / 2, y: b.y + b.h / 2 } : { x: s.x + s.w / 2, y: s.y + s.h / 2 };
  };
  const tags: ReactNode[] = [];
  return (
    <div className="sg-bm" dir="ltr">
      <div className="sg-bm-bar" dir="auto">
        {view !== "front" ? (
          <button type="button" className="sg-key sg-key--quiet sg-bm-tab" onClick={() => (setView("front"), setSide(null), setFace("front"))}>
            <Ico name="go" className="sg-ico sg-bm-back" />
            {label("whole_figure")}
          </button>
        ) : null}
        {hasBack ? (
          <div className="sg-bm-faces" role="group">
            {(["front", "back"] as const).map((f) => (
              <button key={f} type="button" className="sg-key sg-key--quiet sg-bm-tab" aria-pressed={face === f} onClick={() => setFace(f)}>
                {label(f)}
              </button>
            ))}
          </div>
        ) : null}
      </div>
      <div className="sg-bm-sides" aria-hidden="true">
        <span>{label(rightAt === "left" ? "your_right" : "your_left")}</span>
        <span>{label(rightAt === "left" ? "your_left" : "your_right")}</span>
      </div>
      <svg className="sg-bm-fig" viewBox={`-8 -8 ${spec.width + 16} ${spec.height + 16}`} role="group" aria-label={label("map_label")} data-view={view} data-face={face}>
        <defs>
          <clipPath id={clip}>{body.map((p, n) => prim(p, n))}</clipPath>
          <filter id={glow} x="-30%" y="-30%" width="160%" height="160%">
            <feGaussianBlur stdDeviation="6" />
          </filter>
        </defs>
        {/* One continuous outline: the pieces stroked wide, then filled over the inner strokes. */}
        <g className="sg-bm-edge" aria-hidden="true">
          {body.map((p, n) => prim(p, n))}
        </g>
        <g className="sg-bm-skin" aria-hidden="true">
          {body.map((p, n) => prim(p, n))}
        </g>
        {blocks.map((b, n) => {
          const s = area(b);
          if (b.zoom) {
            if (!zoomable(b)) return null;
            const c = centre(b);
            return (
              <g key={`z${n}`} role="button" tabIndex={0} className="sg-bm-zoom" aria-label={label(`view_${b.zoom.view}`)} onClick={() => open(b)} onKeyDown={keyed(() => open(b))}>
                {rect(s, "sg-bm-area", { clipPath: `url(#${clip})` })}
                {rect(b, "sg-bm-hit")}
                <circle className="sg-bm-badge" cx={c.x} cy={c.y} r={14} />
                <path className="sg-bm-plus" d={`M${c.x - 6} ${c.y}h12M${c.x} ${c.y - 6}v12`} />
              </g>
            );
          }
          const region = b.code ? offered.get(b.code) : undefined;
          if (!region) return null;
          const on = picked.includes(region.code);
          const c = centre(b);
          if (on)
            tags.push(
              <text key={`t${region.code}`} className="sg-bm-tag" x={c.x} y={c.y + 26} textAnchor="middle">
                {region.label}
              </text>,
            );
          return (
            <g key={region.code} role="checkbox" aria-checked={on} aria-label={region.label} tabIndex={0} className={on ? "sg-bm-r is-on" : "sg-bm-r"} data-code={region.code} onClick={() => toggle(region.code)} onKeyDown={keyed(() => toggle(region.code))}>
              {on ? rect(s, "sg-bm-glow", { clipPath: `url(#${clip})`, filter: `url(#${glow})` }) : null}
              {rect(s, "sg-bm-area", { clipPath: `url(#${clip})` })}
              {rect(b, "sg-bm-hit")}
              {on ? (
                <>
                  <circle className="sg-bm-pulse" cx={c.x} cy={c.y} r={Math.min(b.w, b.h) / 2 - 2} />
                  <circle className="sg-bm-dot" cx={c.x} cy={c.y} r={10} />
                  <path className="sg-bm-tick" d={`M${c.x - 4.5} ${c.y}l3 3 6-6`} />
                </>
              ) : null}
            </g>
          );
        })}
        <g className="sg-bm-marks" aria-hidden="true">
          {(spec.marks?.[face] ?? []).map((d, n) => (
            <path key={n} d={d} />
          ))}
        </g>
        <g aria-hidden="true">{tags}</g>
      </svg>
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

function prim(p: Prim, n: number): ReactNode {
  if ("e" in p) return <ellipse key={n} cx={p.e[0]} cy={p.e[1]} rx={p.e[2]} ry={p.e[3]} />;
  if ("r" in p) {
    const [x, y, w, h, r] = p.r;
    return <rect key={n} x={x} y={y} width={w} height={h} rx={r} transform={p.rot ? `rotate(${p.rot[0]} ${p.rot[1]} ${p.rot[2]})` : undefined} />;
  }
  return <path key={n} d={p.p} />;
}
