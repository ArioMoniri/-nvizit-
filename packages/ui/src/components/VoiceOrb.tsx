"use client";
import { cx } from "../internal/cx";

export type VoiceOrbState = "idle" | "listening" | "thinking" | "speaking";

export type VoiceOrbProps = {
  /** Live microphone (listening) or playback (speaking) level, 0..1. */
  level?: number;
  state: VoiceOrbState;
  size?: number;
  /** Override the spoken state names. */
  labels?: Partial<Record<VoiceOrbState, string>>;
  /** Show the state name under the orb. */
  showLabel?: boolean;
  className?: string;
};

const defaultLabels: Record<VoiceOrbState, string> = {
  idle: "Hazır",
  listening: "Sizi dinliyorum",
  thinking: "Düşünüyorum",
  speaking: "Konuşuyorum",
};

/**
 * Live voice visual. The core and halo scale with `level` (mic while listening, playback while speaking);
 * thinking shows a slow shimmer; idle breathes. Under reduced motion only the state colour and label change.
 */
export function VoiceOrb({ level = 0, state, size = 160, labels, showLabel = true, className }: VoiceOrbProps) {
  const l = Number.isFinite(level) ? Math.min(1, Math.max(0, level)) : 0;
  const live = state === "listening" || state === "speaking" ? l : 0;
  const text = { ...defaultLabels, ...labels }[state];
  return (
    <div className={cx("ov-orb", className)} data-state={state}>
      <div
        className="ov-orb__stage"
        role="img"
        aria-label={text}
        style={{ width: size, height: size, ["--level" as string]: live.toFixed(3) }}
      >
        <span className="ov-orb__halo" />
        <span className="ov-orb__ring ov-orb__ring--1" />
        <span className="ov-orb__ring ov-orb__ring--2" />
        <span className="ov-orb__core">
          <span className="ov-orb__sheen" />
        </span>
      </div>
      {showLabel ? (
        <p className="ov-orb__label" aria-live="polite">
          {text}
        </p>
      ) : null}
    </div>
  );
}
