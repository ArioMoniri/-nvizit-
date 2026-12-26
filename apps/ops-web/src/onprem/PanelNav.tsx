"use client";
/**
 * The side menu of Önvizit Yönetim (on-site spec 7983156093 B): the search on top (⌘K, it finds pages and
 * single settings), then four groups in sentence case, Bugün · Görüşmeler · İçerik · Kurulum, each item a 34 px
 * row with its icon, the current page marked (`aria-current="page"`). Two items carry a live count, read once
 * when the page opens (never polled: a poll would keep an unattended session alive): Bağlantılar, in red,
 * the services that are down; Satır bildirimleri the reports nobody has handled yet. Groups and items are
 * filtered by role; a group the role has no page of is not shown.
 */
import { useEffect, useState, type ReactNode } from "react";
import { NavIcon } from "@/components/NavIcon";
import { adminRequest } from "@/lib/adminApi";
import { useI18n } from "./i18n";
import { groupsFor, hasRole, REPORT_READERS } from "./nav";
import { VISIT_PAGES, visitQuery } from "./visitFilter";

export type NavCounts = { down: number | null; pending: number | null; kioskErrors?: number | null };

/** The two live counts of the menu. A count the role may not read, or one that fails, is not shown. */
export function useNavCounts(roles: ReadonlyArray<string>): NavCounts {
  const [counts, setCounts] = useState<NavCounts>({ down: null, pending: null, kioskErrors: null });
  const reports = hasRole(roles, REPORT_READERS);
  useEffect(() => {
    const ctrl = new AbortController();
    adminRequest<{ endpoints: Array<{ state: string; availability?: { mode: string } | null }> }>("GET", "/telemetry/endpoints", { signal: ctrl.signal })
      .then((doc) => setCounts((c) => ({ ...c, down: doc.endpoints.filter((e) => e.state === "down").length })))
      .catch(() => undefined);
    // Today's booth errors (#408), on "Kiosk hataları".
    adminRequest<{ today: number }>("GET", "/kiosk-errors/summary", { signal: ctrl.signal })
      .then((doc) => setCounts((c) => ({ ...c, kioskErrors: doc.today })))
      .catch(() => undefined);
    if (reports) {
      adminRequest<{ total: number }>("GET", "/line-reports?handled=false&limit=1", { signal: ctrl.signal })
        .then((doc) => setCounts((c) => ({ ...c, pending: doc.total })))
        .catch(() => undefined);
    }
    return () => ctrl.abort();
  }, [reports]);
  return counts;
}

export function PanelNav({ roles, current, counts, search, rail = false }: { roles: ReadonlyArray<string>; current: string | undefined; counts: NavCounts; search?: ReactNode; rail?: boolean }) {
  const { t } = useI18n();
  // In the rail the label stands beside its icon on hover or keyboard focus (fixed to the screen: the menu
  // clips what overflows it). Decorative: the label is the link's own accessible name already.
  const [tip, setTip] = useState<{ label: string; y: number } | null>(null);
  const show = (label: string) => (e: { currentTarget: HTMLElement }) => {
    if (!rail) return;
    const r = e.currentTarget.getBoundingClientRect();
    setTip({ label, y: r.top + r.height / 2 });
  };
  const hide = () => setTip(null);
  const groups = groupsFor(roles);
  // The Görüşmeler group keeps one filter: its links carry the range last applied in this tab.
  const visit = typeof window === "undefined" ? "" : visitQuery();
  const badge = (id: string) => {
    if (id === "baglantilar" && counts.down) return { n: counts.down, tone: "bad", label: t("app.count.down", { n: counts.down }) };
    if (id === "kiosk-hatalari" && counts.kioskErrors) return { n: counts.kioskErrors, tone: "plain", label: t("nav.kioskErrors.badge", { n: counts.kioskErrors }) };
    if (id === "bildirimler" && counts.pending) return { n: counts.pending, tone: "plain", label: t("app.count.pending", { n: counts.pending }) };
    return null;
  };
  return (
    <div className="onp-nav">
      {search ? <div className="onp-nav__search">{search}</div> : null}
      {groups.map((g) => (
        <div key={g.id} className="onp-nav__group" data-group={g.id}>
          <p className="onp-nav__heading" id={`nav-${g.id}`}>
            {t(g.label)}
          </p>
          <ul className="ops-sidebar__list onp-nav__list" aria-labelledby={`nav-${g.id}`}>
            {g.items
              .filter((p) => p.menu !== false)
              .map((p) => {
                const on = p.id === current;
                const label = t(p.label);
                const b = badge(p.id);
                return (
                  <li key={p.id}>
                    <a
                      className={on ? "ops-sidebar__link is-active" : "ops-sidebar__link"}
                      href={VISIT_PAGES.includes(p.id) ? `${p.href}${visit}` : p.href}
                      aria-current={on ? "page" : undefined}
                      title={rail ? undefined : label}
                      data-nav={p.id}
                      onMouseEnter={show(label)}
                      onMouseLeave={hide}
                      onFocus={show(label)}
                      onBlur={hide}
                    >
                      <NavIcon id={p.icon} />
                      <span className="ops-sidebar__label">
                        {label}
                        {p.test ? <span className="ov-sr-only"> ({t("app.testBadge")})</span> : null}
                        {b ? <span className="ov-sr-only">, {b.label}</span> : null}
                      </span>
                      {b ? (
                        <span className={`onp-nav__count onp-nav__count--${b.tone}`} aria-hidden="true">
                          {b.n}
                        </span>
                      ) : null}
                    </a>
                  </li>
                );
              })}
          </ul>
        </div>
      ))}
      {rail && tip ? (
        <span className="onp-tip" aria-hidden="true" data-testid="nav-tip" style={{ top: tip.y }}>
          {tip.label}
        </span>
      ) : null}
    </div>
  );
}
