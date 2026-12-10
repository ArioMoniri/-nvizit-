export const dynamic = "force-dynamic";

/** Liveness for the container healthcheck; reads no session and calls no upstream. */
export function GET() {
  return new Response(JSON.stringify({ status: "ok" }), {
    headers: { "Content-Type": "application/json", "Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow" },
  });
}
