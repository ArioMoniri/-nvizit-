import "server-only";
import { cookies } from "next/headers";
import type { OpsRole } from "./claims";
import { SESSION_MAX_MS } from "./env";
import { seal, unseal } from "./seal";

export const SESSION_COOKIE = "__Host-ops_session";
export const TX_COOKIE = "__Host-ops_oidc";

export interface OpsSession {
  sub: string;
  name: string;
  roles: OpsRole[];
  access_token: string;
  refresh_token: string | null;
  access_exp: number;
  exp: number;
}
export interface OidcTx {
  verifier: string;
  state: string;
  nonce: string;
  return_to: string;
  exp: number;
}

/** Host-only (no Domain), Secure, HttpOnly, SameSite=Strict, Path=/. */
const strict = { httpOnly: true, secure: true, sameSite: "strict" as const, path: "/" };

export async function readSession(): Promise<OpsSession | null> {
  const v = await unseal<OpsSession>((await cookies()).get(SESSION_COOKIE)?.value);
  if (!v || v.exp < Date.now()) return null;
  return v;
}

export async function writeSession(v: Omit<OpsSession, "exp"> & { exp?: number }): Promise<void> {
  const exp = v.exp ?? Date.now() + SESSION_MAX_MS;
  (await cookies()).set(SESSION_COOKIE, await seal({ ...v, exp }), {
    ...strict,
    maxAge: Math.max(1, Math.floor((exp - Date.now()) / 1000)),
  });
}

export async function readTx(): Promise<OidcTx | null> {
  const v = await unseal<OidcTx>((await cookies()).get(TX_COOKIE)?.value);
  if (!v || v.exp < Date.now()) return null;
  return v;
}

export async function writeTx(v: Omit<OidcTx, "exp">): Promise<void> {
  // The IdP redirect is a cross-site top-level navigation, so the short-lived transaction cookie is Lax.
  (await cookies()).set(TX_COOKIE, await seal({ ...v, exp: Date.now() + 5 * 60 * 1000 }), {
    ...strict,
    sameSite: "lax",
    maxAge: 300,
  });
}

export async function clearCookie(name: string): Promise<void> {
  (await cookies()).delete({ name, path: "/", secure: true });
}
