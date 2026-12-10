"use client";
import { useRef, type KeyboardEvent } from "react";
import { Icon } from "../internal/icons";
import { cx } from "../internal/cx";

export type InputMode = "voice" | "text";

export type ModeSwitchProps = {
  value: InputMode;
  onChange: (mode: InputMode) => void;
  labels?: { voice: string; text: string; group: string };
  size?: "md" | "lg";
  className?: string;
};

/** Sesli ⇄ Yazılı toggle. Radio-group semantics with arrow-key support. */
export function ModeSwitch({ value, onChange, labels = { voice: "Sesli", text: "Yazılı", group: "Yanıt biçimi" }, size = "lg", className }: ModeSwitchProps) {
  const refs = useRef<Record<InputMode, HTMLButtonElement | null>>({ voice: null, text: null });
  const modes: InputMode[] = ["voice", "text"];
  const onKey = (e: KeyboardEvent) => {
    if (["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(e.key)) {
      e.preventDefault();
      const next: InputMode = value === "voice" ? "text" : "voice";
      onChange(next);
      refs.current[next]?.focus();
    }
  };
  return (
    <div role="radiogroup" aria-label={labels.group} className={cx("ov-mode", `ov-mode--${size}`, className)} data-value={value}>
      <span className="ov-mode__thumb" aria-hidden="true" />
      {modes.map((mode) => (
        <button
          key={mode}
          ref={(el) => {
            refs.current[mode] = el;
          }}
          type="button"
          role="radio"
          aria-checked={value === mode}
          tabIndex={value === mode ? 0 : -1}
          className={cx("ov-mode__opt", value === mode && "is-selected")}
          onClick={() => onChange(mode)}
          onKeyDown={onKey}
        >
          <Icon name={mode === "voice" ? "mic" : "keyboard"} size={20} />
          <span>{labels[mode]}</span>
        </button>
      ))}
    </div>
  );
}
