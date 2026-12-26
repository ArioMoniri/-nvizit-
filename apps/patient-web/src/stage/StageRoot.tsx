"use client";
import { useState, type CSSProperties, type ReactNode, type Ref } from "react";
import { usePrefersReducedMotion } from "@onvizit/ui";
import { dirOf } from "@/i18n";
import { useI18n } from "@/i18n/context";
import { useIconLevel, useTextLevel } from "@/lib/textSize";

/** A weak device (few cores or little memory) or a reduced-motion setting: plain blur, short fades, no lens. */
export function lowPower(): boolean {
  if (typeof navigator === "undefined") return false;
  const n = navigator as Navigator & { deviceMemory?: number };
  return (typeof n.hardwareConcurrency === "number" && n.hardwareConcurrency <= 2) || (typeof n.deviceMemory === "number" && n.deviceMemory <= 2);
}

export type StageKind = "pip" | "call" | "hv" | "done";

/**
 * The page never moves sideways. The portrait column scrolls vertically (`overflow-y: auto`), and with that its
 * `overflow-x: clip` computes to `hidden`, which is still a scroll container: a focus move during an entrance
 * (a card or a key that slides in) can scroll the page sideways and leave the whole stage shifted off the screen
 * (seen on a loaded machine: 44 px at 360 px wide). `scrollLeft` 0 is the start edge in both directions (ltr and
 * the Arabic rtl), so the page is put back there at once.
 */
export function holdSideways(e: { currentTarget: HTMLElement }): void {
  const el = e.currentTarget;
  if (el.scrollLeft !== 0) el.scrollLeft = 0;
}

/**
 * The page of the stage view: one neutral page colour, one warm light low on the page that swells a little
 * with the patient's voice, and the logo once, small. `dir` mirrors the whole layout for Arabic.
 */
export function StageRoot({
  stage,
  m,
  by,
  sheet,
  kb,
  alt,
  col,
  level = 0,
  vars,
  label,
  rootRef,
  flags,
  children,
}: {
  stage: StageKind;
  /** The screen within the stage (geometry differs for a few). */
  m?: string;
  by?: "col" | null;
  sheet?: string | null;
  kb?: boolean;
  alt?: boolean;
  col?: boolean;
  /** 0..1, the patient's voice. */
  level?: number;
  vars?: Record<string, string>;
  label: string;
  rootRef?: Ref<HTMLDivElement>;
  /** Further `data-` states of the page (quiet after a red flag, the celebration level, thinking). */
  flags?: Record<string, string | undefined>;
  children: (opts: { lens: boolean; /** Reduced motion or a weak device: nothing flies. */ still: boolean }) => ReactNode;
}) {
  const { t, lang } = useI18n();
  const reduced = usePrefersReducedMotion();
  const [weak] = useState(lowPower);
  const low = weak || reduced;
  // the patient's own sizes for this session (textSize.ts): the text and the answer pictures
  const tz = useTextLevel();
  const iz = useIconLevel();
  return (
    <div
      ref={rootRef}
      className="stg"
      dir={dirOf(lang)}
      lang={lang}
      role="region"
      aria-label={label}
      data-stage={stage}
      data-m={m}
      data-by={by ?? undefined}
      data-sheet={sheet ?? undefined}
      data-kb={kb ? "" : undefined}
      data-alt={alt ? "" : undefined}
      data-col={col ? "" : undefined}
      data-power={low ? "low" : undefined}
      data-tz={tz || undefined}
      data-iz={iz || undefined}
      {...Object.fromEntries(Object.entries(flags ?? {}).map(([k, v]) => [`data-${k}`, v]))}
      style={{ "--lv": level.toFixed(3), ...vars } as CSSProperties}
      onScroll={holdSideways}
    >
      <div className="sg-light" aria-hidden="true" />
      <div className="sg-actor sg-rest" aria-hidden="true" />
      {/* her corner place in the video hand-over, measured by the view (useStageLayout.ts) */}
      <div className="sg-actor sg-rest sg-rest--mini" aria-hidden="true" />
      {/* the room a question is given above the answer cards (a lead line and two lines of the question), measured by the view */}
      <div className="sg-sayref" aria-hidden="true" />
      {children({ lens: !low, still: low })}
      <div className="sg-foot" data-testid="vivax-mark">
        {/* eslint-disable-next-line @next/next/no-img-element -- a bundled logo, shown once and small */}
        <img src="/stage/logo.png" alt="" />
        <span>{t.stage.brand}</span>
      </div>
    </div>
  );
}

/** The host's line with its words lit in time with her voice (spoken words in ink, coming words in grey). */
export function Words({ text, lit, className }: { text: string; lit: number; className: string }) {
  const words = text.split(/\s+/).filter(Boolean);
  // One copy of the sentence (walkthrough item 11): the words themselves, read whole by a screen reader
  // (plain spans, no hidden duplicate); lighting a word only changes its class, so nothing is announced again.
  return (
    <span className={className || undefined}>
      {words.map((w, i) => (
        <span key={i} className={i < lit ? "sg-w is-on" : "sg-w"}>
          {i ? ` ${w}` : w}
        </span>
      ))}
    </span>
  );
}
