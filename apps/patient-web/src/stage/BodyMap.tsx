"use client";
import { useEffect, useId, useLayoutEffect, useMemo, useRef, useState, type CSSProperties, type KeyboardEvent, type RefObject } from "react";
import type { LocaliseRegion } from "@/lib/schemas";
import { Ico } from "./icons";
import { FOOTF, ZOOM, inView, isBack, isFootF, isHandF, sideOf, type Face, type ViewKey } from "./bodymap/atlas";
import { smoothPath, type Pt } from "./bodymap/geom";
import { MapView, keyOf, type Hit, type Target, type ViewState } from "./bodymap/mapView";
import { MapOffer } from "./bodymap/offer";
import { siteRollup } from "./bodymap/sites";

/** The spot step's point (owner decision 2026-12-26, C-MED's conditions): the leaf under the finger, its face and the
 *  tap as fractions of that face's drawing (3 decimals). It only draws the clinician's dot: `code` stays the input. */
export interface Spot {
  leaf: string;
  face: Face;
  x: number;
  y: number;
  /** The leaf's bounding box in the same frame [x0, y0, x1, y1] (the doctor's text says where in the leaf). */
  box: [number, number, number, number];
}

/** A leaf's bounding box on a face, as fractions of that face's whole drawing (sampled on the atlas's own hit test). */
export function leafBox(offer: MapOffer, face: Face, leaf: string): [number, number, number, number] | null {
  const A = offer.A;
  const B = A.box[face]?.whole;
  if (!B) return null;
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  for (let y = B.y0; y <= B.y1; y += 3)
    for (let x = B.x0; x <= B.x1; x += 3) {
      if (!A.inSil(face, x, y) || A.leafAt(face, x, y).code !== leaf) continue;
      if (x < x0) x0 = x;
      if (x > x1) x1 = x;
      if (y < y0) y0 = y;
      if (y > y1) y1 = y;
    }
  if (x0 > x1) return null;
  const f = (v: number, a: number, b: number) => Math.round(Math.min(1, Math.max(0, (v - a) / (b - a))) * 1000) / 1000;
  return [f(x0, B.x0, B.x1), f(y0, B.y0, B.y1), f(x1, B.x0, B.x1), f(y1, B.y0, B.y1)];
}

/** Where a region is seen best: the front unless it is drawn only on the back (the low back, the back), zoomed to its part. */
export function focusView(offer: MapOffer, code: string): ViewState | null {
  for (const face of ["front", "back"] as const) {
    const l = offer.A.leaves[face].find((x) => offer.booth([offer.region(x.code) ?? ""])[0] === code);
    const K = l ? ZOOM[l.g] : undefined;
    if (!K) continue;
    const [v, s] = K.split("_") as [ViewState["view"], "sag" | "sol" | undefined];
    return { view: v, face, side: s ?? (/_sol$|^sol_/.test(code) ? "sol" : "sag") };
  }
  return null;
}

/**
 * RB-59, owner decision 135: the body map, the approved design (prototype r8, hands redrawn) in the booth.
 *
 * One original line drawing of the figure, front and back (a child's proportions in a paediatric visit), whose
 * regions are the booth's signed codes. A tap on the whole figure zooms the camera into that part (head, chest or
 * upper back, abdomen or low back, an arm, a hand, a leg, a foot); a tap in a detail picks the region under the
 * finger (a halo outside the outline snaps to the nearest one; near a small region's edge, or on the midline between
 * the two sides of one part, "which one?" offers the two or three choices). A second tap never removes a pick: the
 * chip's × does. A repeat tap right after a zoom is taken as the first tap again. A sideways swipe turns the figure.
 * The hand has a palm and a back view, the foot a top, a sole and (once their words are signed) an inner and an outer
 * side. On the whole figure a pick shows as its whole part, striped. Controls are Liquid Glass with a solid fallback.
 *
 * Every word is the server's (the signed overlay): `ui` and `regions[].label`; the finer hand and foot names and the
 * map's new words come in `fine` and `ui` only once the owner signs them (docs/review/signoff-r33-bodymap.md) and
 * fall back to the signed broader names until then. The figure is never mirrored on a right-to-left page.
 * Keyboard: every target of the view is a checkbox (a region) or a button (a part to zoom into), Tab then Enter.
 */
export function BodyMap({
  regions,
  view: start,
  picked,
  ui,
  onSet,
  fine = [],
  child = false,
  proxy = false,
  item,
  focus,
  spot = null,
  onSpot,
  onOutside,
}: {
  regions: readonly LocaliseRegion[];
  view: string;
  picked: readonly string[];
  ui: Readonly<Record<string, string>>;
  /** The chosen booth codes, every time they change. */
  onSet: (codes: string[]) => void;
  /** The finer hand and foot names, once signed (absent: the signed broader names). */
  fine?: readonly { code: string; label: string }[];
  /** A paediatric visit: the child's proportions. */
  child?: boolean;
  /** A parent answers for the child: "your child's right" words where they are signed. */
  proxy?: boolean;
  /** A pack's body-place question (`pain_sites`, `skin_sites`): its option codes are the regions (bodymap/sites.ts). */
  item?: string;
  /** The spot step: the one booth code the map is locked on (zoomed to its part, lit; the controls bar is not shown). */
  focus?: string;
  /** The point placed so far (its ring). */
  spot?: Spot | null;
  /** A tap inside the focused region. */
  onSpot?: (s: Spot) => void;
  /** A tap on any other part of the figure (the step asks; the map never changes the region). */
  onOutside?: (code: string) => void;
}) {
  const uid = useId().replace(/[^A-Za-z0-9_-]/g, "");
  const offerKey = JSON.stringify([regions.map((r) => [r.code, r.label, r.zone ?? null]), fine, child, item ?? null]);
  // eslint-disable-next-line react-hooks/exhaustive-deps -- keyed by content: a new array with the same regions is the same offer
  const offer = useMemo(() => new MapOffer(regions, fine, child, item ? siteRollup(item) : undefined), [offerKey]);
  const svgRef = useRef<SVGSVGElement>(null);
  const rootRef = useRef<HTMLDivElement>(null);
  // The page's reading direction (the figure itself is never mirrored; Ön | Arka and the foot views read with the page).
  const [rtl, setRtl] = useState(false);
  useLayoutEffect(() => {
    const host = rootRef.current?.parentElement;
    if (host) setRtl(getComputedStyle(host).direction === "rtl");
  }, []);
  const zoneRef = useRef<HTMLDivElement>(null);
  const sideL = useRef<HTMLDivElement>(null);
  const sideR = useRef<HTMLDivElement>(null);
  const tagRef = useRef<HTMLDivElement>(null);
  const barRef = useRef<HTMLDivElement>(null);
  const viewRef = useRef<MapView | null>(null);
  const [vs, setVs] = useState<ViewState>({ view: "whole", face: "front", side: "sag" });
  const [targets, setTargets] = useState<Target[]>([]);
  const [picker, setPicker] = useState<{ codes: string[]; near: string; x: number; y: number } | null>(null);
  const [said, setSaid] = useState("");
  const [note, setNote] = useState<{ text: string; undo: { code: string; at: number } | null } | null>(null);
  const [bump, setBump] = useState<{ code: string; n: number } | null>(null);
  const focusFirst = useRef(false);
  const reduced = useReducedMotion();
  const w = (k: string): string | null => ui[k] ?? null;
  const W = (k: string, fallback = ""): string => ui[k] ?? fallback;

  // The display selection: the finer codes the patient picked; it always covers the parent's booth codes.
  const [own, setSel] = useState<string[]>([]);
  const sel = useMemo(() => {
    const keep = own.filter((d) => picked.includes(offer.booth([d])[0] ?? d));
    const covered = new Set(offer.booth(keep));
    return [...keep, ...picked.filter((c) => !covered.has(c)).flatMap((c) => offer.displayOf(c))];
  }, [own, picked, offer]);
  const last = sel[sel.length - 1] ?? null;
  const name = (code: string) => offer.label(code);
  const sideWord = (code: string): string => {
    if (!offer.isFine(code)) return "";
    const s = sideOf(code);
    if (!s) return "";
    // a part of the hand says which hand ("Sağ eliniz", "Çocuğunuzun sağ eli")
    if (/^el_/.test(code)) return w(`bm_${proxy ? "child" : "your"}_${s === "sag" ? "right" : "left"}_hand`) ?? "";
    return proxy ? (w(`bm_child_${s === "sag" ? "right" : "left"}_side`) ?? "") : W(s === "sag" ? "your_right" : "your_left");
  };
  const full = (code: string) => {
    const s = sideWord(code);
    return s ? `${name(code)} · ${s}` : name(code);
  };
  const announce = (t: string) => setSaid(t);

  const commit = (next: string[]) => {
    setSel(next);
    onSet(offer.booth(next));
  };
  const add = (code: string, hit?: Hit) => {
    const zone = offer.zoneOf(code);
    if (zone != null) {
      // Kramer: the yellow colour spreads from the head down; the lowest place tapped sets how far it goes.
      const codes = offer.regions().filter((r) => (r.zone ?? 9) <= zone).map((r) => r.code);
      setSel(codes.flatMap((c) => offer.displayOf(c)));
      onSet(codes);
      announce(W("picked", "{region}").replace("{region}", full(code)));
      return;
    }
    if (sel.includes(code)) {
      // A second tap keeps it (people tap twice to make sure): only the chip's × removes it.
      setBump({ code, n: (bump?.n ?? 0) + 1 });
      announce((w("bm_kept") ?? W("picked", "{region}")).replace("{region}", full(code)));
      return;
    }
    if (hit) viewRef.current?.ink(hit);
    setNote(null);
    commit([...sel, code]);
    announce(W("picked", "{region}").replace("{region}", full(code)));
  };
  const remove = (code: string) => {
    const i = sel.indexOf(code);
    if (i < 0) return;
    commit(sel.filter((c) => c !== code));
    const text = W("unpicked", "{region}").replace("{region}", full(code));
    setNote({ text, undo: w("bm_undo") ? { code, at: i } : null });
    announce(text);
  };
  const undo = () => {
    if (!note?.undo) return;
    const { code, at } = note.undo;
    setNote(null);
    if (!sel.includes(code)) commit([...sel.slice(0, at), code, ...sel.slice(at)]);
    announce(W("picked", "{region}").replace("{region}", full(code)));
  };
  useEffect(() => {
    if (!note) return;
    const t = window.setTimeout(() => setNote(null), 4000);
    return () => window.clearTimeout(t);
  }, [note]);

  // The latest handlers for the drawing's callbacks (it lives across renders), set after every render below.
  const live = useRef({ add, tapped: (_c: string, _h: Hit): void => undefined, setVs, setPicker, placeSides: (): void => undefined });

  useEffect(() => {
    const svg = svgRef.current;
    const zone = zoneRef.current;
    if (!svg || !zone) return;
    const mv = new MapView(
      svg,
      zone,
      offer.A,
      offer,
      {
        view: (s) => live.current.setVs(s),
        tap: (code, hit) => live.current.tapped(code, hit),
        picker: (p) => live.current.setPicker(p && withMiddle(p, offer)),
        settled: () => {
          const next = mv.targets();
          setTargets((now) => (JSON.stringify(now) === JSON.stringify(next) ? now : next));
          live.current.placeSides();
        },
      },
      `bm${uid}`,
    );
    viewRef.current = mv;
    mv.topRoom = () => (tagRef.current ? tagRef.current.offsetTop + tagRef.current.offsetHeight + 8 : 0);
    // The question's view first (the head question opens on the head); the side the question offers.
    const views: Record<string, ViewState["view"]> = { head: "head", abdomen: "abd", arm: "arm", hand: "hand", leg: "leg", foot: "foot" };
    const side = offer.regions().some((r) => /_sag$/.test(r.code)) || !offer.regions().some((r) => /_sol$/.test(r.code)) ? "sag" : "sol";
    let first: ViewState = { view: views[start] ?? "whole", face: start === "back" ? "back" : "front", side };
    if (first.view !== "whole" && !offer.usable(keyOf(first), first.view === "hand" ? "hpalm" : first.view === "foot" ? "ftop" : "front")) first.view = "whole";
    const fv = focus ? focusView(offer, focus) : null;
    if (fv) first = fv;
    mv.focusOnly = !!fv;
    // the spot step opens already zoomed (no camera move to wait for, reduced motion or not)
    mv.go(first, { instant: true });
    const ro = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(() => mv.relayout());
    ro?.observe(zone);
    // The tray morphs into place with a transform (no resize): the camera and the targets are fitted again once it rests.
    const settle = (e: Event) => {
      if (e.target instanceof Element && e.target !== zone && e.target.contains(zone)) mv.relayout();
    };
    document.addEventListener("transitionend", settle);
    document.addEventListener("animationend", settle);
    const late = [300, 900].map((ms) => window.setTimeout(() => mv.relayout(), ms));
    if (typeof window !== "undefined") {
      const w = window as unknown as Record<string, unknown>;
      w.__bodyMap = mv;
    }
    return () => {
      ro?.disconnect();
      document.removeEventListener("transitionend", settle);
      document.removeEventListener("animationend", settle);
      late.forEach((t) => window.clearTimeout(t));
      mv.destroy();
      viewRef.current = null;
    };
    // The drawing is built once per offer; the first view is the question's.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [offer]);
  useEffect(() => {
    if (viewRef.current) viewRef.current.reduced = reduced;
  }, [reduced]);
  useEffect(() => {
    viewRef.current?.paint(focus ? offer.displayOf(focus) : sel);
  }, [sel, focus, offer]);
  useEffect(() => {
    viewRef.current?.candidatesShown(picker?.codes ?? null);
  }, [picker]);

  const K = keyOf(vs);
  const detail = vs.view !== "whole";
  const foot = vs.view === "foot";
  const limb = /^(arm|hand|leg|foot)$/.test(vs.view);
  const footWords = !!(w("bm_foot_top") && w("bm_foot_sole") && w("bm_foot_inner") && w("bm_foot_outer"));
  const footLabel = (f: Face): string | null => {
    if (footWords) return W(({ ftop: "bm_foot_top", fsole: "bm_foot_sole", fmed: "bm_foot_inner", flat: "bm_foot_outer" } as Record<string, string>)[f] ?? "");
    const code = f === "ftop" ? `ayak_ustu_${vs.side}` : f === "fsole" ? `taban_${vs.side}` : null;
    return code && offer.has(code) ? offer.label(code) : null;
  };
  const footFaces = FOOTF.filter((f) => footLabel(f) && offer.usable(K, f));
  const turnable = !foot && (isHandF(vs.face) ? offer.usable(K, "hpalm") && offer.usable(K, "hback") : offer.usable(K, "front") && offer.usable(K, "back"));
  const sidesUsable = limb && offer.usable(`${vs.view}_sag` as ViewKey, vs.face) && offer.usable(`${vs.view}_sol` as ViewKey, vs.face);

  // The side words beside the figure, the edge words of a hand or a foot view.
  const words = useMemo(() => {
    const f = vs.face;
    if (isHandF(f)) {
      const thumbR = (f === "hpalm") === (vs.side === "sag");
      const t = w("bm_thumb_side");
      const l = w("bm_little_side");
      return t && l ? { l: thumbR ? l : t, r: thumbR ? t : l, edge: "hand" as const } : null;
    }
    if (isFootF(f)) {
      const m = w("bm_foot_inner_edge");
      const l = w("bm_foot_outer_edge");
      const bigL = vs.side === "sag";
      return m && l ? { l: bigL ? m : l, r: bigL ? l : m, edge: "foot" as const } : null;
    }
    const r = proxy ? (w("bm_child_right_side") ?? W("side_right")) : W("your_right");
    const l = proxy ? (w("bm_child_left_side") ?? W("side_left")) : W("your_left");
    const front = !isBack(f);
    return { l: front ? r : l, r: front ? l : r, edge: null };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [vs.face, vs.side, ui, proxy]);
  const placeSides = () => {
    const mv = viewRef.current;
    const L = sideL.current;
    const R = sideR.current;
    if (!mv || !L || !R) return;
    const s = mv.state;
    let show = { l: true, r: true };
    const k = keyOf(s);
    if (/^(arm|leg)/.test(k)) {
      const vl = !isBack(s.face) ? s.side === "sag" : s.side !== "sag";
      show = { l: vl, r: !vl };
    }
    if (!words) show = { l: false, r: false };
    mv.placeSides(L, R, show, words?.edge ?? null);
  };
  const r3 = (n: number) => Math.round(Math.min(1, Math.max(0, n)) * 1000) / 1000;
  const spotAt = (leaf: string, x: number, y: number): Spot | null => {
    const f = viewRef.current?.state.face ?? vs.face;
    const B = offer.A.box[f]?.whole;
    const box = B ? leafBox(offer, f, leaf) : null;
    return B && box ? { leaf, face: f, x: r3((x - B.x0) / (B.x1 - B.x0)), y: r3((y - B.y0) / (B.y1 - B.y0)), box } : null;
  };
  const tapped = (code: string, hit: Hit) => {
    if (!focus) return add(code, hit);
    const booth = code ? (offer.booth([code])[0] ?? code) : "";
    if (booth !== focus) return onOutside?.(booth);
    const s = spotAt(hit.leaf, hit.x, hit.y);
    if (s) onSpot?.(s);
  };
  // The ring of the placed point, kept on the drawing as the camera settles.
  const ringRef = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const el = ringRef.current;
    const mv = viewRef.current;
    const zone = zoneRef.current;
    if (!el || !mv || !zone || !spot) return;
    const B = offer.A.box[spot.face]?.whole;
    const p = B ? mv.toScreen(B.x0 + spot.x * (B.x1 - B.x0), B.y0 + spot.y * (B.y1 - B.y0)) : null;
    if (!p) return;
    const z = zone.getBoundingClientRect();
    el.style.left = `${p[0] - z.left}px`;
    el.style.top = `${p[1] - z.top}px`;
  });
  // eslint-disable-next-line react-hooks/exhaustive-deps -- every render: the handlers close over this render's state
  useLayoutEffect(() => {
    live.current = { add, tapped, setVs, setPicker, placeSides };
    placeSides();
  });

  // The way a hand or a foot is seen: a small outline and its words.
  const tag = useMemo(() => {
    const f = vs.face;
    if (isHandF(f)) {
      const mx = (f === "hpalm") === (vs.side === "sag") ? 1 : -1;
      const k = 40 / 215;
      const Q = offer.A.handGlyph.map((p) => [(p[0] * mx + 70) * k, (p[1] + 185) * k, p[2] ?? 0] as Pt);
      const code = f === "hpalm" ? `el_avuc_${vs.side}` : `el_ustu_${vs.side}`;
      const text = w(f === "hpalm" ? "bm_palm" : "bm_back_of_hand") ?? (offer.has(code) ? offer.label(code) : "");
      return { vb: `0 0 ${(140 * k).toFixed(1)} ${(215 * k).toFixed(1)}`, d: smoothPath(Q, true), cls: f === "hpalm" ? "bm-gp" : "bm-go", edge: "", dots: [] as [number, number, number][], a: text, b: "" };
    }
    if (!isFootF(f)) return null;
    const P = offer.A.footGlyph;
    const mx = vs.side === "sol" ? -1 : 1;
    const k = 34 / 290;
    const Q = P.map((p) => [(p[0] * mx + 70) * k, (p[1] + 12) * k, p[2] ?? 0] as Pt);
    const edge = (med: boolean) => smoothPath(Q.filter((_, i) => ((P[i]?.[0] ?? 0) < 0) === med && (P[i]?.[1] ?? 0) > 40 && (P[i]?.[1] ?? 0) < 250), false);
    const dots: [number, number, number][] = f === "fsole" ? ([[-38, 18, 8], [-4.5, 6, 4.5], [17, 12, 4], [35.5, 22, 3.6], [52.5, 34, 3.3]] as const).map(([x, y, r]) => [(x * mx + 70) * k, (y + 12) * k, r * k * 1.2]) : [];
    const key = ({ ftop: "bm_tag_top", fsole: "bm_tag_sole", fmed: "bm_tag_inner", flat: "bm_tag_outer" } as Record<string, string>)[f] ?? "";
    const [a, b] = (w(key) ?? footLabel(f) ?? "").split("|");
    return { vb: `0 0 ${(140 * k).toFixed(1)} ${(290 * k).toFixed(1)}`, d: smoothPath(Q, true), cls: f === "fsole" ? "bm-gp" : "bm-go", edge: f === "fmed" ? edge(true) : f === "flat" ? edge(false) : "", dots, a: a ?? "", b: b ?? "" };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [vs.face, vs.side, offer, ui]);
  useEffect(() => {
    viewRef.current?.relayout();
  }, [tag?.a]);

  const go = (next: Partial<ViewState>, viaKey = false) => {
    const mv = viewRef.current;
    if (!mv) return;
    focusFirst.current = viaKey;
    setPicker(null);
    mv.go(next);
  };
  useEffect(() => {
    if (!focusFirst.current || !targets.length) return;
    focusFirst.current = false;
    zoneRef.current?.querySelector<HTMLElement>(".bm-t")?.focus();
  }, [targets]);

  // The keyboard's way in: Enter or Space on a target (a pointer tap goes through the drawing's own hit test).
  const onKey = (e: KeyboardEvent, fn: () => void) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      fn();
    }
  };
  const zoomName = (k: string): string => {
    const [v, s] = k.split("_");
    const side = s ? ` · ${W(s === "sag" ? "your_right" : "your_left")}` : "";
    const named = v === "head" ? w("view_head") : v === "abd" && !isBack(vs.face) ? w("view_abdomen") : v === "arm" ? w("view_arm") : v === "hand" ? w("view_hand") : v === "leg" ? w("view_leg") : v === "foot" ? w("view_foot") : null;
    if (named) return named + side;
    // a part with no signed name of its own (the chest, the upper and the low back): the names of what it holds
    const codes = new Set(offer.A.leaves[vs.face].filter((l) => inView(k as ViewKey, l.code, l.g)).map((l) => offer.region(l.code)).filter((c): c is string => !!c));
    return [...codes].slice(0, 3).map(name).join(", ");
  };
  const zoomTo = (k: string) => {
    const [v, s] = k.split("_") as [ViewState["view"], "sag" | "sol" | undefined];
    go({ view: v, side: s ?? vs.side }, true);
  };

  const order = last ? [last, ...[...sel].reverse().filter((c) => c !== last)] : [];
  // The whole-part keys ("Bütün baş") and the offered codes the drawing has no place for: in the chips' row.
  const keys = offer.loose().filter((r) => !sel.includes(r.code));
  const segI = isBack(vs.face) ? 1 : 0;
  const footI = footFaces.indexOf(vs.face);
  const style = { "--bm-hatch": `url(#bm${uid}hatch)` } as CSSProperties;

  const sideSeg = sidesUsable ? (
    <div className="bm-glass bm-seg" role="radiogroup" dir="ltr" style={{ "--i": vs.side === "sag" ? 0 : 1 } as CSSProperties}>
      <span className="bm-thumb" aria-hidden="true" />
      {(["sag", "sol"] as const).map((s) => (
        <button
          key={s}
          type="button"
          role="radio"
          aria-checked={vs.side === s}
          onClick={() => viewRef.current?.armed() && s !== vs.side && go({ side: s })}
          dir="auto"
        >
          {proxy ? (w(`bm_child_${s === "sag" ? "right" : "left"}_side`) ?? W(s === "sag" ? "side_right" : "side_left")) : W(s === "sag" ? "your_right" : "your_left")}
        </button>
      ))}
    </div>
  ) : null;

  return (
    <div className={`sg-bm${child ? " is-child" : ""}${focus ? " is-focus" : ""}`} dir="ltr" style={style} data-view={K} data-face={vs.face} data-focus={focus} ref={rootRef}>
      {focus ? null : <div className="bm-bar" ref={barRef}>
        {detail ? (
          <button type="button" className="bm-glass bm-pill bm-back" onClick={() => go({ view: "whole" })} dir="auto">
            <Ico name="go" className="sg-ico bm-back-ico" />
            <span className="bm-back-t">{W("whole_figure")}</span>
          </button>
        ) : null}
        <div className="bm-slot" dir="auto">
          {note || order.length || keys.length ? (
            <div className="bm-chips">
              {note ? (
                <div className="bm-glass bm-chip is-msg">
                  <span>{note.text}</span>
                  {note.undo ? (
                    <button type="button" className="bm-undo" onClick={undo}>
                      {W("bm_undo")}
                    </button>
                  ) : null}
                </div>
              ) : null}
              {order.map((c) => chip(c))}
              {keys.map((r) => (
                <button key={r.code} type="button" role="checkbox" aria-checked="false" className="bm-glass bm-chip bm-key sg-bm-whole" onClick={() => add(r.code)}>
                  {name(r.code)}
                </button>
              ))}
              {!note && !order.length ? <span className="bm-none">{W("none_yet")}</span> : null}
            </div>
          ) : (
            <p className="bm-none">{W("none_yet")}</p>
          )}
        </div>
        {foot ? (
          sideSeg
        ) : turnable ? (
          <div className="bm-glass bm-seg" role="radiogroup" dir={rtl ? "rtl" : "ltr"} style={{ "--i": segI } as CSSProperties} data-on={segI}>
            <span className="bm-thumb" aria-hidden="true" />
            <button type="button" role="radio" aria-checked={segI === 0} onClick={() => isBack(vs.face) && go({ face: "front" })}>
              {W("front")}
            </button>
            <button type="button" role="radio" aria-checked={segI === 1} onClick={() => !isBack(vs.face) && go({ face: "back" })}>
              {W("back")}
            </button>
          </div>
        ) : null}
      </div>}
      <div className="bm-zone" ref={zoneRef} data-picking={picker ? "" : undefined}>
        <svg ref={svgRef} className="sg-bm-fig bm-map" role="img" aria-label={W("map_label")} xmlns="http://www.w3.org/2000/svg" preserveAspectRatio="xMinYMin meet" />
        <div className="bm-side" ref={sideL} aria-hidden="true" dir="auto">
          {words?.l}
        </div>
        <div className="bm-side is-r" ref={sideR} aria-hidden="true" dir="auto">
          {words?.r}
        </div>
        {tag ? (
          <div className="bm-tag" ref={tagRef} aria-hidden="true" dir="auto">
            <svg viewBox={tag.vb}>
              <path className={tag.cls} d={tag.d} />
              {tag.edge ? <path className="bm-ge" d={tag.edge} /> : null}
              {tag.dots.map(([x, y, r], i) => (
                <circle key={i} cx={x.toFixed(1)} cy={y.toFixed(1)} r={r.toFixed(1)} className="bm-gd" />
              ))}
            </svg>
            {tag.a ? (
              <span>
                <b>{tag.a}</b>
                {tag.b ? ` ${tag.b}` : ""}
              </span>
            ) : null}
          </div>
        ) : null}
        <div className="bm-targets" key={`${K}:${vs.face}`}>
          {(focus ? targets.filter((t) => offer.booth([t.id])[0] === focus) : targets).map((t) => {
            const z = t.id.startsWith("zoom:") ? t.id.slice(5) : null;
            if (focus && !z) {
              const place = () => {
                const z0 = zoneRef.current?.getBoundingClientRect();
                const p = z0 ? viewRef.current?.toLocal(z0.left + t.x, z0.top + t.y) : null;
                const h = p ? viewRef.current?.hitLocal(p.x, p.y, p.ppu) : null;
                const s = p && h ? spotAt(h.leaf, p.x, p.y) : null;
                if (s) onSpot?.(s);
              };
              return (
                <button
                  key={t.id}
                  type="button"
                  className={spot ? "bm-t is-on" : "bm-t"}
                  style={{ left: t.x, top: t.y }}
                  aria-pressed={!!spot}
                  aria-label={full(t.id)}
                  data-code={t.id}
                  onClick={(e) => {
                    if (e.detail === 0) place();
                  }}
                  onKeyDown={(e) => onKey(e, place)}
                />
              );
            }
            const pos = { left: t.x, top: t.y };
            if (z)
              return (
                <button
                  key={t.id}
                  type="button"
                  className="bm-t"
                  style={pos}
                  aria-label={zoomName(z)}
                  data-zoom={z}
                  onClick={(e) => {
                    if (e.detail === 0) zoomTo(z);
                  }}
                  onKeyDown={(e) => onKey(e, () => zoomTo(z))}
                />
              );
            const on = sel.includes(t.id);
            return (
              <span
                key={t.id}
                role="checkbox"
                tabIndex={0}
                aria-checked={on}
                aria-label={full(t.id)}
                className={on ? "bm-t is-on sg-bm-r" : "bm-t sg-bm-r"}
                style={pos}
                data-code={t.id}
                onClick={(e) => {
                  if (e.detail === 0) add(t.id);
                }}
                onKeyDown={(e) => onKey(e, () => (on ? remove(t.id) : add(t.id)))}
              />
            );
          })}
        </div>
        {focus && spot ? <div className="bm-spot sg-bm-spot" ref={ringRef} aria-hidden="true" /> : null}
        {picker ? <Picker picker={picker} zone={zoneRef} title={w("bm_which")} label={name} side={sideWord} onPick={(c) => (setPicker(null), add(c))} /> : null}
      </div>
      {!focus && foot && footFaces.length > 1 ? (
        <div className="bm-viewbar">
          <div className="bm-glass bm-seg bm-seg4" role="radiogroup" dir={rtl ? "rtl" : "ltr"} style={{ "--i": footI, "--n": footFaces.length } as CSSProperties}>
            {footI >= 0 ? <span className="bm-thumb" aria-hidden="true" /> : null}
            {footFaces.map((f) => (
              <button key={f} type="button" role="radio" aria-checked={vs.face === f} onClick={() => viewRef.current?.armed() && vs.face !== f && go({ face: f })}>
                {footLabel(f)}
              </button>
            ))}
          </div>
        </div>
      ) : !focus && !foot && limb && sideSeg ? (
        <div className="bm-viewbar">{sideSeg}</div>
      ) : null}
      <p className="bm-live sg-bm-said" dir="auto" aria-live="polite">
        {said}
      </p>
    </div>
  );

  function chip(c: string) {
    const s = sideWord(c);
    return (
      <div key={`${c}${bump?.code === c ? bump.n : ""}`} className={`bm-glass bm-chip${bump?.code === c ? " is-bump" : ""}`} data-code={c}>
        <span className="bm-dot" aria-hidden="true" />
        <span className="bm-cn">{name(c)}</span>
        {s ? <span className="bm-cs">· {s}</span> : null}
        <button type="button" className="bm-x" aria-pressed="true" aria-label={full(c)} onClick={() => remove(c)}>
          <svg viewBox="0 0 12 12" aria-hidden="true">
            <path d="M3 3l6 6M9 3l-6 6" />
          </svg>
        </button>
      </div>
    );
  }
}

/** On the spine of the low back "which one?" offers its middle too (the drawing does not cut it out). */
function withMiddle<P extends { codes: string[] }>(p: P, offer: MapOffer): P {
  const i = p.codes.indexOf("bel_sag");
  const j = p.codes.indexOf("bel_sol");
  if (i < 0 || j < 0 || !offer.has("bel_orta") || p.codes.includes("bel_orta")) return p;
  const codes = [...p.codes.filter((c) => c !== "bel_sag" && c !== "bel_sol")];
  const pair = i < j ? ["bel_sag", "bel_orta", "bel_sol"] : ["bel_sol", "bel_orta", "bel_sag"];
  return { ...p, codes: [...pair, ...codes].slice(0, 3) };
}

/** "Which one?": the two or three regions near the tap, in the band of the map away from the spot. */
function Picker({ picker, zone: zoneRef, title, label, side, onPick }: { picker: { codes: string[]; near: string; x: number; y: number }; zone: RefObject<HTMLDivElement | null>; title: string | null; label: (c: string) => string; side: (c: string) => string; onPick: (c: string) => void }) {
  const ref = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const p = ref.current;
    const zone = zoneRef.current;
    if (!p || !zone) return;
    const z = zone.getBoundingClientRect();
    const E = 6;
    const FG = 40;
    const pw = p.offsetWidth;
    const ph = p.offsetHeight;
    const tx = picker.x - z.left;
    const ty = picker.y - z.top;
    const upper = ty < z.height * 0.42;
    let y = upper ? z.height - E - ph : E;
    if (!upper && y + ph > ty - FG) y = Math.max(E, ty - FG - ph);
    if (upper && y < ty + FG) y = Math.min(z.height - E - ph, ty + FG);
    const x = Math.max(E, Math.min(z.width - E - pw, tx - pw / 2));
    p.style.left = `${x}px`;
    p.style.top = `${y}px`;
    p.querySelector<HTMLButtonElement>("button.is-near")?.focus({ preventScroll: true });
  }, [picker, zoneRef]);
  return (
    <div className="bm-glass bm-pick" ref={ref} role="group" aria-label={title ?? undefined}>
      {title ? (
        <div className="bm-pick-t" dir="auto">
          {title}
        </div>
      ) : null}
      <div className="bm-pick-o">
        {picker.codes.map((c) => {
          const s = side(c);
          return (
            <button key={c} type="button" className={c === picker.near ? "is-near" : undefined} onClick={() => onPick(c)} dir="auto">
              <span>{label(c)}</span>
              {s ? <span className="bm-pick-s">{s}</span> : null}
            </button>
          );
        })}
      </div>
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
