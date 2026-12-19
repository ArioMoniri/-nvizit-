"use client";
import { useEffect, useState } from "react";
import { useI18n } from "@/i18n/context";
import { STAR } from "./star";

export const CELEBRATE_MS = 1800;
/** With the child cheer clip the moment stays long enough for her to clap (the clip claps from about 1 s to 4 s). */
export const CHEER_MS = 3600;
export const REWARD_MS = 900;
/** The child cheer clip (owner decision 80): white background, no audio track; shown only for `cheer_expression: "clap"`. */
export const CLAP_CLIP = "/child/clap.mp4";

/**
 * The moment `id` is shown for `ms`, once. A component mounted together with its moment (the section-complete
 * moment mounts on the very render that counts it) shows it at once; id 0 is "no moment yet".
 */
function useShown(id: number, ms: number): number | null {
  const [shown, setShown] = useState<number | null>(id > 0 ? id : null);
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
 * `cheer` is the server's `presentation.cheer_expression`: with `clap` (playful, celebrations at full) she
 * claps in a small circle beside the line, muted; never under reduced motion or on a low-power kiosk.
 */
export function SectionCelebrate({ id, cheer = null, lowPower = false }: { id: number; cheer?: "clap" | null; lowPower?: boolean }) {
  const { t } = useI18n();
  const clap = cheer === "clap" && !lowPower;
  const shown = useShown(id, clap ? CHEER_MS : CELEBRATE_MS);
  return (
    <div className="kid-celebrate-slot" role="status" aria-live="polite">
      {shown != null ? (
        <div className="kid-celebrate" key={shown} data-cheer={clap ? "clap" : undefined}>
          <span className="kid-celebrate__stars" aria-hidden="true">
            {Array.from({ length: 6 }, (_, i) => (
              <svg key={i} viewBox="0 0 24 24" width={26} height={26} style={{ ["--i" as string]: i }}>
                <path d={STAR} />
              </svg>
            ))}
          </span>
          {clap ? (
            <span className="kid-cheer" aria-hidden="true">
              <video className="kid-cheer__clip" src={CLAP_CLIP} autoPlay muted playsInline preload="auto" disablePictureInPicture />
            </span>
          ) : null}
          <span className="kid-celebrate__text">
            <p className="kid-celebrate__title">{t.child.sectionDone.title}</p>
            <p className="kid-celebrate__body">{t.child.sectionDone.body}</p>
          </span>
        </div>
      ) : null}
    </div>
  );
}
