"use client";
import { useRef, type KeyboardEvent } from "react";
import { cx } from "../internal/cx";

export type SegmentOption<V extends string = string> = { value: V; label: string; disabled?: boolean };

export type SegmentedControlProps<V extends string = string> = {
  /** Accessible name of the group, e.g. "Zaman aralığı". */
  label: string;
  options: ReadonlyArray<SegmentOption<V>>;
  value: V;
  onChange: (value: V) => void;
  size?: "md" | "lg";
  className?: string;
};

/** Radio-group semantics; arrow keys move and select, Home/End jump. Selected thumb slides. */
export function SegmentedControl<V extends string = string>({ label, options, value, onChange, size = "md", className }: SegmentedControlProps<V>) {
  const refs = useRef<Array<HTMLButtonElement | null>>([]);
  const enabled = options.map((o, i) => (o.disabled ? -1 : i)).filter((i) => i >= 0);
  const current = Math.max(0, options.findIndex((o) => o.value === value));

  const move = (to: number) => {
    const opt = options[to];
    if (!opt) return;
    onChange(opt.value);
    refs.current[to]?.focus();
  };

  const onKeyDown = (e: KeyboardEvent<HTMLButtonElement>) => {
    const pos = enabled.indexOf(current);
    let next: number | undefined;
    if (e.key === "ArrowRight" || e.key === "ArrowDown") next = enabled[(pos + 1) % enabled.length];
    else if (e.key === "ArrowLeft" || e.key === "ArrowUp") next = enabled[(pos - 1 + enabled.length) % enabled.length];
    else if (e.key === "Home") next = enabled[0];
    else if (e.key === "End") next = enabled[enabled.length - 1];
    if (next !== undefined) {
      e.preventDefault();
      move(next);
    }
  };

  return (
    <div
      role="radiogroup"
      aria-label={label}
      className={cx("ov-seg", `ov-seg--${size}`, className)}
      style={{ ["--seg-count" as string]: options.length, ["--seg-index" as string]: current }}
    >
      <span className="ov-seg__thumb" aria-hidden="true" />
      {options.map((o, i) => {
        const selected = o.value === value;
        return (
          <button
            key={o.value}
            ref={(el) => {
              refs.current[i] = el;
            }}
            type="button"
            role="radio"
            aria-checked={selected}
            tabIndex={selected ? 0 : -1}
            disabled={o.disabled}
            className={cx("ov-seg__opt", selected && "is-selected")}
            onClick={() => onChange(o.value)}
            onKeyDown={onKeyDown}
          >
            {o.label}
          </button>
        );
      })}
    </div>
  );
}
