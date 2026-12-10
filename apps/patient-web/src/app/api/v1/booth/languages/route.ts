import { NextResponse } from "next/server";
import { languages } from "@/server/catalog";
import { readBooth, readStaff } from "@/server/cookies";
import { bffError } from "@/server/upstream";

export const dynamic = "force-dynamic";

/** Enabled session languages (services/api `GET /booth/languages`, cached); Turkish only if it fails. */
export async function GET() {
  const [staff, booth] = await Promise.all([readStaff(), readBooth()]);
  if (!staff && !booth) return bffError(401, "staff_signin_required", "Görevli girişi gerekli.", false);
  return NextResponse.json(await languages(), { headers: { "Cache-Control": "no-store" } });
}
