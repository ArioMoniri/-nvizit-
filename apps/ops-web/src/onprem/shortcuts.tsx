"use client";
/**
 * Keyboard shortcuts of Önvizit Yönetim (owner request: keyboard-first). Outside a field and with no
 * Ctrl/⌘/Alt held: `?` opens the list, `g` then a letter opens a page (`g a` Ayarlar). `/` and Ctrl/⌘+K open
 * the search (search/GlobalSearch). Ctrl/⌘+S saves on Ayarlar (screens/onprem/Settings). Escape closes the open
 * panel, menu or dialog. Nothing here is captured while a field has the focus, so typing is never taken.
 */
import { useEffect, useId, useRef } from "react";
import { Glass } from "@/components/ui";
import { useI18n, type MessageKey } from "./i18n";
import { hasRole, PANEL_PAGES } from "./nav";

/** `g` + letter → page id. */
export const GO_KEYS: ReadonlyArray<{ key: string; page: string }> = [
  { key: "h", page: "genel-bakis" },
  { key: "b", page: "baglantilar" },
  { key: "r", page: "bildirimler" },
  { key: "k", page: "kayitlar" },
  { key: "i", page: "izler" },
  { key: "s", page: "sorular" },
  { key: "f", page: "formlar" },
  { key: "a", page: "ayarlar" },
  { key: "e", page: "adresler" },
  { key: "t", page: "test-hastalari" },
  { key: "u", page: "hesaplar" },
];

/** A field, or something that takes keys itself: shortcuts leave it alone. */
export function takesKeys(target: EventTarget | null): boolean {
  const el = target as HTMLElement | null;
  if (!el || !el.tagName) return false;
  return el.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(el.tagName) || el.closest("[role=dialog], [role=listbox], [role=menu]") !== null;
}

export function usePanelShortcuts(roles: ReadonlyArray<string>, openHelp: () => void, navigate: (href: string) => void = (href) => window.location.assign(href)) {
  const pending = useRef<number | null>(null);
  useEffect(() => {
    const clear = () => {
      if (pending.current !== null) window.clearTimeout(pending.current);
      pending.current = null;
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.ctrlKey || e.metaKey || e.altKey || e.defaultPrevented || takesKeys(e.target)) return;
      if (pending.current !== null) {
        const go = GO_KEYS.find((g) => g.key === e.key.toLocaleLowerCase("en"));
        clear();
        const page = go ? PANEL_PAGES.find((p) => p.id === go.page) : undefined;
        if (page && hasRole(roles, page.roles)) {
          e.preventDefault();
          navigate(page.href);
        }
        return;
      }
      if (e.key === "?") {
        e.preventDefault();
        openHelp();
      } else if (e.key === "g") {
        pending.current = window.setTimeout(clear, 1500);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("keydown", onKey);
      clear();
    };
  }, [roles, openHelp, navigate]);
}

/** The list of shortcuts: a modal dialog, focus kept inside, Escape or the button closes it. */
export function ShortcutsDialog({ onClose }: { onClose: () => void }) {
  const { t } = useI18n();
  const title = useId();
  const box = useRef<HTMLElement>(null);
  const opener = useRef<Element | null>(typeof document === "undefined" ? null : document.activeElement);
  useEffect(() => {
    box.current?.querySelector<HTMLElement>("button")?.focus();
    const back = opener.current;
    return () => {
      if (back instanceof HTMLElement) back.focus();
    };
  }, []);
  const rows: Array<[string[], MessageKey | string]> = [
    [["/", "⌘K"], "app.shortcuts.search"],
    [["?"], "app.shortcuts.help"],
    [["Esc"], "app.shortcuts.escape"],
    [["⌘S"], "app.shortcuts.save"],
    [["↑", "↓"], "app.shortcuts.rows"],
  ];
  const label = (k: MessageKey | string) => t(k as MessageKey);
  return (
    <div
      className="gs-backdrop onp-shortcuts__backdrop"
      onMouseDown={(e) => e.target === e.currentTarget && onClose()}
      onKeyDown={(e) => {
        if (e.key === "Escape") {
          e.preventDefault();
          onClose();
        }
        if (e.key === "Tab") {
          e.preventDefault(); // one control inside: focus stays on it
          box.current?.querySelector<HTMLElement>("button")?.focus();
        }
      }}
    >
      <Glass as="section" ref={box} className="onp-shortcuts" role="dialog" aria-modal="true" aria-labelledby={title}>
        <div className="onp-shortcuts__head">
          <h2 id={title} className="onp-shortcuts__title">
            {t("app.shortcuts.title")}
          </h2>
          <button type="button" className="ops-btn ops-btn--secondary ops-btn--sm" onClick={onClose}>
            {t("app.shortcuts.close")}
          </button>
        </div>
        <dl className="ops-plate onp-shortcuts__list">
          {rows.map(([keys, text]) => (
            <div key={keys.join("")}>
              <dt>
                {keys.map((k) => (
                  <kbd key={k} className="gs-kbd">
                    {k}
                  </kbd>
                ))}
              </dt>
              <dd>{label(text)}</dd>
            </div>
          ))}
          <div>
            <dt>
              <kbd className="gs-kbd">g</kbd>
            </dt>
            <dd>{t("app.shortcuts.go")}</dd>
          </div>
          {GO_KEYS.map((g) => {
            const page = PANEL_PAGES.find((p) => p.id === g.page)!;
            return (
              <div key={g.key} className="onp-shortcuts__go">
                <dt>
                  <kbd className="gs-kbd">g</kbd> <kbd className="gs-kbd">{g.key}</kbd>
                </dt>
                <dd>{t(page.label)}</dd>
              </div>
            );
          })}
        </dl>
      </Glass>
    </div>
  );
}
