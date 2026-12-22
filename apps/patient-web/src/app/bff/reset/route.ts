import { NextResponse } from "next/server";
import { endBooth } from "@/server/booth";
import { clearAll, readBooth } from "@/server/cookies";

export async function POST() {
  // The API ends the session first (RB-66): the cookies cleared below could otherwise be replayed.
  const booth = await readBooth();
  if (booth) await endBooth(booth);
  await clearAll();
  return NextResponse.json({ ok: true }, { headers: { "Cache-Control": "no-store", "Clear-Site-Data": '"storage"' } });
}
