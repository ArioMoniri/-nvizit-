"use client";
import { useEffect, useRef, type CSSProperties } from "react";
import { Glass } from "./Glass";

/** Vela's badge: the heights (0..1) of the bars of a small sound wave, her mark in place of a face. */
export const WAVE_GLYPH = [0.35, 0.7, 1, 0.6, 0.85, 0.4] as const;

/** How many bars the voice meter has, and each bar's share of the level (a speech-like contour, centre high). */
export const BAR_WEIGHTS = [0.45, 0.7, 0.95, 1, 0.85, 0.6, 0.4] as const;

/**
 * One frame of the meter: each bar's height (0..1) from the playback level and the time, so the bars move
 * with the voice and never in lockstep. Pure, for the unit test: silence is flat, a louder voice is taller.
 */
export function meterBars(level: number, t: number): number[] {
  // Perceptual: a quiet voice still moves the bars visibly (square root of the RMS level).
  const lv = Math.sqrt(Math.max(0, Math.min(1, level)));
  return BAR_WEIGHTS.map((w, i) => Math.round(Math.min(1, lv * w * (0.7 + 0.3 * Math.sin(t / 90 + i * 1.7))) * 1000) / 1000);
}

/**
 * Who is speaking when it is not Viva (RB-55; owner decisions 103, 104): a speaker card above the caption
 * with the name and a live voice meter driven by the audio that is playing (its analysed level; where the
 * browser cannot analyse it, a gentle generic wave while the voice plays). Vida is drawn with her tablet,
 * Vela as a voice with no face: a small sound-wave badge (owner addendum 2026-12-22, item 7). Never an
 * avatar, never a picture of a person. Viva, who is seen, has no card. The card stands on the stage's liquid
 * glass, a squircle (stage/Glass.tsx); the words themselves stay the large caption below.
 * `intro`: the opening names her while the host speaks (item 6): her card is up, without a meter.
 */
export function SpeakerCard({ speaker, name, live, level, lens = true, intro = false }: { speaker: "vida" | "vela"; name: string; live: boolean; level: () => number; lens?: boolean; intro?: boolean }) {
  const el = useRef<HTMLParagraphElement>(null);
  useEffect(() => {
    const c = el.current;
    if (!c || !live) return;
    const bars = [...c.querySelectorAll<HTMLElement>(".sg-wave i")];
    let raf = 0;
    let heard = false;
    const t0 = performance.now();
    const draw = (now: number) => {
      const lv = level();
      if (lv > 0.01) heard = true;
      // No analysable level after a moment (no captureStream here): the CSS wave stands in.
      if (!heard && now - t0 > 450) c.dataset.meter = "css";
      else if (heard) {
        c.dataset.meter = "live";
        const h = meterBars(lv, now);
        bars.forEach((b, i) => b.style.setProperty("--h", String(h[i] ?? 0)));
        c.style.setProperty("--lv", lv.toFixed(3));
      }
      raf = requestAnimationFrame(draw);
    };
    raf = requestAnimationFrame(draw);
    return () => {
      cancelAnimationFrame(raf);
      delete c.dataset.meter;
      c.style.setProperty("--lv", "0");
      bars.forEach((b) => b.style.setProperty("--h", "0"));
    };
  }, [live, level]);
  return (
    <Glass lens={lens} className="sg-cast" data-speaker={speaker}>
      <p ref={el} className="sg-who sg-voice" data-colleague data-speaker={speaker} data-live={live || undefined} data-intro={intro || undefined}>
      <span className="av" aria-hidden="true">
        {speaker === "vida" ? (
          // Her tablet: a slate with a lit screen of note lines and its stylus.
          <span className="tab">
            <i />
            <i />
            <i />
            <b className="pen" />
          </span>
        ) : (
          // A voice with no face: a small sound wave.
          <span className="wv">
            {WAVE_GLYPH.map((h, n) => (
              <i key={n} style={{ "--g": h } as CSSProperties} />
            ))}
          </span>
        )}
      </span>
      <span className="nm">{name}</span>
      {intro ? null : (
        <span className={live ? "sg-wave is-live" : "sg-wave"} aria-hidden="true">
          {BAR_WEIGHTS.map((_, n) => (
            <i key={n} style={{ "--i": n } as CSSProperties} />
          ))}
        </span>
      )}
      </p>
    </Glass>
  );
}
