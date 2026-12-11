"use client";
import type { CSSProperties } from "react";
import { cx } from "../internal/cx";
import { Icon, type IconName } from "../internal/icons";

export type VoiceOrbState = "idle" | "listening" | "thinking" | "speaking";

export type VoiceOrbProps = {
  /** Live microphone (listening) or playback (speaking) level, 0..1. */
  level?: number;
  state: VoiceOrbState;
  size?: number;
  /** Override the spoken state names. */
  labels?: Partial<Record<VoiceOrbState, string>>;
  /** Show the state name under the orb (a polite live region). */
  showLabel?: boolean;
  className?: string;
  /**
   * "mini": a small orb for a chat avatar or a "thinking" bubble (layered conic colour). Decorative there
   * (aria-hidden): the caller keeps its own text. Only thinking and speaking minis move.
   */
  variant?: "full" | "mini";
  /** While speaking, the orb is a button: a tap stops the voice at once (barge-in). */
  onInterrupt?: () => void;
  /** Accessible name of that button ("Konuşmayı durdur"). */
  stopLabel?: string;
};

const defaultLabels: Record<VoiceOrbState, string> = {
  idle: "Hazır",
  listening: "Sizi dinliyorum",
  thinking: "Düşünüyorum",
  speaking: "Konuşuyorum",
};

/** The static cue under reduced motion (and in forced colours): one glyph per state. */
const ICONS: Record<VoiceOrbState, IconName> = { idle: "dot", listening: "mic", thinking: "spark", speaking: "speaker" };

/**
 * A calm, living voice orb. Layered colour turns slowly inside a glass sphere; each state has its own
 * colours and pace: idle breathes, listening swells with the microphone, thinking turns faster, speaking
 * swells with the playback level. Under reduced motion nothing moves: only the state colour and an icon.
 * Transform, opacity and filter only (kiosk GPU). Our own drawing; the layered look is inspired by
 * 21st.dev "Siri Orb" (no code copied).
 */
export function VoiceOrb({ level = 0, state, size = 160, labels, showLabel = true, className, variant = "full", onInterrupt, stopLabel }: VoiceOrbProps) {
  if (variant === "mini") {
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
  const style = { width: size, height: size, "--level": live.toFixed(3), "--orb-size": `${size}px` } as CSSProperties;
  const inner = (
    <>
      <span className="ov-orb__aura" />
      <span className="ov-orb__body">
        <span className="ov-orb__swirl" />
        <span className="ov-orb__swirl ov-orb__swirl--2" />
        <span className="ov-orb__glint" />
      </span>
      <span className="ov-orb__icon" aria-hidden="true">
        <Icon name={ICONS[state]} size={Math.max(16, Math.round(size * 0.26))} />
      </span>
    </>
  );
  const interruptible = state === "speaking" && !!onInterrupt;
  return (
    <div className={cx("ov-orb", className)} data-state={state}>
      {interruptible ? (
        <button type="button" className="ov-orb__stage ov-orb__stage--button" style={style} aria-label={stopLabel ?? text} onClick={onInterrupt}>
          {inner}
        </button>
      ) : (
        <div className="ov-orb__stage" role="img" aria-label={text} style={style}>
          {inner}
        </div>
      )}
      {showLabel ? (
        <p className="ov-orb__label" aria-live="polite">
          {text}
        </p>
      ) : null}
    </div>
  );
}
