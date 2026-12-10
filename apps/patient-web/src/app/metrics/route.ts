export const dynamic = "force-dynamic";

/**
 * Prometheus endpoint. The booth BFF emits no custom metrics yet (anything added must first be
 * listed in metrics_catalog.yaml); request metrics come from the edge and services/api.
 */
export function GET() {
  return new Response("", { headers: { "Content-Type": "text/plain; version=0.0.4", "Cache-Control": "no-store" } });
}
