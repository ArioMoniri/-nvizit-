import type { NextConfig } from "next";
import { fileURLToPath } from "node:url";

/** Static security headers. The CSP (with per-request nonce) is set in src/proxy.ts. */
const securityHeaders = [
  { key: "X-Robots-Tag", value: "noindex, nofollow" },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "Referrer-Policy", value: "no-referrer" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=(), payment=(), usb=(), interest-cohort=()" },
  { key: "Cross-Origin-Opener-Policy", value: "same-origin" },
  { key: "Cross-Origin-Resource-Policy", value: "same-origin" },
  { key: "Strict-Transport-Security", value: "max-age=63072000; includeSubDomains" },
  { key: "Cache-Control", value: "no-store" },
];

const shared: NextConfig = {
  outputFileTracingRoot: fileURLToPath(new URL("../..", import.meta.url)),
  poweredByHeader: false,
  reactStrictMode: true,
  transpilePackages: ["@onvizit/ui"],
};

/** Cloud default: a Node server (BFF routes, server-side session check, per-request CSP nonce). */
const standalone: NextConfig = {
  ...shared,
  output: "standalone",
  // `page.cloud.tsx`: a screen of the cloud console only (capacity, models, error tracking...). The static
  // export takes `.tsx` alone, so on the pod those addresses are no page: the gateway answers a real 404.
  pageExtensions: ["cloud.tsx", "tsx", "ts", "jsx", "js"],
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
