"use client";
import { useEffect, useMemo, useRef } from "react";
import { usePrefersReducedMotion } from "@onvizit/ui";
import { splitSentences } from "@/lib/readAlong";

/**
 * A text as sentences: the one being read carries `aria-current` and a highlight, and is kept in view
 * (a jump instead of a glide under reduced motion). The text itself is unchanged. Used by the read-back's
 * "Dinle" and by the research passage (with `className="pw-passage"`: large type, one line per sentence).
 */
export function ReadAlongText({ text, current, lang, className }: { text: string; current: number | null; lang: string; className?: string }) {
  const sentences = useMemo(() => splitSentences(text), [text]);
  const reduced = usePrefersReducedMotion();
  const refs = useRef<(HTMLSpanElement | null)[]>([]);
  useEffect(() => {
    if (current === null) return;
    refs.current[current]?.scrollIntoView({ block: "nearest", behavior: reduced ? "auto" : "smooth" });
  }, [current, reduced]);
  return (
    <p className={className ? `pw-readback-text ${className}` : "pw-readback-text"} lang={lang}>
      {sentences.map((s, i) => (
        <span
          key={i}
          ref={(el) => {
            refs.current[i] = el;
          }}
          className={i === current ? "pw-readalong pw-readalong--current" : "pw-readalong"}
          aria-current={i === current ? "true" : undefined}
        >
          {s}
        </span>
      ))}
    </p>
  );
}
