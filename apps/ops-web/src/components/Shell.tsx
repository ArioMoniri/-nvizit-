"use client";
import { GlassNav, type NavTab } from "@onvizit/ui";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { RefreshProvider } from "@/lib/useOps";

export const TABS: ReadonlyArray<NavTab & { href: string }> = [
  { id: "izleme", label: "İzleme", href: "/" },
  { id: "kapasite", label: "Kapasite ve SLO", href: "/kapasite" },
  { id: "hasta-yuku", label: "Hasta yükü", href: "/hasta-yuku" },
  { id: "guvenlik", label: "Güvenlik", href: "/guvenlik" },
  { id: "medlog", label: "MEDLOG", href: "/medlog" },
  { id: "icerik", label: "İçerik", href: "/icerik" },
  { id: "ses", label: "Ses", href: "/ses" },
  { id: "modeller", label: "Modeller", href: "/modeller" },
  { id: "erisim", label: "Erişim", href: "/erisim" },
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
  return (
    <RefreshProvider>
      <a className="ops-skip" href="#icerik-ana">
        İçeriğe geç
      </a>
      <header className="ops-nav">
        <GlassNav brand={{ icon: "platform", label: "İzleme merkezi ana sayfa", href: "/" }} label="İzleme merkezi bölümleri" tabs={TABS} activeTab={activeTab(pathname)} avatar={{ initials: initials(name), name }} />
        <form method="post" action="/bff/auth/logout" className="ops-logout">
          <span className="ops-logout__who">
            {name} · {roles}
          </span>
          <button type="submit" className="ops-logout__btn">
            Çıkış
          </button>
        </form>
      </header>
      <main id="icerik-ana" className="ops-main" tabIndex={-1}>
        {children}
      </main>
    </RefreshProvider>
  );
}
