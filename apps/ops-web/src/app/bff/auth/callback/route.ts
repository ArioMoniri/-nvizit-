import type { NextRequest } from "next/server";
import { continuePage } from "@/server/continuePage";
import { env } from "@/server/env";
import { completeLogin } from "@/server/oidc";
import { clearCookie, readTx, TX_COOKIE, writeSession } from "@/server/session";

export const dynamic = "force-dynamic";

function continueTo(path: string) {
  const u = new URL(path, env.publicOrigin());
  return continuePage(u.pathname + u.search);
}

export async function GET(request: NextRequest) {
  const tx = await readTx();
  await clearCookie(TX_COOKIE);
  if (!tx) return continueTo("/giris?neden=sure");
  const current = new URL(request.nextUrl.pathname + request.nextUrl.search, env.publicOrigin());
  let result;
  try {
    result = await completeLogin(current, tx.verifier, tx.state, tx.nonce);
  } catch {
    return continueTo("/giris?neden=hata");
  }
  if (!result.ok) return continueTo(`/giris?neden=${result.reason === "webauthn" ? "anahtar" : "rol"}`);
  await writeSession(result.session);
  return continueTo(tx.return_to);
}
