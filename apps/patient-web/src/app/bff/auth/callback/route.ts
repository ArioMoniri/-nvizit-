import { NextResponse, after, type NextRequest } from "next/server";
import { acknowledgeRed, endBooth } from "@/server/booth";
import { OIDC_TX_COOKIE, clear, clearBooth, readBooth, readTx, writeStaff } from "@/server/cookies";
import { env } from "@/server/env";
import { ENDED_PARAM } from "@/lib/ended";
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
    if (tx.intent === "red_ack") {
      // Staff took over a RED session: record red_acknowledged (staff sub, script) server side, then the
      // patient session ends at the booth (the record stays server side). If the acknowledgement fails
      // the RED screen stays up so staff can sign in again.
      const booth = await readBooth();
      if (booth) {
        const { res } = await acknowledgeRed(booth, staff.access_token);
        if (!res.ok) return NextResponse.redirect(new URL("/?signin=failed", origin), 303);
        await endBooth(booth);
      }
      await clearBooth();
      after(warmGpu);
      // RB-66: the booth wipes what is left of the patient in the browser (resetBooth), staff stays signed in.
      return NextResponse.redirect(new URL(`/?${ENDED_PARAM}=1`, origin), 303);
    }
    after(warmGpu);
    return NextResponse.redirect(new URL("/", origin), 303);
  } catch {
    return NextResponse.redirect(new URL("/?signin=failed", origin), 303);
  }
}
