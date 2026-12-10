"use client";
import { useState } from "react";
import { VoiceOrb } from "@onvizit/ui";
import { tr } from "@/i18n/tr";
import type { Screen, SessionState } from "@/lib/schemas";
import { encouragement, journeyValue, sectionFill, SECTIONS, type Section } from "@/lib/journey";
import { ProgressRing } from "./ProgressRing";
import { usePresence, type PresenceStore } from "./presence";

export interface CallBarProps {
  screen: Screen;
  state: SessionState;
  store: PresenceStore;
  /** An answer is in flight: the assistant is "thinking". */
  busy: boolean;
}

/**
 * Persistent assistant presence for P4/P5/P6, like a calm live call: the voice orb reacts to the
 * question clip and the microphone, the segmented ring shows the journey, one line of status and
 * one line of gentle encouragement. Never a countdown, never pressure.
 */
export function CallBar({ screen, state, store, busy }: CallBarProps) {
  const p = usePresence(store);
  const orbState = busy ? "thinking" : p.state;
  const level = busy ? 0 : p.level;

  // Monotone ring: an estimate that grows never makes progress go backwards.
  const now = sectionFill(screen, state.progress.fraction);
  const [peak, setPeak] = useState(now);
  if (SECTIONS.some((s) => now[s] > peak[s])) {
    setPeak(Object.fromEntries(SECTIONS.map((s) => [s, Math.max(now[s], peak[s])])) as Record<Section, number>);
  }

  const caption = busy ? tr.presence.thinking : (p.caption ?? tr.presence.state[orbState]);
  const isQuestion = screen === "question";
  const minutes = state.time_left_s != null ? Math.max(1, Math.ceil(state.time_left_s / 60)) : null;
  const cheer = isQuestion ? tr.presence.cheer[encouragement(state.progress.answered, state.progress.fraction)] : tr.presence.stage[screen === "narrative" ? "narrative" : "confirm"];
  const valueText = isQuestion ? tr.question.progress(state.progress.answered, state.progress.estimated_total) : tr.presence.sectionNow(tr.presence.sections.story);

  return (
    <aside className="pw-callbar glass-chrome" aria-label={tr.presence.region} data-state={orbState}>
      <ProgressRing fill={peak} value={journeyValue(peak)} label={tr.question.progressLabel} valueText={valueText} size={124}>
        <VoiceOrb size={84} showLabel={false} level={level} state={orbState} labels={{ ...tr.presence.state }} />
      </ProgressRing>
      <div className="pw-callbar__text">
        <p className="pw-dotlabel">{tr.presence.name}</p>
        <p className="pw-callbar__caption">{caption}</p>
        <p className="pw-callbar__cheer">{cheer}</p>
      </div>
      <div className="pw-callbar__side">
        {isQuestion ? (
          <p className="pw-callbar__count">{tr.question.progress(state.progress.answered, state.progress.estimated_total)}</p>
        ) : null}
        {isQuestion && minutes != null ? <p className="pw-callbar__time">{tr.question.timeLeft(minutes)}</p> : null}
        <ol className="pw-legend" aria-label={tr.presence.sectionsLabel}>
          {SECTIONS.map((s) => (
            <li key={s} className={peak[s] >= 1 ? "is-done" : peak[s] > 0 ? "is-now" : undefined} data-section={s}>
              {tr.presence.sections[s]}
              <span className="pw-legend__bar" aria-hidden="true">
                <span className="pw-legend__fill" style={{ transform: `scaleX(${Math.min(1, Math.max(0, peak[s]))})` }} />
              </span>
              {peak[s] >= 1 ? <span className="pw-sr-only"> ({tr.presence.sectionDone})</span> : null}
            </li>
          ))}
        </ol>
      </div>
    </aside>
  );
}
