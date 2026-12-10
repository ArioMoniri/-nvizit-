export const dynamic = "force-dynamic";

const REQUIRED = ["API_BASE_URL", "PUBLIC_ORIGIN", "SESSION_SECRET", "STAFF_ISSUER", "STAFF_CLIENT_ID", "BOOTH_ISSUER", "BOOTH_CLIENT_ID"];

/** Ready when the BFF configuration is present. Reports missing names only, never values. */
export function GET() {
  const missing = REQUIRED.filter((n) => !process.env[n]);
  return Response.json(
    { status: missing.length ? "not_ready" : "ready", missing },
    { status: missing.length ? 503 : 200, headers: { "Cache-Control": "no-store" } },
  );
}
