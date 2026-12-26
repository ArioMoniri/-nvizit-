import type { Metadata, Viewport } from "next";
import { headers } from "next/headers";
import type { ReactNode } from "react";
import { FAVICON_DATA_URL } from "./favicon";
import "@onvizit/ui/tokens.css";
import "./tokens.css";
import "@/components/ui/ui.css";
import "./ops.css";
import "@/screens/sql/sqlExplorer.css";
import "@/layout/shell.css";
import "@/components/data/dataTable.css";
import "./responsive.css";
import "./redesign.css";
// Owner decision 156: the Ö-orb logo and the sign-in halo (own file, after the shell's styles).
import "@onvizit/ui/brand.css";
import "./brand.css";
// The whole-panel redesign (on-site spec 7983156093): menu, home, settings, Sorular, filters, focus.
import "./redesign2.css";

export const metadata: Metadata = {
  title: { default: "Önvizit Yönetim", template: "%s · Önvizit Yönetim" },
  robots: { index: false, follow: false, nocache: true, googleBot: { index: false, follow: false } },
  formatDetection: { telephone: false, email: false, address: false },
  // The orb alone (owner decision 156): a simplified still orb at favicon sizes.
  icons: {
    icon: [
      { url: FAVICON_DATA_URL, type: "image/svg+xml" },
      { url: "/favicon.svg", type: "image/svg+xml" },
      { url: "/favicon.ico", sizes: "16x16 32x32 48x48" },
    ],
    apple: [{ url: "/apple-touch-icon.png", sizes: "180x180" }],
  },
};

export const viewport: Viewport = { width: "device-width", initialScale: 1, themeColor: "#F6F6F7" };

export default async function RootLayout({ children }: { children: ReactNode }) {
  // Reading request headers keeps every page dynamic so the per-request CSP nonce is applied.
  // The static build has no request: its inline scripts are allowed by hash (scripts/bundle/csp_hashes.py).
  if (process.env.ONVIZIT_STATIC_EXPORT !== "1") await headers();
  return (
    <html lang="tr" data-module="ops" data-theme="light">
      <body>{children}</body>
    </html>
  );
}
