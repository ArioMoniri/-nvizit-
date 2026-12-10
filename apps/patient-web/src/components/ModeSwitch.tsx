"use client";
import type { Mode } from "@/lib/schemas";
import { tr } from "@/i18n/tr";

export type ModeSwitchProps = {
  mode: Mode;
  onChange: (mode: Mode) => void;
  disabled?: boolean;
  voiceAvailable?: boolean;
};

/** Sesli ⇄ Yazılı, visible on every patient screen. */
export function ModeSwitch({ mode, onChange, disabled, voiceAvailable = true }: ModeSwitchProps) {
  const opts: { value: Mode; label: string }[] = [
    { value: "voice", label: tr.mode.voice },
    { value: "typed", label: tr.mode.typed },
  ];
  return (
    <div className="pw-mode" role="radiogroup" aria-label={tr.mode.label}>
      {opts.map((o) => (
        <button
          key={o.value}
          type="button"
          role="radio"
          aria-checked={mode === o.value}
          className={mode === o.value ? "is-on" : undefined}
          disabled={disabled || (o.value === "voice" && !voiceAvailable)}
          onClick={() => mode !== o.value && onChange(o.value)}
        >
          <span aria-hidden="true" className={`pw-mode__icon pw-mode__icon--${o.value}`} />
          {o.label}
        </button>
      ))}
    </div>
  );
}
