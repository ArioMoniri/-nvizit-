"use client";
import { useEffect, useState, type CSSProperties } from "react";
import { confetti, motes } from "./celebrate";

/**
 * The celebration layer: where the few moving rewards are drawn. Today it holds the light motes of the
 * `full` level (soft discs that rise from the tick and fade) and the adult finish's confetti (coloured paper
 * thrown up from the tick, turning as it falls; owner, 2026-12-26); a further tier (the child mode's own
 * effects) plugs in here as another `kind`, behind the same gate. The layer comes before the host and
 * the text in the page, so it is never over her face, the question or a control; it takes no input,
 * makes no sound, and leaves at once when the patient starts to speak, type or touch. Decorative.
 */
export function CelebrationLayer({
  kind = "motes",
  count,
  ms,
  id,
  paused,
  origin,
  delay = 0,
}: {
  kind?: "motes" | "confetti";
  count: number;
  /** How long it may stay once it starts, ms. */
  ms: number;
  /** A new id plays it again. */
  id: number | string;
  paused?: boolean;
  origin: "say" | "page";
  /** When it starts, ms after it is asked for (the finish: once the tick has drawn). */
  delay?: number;
}) {
  const [done, setDone] = useState<number | string | null>(null);
  const [started, setStarted] = useState<number | string | null>(delay > 0 ? null : id);
  useEffect(() => {
    if (count === 0) return;
    const a = window.setTimeout(() => setStarted(id), delay);
    const t = window.setTimeout(() => setDone(id), delay + ms);
    return () => {
      window.clearTimeout(a);
      window.clearTimeout(t);
    };
  }, [id, count, ms, delay]);
  // Cancelled by the patient: gone for good, never replayed.
  const [cancelled, setCancelled] = useState<number | string | null>(null);
  if (paused && cancelled !== id && count > 0) setCancelled(id);
  if (count === 0 || started !== id || done === id || cancelled === id) return null;
  return (
    <div className="sg-cele" aria-hidden="true" data-effect={kind} data-origin={origin} key={id}>
      {kind === "confetti"
        ? confetti(count).map((p, i) => (
            <i
              key={i}
              data-tone={p.tone}
              style={{ "--dx": `${p.dx}rem`, "--up": `${p.up}rem`, "--fall": `${p.fall}rem`, "--rot": `${p.rot}deg`, "--delay": `${p.delay}s`, "--time": `${p.time}s`, "--w": `${p.w}rem`, "--h": `${p.h}rem` } as CSSProperties}
            />
          ))
        : motes(count).map((m, i) => (
            <i key={i} data-tone={m.tone} style={{ "--dx": `${m.dx}rem`, "--dy": `${m.dy}rem`, "--delay": `${m.delay}s`, "--time": `${m.time}s`, "--size": `${m.size}rem` } as CSSProperties} />
          ))}
    </div>
  );
}
