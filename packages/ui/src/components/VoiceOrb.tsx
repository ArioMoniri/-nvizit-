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
  /**
   * "mini": a small "thinking" orb for a chat bubble (layered conic colour, slow turn, gentle breath).
   * Decorative there (aria-hidden): the caller keeps its own `role="status"` text.
   */
  variant?: "full" | "mini";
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
export function VoiceOrb({ level = 0, state, size = 160, labels, showLabel = true, className, variant = "full" }: VoiceOrbProps) {
  if (variant === "mini") {
    // Our own drawing; the layered-orb look is inspired by 21st.dev "Siri Orb" (no code copied).
    return (
      <span className={cx("ov-orb ov-orb--mini", className)} data-state={state} aria-hidden="true">
        <span className="ov-orb__stage" style={{ width: size, height: size }}>
          <span className="ov-orb__swirl" />
          <span className="ov-orb__swirl ov-orb__swirl--2" />
          <span className="ov-orb__glint" />
        </span>
      </span>
    );
  }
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
