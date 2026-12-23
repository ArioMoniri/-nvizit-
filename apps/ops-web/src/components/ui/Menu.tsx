"use client";
/**
 * A menu button (WAI-ARIA menu pattern) on the panel's glass: the button opens a floating menu and focus moves to
 * its first item; arrow keys move between items, Home and End go to the ends, Escape or Tab closes it and focus
 * goes back to the button; a click elsewhere closes it. Items are `MenuItem`s, optionally in labelled
 * `MenuGroup`s; a disabled item stays reachable by keyboard and says so.
 */
import { createContext, useContext, useEffect, useId, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { Glass } from "./Glass";

const ITEMS = '[role="menuitem"], [role="menuitemcheckbox"]';
/** Closes the open menu and gives focus back to its button (an item closes it before it acts). */
const MenuClose = createContext<() => void>(() => undefined);

export function MenuButton({ label, content, className, children, align = "end" }: { label: string; content: ReactNode; className?: string; children: ReactNode; align?: "start" | "end" }) {
  const [open, setOpen] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLElement>(null);
  const id = useId();
  const items = () => [...(menu.current?.querySelectorAll<HTMLElement>(ITEMS) ?? [])];
  const close = (focus = true) => {
    setOpen(false);
    if (focus) button.current?.focus();
  };
  useEffect(() => {
    if (!open) return;
    items()[0]?.focus();
    const onDown = (e: PointerEvent) => {
      const t = e.target as Node;
      if (!menu.current?.contains(t) && !button.current?.contains(t)) setOpen(false);
    };
    document.addEventListener("pointerdown", onDown);
    return () => document.removeEventListener("pointerdown", onDown);
  }, [open]);
  const onKey = (e: KeyboardEvent<HTMLElement>) => {
    const list = items();
    const at = list.indexOf(document.activeElement as HTMLElement);
    let next: number | null = null;
    if (e.key === "ArrowDown") next = (at + 1) % list.length;
    else if (e.key === "ArrowUp") next = (at - 1 + list.length) % list.length;
    else if (e.key === "Home") next = 0;
    else if (e.key === "End") next = list.length - 1;
    else if (e.key === "Escape") {
      e.preventDefault();
      close();
      return;
    } else if (e.key === "Tab") {
      close(false);
      return;
    }
    if (next === null) return;
    e.preventDefault();
    list[next]?.focus();
  };
  const onButtonKey = (e: KeyboardEvent<HTMLButtonElement>) => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      setOpen(true);
    }
  };
  return (
    <div className="ops-menuwrap">
      <button
        ref={button}
        type="button"
        className={className ?? "ops-btn ops-btn--secondary"}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={open ? id : undefined}
        onClick={() => setOpen((x) => !x)}
        onKeyDown={onButtonKey}
      >
        {content}
      </button>
      {open ? (
        <Glass ref={menu} id={id} role="menu" aria-label={label} className={`ops-menu ops-menu--${align}`} onKeyDown={onKey}>
          <MenuClose.Provider value={close}>{children}</MenuClose.Provider>
        </Glass>
      ) : null}
    </div>
  );
}

export function MenuGroup({ label, children }: { label: string; children: ReactNode }) {
  const id = useId();
  return (
    <div role="group" aria-labelledby={id} className="ops-menu__group">
      <p id={id} className="ops-menu__label">
        {label}
      </p>
      {children}
    </div>
  );
}

export function MenuItem({ children, onSelect, disabled = false, checked }: { children: ReactNode; onSelect: () => void; disabled?: boolean; checked?: boolean }) {
  const close = useContext(MenuClose);
  const check = checked !== undefined;
  return (
    <button
      type="button"
      role={check ? "menuitemcheckbox" : "menuitem"}
      aria-checked={check ? checked : undefined}
      aria-disabled={disabled || undefined}
      tabIndex={-1}
      className="onp-menuitem"
      onClick={() => {
        if (disabled) return;
        // A checkbox item keeps the menu open; an action closes it first.
        if (!check) close();
        onSelect();
      }}
    >
      {check ? <span className="ops-menu__check" aria-hidden="true">{checked ? "✓" : ""}</span> : null}
      {children}
    </button>
  );
}
