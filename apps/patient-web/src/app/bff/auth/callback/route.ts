import { NextResponse, after, type NextRequest } from "next/server";
import { BOOTH_COOKIE, OIDC_TX_COOKIE, clear, readTx, writeStaff } from "@/server/cookies";
import { env } from "@/server/env";
import { completeLogin } from "@/server/oidc";
import { warmGpu } from "@/server/upstream";

export const dynamic = "force-dynamic";

export async function GET(req: NextRequest) {
  const origin = env.publicOrigin();
  const tx = await readTx();
  await clear(OIDC_TX_COOKIE);
  if (!tx) return NextResponse.redirect(new URL("/?signin=expired", origin), 303);
  try {
    // Rebuild the callback URL on the public origin so redirect_uri matches what was registered.
    const current = new URL(`${origin}${req.nextUrl.pathname}${req.nextUrl.search}`);
    const staff = await completeLogin(current, tx.verifier, tx.state, tx.nonce);
    await writeStaff({ sub: staff.sub, name: staff.name, access_token: staff.access_token }, staff.expires_in);
    // Staff acknowledged a RED takeover: the patient session ends at the booth (the record stays server side).
    if (tx.intent === "red_ack") await clear(BOOTH_COOKIE);
    after(warmGpu);
    return NextResponse.redirect(new URL("/", origin), 303);
  } catch {
    return NextResponse.redirect(new URL("/?signin=failed", origin), 303);
  }
}
