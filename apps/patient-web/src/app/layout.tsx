import type { Metadata, Viewport } from "next";
import { headers } from "next/headers";
import type { ReactNode } from "react";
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
import "./clay.css";
import "./notch.css";
import "./voice.css";
// Owner decision 156: the orb logo, its welcome, wipe and halo (own files, after the stage).
import "@onvizit/ui/brand.css";
import "@/brand/booth-orb.css";
// The T.C. screen: one centred column, the digit slots, the keypad panel (owner feedback; after the stage it refines).
import "./tc.css";

export const metadata: Metadata = {
  title: "Önvizit",
  description: "Muayene öncesi ön görüşme",
  robots: { index: false, follow: false },
  formatDetection: { telephone: false, email: false, address: false },
  // The orb alone (owner decision 156): a simplified still orb at favicon sizes.
  icons: {
    icon: [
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
  if (process.env.ONVIZIT_STATIC_EXPORT !== "1") await headers();
  return (
    <html lang="tr" data-module="patient" data-theme="light">
      <body>{children}</body>
    </html>
  );
}
