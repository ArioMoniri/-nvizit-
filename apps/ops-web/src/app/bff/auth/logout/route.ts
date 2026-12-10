import { continuePage } from "@/server/continuePage";
import { env } from "@/server/env";
import { logoutUrl } from "@/server/oidc";
import { clearCookie, SESSION_COOKIE } from "@/server/session";

export const dynamic = "force-dynamic";

export async function POST(request: Request) {
  if (request.headers.get("origin") !== env.publicOrigin()) return new Response(null, { status: 403 });
  await clearCookie(SESSION_COOKIE);
  const url = (await logoutUrl()) ?? new URL("/giris", env.publicOrigin());
  return continuePage(url.toString());
}
