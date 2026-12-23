"use client";
import { useId, useRef, type KeyboardEvent, type ReactNode } from "react";

export type TabItem<V extends string = string> = { value: V; label: ReactNode; badge?: ReactNode; count?: ReactNode };

/**
 * Tabs for a long page (WAI-ARIA tabs, manual activation is not needed here: a tab shows its panel at once).
 * Arrow keys move between tabs, Home and End go to the ends; only the selected tab is in the tab order.
 * `children` renders the selected panel; the panel is labelled by its tab.
 */
export function Tabs<V extends string>({
  label,
  items,
  value,
  onChange,
  children,
  className,
}: {
  label: string;
  items: ReadonlyArray<TabItem<V>>;
  value: V;
  onChange: (v: V) => void;
  children: ReactNode;
  className?: string;
}) {
  const base = useId();
  const refs = useRef<Array<HTMLButtonElement | null>>([]);
  const current = Math.max(0, items.findIndex((i) => i.value === value));
  const go = (i: number) => {
    const n = (i + items.length) % items.length;
    onChange(items[n]!.value);
    refs.current[n]?.focus();
  };
  const onKey = (e: KeyboardEvent<HTMLButtonElement>) => {
    if (e.key === "ArrowRight" || e.key === "ArrowDown") go(current + 1);
    else if (e.key === "ArrowLeft" || e.key === "ArrowUp") go(current - 1);
    else if (e.key === "Home") go(0);
    else if (e.key === "End") go(items.length - 1);
    else return;
    e.preventDefault();
  };
  const tabId = (i: number) => `${base}-tab-${i}`;
  const panelId = `${base}-panel`;
  return (
    <div className={["ops-tabs", className].filter(Boolean).join(" ")}>
      <div className="ops-tabs__list" role="tablist" aria-label={label}>
        {items.map((item, i) => {
          const on = i === current;
          return (
            <button
              key={item.value}
              ref={(el) => {
                refs.current[i] = el;
              }}
              id={tabId(i)}
              type="button"
              role="tab"
              className={on ? "ops-tabs__tab is-on" : "ops-tabs__tab"}
              aria-selected={on}
              aria-controls={on ? panelId : undefined}
              tabIndex={on ? 0 : -1}
              onClick={() => onChange(item.value)}
              onKeyDown={onKey}
            >
              {item.label}
              {item.count !== undefined ? <span className="ops-tabs__count">{item.count}</span> : null}
              {item.badge !== undefined ? <span className="ops-tabs__badge">{item.badge}</span> : null}
            </button>
          );
        })}
      </div>
      <div className="ops-tabs__panel" role="tabpanel" id={panelId} aria-labelledby={tabId(current)} tabIndex={0}>
        {children}
      </div>
    </div>
  );
}
