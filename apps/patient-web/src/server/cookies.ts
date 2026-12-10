import "server-only";
import { cookies } from "next/headers";
import { IDLE_MS, STAFF_MS } from "./env";
import { seal, unseal } from "./seal";

export const BOOTH_COOKIE = "__Host-onvizit_booth";
export const STAFF_COOKIE = "__Host-onvizit_staff";
export const OIDC_TX_COOKIE = "__Host-onvizit_oidc";

export interface BoothCookie {
  sid: string;
  exp: number;
  resume_until: number;
}
export interface StaffCookie {
  sub: string;
  name: string;
  access_token: string;
  exp: number;
}
export interface OidcTx {
  verifier: string;
  state: string;
  nonce: string;
  intent: "start" | "red_ack";
  exp: number;
}

const base = { httpOnly: true, secure: true, sameSite: "strict" as const, path: "/" };

export async function readBooth(): Promise<BoothCookie | null> {
  const v = await unseal<BoothCookie>((await cookies()).get(BOOTH_COOKIE)?.value);
  if (!v) return null;
  const now = Date.now();
  if (v.exp < now || v.resume_until < now) return null;
  return v;
}

export async function writeBooth(sid: string, resumeUntil: number): Promise<void> {
  const exp = Math.min(Date.now() + IDLE_MS, resumeUntil);
  const value = await seal({ sid, exp, resume_until: resumeUntil } satisfies BoothCookie);
  (await cookies()).set(BOOTH_COOKIE, value, { ...base, maxAge: Math.max(1, Math.floor((exp - Date.now()) / 1000)) });
}

export async function readStaff(): Promise<StaffCookie | null> {
  const v = await unseal<StaffCookie>((await cookies()).get(STAFF_COOKIE)?.value);
  if (!v || v.exp < Date.now()) return null;
  return v;
}

export async function writeStaff(v: Omit<StaffCookie, "exp">, tokenExpSec: number | undefined): Promise<void> {
  const exp = Math.min(Date.now() + STAFF_MS, tokenExpSec ? Date.now() + tokenExpSec * 1000 : Infinity);
  (await cookies()).set(STAFF_COOKIE, await seal({ ...v, exp }), { ...base, maxAge: Math.floor((exp - Date.now()) / 1000) });
}

export async function readTx(): Promise<OidcTx | null> {
  const v = await unseal<OidcTx>((await cookies()).get(OIDC_TX_COOKIE)?.value);
  if (!v || v.exp < Date.now()) return null;
  return v;
}

export async function writeTx(v: Omit<OidcTx, "exp">): Promise<void> {
  // The OIDC redirect comes back as a top-level cross-site navigation, so this one is Lax.
  (await cookies()).set(OIDC_TX_COOKIE, await seal({ ...v, exp: Date.now() + 5 * 60 * 1000 }), {
    ...base,
    sameSite: "lax",
    maxAge: 300,
  });
}

export async function clearAll(): Promise<void> {
  const jar = await cookies();
  for (const name of [BOOTH_COOKIE, STAFF_COOKIE, OIDC_TX_COOKIE]) jar.delete({ name, path: "/", secure: true });
}

export async function clear(name: string): Promise<void> {
  (await cookies()).delete({ name, path: "/", secure: true });
}
