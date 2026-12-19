"use client";
import { useEffect, useState, type CSSProperties } from "react";
import { motes } from "./celebrate";

/**
 * The celebration layer: where the few moving rewards are drawn. Today it holds the light motes of the
 * `full` level (soft discs that rise from the tick and fade); a further tier (the child mode's own
 * effects) plugs in here as another `kind`, behind the same gate. The layer comes before the host and
 * the text in the page, so it is never over her face, the question or a control; it takes no input,
 * makes no sound, and leaves at once when the patient starts to speak, type or touch. Decorative.
 */
export function CelebrationLayer({ kind = "motes", count, ms, id, paused, origin }: { kind?: "motes"; count: number; /** How long it may stay, ms. */ ms: number; /** A new id plays it again. */ id: number | string; paused?: boolean; origin: "say" | "page" }) {
  const [done, setDone] = useState<number | string | null>(null);
  useEffect(() => {
    if (count === 0) return;
    const t = window.setTimeout(() => setDone(id), ms);
    return () => window.clearTimeout(t);
  }, [id, count, ms]);
  // Cancelled by the patient: gone for good, never replayed.
  const [cancelled, setCancelled] = useState<number | string | null>(null);
  if (paused && cancelled !== id && count > 0) setCancelled(id);
  if (count === 0 || done === id || cancelled === id) return null;
  return (
    <div className="sg-cele" aria-hidden="true" data-effect={kind} data-origin={origin} key={id}>
      {motes(count).map((m, i) => (
        <i key={i} data-tone={m.tone} style={{ "--dx": `${m.dx}rem`, "--dy": `${m.dy}rem`, "--delay": `${m.delay}s`, "--time": `${m.time}s`, "--size": `${m.size}rem` } as CSSProperties} />
      ))}
    </div>
  );
}
