import type { Metadata, Viewport } from "next";
import { headers } from "next/headers";
import type { ReactNode } from "react";
import { FAVICON_DATA_URL } from "./favicon";
import { BOOT_CSS } from "@/booth/Boot";
// v1.0.1: the Glisse material's stylesheet, first, so ours wins ties (its own <style> injection is skipped:
// the CSP allows no inline style without the nonce; see the meta below).
import "glisse/styles.css";
import "@onvizit/ui/tokens.css";
import "./booth.css";
import "./chat-enhance.css";
import "./finish.css";
import "./intro.css";
import "./motion.css";
import "./picker.css";
import "./chat-glass.css";
import "./collected.css";
import "./child.css";
import "./stage.css";
import "./scene.css";
// RB-51..55: the booth polish layers, after the stage they refine (own files, so the stage layout merges cleanly).
import "./arabic.css";
import "./tiles.css";
import "./notch.css";
import "./voice.css";
// Owner decision 156: the orb logo, its welcome, wipe and halo (own files, after the stage).
import "@onvizit/ui/brand.css";
import "@/brand/booth-orb.css";
// RB-57: the "Sorun bildir" entry and sheet (own file, so the stage layout merges cleanly).
import "./report.css";
// The T.C. screen: one centred column, the digit slots, the keypad panel (owner feedback; after the stage it refines).
import "./tc.css";
// v1.0.1: our tokens on the Glisse material (stage/material).
import "@/stage/material/material.css";
import "./material-paper.css";
// the shared Glisse control material, then its booth mapping: last, so it wins over the controls' solid fills
import "./endscreens.css";
import "@onvizit/ui/glisse-material.css";
import "./glisse.css";

export const metadata: Metadata = {
  title: "Önvizit",
  description: "Muayene öncesi ön görüşme",
  robots: { index: false, follow: false },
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

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  themeColor: "#F2F2F7",
};

export default async function RootLayout({ children }: { children: ReactNode }) {
  // Reading request headers keeps every page dynamic so the per-request CSP nonce is applied.
  // The static build has no request: its inline scripts are allowed by hash (scripts/bundle/csp_hashes.py).
  const nonce = process.env.ONVIZIT_STATIC_EXPORT !== "1" ? ((await headers()).get("x-nonce") ?? undefined) : undefined;
  return (
    <html lang="tr" data-module="patient" data-theme="light" data-glisse-refraction="off">
      <head>
        {/* Critical style of the first paint (the boot splash): set before any stylesheet arrives. The
            browser hides a nonce from the DOM, so hydration sees it empty. */}
        <style nonce={nonce} suppressHydrationWarning dangerouslySetInnerHTML={{ __html: BOOT_CSS }} />
        {/* Glisse adds its stylesheet only when no element has this id: it comes bundled instead (above). */}
        <meta id="glisse-styles" name="onvizit-material" content="bundled" />
      </head>
      <body>
        {children}
        {/* Owner decision 2026-12-26: the Vivax name and logo stand at the upper-right corner of the whole page,
            only there, the same spot on every screen and every size (smaller on a phone); not a control. */}
        <div className="vx-corner" data-testid="vivax-mark" aria-hidden="true">
          {/* eslint-disable-next-line @next/next/no-img-element -- a bundled logo, shown once and small */}
          <img src="/stage/logo.png" alt="" />
          <span>Vivax</span>
        </div>
      </body>
    </html>
  );
}
