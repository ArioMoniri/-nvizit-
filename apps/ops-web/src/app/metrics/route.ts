import { renderMetrics } from "@/server/metrics";

export const dynamic = "force-dynamic";

/**
 * Prometheus scrape endpoint (job ops-web, infra/observability/prometheus/prometheus.yml). Reads no
 * session and calls no upstream; counters only, no PHI. Caddy does not route /metrics publicly.
 */
export function GET() {
  return new Response(renderMetrics(), {
    headers: { "Content-Type": "text/plain; version=0.0.4; charset=utf-8", "Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow" },
  });
}
