import { NextResponse } from "next/server";
import { StartSessionResponse } from "@/lib/schemas";
import { STAFF_COOKIE, clear, readStaff, writeBooth } from "@/server/cookies";
import { bffError, forward } from "@/server/upstream";

export const dynamic = "force-dynamic";

export async function POST(req: Request) {
  const staff = await readStaff();
  if (!staff) return bffError(401, "staff_signin_required", "Görevli girişi gerekli.", false);
  const { res, boothCookie } = await forward(req, "/booth/sessions", { headers: { "X-Staff-Authorization": `Bearer ${staff.access_token}` } });
  if (!res.ok) return res;
  const json: unknown = await res.json();
  const parsed = StartSessionResponse.safeParse(json);
  // services/api issues its booth cookie here; every /sessions/{id}/* call needs that token.
  if (!parsed.success || !boothCookie?.token) return bffError(502, "invalid_response", "Beklenmeyen bir yanıt alındı.", true);
  await writeBooth(parsed.data.session_id, Date.parse(parsed.data.resume_until), boothCookie.token);
  // One staff sign-in starts exactly one patient session; the screen is now the patient's.
  await clear(STAFF_COOKIE);
  return NextResponse.json(parsed.data, { status: 201, headers: { "Cache-Control": "no-store" } });
}
