"use client";
import { useEffect, useState } from "react";
import { useI18n } from "@/i18n/context";
import { STAR } from "./star";

export const CELEBRATE_MS = 1800;
export const REWARD_MS = 900;

function useShown(id: number, ms: number): number | null {
  const [shown, setShown] = useState<number | null>(null);
  const [prev, setPrev] = useState(id);
  if (id !== prev) {
    setPrev(id);
    setShown(id > 0 ? id : null);
  }
  useEffect(() => {
    if (shown == null) return;
    const timer = window.setTimeout(() => setShown(null), ms);
    return () => window.clearTimeout(timer);
  }, [shown, ms]);
  return shown;
}

/**
 * One star that pops beside the answer tray after a question whose decoration says `reward: "star"`.
 * Decorative only (hidden from assistive technology), CSS motion, no sound.
 */
export function RewardStar({ id }: { id: number }) {
  const shown = useShown(id, REWARD_MS);
  return shown == null ? null : (
    <span className="kid-reward" key={shown} aria-hidden="true">
      <svg viewBox="0 0 24 24" width={44} height={44}>
        <path d={STAR} />
      </svg>
    </span>
  );
}

/**
 * The section-complete moment in playful mode: one calm line and a short ring of stars (CSS only, no
 * sound, no flashing: one slow fade and drift). Still under reduced motion and on a low-power kiosk.
 */
export function SectionCelebrate({ id }: { id: number }) {
  const { t } = useI18n();
  const shown = useShown(id, CELEBRATE_MS);
  return (
    <div className="kid-celebrate-slot" role="status" aria-live="polite">
      {shown != null ? (
        <div className="kid-celebrate" key={shown}>
          <span className="kid-celebrate__stars" aria-hidden="true">
            {Array.from({ length: 6 }, (_, i) => (
              <svg key={i} viewBox="0 0 24 24" width={26} height={26} style={{ ["--i" as string]: i }}>
                <path d={STAR} />
              </svg>
            ))}
          </span>
          <p className="kid-celebrate__title">{t.child.sectionDone.title}</p>
          <p className="kid-celebrate__body">{t.child.sectionDone.body}</p>
        </div>
      ) : null}
    </div>
  );
}
