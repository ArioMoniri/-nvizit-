"use client";

export type VoiceOrbProps = {
  /** 0..1 live input level. */
  level: number;
  state: "idle" | "connecting" | "listening" | "speaking";
  label: string;
  size?: number;
};

/** Live audio level: a calm orb plus a 5-bar waveform. Purely visual; `label` carries the state. */
export function VoiceOrb({ level, state, label, size = 132 }: VoiceOrbProps) {
  const l = Math.max(0, Math.min(1, level));
  const bars = [0.55, 0.8, 1, 0.8, 0.55];
  return (
    <div className="pw-orb" data-state={state} role="img" aria-label={label} style={{ width: size, height: size }}>
      <span className="pw-orb__halo" style={{ transform: `scale(${1 + l * 0.35})` }} aria-hidden="true" />
      <span className="pw-orb__core" aria-hidden="true">
        {bars.map((b, i) => (
          <span key={i} className="pw-orb__bar" style={{ transform: `scaleY(${0.25 + Math.min(1, l * b * 1.6) * 0.75})` }} />
        ))}
      </span>
    </div>
  );
}
