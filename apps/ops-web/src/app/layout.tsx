import type { Metadata, Viewport } from "next";
import { headers } from "next/headers";
import type { ReactNode } from "react";
import "@onvizit/ui/tokens.css";
import "./tokens.css";
import "@/components/ui/ui.css";
import "./ops.css";
import "@/layout/shell.css";
import "@/components/data/dataTable.css";
import "./responsive.css";
import "./redesign.css";

export const metadata: Metadata = {
  title: { default: "İzleme merkezi · Önvizit", template: "%s · İzleme merkezi" },
  robots: { index: false, follow: false, nocache: true, googleBot: { index: false, follow: false } },
  formatDetection: { telephone: false, email: false, address: false },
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
