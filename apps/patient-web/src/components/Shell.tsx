import type { ReactNode } from "react";
import { tr } from "@/i18n/tr";

/** Booth frame: platform mark, one right-side control slot, a single focal main region. */
export function Shell({ right, children, tone = "default" }: { right?: ReactNode; children: ReactNode; tone?: "default" | "alarm" }) {
  return (
    <div className="pw-shell" data-tone={tone}>
      <header className="pw-top">
        <span className="pw-brand">
          <span className="pw-brand__mark" aria-hidden="true" />
          {tr.platform}
        </span>
        {right ? <div className="pw-top__right">{right}</div> : null}
      </header>
      <main id="main" className="pw-main" tabIndex={-1}>
        {children}
      </main>
    </div>
  );
}

/** Language selector. Türkçe is the only implemented language; the control is ready for more. */
export function LanguageSelect({ value = "tr", onChange }: { value?: "tr"; onChange?: (v: "tr") => void }) {
  const langs = [{ code: "tr" as const, label: tr.language.tr }];
  return (
    <div className="pw-lang" role="radiogroup" aria-label={tr.language.label}>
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
      {meta ? <p className="pw-meta">{meta}</p> : null}
      <h1 className="pw-title" id={id}>
        {title}
      </h1>
      {body ? <p className="pw-lead">{body}</p> : null}
    </div>
  );
}
