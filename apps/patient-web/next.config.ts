import type { NextConfig } from "next";
import { fileURLToPath } from "node:url";

const securityHeaders = [
  { key: "X-Frame-Options", value: "DENY" },
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "Referrer-Policy", value: "no-referrer" },
  { key: "Permissions-Policy", value: "microphone=(self), camera=(), geolocation=(), payment=(), usb=(), interest-cohort=()" },
  { key: "Cross-Origin-Opener-Policy", value: "same-origin" },
  { key: "Cross-Origin-Resource-Policy", value: "same-origin" },
  { key: "Strict-Transport-Security", value: "max-age=63072000; includeSubDomains" },
];

const shared: NextConfig = {
  outputFileTracingRoot: fileURLToPath(new URL("../..", import.meta.url)),
  poweredByHeader: false,
  reactStrictMode: true,
  transpilePackages: ["@onvizit/ui"],
};

/** Cloud default: a Node server (BFF routes, per-request CSP nonce in src/proxy.ts). */
const standalone: NextConfig = {
  ...shared,
  // Trace from the monorepo root so workspace packages land in the standalone bundle.
  output: "standalone",
  async headers() {
    return [{ source: "/:path*", headers: securityHeaders }];
  },
};

/**
 * `ONVIZIT_STATIC_EXPORT=1` (pod, no Node at runtime): plain files in `out/`.
 * Only `.tsx` files are routes here, so every `route.ts`, `proxy.ts` and `instrumentation.ts` stays out
 * of the build; the gateway answers those paths and sets the headers (docs/static-export.md).
 */
const staticExport: NextConfig = {
  ...shared,
  output: "export",
  distDir: "out",
  pageExtensions: ["tsx"],
  trailingSlash: true,
  images: { unoptimized: true },
};

const nextConfig = process.env.ONVIZIT_STATIC_EXPORT === "1" ? staticExport : standalone;

export default nextConfig;
