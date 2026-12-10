"use client";
import { useEffect, useRef, useState } from "react";
import { usePrefersReducedMotion } from "@onvizit/ui/motion";

export type TypewriterProps = {
  text: string;
  /** ms per word while catching up. */
  wordMs?: number;
  className?: string;
  as?: "p" | "h2" | "div";
  id?: string;
  /** Announce the full text politely once it is stable (questions); live transcripts use their own region. */
  announce?: boolean;
};

/**
 * Streams words as they arrive and highlights the latest one. When `text` grows (live STT)
 * only the new words animate. Under reduced motion the full text shows at once.
 */
export function Typewriter({ text, wordMs = 70, className, as: As = "p", id, announce = false }: TypewriterProps) {
  const words = text.split(/\s+/).filter(Boolean);
  const reduced = usePrefersReducedMotion();
  const [shown, setShown] = useState(0);
  const prevText = useRef(text);

  useEffect(() => {
    // A replaced (not extended) text restarts from the first word.
    if (!text.startsWith(prevText.current)) setShown(0);
    prevText.current = text;
  }, [text]);

  useEffect(() => {
    if (reduced || shown >= words.length) return;
    const t = window.setTimeout(() => setShown((s) => Math.min(words.length, s + 1)), wordMs);
    return () => window.clearTimeout(t);
  }, [reduced, shown, words.length, wordMs]);

  const visible = reduced ? words.length : Math.min(shown, words.length);
  return (
    <As className={["pw-typewriter", className].filter(Boolean).join(" ")} id={id}>
      <span aria-hidden="true">
        {words.slice(0, visible).map((w, i) => (
          <span key={i} className={i === visible - 1 ? "pw-typewriter__latest" : undefined}>
            {w}
            {i < visible - 1 ? " " : ""}
          </span>
        ))}
        {visible < words.length ? <span className="pw-typewriter__caret" /> : null}
      </span>
      <span className="pw-sr-only" aria-live={announce ? "polite" : undefined}>
        {text}
      </span>
    </As>
  );
}
