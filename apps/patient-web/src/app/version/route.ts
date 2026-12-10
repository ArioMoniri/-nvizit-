import pkg from "../../../package.json";

export const dynamic = "force-dynamic";

export function GET() {
  return Response.json(
    { service: "patient-web", version: pkg.version, commit: process.env.GIT_COMMIT ?? null, built_at: process.env.BUILD_TIME ?? null },
    { headers: { "Cache-Control": "no-store" } },
  );
}
