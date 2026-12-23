"use client";
import type { NavTab } from "@onvizit/ui";
import { apiUrl } from "@onvizit/ui/runtime";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { RefreshProvider } from "@/lib/useOps";
import { BrandMark } from "@onvizit/ui/brand";
import { NavIcon } from "./NavIcon";

export const TABS: ReadonlyArray<NavTab & { href: string }> = [
  { id: "izleme", label: "İzleme", href: "/" },
  { id: "kapasite", label: "Kapasite ve SLO", href: "/kapasite" },
  { id: "hasta-yuku", label: "Hasta yükü", href: "/hasta-yuku" },
  { id: "guvenlik", label: "Güvenlik", href: "/guvenlik" },
  { id: "hatalar", label: "Hatalar", href: "/hatalar" },
  { id: "arastirma", label: "Araştırma", href: "/arastirma" },
  { id: "medlog", label: "MEDLOG", href: "/medlog" },
  { id: "icerik", label: "İçerik", href: "/icerik" },
  { id: "sorular", label: "Sorular", href: "/sorular" },
  { id: "ses", label: "Ses", href: "/ses" },
  { id: "modeller", label: "Modeller", href: "/modeller" },
  { id: "erisim", label: "Erişim", href: "/erisim" },
  { id: "api-ayarlari", label: "API ayarları", href: "/api-ayarlari" },
  { id: "icd", label: "ICD tabloları", href: "/icd" },
  { id: "formlar", label: "Bölüm formları", href: "/formlar" },
];

/** Sidebar groups: what is happening (monitoring) vs. what can be changed (configuration). */
const GROUPS: ReadonlyArray<{ label: string; ids: ReadonlyArray<string> }> = [
  { label: "İzleme", ids: ["izleme", "kapasite", "hasta-yuku", "guvenlik", "hatalar", "arastirma"] },
  { label: "Yapılandırma", ids: ["medlog", "icerik", "sorular", "ses", "modeller", "erisim", "api-ayarlari", "icd", "formlar"] },
];

export function activeTab(pathname: string): string {
  const match = TABS.filter((t) => t.href !== "/" && pathname.startsWith(t.href))[0];
  return match?.id ?? "izleme";
}

const initials = (name: string) =>
  name
    .split(/[\s._-]+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((p) => p[0]?.toLocaleUpperCase("tr-TR"))
    .join("") || "?";

export function Shell({ name, roles, children }: { name: string; roles: string; children: ReactNode }) {
  const pathname = usePathname();
  const active = activeTab(pathname);
  const current = TABS.find((t) => t.id === active);
  return (
    <RefreshProvider>
      <div className="ops-app ambient">
        <a className="ops-skip" href="#icerik-ana">
          İçeriğe geç
        </a>
        <div className="ops-sidebar glass-chrome">
          <nav className="ops-sidebar__nav" aria-label="İzleme merkezi bölümleri">
            {/* Full page loads, as the section links below and the previous GlassNav did. */}
            {/* eslint-disable-next-line @next/next/no-html-link-for-pages */}
            <a className="ops-brand" href="/">
              {/* Owner decision 156: the Ö-orb logo; the orb alone where the rail hides the words. */}
              <span className="ops-brand__mark" aria-hidden="true">
                <BrandMark variant="icon" size={30} />
              </span>
              <span className="ops-brand__text">
                <span className="ops-brand__name">
                  <BrandMark variant="wordmark" size={19} />
                </span>{" "}
                <span className="ops-brand__sub">İzleme merkezi</span>
              </span>
            </a>
            {GROUPS.map((g) => (
              <div key={g.label} className="ops-sidebar__group">
                <p className="ops-sidebar__heading" aria-hidden="true">
                  {g.label}
                </p>
                <ul className="ops-sidebar__list">
                  {g.ids.map((id) => {
                    const t = TABS.find((x) => x.id === id)!;
                    const on = t.id === active;
                    return (
                      <li key={t.id}>
                        <a className={on ? "ops-sidebar__link is-active" : "ops-sidebar__link"} href={t.href} aria-current={on ? "page" : undefined} title={t.label}>
                          <NavIcon id={t.id} />
                          <span className="ops-sidebar__label">{t.label}</span>
                        </a>
                      </li>
                    );
                  })}
                </ul>
              </div>
            ))}
          </nav>
        </div>
        <div className="ops-body">
          <header className="ops-topbar glass-chrome">
            <p className="ops-crumbs">
              <span className="ops-crumbs__root">İzleme merkezi</span>
              <span className="ops-crumbs__sep" aria-hidden="true">
                /
              </span>
              <span className="ops-crumbs__here">{current?.label ?? "İzleme"}</span>
            </p>
            <form method="post" action={apiUrl("/bff/auth/logout")} className="ops-logout">
              <span className="ops-avatar" aria-hidden="true">
                {initials(name)}
              </span>
              <span className="ops-logout__who">
                <span className="ops-logout__name">{name}</span>
                <span className="ops-logout__role">{roles}</span>
              </span>
              <button type="submit" className="ops-btn ops-btn--secondary ops-btn--sm ops-logout__btn">
                Çıkış
              </button>
            </form>
          </header>
          <main id="icerik-ana" className="ops-main" tabIndex={-1}>
            {children}
          </main>
        </div>
      </div>
    </RefreshProvider>
  );
}
