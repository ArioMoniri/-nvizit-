"use client";
import { useState } from "react";
import { Icon } from "@onvizit/ui";
import { useI18n } from "@/i18n/context";
import { sectionFill, SECTIONS, type Section } from "@/lib/journey";
import type { SessionState } from "@/lib/schemas";

/** Anlatım · Sorular · Özet as three thin bars; never goes backwards when the estimate grows. */
export function ChatProgress({ state }: { state: SessionState }) {
  const { t } = useI18n();
  const now = sectionFill(state.screen, state.progress.fraction);
  const [peak, setPeak] = useState(now);
  if (SECTIONS.some((s) => now[s] > peak[s])) {
    setPeak(Object.fromEntries(SECTIONS.map((s) => [s, Math.max(now[s], peak[s])])) as Record<Section, number>);
  }
  return (
    <ol className="pw-legend pw-legend--header" aria-label={t.chat.progress}>
      {SECTIONS.map((s) => {
        const f = Math.min(1, Math.max(0, peak[s]));
        const state = f >= 1 ? "done" : f > 0 ? "now" : undefined;
        return (
          <li key={s} className={state ? `is-${state}` : undefined} data-section={s} aria-current={state === "now" ? "step" : undefined}>
            {t.chat.sections[s]}
            <span className="pw-legend__bar" aria-hidden="true">
              <span className="pw-legend__fill" style={{ transform: `scaleX(${f})` }} />
            </span>
            {state ? <span className="pw-sr-only"> ({state === "done" ? t.chat.sectionDone : t.chat.sectionNow})</span> : null}
          </li>
        );
      })}
    </ol>
  );
}

/** The assistant's voice on/off; a toggle button like "Yazıyı büyüt". */
export function SpeakerToggle({ on, onChange }: { on: boolean; onChange: (on: boolean) => void }) {
  const { t } = useI18n();
  return (
    <button type="button" className="pw-textsize glass-pill glass-interactive" aria-pressed={on} onClick={() => onChange(!on)}>
      <Icon name={on ? "speaker" : "speaker-off"} size={24} />
      {t.chat.speaker}
    </button>
  );
}
