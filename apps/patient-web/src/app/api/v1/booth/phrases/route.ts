import { NextResponse } from "next/server";
import { isLang } from "@/i18n";
import { phrases } from "@/server/catalog";
import { readBooth } from "@/server/cookies";
import { bffError } from "@/server/upstream";

export const dynamic = "force-dynamic";

/** Assistant phrases (services/api `GET /booth/phrases`, cached). 404 when the api has none: the booth uses its dictionary. */
export async function GET(req: Request) {
  if (!(await readBooth())) return bffError(401, "session_expired", "Oturumunuz sona erdi.", false);
  const lang = new URL(req.url).searchParams.get("lang");
  if (!isLang(lang)) return bffError(404, "not_found", "Bulunamadı.", false);
  const found = await phrases(lang);
  if (!found) return bffError(404, "not_found", "Bulunamadı.", false);
  return NextResponse.json(found, { headers: { "Cache-Control": "no-store" } });
}
