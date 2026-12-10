import { NextResponse, type NextRequest } from "next/server";
import { buildLoginUrl } from "@/server/oidc";
import { safeReturnTo } from "@/server/returnTo";
import { writeTx } from "@/server/session";

export const dynamic = "force-dynamic";

export async function GET(request: NextRequest) {
  const { url, verifier, state, nonce } = await buildLoginUrl();
  await writeTx({ verifier, state, nonce, return_to: safeReturnTo(request.nextUrl.searchParams.get("geri")) });
  return NextResponse.redirect(url, 303);
}
