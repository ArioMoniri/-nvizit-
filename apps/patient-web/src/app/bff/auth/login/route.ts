import { NextResponse, type NextRequest } from "next/server";
import { writeTx } from "@/server/cookies";
import { env } from "@/server/env";
import { buildLoginUrl } from "@/server/oidc";

export const dynamic = "force-dynamic";

export async function GET(req: NextRequest) {
  const intent = req.nextUrl.searchParams.get("intent") === "red_ack" ? "red_ack" : "start";
  try {
    const { url, verifier, state, nonce } = await buildLoginUrl();
    await writeTx({ verifier, state, nonce, intent });
    return NextResponse.redirect(url, 303);
  } catch {
    return NextResponse.redirect(new URL("/?signin=unavailable", env.publicOrigin()), 303);
  }
}
