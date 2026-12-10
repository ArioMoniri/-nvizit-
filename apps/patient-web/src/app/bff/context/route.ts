import { NextResponse } from "next/server";
import { readBooth, readStaff } from "@/server/cookies";
import { env } from "@/server/env";

export const dynamic = "force-dynamic";

export async function GET() {
  const [staff, booth] = await Promise.all([readStaff(), readBooth()]);
  return NextResponse.json(
    {
      staff: staff ? { display_name: staff.name } : null,
      session_id: booth?.sid ?? null,
      features: { research_enabled: env.researchEnabled() },
      terms_version: env.termsVersion(),
      departments: env.departments(),
    },
    { headers: { "Cache-Control": "no-store" } },
  );
}
