import { useEffect, useLayoutEffect, useRef } from "react";
import type { GlowInput } from "./edgeGlow";
import { crest, moundState, moundStep, moundText, particle, wordOpacity, wordsOf, type MoundVariant, type Pt } from "./moundMotion";

/**
 * The heard tile's words with the mound under them (moundMotion.ts has the motion and why). One canvas over the tile
 * (the mound at its foot, the particles inside the tile only: never over the dock, her words or the Vivax mark) and the
 * real words as text in the line (their shaping, their direction and their reading order are the browser's, exactly as
 * the plain transcript). Per frame only the canvas and each word's opacity are written; every box is read once, when the
 * words or the tile's size change.
 */
const INK = "26, 102, 224"; // the stage's one accent (the glass palette's blue, the edge glow's); never a red
const GLYPHS = ["·", ":", "-", "=", "+", "*", "#", "%"];

type Probe = { t: number; alpha: number; h: number; slow: boolean; flying: number; particles: number; landed: number; parts: { x: number; y: number; a: number }[]; hush: boolean; sounding: boolean; live: boolean };

export function VoiceMound({ variant, input, text, dir, placeholder }: { variant: MoundVariant; input: GlowInput; text: string; dir: "ltr" | "rtl"; placeholder?: string }) {
  const root = useRef<HTMLSpanElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const st = useRef(moundState());
  const now = useRef(input);
  const kick = useRef<() => void>(() => {});
  // the words' places in the canvas, read once per change (never per frame)
  const spots = useRef<{ el: HTMLElement; to: Pt }[]>([]);
  const box = useRef({ w: 0, h: 0, foot: 0, dpr: 1 });
  const words = wordsOf(text);

  const measure = () => {
    const c = canvas.current;
    const r = root.current;
    if (!c || !r) return;
    const cb = c.getBoundingClientRect();
    // the mound's band: from the foot of the words to the foot of the tile
    const tb = r.querySelector(".vm-t")?.getBoundingClientRect();
    const foot = tb ? Math.max(0, cb.bottom - tb.bottom - 4) : 0;
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    if (box.current.w !== cb.width || box.current.h !== cb.height || box.current.dpr !== dpr) {
      c.width = Math.round(cb.width * dpr);
      c.height = Math.round(cb.height * dpr);
    }
    box.current = { w: cb.width, h: cb.height, foot: foot || cb.height * 0.35, dpr };
    spots.current = [...r.querySelectorAll<HTMLElement>(".vm-w")].map((el) => {
      const b = el.getClientRects()[0] ?? el.getBoundingClientRect();
      return { el, to: { x: b.left + b.width / 2 - cb.left, y: b.top + b.height / 2 - cb.top } };
    });
  };

  useEffect(() => {
    let raf = 0;
    const s = st.current;
    const reduce = window.matchMedia?.("(prefers-reduced-motion: reduce)");
    const ro = new ResizeObserver(() => {
      measure();
      kick.current();
    });
    if (canvas.current) ro.observe(canvas.current);
    const frame = (t: number) => {
      raf = 0;
      const stage = root.current?.closest<HTMLElement>(".stg");
      const still = stage?.dataset.power === "low" || !!reduce?.matches;
      const m = moundStep(s, now.current, t, still);
      const c = canvas.current;
      const ctx = c?.getContext("2d");
      const { w, h, foot, dpr } = box.current;
      const parts: Probe["parts"] = [];
      let flying = 0;
      if (c && ctx && w > 0) {
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        ctx.clearRect(0, 0, w, h);
        const dirS: 1 | -1 = dir === "rtl" ? -1 : 1;
        const lvl = now.current.live ? s.glow.s : 0;
        if (m.alpha > 0.002 && m.h > 0) {
          const cell = Math.max(9, Math.min(16, foot / 5));
          const cols = Math.max(8, Math.floor(w / cell));
          const rowsMax = Math.max(3, Math.floor(foot / cell));
          const x0 = (w - cols * cell) / 2;
          ctx.save();
          if (!m.slow && !still) {
            ctx.shadowColor = `rgba(${INK}, 0.35)`;
            ctx.shadowBlur = 5;
          }
          if (variant === "glyph") {
            ctx.font = `600 ${Math.round(cell * 0.95)}px ui-monospace, "SF Mono", Menlo, monospace`;
            ctx.textAlign = "center";
            ctx.textBaseline = "middle";
          }
          const tick = still ? 0 : Math.floor(t / 110);
          for (let col = 0; col < cols; col++) {
            const k = crest((col + 0.5) / cols, m.h, still ? 0 : t, still ? 0 : lvl, dirS);
            const rows = k * rowsMax;
            for (let row = 0; row < Math.ceil(rows); row++) {
              const edge = Math.min(1, rows - row);
              const top = 1 - row / rowsMax;
              const a = m.alpha * edge * (0.28 + 0.62 * top);
              const cx = x0 + (col + 0.5) * cell;
              const cy = h - (row + 0.5) * cell;
              ctx.fillStyle = `rgba(${INK}, ${a.toFixed(3)})`;
              if (variant === "glyph") {
                const dens = 1 - row / Math.max(1, rows);
                const hash = ((col * 73856093) ^ (row * 19349663) ^ (tick * 83492791)) >>> 0;
                const g = Math.min(GLYPHS.length - 1, Math.floor(dens * (GLYPHS.length - 2)) + (hash % 2));
                ctx.fillText(GLYPHS[g]!, cx, cy);
              } else {
                const rad = cell * 0.4 * (still ? 0.5 : 0.3 + 0.7 * Math.min(1, lvl * 1.4)) * (0.55 + 0.45 * edge);
                ctx.beginPath();
                ctx.arc(cx, cy, Math.max(0.6, rad), 0, Math.PI * 2);
                ctx.fill();
              }
            }
          }
          ctx.restore();
        }
        // the words on their way: from the crest under them (pulled to the middle) to their place in the line
        s.words.forEach((wd, i) => {
          if (wd.phase !== 1) return;
          flying++;
          const spot = spots.current[i];
          if (!spot) return;
          const fx = w / 2 + (spot.to.x - w / 2) * 0.35;
          const from = { x: fx, y: h - Math.max(4, crest(fx / w, m.h, t, lvl, dirS) * foot) };
          for (let j = 0; j < wd.n; j++) {
            const p = particle(wd, j, t, from, spot.to);
            if (!p) continue;
            parts.push({ x: Math.round(p.x), y: Math.round(p.y), a: +p.a.toFixed(2) });
            if (!m.slow) {
              ctx.strokeStyle = `rgba(${INK}, ${(p.a * 0.35).toFixed(3)})`;
              ctx.lineWidth = 1.2;
              ctx.beginPath();
              ctx.moveTo(p.px, p.py);
              ctx.lineTo(p.x, p.y);
              ctx.stroke();
            }
            ctx.fillStyle = `rgba(${INK}, ${p.a.toFixed(3)})`;
            ctx.fillRect(p.x - 1.2, p.y - 1.2, 2.4, 2.4);
          }
        });
      }
      // each word's opacity in the line (its room was there all along); a soft focus while it resolves, fast screens only
      let landed = 0;
      s.words.forEach((wd, i) => {
        const el = spots.current[i]?.el;
        if (!el) return;
        const o = wordOpacity(wd, t);
        if (wd.phase >= 2) landed++;
        el.style.opacity = o >= 1 ? "" : o.toFixed(3);
        el.style.filter = o >= 1 || m.slow || still || wd.phase === 3 ? "" : `blur(${((1 - o) * 3).toFixed(2)}px)`;
      });
      const probe = (window as unknown as { __vmProbe?: (p: Probe) => void }).__vmProbe;
      probe?.({ t, alpha: +m.alpha.toFixed(3), h: +m.h.toFixed(3), slow: m.slow, flying, particles: parts.length, landed, parts, hush: now.current.hush, sounding: now.current.sounding, live: now.current.live });
      if (!m.rest) raf = requestAnimationFrame(frame);
      else s.last = 0;
    };
    kick.current = () => {
      if (!raf) raf = requestAnimationFrame(frame);
    };
    measure();
    kick.current();
    return () => {
      ro.disconnect();
      if (raf) cancelAnimationFrame(raf);
      kick.current = () => {};
    };
    // the variant and direction are fixed for a tile's life; the loop reads the rest through refs
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [variant, dir]);

  // new words: into the state (they wait their turn to fly), then their places read once they are laid out
  useLayoutEffect(() => {
    const reduce = window.matchMedia?.("(prefers-reduced-motion: reduce)");
    const still = root.current?.closest<HTMLElement>(".stg")?.dataset.power === "low" || !!reduce?.matches;
    moundText(st.current, text, performance.now(), still);
    measure();
    kick.current();
  }, [text]);

  const { level, speech, hush, sounding, live } = input;
  useEffect(() => {
    now.current = { level, speech, hush, sounding, live };
    kick.current();
  }, [level, speech, hush, sounding, live]);

  return (
    <span ref={root} className="vm" data-v={variant}>
      <canvas ref={canvas} className="vm-c" aria-hidden="true" />
      <span className="t vm-t" dir="auto">
        {words.length === 0 && placeholder ? <span className="vm-ph">{placeholder}</span> : null}
        {words.map((wd, i) => (
          <span key={i}>
            {i > 0 ? " " : null}
            <span className="vm-w" style={{ opacity: 0 }}>
              {wd}
            </span>
          </span>
        ))}
      </span>
    </span>
  );
}
