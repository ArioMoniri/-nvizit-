import { NextResponse } from "next/server";
import { departments } from "@/server/catalog";
import { readBooth, readStaff } from "@/server/cookies";
import { env } from "@/server/env";

export const dynamic = "force-dynamic";

export async function GET() {
  const [staff, booth, depts] = await Promise.all([readStaff(), readBooth(), departments()]);
  return NextResponse.json(
    {
      staff: staff ? { display_name: staff.name } : null,
      session_id: booth?.sid ?? null,
      features: { research_enabled: env.researchEnabled(), lean_confirm: env.leanConfirm() },
      terms_version: env.termsVersion(),
      departments: depts,
      deployment: env.deployment(),
    },
    { headers: { "Cache-Control": "no-store" } },
  );
}
