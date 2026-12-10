"use client";
import { useEffect, useMemo, useRef, useState, type ElementType } from "react";
import { usePrefersReducedMotion } from "../motion";
import { cx } from "../internal/cx";

export type TypewriterProps = {
  /** Text received so far. Grows as the stream delivers words. */
  text: string;
  /** True while more words may arrive: shows the soft caret and sets aria-busy. */
  streaming?: boolean;
  /**
   * Index of the word being spoken by TTS. When given, that word is highlighted.
   * When omitted, the last revealed word is highlighted while streaming.
   */
  spokenIndex?: number;
  /** Highlight the last spoken word. Defaults to true. */
  highlight?: boolean;
  /** Pace when several words arrive at once (ms per word). */
  wordIntervalMs?: number;
  as?: ElementType;
  size?: "body" | "booth" | "display";
  className?: string;
  onRevealed?: () => void;
};

const tokenize = (t: string) => t.split(/(\s+)/).filter((s) => s.length > 0);

/** Reveals streamed words one by one with a soft caret, like someone talking. */
export function Typewriter({
  text,
  streaming = false,
  spokenIndex,
  highlight = true,
  wordIntervalMs = 55,
  as: As = "p",
  size = "booth",
  className,
  onRevealed,
}: TypewriterProps) {
  const reduced = usePrefersReducedMotion();
  const tokens = useMemo(() => tokenize(text), [text]);
  const wordCount = useMemo(() => tokens.filter((t) => !/^\s+$/.test(t)).length, [tokens]);
  const [revealed, setRevealed] = useState(reduced ? wordCount : 0);
  const prevText = useRef(text);
  const doneRef = useRef(onRevealed);
  doneRef.current = onRevealed;

  // A new utterance (text not extending the previous one) restarts the reveal.
  useEffect(() => {
    if (!text.startsWith(prevText.current)) setRevealed(0);
    prevText.current = text;
  }, [text]);

  useEffect(() => {
    if (reduced) {
      setRevealed(wordCount);
      return;
    }
    if (revealed >= wordCount) {
      if (!streaming && wordCount > 0) doneRef.current?.();
      return;
    }
    const backlog = wordCount - revealed;
    const step = backlog > 12 ? Math.ceil(backlog / 6) : 1;
    const t = window.setTimeout(() => setRevealed((r) => Math.min(wordCount, r + step)), wordIntervalMs);
    return () => window.clearTimeout(t);
  }, [revealed, wordCount, reduced, streaming, wordIntervalMs]);

  const lit = spokenIndex ?? (streaming ? revealed - 1 : -1);
  let w = -1;
  return (
    <As className={cx("ov-tw", `ov-tw--${size}`, reduced && "is-static", className)} aria-live="polite" aria-busy={streaming || revealed < wordCount}>
      {tokens.map((tok, i) => {
        if (/^\s+$/.test(tok)) return <span key={i}>{tok}</span>;
        w += 1;
        const visible = w < revealed;
        return (
          <span key={i} className={cx("ov-tw__word", visible ? "is-in" : "is-pending", highlight && w === lit && visible && "is-lit")}>
            {tok}
          </span>
        );
      })}
      {streaming || revealed < wordCount ? <span className="ov-tw__caret" aria-hidden="true" /> : null}
    </As>
  );
}
