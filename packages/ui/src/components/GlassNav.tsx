"use client";
import { useEffect, type ReactNode } from "react";
import { Icon, type IconName } from "../internal/icons";
import { cx } from "../internal/cx";

export type NavTab = { id: string; label: string; href?: string };

export type GlassNavProps = {
  /** Accessible name of the navigation landmark. */
  label?: string;
  /** Round module icon at the far left (links home). */
  brand?: { icon: IconName; label: string; href?: string };
  /** Context switcher (hospital / department / unit). */
  context?: { label: string; current: ReactNode; onOpen: () => void };
  tabs: ReadonlyArray<NavTab>;
  activeTab: string;
  onTabChange?: (id: string) => void;
  /** Opens the command palette; ⌘K / Ctrl+K also call it. */
  search?: { onOpen: () => void; label?: string; shortcut?: string };
  notifications?: { count: number; onOpen: () => void; label?: string };
  avatar?: { initials: string; name: string; onOpen?: () => void };
  className?: string;
};

/** Floating glass pills: module icon + context switcher left, tabs centre (active = white pill), search + notifications + avatar right. */
export function GlassNav({ label = "Ana gezinme", brand, context, tabs, activeTab, onTabChange, search, notifications, avatar, className }: GlassNavProps) {
  useEffect(() => {
    if (!search) return;
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        search.onOpen();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [search]);

  const notifLabel = notifications
    ? `${notifications.label ?? "Bildirimler"}${notifications.count > 0 ? `, ${notifications.count} okunmamış` : ""}`
    : "";

  return (
    <nav className={cx("ov-glassnav", className)} aria-label={label}>
      <div className="ov-glassnav__left">
        {brand ? (
          <a className="ov-glassnav__round ov-glass" href={brand.href ?? "/"} aria-label={brand.label}>
            <Icon name={brand.icon} size={18} />
          </a>
        ) : null}
        {context ? (
          <button type="button" className="ov-glassnav__context ov-glass" onClick={context.onOpen} aria-label={`${context.label}: ${typeof context.current === "string" ? context.current : ""}`.trim()}>
            <span className="ov-glassnav__context-text">{context.current}</span>
            <Icon name="chevron-down" size={16} />
          </button>
        ) : null}
      </div>
      <ul className="ov-glassnav__tabs ov-glass">
        {tabs.map((t) => {
          const active = t.id === activeTab;
          const cls = cx("ov-glassnav__tab", active && "is-active");
          return (
            <li key={t.id}>
              {t.href ? (
                <a className={cls} href={t.href} aria-current={active ? "page" : undefined} onClick={() => onTabChange?.(t.id)}>
                  {t.label}
                </a>
              ) : (
                <button type="button" className={cls} aria-current={active ? "page" : undefined} onClick={() => onTabChange?.(t.id)}>
                  {t.label}
                </button>
              )}
            </li>
          );
        })}
      </ul>
      <div className="ov-glassnav__right">
        {search ? (
          <button type="button" className="ov-glassnav__search ov-glass" onClick={search.onOpen} aria-keyshortcuts="Meta+K Control+K">
            <Icon name="search" size={18} />
            <span className="ov-glassnav__search-label">{search.label ?? "Ara"}</span>
            <kbd className="ov-kbd">{search.shortcut ?? "⌘K"}</kbd>
          </button>
        ) : null}
        {notifications ? (
          <button type="button" className="ov-glassnav__round ov-glass" onClick={notifications.onOpen} aria-label={notifLabel}>
            <Icon name="bell" size={20} />
            {notifications.count > 0 ? (
              <span className="ov-glassnav__count" aria-hidden="true">
                {notifications.count > 99 ? "99+" : notifications.count}
              </span>
            ) : null}
          </button>
        ) : null}
        {avatar ? (
          avatar.onOpen ? (
            <button type="button" className="ov-avatar ov-glassnav__avatar" onClick={avatar.onOpen} aria-label={`Hesap: ${avatar.name}`}>
              <span aria-hidden="true">{avatar.initials}</span>
            </button>
          ) : (
            <span className="ov-avatar ov-glassnav__avatar" role="img" aria-label={`Hesap: ${avatar.name}`}>
              <span aria-hidden="true">{avatar.initials}</span>
            </span>
          )
        ) : null}
      </div>
    </nav>
  );
}
