import type { Metadata, Viewport } from "next";
import { headers } from "next/headers";
import type { ReactNode } from "react";
import "@onvizit/ui/tokens.css";
import "./ops.css";

export const metadata: Metadata = {
  title: { default: "İzleme merkezi · Önvizit", template: "%s · İzleme merkezi" },
  robots: { index: false, follow: false, nocache: true, googleBot: { index: false, follow: false } },
  formatDetection: { telephone: false, email: false, address: false },
};

export const viewport: Viewport = { width: "device-width", initialScale: 1, themeColor: "#F2F2F7" };

export default async function RootLayout({ children }: { children: ReactNode }) {
  // Reading request headers keeps every page dynamic so the per-request CSP nonce is applied.
  await headers();
  return (
    <html lang="tr" data-module="ops" data-theme="light">
      <body>{children}</body>
    </html>
  );
}
