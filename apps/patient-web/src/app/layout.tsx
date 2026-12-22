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
// RB-57: the "Sorun bildir" entry and sheet (own file, so the stage layout merges cleanly).
import "./report.css";

export const metadata: Metadata = {
  title: "Önvizit",
  description: "Muayene öncesi ön görüşme",
  robots: { index: false, follow: false },
  formatDetection: { telephone: false, email: false, address: false },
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
