"use client";
import { useEffect, useRef } from "react";
import { usePrefersReducedMotion } from "@onvizit/ui";

/**
 * The T.C. number as 11 digit slots across the column (owner feedback on the T.C. screen): rounded cells,
 * the typed digits large in their cells, the next cell lit (a caret), the filled ones tinted, a small gap
 * after the 3rd, 6th and 9th digit (3-3-3-2) to help reading. A digit pops in; a refused number shakes the
 * row once. Reduced motion: neither. Decision 9: the number is not masked. Screen readers hear only the
 * label (`role="img"`), the same line as before; the cells are presentational.
 */
export function TcSlots({ digits, length, label, shake }: { digits: string; length: number; label: string; shake: number }) {
  const row = useRef<HTMLDivElement>(null);
  const reduced = usePrefersReducedMotion();
  // Only a new refusal shakes (not the row coming back with an older count, e.g. after the session start sent
  // the patient back to the number).
  const seen = useRef(shake);
  useEffect(() => {
    const el = row.current;
    const fresh = shake !== seen.current;
    seen.current = shake;
    if (!fresh || !shake || reduced || !el || typeof el.animate !== "function") return;
    const a = el.animate(
      [
        { transform: "translateX(0)" },
        { transform: "translateX(-0.5rem)" },
        { transform: "translateX(0.45rem)" },
        { transform: "translateX(-0.3rem)" },
        { transform: "translateX(0.18rem)" },
        { transform: "translateX(0)" },
      ],
      { duration: 380, easing: "cubic-bezier(.36,.07,.19,.97)" },
    );
    return () => a.cancel();
  }, [shake, reduced]);
  return (
    <div className="sg-tc" ref={row} role="img" aria-label={label} data-slots={length} data-shake={shake || undefined}>
      {Array.from({ length }, (_, i) => {
        const filled = i < digits.length;
        // A new key when a cell fills, so its pop plays once (CSS, on mount).
        return (
          <i key={filled ? `f${i}` : `e${i}`} className={filled ? "is-f" : i === digits.length ? "is-c" : ""} data-g={i === 3 || i === 6 || i === 9 ? "" : undefined}>
            {filled ? digits[i] : null}
          </i>
        );
      })}
    </div>
  );
}
