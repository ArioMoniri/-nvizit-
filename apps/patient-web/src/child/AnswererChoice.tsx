"use client";
import { useI18n } from "@/i18n/context";
import type { AnswererRole } from "@/lib/schemas";

/** Two simple line figures (no emoji on this screen: it speaks to the adult as much as to the child). */
function Figure({ who }: { who: AnswererRole }) {
  return (
    <svg className="kid-choice__icon" viewBox="0 0 64 64" width={72} height={72} fill="none" stroke="currentColor" strokeWidth={3.5} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {who === "parent" ? (
        <>
          <circle cx="24" cy="14" r="7" />
          <path d="M12 54V36a12 12 0 0 1 24 0v18" />
          <circle cx="47" cy="30" r="5" />
          <path d="M39 54V46a8 8 0 0 1 16 0v8" />
        </>
      ) : (
        <>
          <circle cx="32" cy="20" r="9" />
          <path d="M18 56V46a14 14 0 0 1 28 0v10" />
          <path d="M27 20h.01M37 20h.01M28 24.5c2.5 2 5.5 2 8 0" />
        </>
      )}
    </svg>
  );
}

/**
 * "Soruları kim yanıtlayacak?": the first step of a paediatric visit. Two large tiles, icon and word;
 * the server lists who may be chosen (`options`) and records the choice.
 */
export function AnswererChoice({ options, busy, onChoose }: { options: readonly AnswererRole[]; busy: boolean; onChoose: (who: AnswererRole) => void }) {
  const { t } = useI18n();
  const hint = { parent: t.child.parentHint, child: t.child.childHint } as const;
  return (
    <section className="pw-panel kid-choice" aria-labelledby="kid-choice-title">
      <h1 id="kid-choice-title" className="kid-choice__title">
        {t.child.choiceTitle}
      </h1>
      <p className="kid-choice__lead">{t.child.choiceLead}</p>
      <div className="kid-choice__tiles" role="group" aria-labelledby="kid-choice-title">
        {options.map((who) => (
          <button key={who} type="button" className="kid-choice__tile" data-who={who} disabled={busy} onClick={() => onChoose(who)}>
            <Figure who={who} />
            <span className="kid-choice__name">{t.child[who]}</span>
            <span className="kid-choice__hint">{hint[who]}</span>
          </button>
        ))}
      </div>
    </section>
  );
}
