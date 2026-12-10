"use client";
import { useEffect, useId, useMemo, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { useDialog, useMounted } from "../internal/useDialog";
import { usePrefersReducedMotion } from "../motion";
import { usePresence } from "../internal/usePresence";
import { Icon } from "../internal/icons";

export type CommandItem = {
  id: string;
  label: string;
  group?: string;
  hint?: ReactNode;
  keywords?: ReadonlyArray<string>;
  onSelect: () => void;
};

export type CommandPaletteProps = {
  open: boolean;
  onClose: () => void;
  items: ReadonlyArray<CommandItem>;
  label?: string;
  placeholder?: string;
  emptyText?: string;
};

const norm = (s: string) => s.toLocaleLowerCase("tr-TR").normalize("NFD").replace(/[̀-ͯ]/g, "");

/** ⌘K palette: combobox + listbox, arrow keys, Enter to run, Escape to close. Turkish-aware matching. */
export function CommandPalette({ open, onClose, items, label = "Komut ara", placeholder = "Sayfa, hasta kimliği veya komut ara", emptyText = "Eşleşen sonuç yok" }: CommandPaletteProps) {
  const panel = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const mounted = useMounted();
  const reduced = usePrefersReducedMotion();
  const { rendered, closing } = usePresence(open, reduced ? 0 : 120);
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const listId = useId();
  useDialog(open, onClose, panel, input);

  useEffect(() => {
    if (open) {
      setQuery("");
      setActive(0);
    }
  }, [open]);

  const results = useMemo(() => {
    const q = norm(query.trim());
    if (!q) return items;
    return items.filter((it) => [it.label, it.group ?? "", ...(it.keywords ?? [])].some((s) => norm(s).includes(q)));
  }, [items, query]);

  const run = (it: CommandItem | undefined) => {
    if (!it) return;
    onClose();
    it.onSelect();
  };

  const onKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setActive((a) => (results.length ? (a + 1) % results.length : 0));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActive((a) => (results.length ? (a - 1 + results.length) % results.length : 0));
    } else if (e.key === "Enter") {
      e.preventDefault();
      run(results[active]);
    }
  };

  if (!mounted || !rendered) return null;
  let lastGroup: string | undefined;
  return createPortal(
    <div className="ov-layer ov-layer--center" data-state={closing ? "closing" : "open"}>
      <div className="ov-scrim" onClick={onClose} />
          <div ref={panel} className="ov-cmdk" role="dialog" aria-modal="true" aria-label={label}>
            <div className="ov-cmdk__input-row">
              <Icon name="search" size={20} />
              <input
                ref={input}
                className="ov-cmdk__input"
                role="combobox"
                aria-expanded="true"
                aria-controls={listId}
                aria-autocomplete="list"
                aria-activedescendant={results[active] ? `${listId}-${results[active]!.id}` : undefined}
                aria-label={label}
                placeholder={placeholder}
                value={query}
                onChange={(e) => {
                  setQuery(e.target.value);
                  setActive(0);
                }}
                onKeyDown={onKeyDown}
              />
              <kbd className="ov-kbd">Esc</kbd>
            </div>
            <ul id={listId} role="listbox" aria-label={label} className="ov-cmdk__list">
              {results.length === 0 ? (
                <li className="ov-cmdk__empty" role="presentation">
                  {emptyText}
                </li>
              ) : (
                results.map((it, i) => {
                  const showGroup = it.group && it.group !== lastGroup;
                  lastGroup = it.group;
                  return (
                    <li key={it.id} role="presentation">
                      {showGroup ? (
                        <div className="ov-cmdk__group" aria-hidden="true">
                          {it.group}
                        </div>
                      ) : null}
                      <div
                        id={`${listId}-${it.id}`}
                        role="option"
                        aria-selected={i === active}
                        className="ov-cmdk__item"
                        onMouseMove={() => setActive(i)}
                        onClick={() => run(it)}
                      >
                        <span>{it.label}</span>
                        {it.hint ? <span className="ov-cmdk__hint">{it.hint}</span> : null}
                      </div>
                    </li>
                  );
                })
              )}
            </ul>
          </div>
    </div>,
    document.body,
  );
}
