"use client";
import { useState } from "react";
import { useI18n } from "@/i18n/context";
import { STAR } from "./star";
import type { ChildMode, SessionState } from "@/lib/schemas";
import { STAR_STEPS, starsDone } from "./childMode";


/**
 * The child's progress cue: five steps on a path, filled as the questions go (never backwards, never a
 * number or a percent). Playful: stars. Teen: the same path with plain dots, no star and no colour play.
 */
export function StarPath({ state, mode }: { state: SessionState; mode: Exclude<ChildMode, "off"> }) {
  const { t } = useI18n();
  const now = starsDone(state.progress.fraction, state.screen);
  const [peak, setPeak] = useState(now);
  if (now > peak) setPeak(now);
  return (
    <div className="kid-path" data-mode={mode} role="img" aria-label={t.child.starPath(peak, STAR_STEPS)}>
      {Array.from({ length: STAR_STEPS }, (_, i) => (
        <span key={i} className="kid-path__step" data-done={i < peak ? "true" : undefined} data-now={i === peak ? "true" : undefined} aria-hidden="true">
          {mode === "playful" ? (
            <svg viewBox="0 0 24 24" width={28} height={28}>
              <path d={STAR} />
            </svg>
          ) : (
            <span className="kid-path__dot" />
          )}
        </span>
      ))}
    </div>
  );
}
