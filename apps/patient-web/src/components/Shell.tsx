"use client";
import { useRef, type ReactNode } from "react";
import { useI18n } from "@/i18n/context";
import { useLargeText } from "@/lib/textSize";
import { BrandMark } from "@onvizit/ui/brand";

export type Wash = "ambient" | "calm";

/**
 * Booth frame: platform mark, a centre slot and a right-side control slot, a single focal main region,
 * and a soft colour-blob wash behind everything. `ambient` drifts slowly (idle P1); `calm` is still.
 * `layout="chat"` fixes the frame to the viewport: glass header, scrolling transcript, docked composer.
 */
export function Shell({
  right,
  center,
  children,
  wash = "calm",
  textToggle = false,
  layout = "page",
}: {
  right?: ReactNode;
  center?: ReactNode;
  children: ReactNode;
  wash?: Wash;
  /** Show the "Yazıyı büyüt" toggle (patient screens). */
  textToggle?: boolean;
  layout?: "page" | "chat";
}) {
  const [large] = useLargeText();
  const { t } = useI18n();
  return (
    <div className="pw-shell ambient" data-text={large ? "large" : undefined} data-layout={layout}>
      <div className="pw-wash" data-wash={wash} aria-hidden="true">
        <span className="pw-wash__blob pw-wash__blob--a" />
        <span className="pw-wash__blob pw-wash__blob--b" />
        <span className="pw-wash__blob pw-wash__blob--c" />
      </div>
      <header className={layout === "chat" ? "pw-top pw-top--chat glass-chrome" : "pw-top"}>
        {/* The Önvizit logo (owner decision 156): the orb is the body of the Ö; static in the header. */}
        <span className="pw-brand" lang="tr">
          <BrandMark variant="wordmark" className="pw-brand__wm" size={layout === "chat" ? 28 : 32} />
        </span>
        {center ? <div className="pw-top__center">{center}</div> : null}
        <div className="pw-top__right">
          {textToggle ? <TextSizeToggle /> : null}
          {right}
          {/* Owner rule (v1.0.1): the Vivax name and logo on every screen, at the header's inline end, as on the stage. */}
          <span className="pw-vivax" data-testid="vivax-mark">
            {/* eslint-disable-next-line @next/next/no-img-element -- a bundled logo, shown once and small */}
            <img src="/stage/logo.png" alt="" />
            <span>{t.stage.brand}</span>
          </span>
        </div>
      </header>
      <main id="main" className="pw-main" tabIndex={-1}>
        {children}
      </main>
    </div>
  );
}

/**
 * Low-vision text size as a compact pair "A− | A+": büyüt scales the booth text about 1.25× (the
 * maximum), küçült steps back to the default (never smaller). The end of the range is marked with
 * aria-disabled (the button stays focusable). Persists for this patient's session.
 */
export function TextSizeToggle() {
  const [large, setLarge] = useLargeText();
  const { t } = useI18n();
  return (
    <div className="pw-textsize-pair glass-pill" role="group" aria-label={t.textSize.group}>
      <button
        type="button"
        className="pw-textsize pw-textsize--less glass-interactive"
        aria-disabled={!large}
        onClick={() => large && setLarge(false)}
      >
        <span className="pw-textsize__glyph" aria-hidden="true">
          A−
        </span>
        <span className="pw-sr-only">{t.textSize.smaller}</span>
      </button>
      <button type="button" className="pw-textsize glass-interactive" aria-pressed={large} aria-disabled={large} onClick={() => !large && setLarge(true)}>
        <span className="pw-textsize__glyph" aria-hidden="true">
          A+
        </span>
        <span className="pw-textsize__label">{t.textSize.label}</span>
      </button>
    </div>
  );
}

export interface LanguageOption {
  code: string;
  /** The language's own name. */
  name: string;
  dir?: "ltr" | "rtl";
  reviewed?: boolean;
}

/**
 * Session language. One option is shown as a label, not a control (a one-option switch looks broken);
 * more become a radiogroup (arrow keys move and select). `draftLabel` marks unreviewed translations
 * and is for staff screens only.
 */
export function LanguageSelect({
  languages,
  value,
  onChange,
  label,
  labelledBy,
  draftLabel,
}: {
  languages: readonly LanguageOption[];
  value: string;
  onChange?: (code: string) => void;
  label: string;
  /** Id of a visible label; `label` then only names the static form. */
  labelledBy?: string;
  draftLabel?: string;
}) {
  const refs = useRef<(HTMLButtonElement | null)[]>([]);
  const current = languages.find((l) => l.code === value) ?? languages[0];
  const draft = (l: LanguageOption) =>
    draftLabel && l.reviewed === false ? (
      <span className="pw-lang__draft" lang="tr" dir="ltr">
        {draftLabel}
      </span>
    ) : null;
  if (!current) return null;
  if (languages.length === 1 || !onChange) {
    return (
      <p className="pw-lang pw-lang--single glass-pill">
        <span className="pw-sr-only">{label}: </span>
        <span lang={current.code} dir={current.dir}>
          {current.name}
        </span>
        {draft(current)}
      </p>
    );
  }
  const move = (from: number, step: number) => {
    const i = (from + step + languages.length) % languages.length;
    const next = languages[i];
    if (!next) return;
    onChange(next.code);
    refs.current[i]?.focus();
  };
  return (
    <div
      className="pw-lang glass-pill"
      role="radiogroup"
      aria-label={labelledBy ? undefined : label}
      aria-labelledby={labelledBy}
    >
      {languages.map((l, i) => {
        const on = l.code === current.code;
        return (
          <button
            key={l.code}
            ref={(el) => {
              refs.current[i] = el;
            }}
            type="button"
            role="radio"
            aria-checked={on}
            tabIndex={on ? 0 : -1}
            className={on ? "is-on" : undefined}
            onClick={() => onChange(l.code)}
            onKeyDown={(e) => {
              // Arrow keys follow the visual order, which flips under RTL.
              const rtl = getComputedStyle(e.currentTarget).direction === "rtl";
              if (e.key === "ArrowDown" || e.key === (rtl ? "ArrowLeft" : "ArrowRight")) move(i, 1);
              else if (e.key === "ArrowUp" || e.key === (rtl ? "ArrowRight" : "ArrowLeft")) move(i, -1);
              else return;
              e.preventDefault();
            }}
          >
            <span lang={l.code} dir={l.dir}>
              {l.name}
            </span>
            {draft(l)}
          </button>
        );
      })}
    </div>
  );
}

export function ScreenHead({ meta, title, body, id }: { meta?: string; title: ReactNode; body?: ReactNode; id?: string }) {
  return (
    <div className="pw-head">
      {meta ? <p className="pw-meta pw-dotlabel">{meta}</p> : null}
      <h1 className="pw-title" id={id} tabIndex={-1}>
        {title}
      </h1>
      {body ? <p className="pw-lead">{body}</p> : null}
    </div>
  );
}
