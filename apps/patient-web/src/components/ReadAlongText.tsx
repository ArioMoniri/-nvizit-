"use client";
import { memo, useCallback, useEffect, useMemo, useRef, type KeyboardEvent, type ReactNode } from "react";
import { usePrefersReducedMotion } from "@onvizit/ui";
import { splitSentences } from "@/lib/readAlong";
import type { ReadPosition } from "@/lib/charAlign";

/** How long the guide leaves the text alone after the patient scrolls it themselves. */
export const USER_SCROLL_HOLD_MS = 4000;

/**
 * A text read aloud, as sentences. The sentence being read carries `aria-current` and a soft band; with a
 * letter-level `position` (hooks/useReadAloud.ts) the word being said is marked, the letters already said in
 * it are stronger and the letters being said this instant are emphasised. The text itself never changes,
 * and nothing is announced while it moves (no live region: the voice is already speaking).
 *
 * The guide keeps the line being read in view: it scrolls only when that line leaves the middle of the view
 * (a jump instead of a glide under reduced motion), and leaves the text alone for a few seconds after the
 * patient scrolls it themselves; scrolling past the voice is reported (`onScrollAhead`). With `onSentence`
 * each sentence is a button: a tap (or Enter) reads again from there.
 *
 * Used by the read-back's "Dinle", the research consent text and the research passage (with
 * `className="pw-passage"`: large type, one line per sentence; there `current` is the pace guide's line).
 */
export function ReadAlongText({
  text,
  current,
  position = null,
  lang,
  className,
  onSentence,
  onScrollAhead,
  hint,
  subscribe,
}: {
  text: string;
  /** The sentence being read when there is no letter-level position (the passage's pace guide). */
  current: number | null;
  position?: ReadPosition | null;
  lang: string;
  className?: string;
  /** "Read again from here" on a tap of sentence `i`. */
  onSentence?: (i: number) => void;
  onScrollAhead?: () => void;
  /** Shown under the text when sentences can be tapped. */
  hint?: string;
  /** Every frame's position (hooks/useReadAloud.ts): the letters of the word being said follow it without a
   *  render; `position` itself changes once a word. */
  subscribe?: (fn: (p: ReadPosition) => void) => () => void;
}) {
  const sentences = useMemo(() => splitSentences(text), [text]);
  const starts = useMemo(() => {
    const out: number[] = [];
    let at = 0;
    for (const s of sentences) {
      out.push(at);
      at += s.length;
    }
    return out;
  }, [sentences]);
  const reduced = usePrefersReducedMotion();
  const root = useRef<HTMLParagraphElement>(null);
  const userScrolled = useRef(-Infinity);
  const ours = useRef(false);
  const on = position ? position.sentence : current;

  // The patient's own scrolling: the guide holds back, and scrolling past the voice is reported.
  useEffect(() => {
    const mark = () => {
      if (!ours.current) userScrolled.current = performance.now();
    };
    const onScroll = () => {
      if (ours.current || performance.now() - userScrolled.current > 600) return;
      const cur = root.current?.querySelector<HTMLElement>("[data-ra-cur]") ?? root.current?.querySelector<HTMLElement>("[aria-current='true']");
      if (!cur) return;
      const box = cur.getBoundingClientRect();
      const view = viewport(root.current!);
      if (box.bottom < view.top) onScrollAhead?.();
    };
    window.addEventListener("wheel", mark, { passive: true });
    window.addEventListener("touchmove", mark, { passive: true });
    window.addEventListener("keydown", mark);
    window.addEventListener("scroll", onScroll, { passive: true, capture: true });
    return () => {
      window.removeEventListener("wheel", mark);
      window.removeEventListener("touchmove", mark);
      window.removeEventListener("keydown", mark);
      window.removeEventListener("scroll", onScroll, { capture: true });
    };
  }, [onScrollAhead]);

  // The guide: the line being read stays in the middle band of the view. Checked when the voice reaches a
  // new line of text (not every word), and moved only when that line has left the band.
  const wordAt = position?.word?.[0] ?? null;
  const lastLine = useRef<number | null>(null);
  useEffect(() => {
    if (on === null || on === undefined) {
      lastLine.current = null;
      return;
    }
    if (performance.now() - userScrolled.current < USER_SCROLL_HOLD_MS) return;
    const el = root.current?.querySelector<HTMLElement>("[data-ra-cur]") ?? root.current?.querySelector<HTMLElement>(`[data-ra-s="${on}"]`);
    if (!el) return;
    const line = el.offsetTop;
    if (line === lastLine.current) return;
    lastLine.current = line;
    const box = el.getBoundingClientRect();
    const view = viewport(root.current!);
    const band = (view.bottom - view.top) * 0.2;
    if (box.top >= view.top + band && box.bottom <= view.bottom - band) return;
    ours.current = true;
    el.scrollIntoView({ block: "center", behavior: reduced ? "auto" : "smooth" });
    window.setTimeout(() => (ours.current = false), reduced ? 50 : 600);
  }, [on, wordAt, reduced]);

  // The letters said and being said in the current word, every frame, by class only.
  useEffect(() => {
    if (!subscribe) return;
    let last = "";
    let lastWord: Element | null = null;
    return subscribe((p) => {
      // the media time this frame's letters stand for (read by the e2e check of the ±80 ms follow)
      root.current?.setAttribute("data-ra-ms", String(Math.round(p.ms)));
      // A new word's letters arrive with React's render, a frame or more after the voice reached it, and carry
      // the letters as they stood at that render: when the word on the page changes, they are set again from this
      // frame's position, not left at the render's until the next letter (C-MED v1.0.1 gate: the letter lit was
      // the render's, not the voice's, on about 5% of frames).
      const word = root.current?.querySelector("[data-ra-cur]") ?? null;
      const key = `${p.now[0]}:${p.now[1]}`;
      if (key === last && word === lastWord) return;
      last = key;
      lastWord = word;
      root.current?.querySelectorAll<HTMLElement>("[data-ra-cur] [data-k]").forEach((el) => {
        const k = Number(el.dataset.k);
        el.className = k < p.now[0] ? "pw-ra-said" : k <= p.now[1] ? "pw-ra-letters" : "";
      });
    });
  }, [subscribe]);

  const tap = useCallback((i: number) => onSentence?.(i), [onSentence]);
  const cls = ["pw-readback-text", "pw-readalong-text", className].filter(Boolean).join(" ");
  return (
    <>
      <p ref={root} className={cls} lang={lang} data-ra-letters={position ? "" : undefined}>
        {sentences.map((s, i) => (
          <Sentence
            key={i}
            index={i}
            text={s}
            offset={starts[i]!}
            current={i === on}
            position={i === on ? position : null}
            onTap={onSentence ? tap : undefined}
          />
        ))}
      </p>
      {onSentence && hint ? <p className="pw-readalong-hint">{hint}</p> : null}
    </>
  );
}

/** The nearest scrolling box of `el`, or the window. */
function viewport(el: HTMLElement): { top: number; bottom: number } {
  for (let p = el.parentElement; p; p = p.parentElement) {
    const o = getComputedStyle(p).overflowY;
    if ((o === "auto" || o === "scroll") && p.scrollHeight > p.clientHeight) {
      const r = p.getBoundingClientRect();
      return { top: r.top, bottom: r.bottom };
    }
  }
  return { top: 0, bottom: window.innerHeight };
}

const Sentence = memo(function Sentence({
  index,
  text,
  offset,
  current,
  position,
  onTap,
}: {
  index: number;
  text: string;
  offset: number;
  current: boolean;
  position: ReadPosition | null;
  onTap?: (i: number) => void;
}) {
  const cls = current ? "pw-readalong pw-readalong--current" : "pw-readalong";
  const tappable = onTap
    ? {
        role: "button" as const,
        tabIndex: 0,
        onClick: () => onTap(index),
        onKeyDown: (e: KeyboardEvent) => {
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            onTap(index);
          }
        },
      }
    : {};
  return (
    <span className={cls} data-ra-s={index} aria-current={current ? "true" : undefined} {...tappable}>
      {position ? <Letters text={text} offset={offset} position={position} /> : text}
    </span>
  );
});

/** The sentence being read, word by word: said, the word being said (its letters said and being said), to come. */
function Letters({ text, offset, position }: { text: string; offset: number; position: ReadPosition }) {
  const parts: ReactNode[] = [];
  let at = 0;
  for (const m of text.matchAll(/\S+/gu)) {
    const ws = m.index;
    const we = ws + m[0].length;
    if (ws > at) parts.push(text.slice(at, ws));
    const g0 = offset + ws;
    const g1 = offset + we;
    const word = position.word;
    if (word && word[0] === g0) {
      // one span a letter: their classes follow the voice every frame (ReadAlongText's subscription)
      parts.push(
        <span key={ws} className="pw-ra-w pw-ra-w--now" data-ra-cur="">
          {Array.from(m[0], (ch, q) => {
            const k = g0 + q;
            return (
              <span key={q} data-k={k} className={k < position.now[0] ? "pw-ra-said" : k <= position.now[1] ? "pw-ra-letters" : ""}>
                {ch}
              </span>
            );
          })}
        </span>,
      );
    } else {
      parts.push(
        <span key={ws} className={g1 <= Math.max(0, position.char) && position.char >= 0 ? "pw-ra-w pw-ra-w--said" : "pw-ra-w"}>
          {m[0]}
        </span>,
      );
    }
    at = we;
  }
  if (at < text.length) parts.push(text.slice(at));
  return <>{parts}</>;
}
