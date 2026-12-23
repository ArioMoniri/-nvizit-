"use client";
/**
 * The sidebar of the admin panel: the groups of {@link NAV_GROUPS}, each collapsible, the current page
 * highlighted (`aria-current="page"`) and its group always open. Which groups are open is remembered in
 * this browser. The test group carries a badge and a tint: its pages show test data only.
 */
import { useEffect, useId, useState } from "react";
import { NavIcon } from "@/components/NavIcon";
import { adminApi } from "@/lib/adminApi";
import { useI18n } from "./i18n";
import { groupOf, groupsFor } from "./nav";

const STORE_KEY = "onvizit.admin.nav.open";

function storedOpen(): string[] | null {
  try {
    const raw = window.localStorage.getItem(STORE_KEY);
    const parsed: unknown = raw ? JSON.parse(raw) : null;
    return Array.isArray(parsed) ? parsed.filter((x): x is string => typeof x === "string") : null;
  } catch {
    return null;
  }
}

export function PanelNav({ roles, current }: { roles: ReadonlyArray<string>; current: string | undefined }) {
  const { t, lang } = useI18n();
  const base = useId();
  const groups = groupsFor(roles);
  const here = current ? groupOf(current)?.id : undefined;
  // Every group open until the browser says otherwise (the first visit sees the whole panel).
  const [open, setOpen] = useState<ReadonlyArray<string>>(() => (typeof window === "undefined" ? null : storedOpen()) ?? groups.map((g) => g.id));
  const toggle = (id: string) => {
    const next = open.includes(id) ? open.filter((x) => x !== id) : [...open, id];
    setOpen(next);
    try {
      window.localStorage.setItem(STORE_KEY, JSON.stringify(next));
    } catch {
      // private mode: the choice lasts for this page only
    }
  };
  return (
    <div className="onp-nav">
      {groups.map((g) => {
        const listId = `${base}-${g.id}`;
        const expanded = g.id === here || open.includes(g.id);
        return (
          <div key={g.id} className={g.test ? "onp-nav__group is-test" : "onp-nav__group"} data-group={g.id}>
            <button
              type="button"
              className={g.id === here ? "onp-nav__toggle has-active" : "onp-nav__toggle"}
              aria-expanded={expanded}
              aria-controls={listId}
              onClick={() => g.id !== here && toggle(g.id)}
              aria-disabled={g.id === here || undefined}
            >
              <span className="onp-nav__toggle-text" lang={lang}>
                {t(g.label)} {g.test ? <span className="onp-test-badge">{t("app.testBadge")}</span> : null}
              </span>
              <span className="onp-nav__chev" aria-hidden="true">
                <NavIcon id="asagi" size={16} />
              </span>
            </button>
            <ul id={listId} className={expanded ? "ops-sidebar__list onp-nav__list" : "ops-sidebar__list onp-nav__list is-collapsed"} aria-label={t(g.label)}>
              {g.items.map((p) => {
                const on = p.id === current;
                const label = t(p.label);
                return (
                  <li key={p.id}>
                    <a className={on ? "ops-sidebar__link is-active" : "ops-sidebar__link"} href={p.href} aria-current={on ? "page" : undefined} title={label}>
                      <NavIcon id={p.icon} />
                      <span className="ops-sidebar__label">
                        {label}
                        {g.test ? <span className="ov-sr-only"> ({t("app.testBadge")})</span> : null}
                      </span>
                      {p.badge === "kioskErrors" ? <KioskErrorBadge /> : null}
                    </a>
                  </li>
                );
              })}
            </ul>
          </div>
        );
      })}
    </div>
  );
}

/** Today's kiosk errors on the menu link ("Kiosk hataları", #408): read once per page load, never polled (a poll
 * would keep an unattended session alive). Nothing is shown at zero or when the count cannot be read. */
export function KioskErrorBadge() {
  const { t } = useI18n();
  const [n, setN] = useState(0);
  useEffect(() => {
    const ctrl = new AbortController();
    adminApi.kioskErrors
      .summary(ctrl.signal)
      .then((s) => setN(s.today))
      .catch(() => undefined);
    return () => ctrl.abort();
  }, []);
  if (n <= 0) return null;
  return (
    <span className="onp-nav-badge" data-count={n}>
      <span aria-hidden="true">{n > 99 ? "99+" : n}</span>
      <span className="ops-visually-hidden">{t("nav.kioskErrors.badge", { n })}</span>
    </span>
  );
}
