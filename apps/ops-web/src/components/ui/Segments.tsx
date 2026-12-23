"use client";
import { useRef, type KeyboardEvent } from "react";

export type Segment<V extends string> = { value: V; label: string; count?: string };

/**
 * A compact segmented control (owner decision 150: a 32 px squircle track, no pills), as a radio group: arrow
 * keys move and choose, Home and End go to the ends, only the chosen one is in the tab order. A segment may
 * carry a count (mono), read as part of its name ("Taslak bekleyen 6").
 */
export function Segments<V extends string>({ label, options, value, onChange, className }: { label: string; options: ReadonlyArray<Segment<V>>; value: V; onChange: (v: V) => void; className?: string }) {
  const refs = useRef<Array<HTMLButtonElement | null>>([]);
  const current = Math.max(0, options.findIndex((o) => o.value === value));
  const go = (i: number) => {
    const n = (i + options.length) % options.length;
    onChange(options[n]!.value);
    refs.current[n]?.focus();
  };
  const onKey = (e: KeyboardEvent<HTMLButtonElement>) => {
    if (e.key === "ArrowRight" || e.key === "ArrowDown") go(current + 1);
    else if (e.key === "ArrowLeft" || e.key === "ArrowUp") go(current - 1);
    else if (e.key === "Home") go(0);
    else if (e.key === "End") go(options.length - 1);
    else return;
    e.preventDefault();
  };
  return (
    <div role="radiogroup" aria-label={label} className={["ops-seg", className].filter(Boolean).join(" ")}>
      {options.map((o, i) => {
        const on = i === current;
        return (
          <button
            key={o.value}
            ref={(el) => {
              refs.current[i] = el;
            }}
            type="button"
            role="radio"
            aria-checked={on}
            tabIndex={on ? 0 : -1}
            className={on ? "ops-seg__opt is-on" : "ops-seg__opt"}
            onClick={() => onChange(o.value)}
            onKeyDown={onKey}
          >
            {o.label}
            {o.count !== undefined ? <span className="ops-seg__n"> {o.count}</span> : null}
          </button>
        );
      })}
    </div>
  );
}
