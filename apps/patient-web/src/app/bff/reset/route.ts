import { NextResponse } from "next/server";
import { clearAll } from "@/server/cookies";

export async function POST() {
  await clearAll();
  return NextResponse.json({ ok: true }, { headers: { "Cache-Control": "no-store", "Clear-Site-Data": '"cache", "storage"' } });
}
