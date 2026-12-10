"use client";
import type { ReactNode } from "react";
import { tr } from "@/i18n/tr";
import { useLargeText } from "@/lib/textSize";

export type Wash = "ambient" | "calm" | "call";

/**
 * Booth frame: platform mark, one right-side control slot, a single focal main region, and a
 * soft colour-blob wash behind everything. `ambient` drifts slowly (idle P1); the others are still.
 */
export function Shell({
  right,
  children,
  tone = "default",
  wash = "calm",
  textToggle = false,
}: {
  right?: ReactNode;
  children: ReactNode;
  tone?: "default" | "alarm";
  wash?: Wash;
  /** Show the "Yazıyı büyüt" toggle (patient screens). */
  textToggle?: boolean;
}) {
  const [large] = useLargeText();
  return (
    <div className="pw-shell ambient" data-tone={tone} data-text={large ? "large" : undefined}>
      <div className="pw-wash" data-wash={wash} aria-hidden="true">
        <span className="pw-wash__blob pw-wash__blob--a" />
        <span className="pw-wash__blob pw-wash__blob--b" />
        <span className="pw-wash__blob pw-wash__blob--c" />
      </div>
      <header className="pw-top">
        <span className="pw-brand glass-pill">
          <span className="pw-brand__mark" aria-hidden="true" />
          {tr.platform}
        </span>
        {right || textToggle ? (
          <div className="pw-top__right">
            {textToggle ? <TextSizeToggle /> : null}
            {right}
          </div>
        ) : null}
      </header>
      <main id="main" className="pw-main" tabIndex={-1}>
        {children}
      </main>
    </div>
  );
}

/** Low-vision toggle: scales the booth text about 1.25×; persists for this patient's session. */
export function TextSizeToggle() {
  const [large, setLarge] = useLargeText();
  return (
    <button type="button" className="pw-textsize glass-pill glass-interactive" aria-pressed={large} onClick={() => setLarge(!large)}>
      <span className="pw-textsize__glyph" aria-hidden="true">
        A+
      </span>
      {tr.textSize.label}
    </button>
  );
}

/** Session language. Türkçe is the only implemented language, so it is shown as a label, not a control
 * (a one-option switch looks broken). Add languages here and it becomes a radiogroup. */
export function LanguageSelect({ value = "tr", onChange }: { value?: "tr"; onChange?: (v: "tr") => void }) {
  const langs = [{ code: "tr" as const, label: tr.language.tr }];
  const [only] = langs;
  if (langs.length === 1 && only) {
    return (
      <p className="pw-lang pw-lang--single glass-pill">
        <span className="pw-sr-only">{tr.language.label}: </span>
        {only.label}
      </p>
    );
  }
  return (
    <div className="pw-lang glass-pill" role="radiogroup" aria-label={tr.language.label}>
      {langs.map((l) => (
        <button key={l.code} type="button" role="radio" aria-checked={value === l.code} className={value === l.code ? "is-on" : undefined} onClick={() => onChange?.(l.code)}>
          {l.label}
        </button>
      ))}
    </div>
  );
}

export function ScreenHead({ meta, title, body, id }: { meta?: string; title: ReactNode; body?: ReactNode; id?: string }) {
  return (
    <div className="pw-head">
      {meta ? <p className="pw-meta pw-dotlabel">{meta}</p> : null}
      <h1 className="pw-title" id={id}>
        {title}
      </h1>
      {body ? <p className="pw-lead">{body}</p> : null}
    </div>
  );
}
