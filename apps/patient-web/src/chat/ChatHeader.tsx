"use client";
import { useState } from "react";
import { Icon } from "@onvizit/ui";
import { useI18n } from "@/i18n/context";
import { sectionFill, SECTIONS, type Section } from "@/lib/journey";
import type { SessionState } from "@/lib/schemas";

/** Questions left at which the header says "Birkaç soru kaldı". */
export const FEW_LEFT = 3;

/**
 * Anlatım · Sorular · Özet as three thin bars (never backwards when the estimate grows), with a count
 * inside the questions section ("Sorular 3/8") and "Birkaç soru kaldı" near the end. Never a percent.
 */
export function ChatProgress({ state }: { state: SessionState }) {
  const { t } = useI18n();
  const now = sectionFill(state.screen, state.progress.fraction);
  const [peak, setPeak] = useState(now);
  if (SECTIONS.some((s) => now[s] > peak[s])) {
    setPeak(Object.fromEntries(SECTIONS.map((s) => [s, Math.max(now[s], peak[s])])) as Record<Section, number>);
  }
  const { answered, estimated_total: total } = state.progress;
  const asking = state.screen === "question" && total > 0; // never a count on the RED core
  const shown = Math.min(answered + 1, total);
  const few = asking && total - answered <= FEW_LEFT;
  // Eyebrow: the section now, and "n / N" only while the server counts questions (never invented).
  const current = SECTIONS.find((s) => peak[s] > 0 && peak[s] < 1) ?? [...SECTIONS].reverse().find((s) => peak[s] > 0) ?? SECTIONS[0];
  const section = state.screen === "question" ? "questions" : current;
  return (
    <div className="pw-progress">
      <p className="chatx-eyebrow" aria-hidden="true">
        <span className="chatx-eyebrow__section">{t.chat.sections[section]}</span>
        {asking ? <span className="chatx-eyebrow__count"> · {t.chatx.count(shown, total)}</span> : null}
      </p>
      <ol className="pw-legend pw-legend--header" aria-label={t.chat.progress}>
        {SECTIONS.map((s) => {
          const f = Math.min(1, Math.max(0, peak[s]));
          const st = f >= 1 ? "done" : f > 0 ? "now" : undefined;
          return (
            <li key={s} className={st ? `is-${st}` : undefined} data-section={s} aria-current={st === "now" ? "step" : undefined}>
              <span className="pw-legend__name">
                {t.chat.sections[s]}
                {s === "questions" && asking ? <span className="pw-legend__count"> · {t.chat.count(shown, total)}</span> : null}
              </span>
              <span className="pw-legend__bar" aria-hidden="true">
                <span className="pw-legend__fill" style={{ transform: `scaleX(${f})` }} />
              </span>
              {st ? <span className="pw-sr-only"> ({st === "done" ? t.chat.sectionDone : t.chat.sectionNow})</span> : null}
            </li>
          );
        })}
      </ol>
      {few ? <p className="pw-progress__few">{t.chat.fewLeft}</p> : null}
    </div>
  );
}

/** The assistant's voice on/off (in the composer's "+" helpers). */
export function SpeakerToggle({ on, onChange }: { on: boolean; onChange: (on: boolean) => void }) {
  const { t } = useI18n();
  return (
    <button type="button" className="pw-textsize glass-pill glass-interactive" aria-pressed={on} onClick={() => onChange(!on)}>
      <Icon name={on ? "speaker" : "speaker-off"} size={24} />
      {t.chat.speaker}
    </button>
  );
}

/** "Sustur" in the header while the assistant speaks (always one tap away). */
export function StopSpeaking({ onStop }: { onStop: () => void }) {
  const { t } = useI18n();
  return (
    <button type="button" className="pw-textsize glass-pill glass-interactive" onClick={onStop}>
      <Icon name="stop" size={24} />
      {t.chat.stopSpeaking}
    </button>
  );
}
