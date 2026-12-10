import "server-only";
import { cookies } from "next/headers";
import { IDLE_MS, STAFF_MS } from "./env";
import { seal, unseal } from "./seal";

/** The BFF's own sealed booth state (session id, idle window and the API booth token). */
export const BOOTH_COOKIE = "__Host-onvizit_bff";
/**
 * services/api's booth cookie, holding the API's booth token as the API issued it. The BFF sends the
 * token upstream from its sealed cookie; this copy exists for the STT WebSocket, which the edge
 * routes from the browser straight to services/api (it authenticates this cookie itself).
 */
export const API_BOOTH_COOKIE = "__Host-onvizit_booth";
export const STAFF_COOKIE = "__Host-onvizit_staff";
export const OIDC_TX_COOKIE = "__Host-onvizit_oidc";

export interface BoothCookie {
  sid: string;
  /** services/api booth token (value of its `__Host-onvizit_booth` cookie). */
  api_token: string;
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
  if (!v || !v.api_token) return null;
  const now = Date.now();
  if (v.exp < now || v.resume_until < now) return null;
  return v;
}

/** Writes (or slides) the booth session: the sealed BFF state and the API's own cookie, same lifetime. */
export async function writeBooth(sid: string, resumeUntil: number, apiToken: string): Promise<void> {
  const exp = Math.min(Date.now() + IDLE_MS, resumeUntil);
  const value = await seal({ sid, api_token: apiToken, exp, resume_until: resumeUntil } satisfies BoothCookie);
  const maxAge = Math.max(1, Math.floor((exp - Date.now()) / 1000));
  const jar = await cookies();
  jar.set(BOOTH_COOKIE, value, { ...base, maxAge });
  jar.set(API_BOOTH_COOKIE, apiToken, { ...base, maxAge });
}

export async function clearBooth(): Promise<void> {
  const jar = await cookies();
  for (const name of [BOOTH_COOKIE, API_BOOTH_COOKIE]) jar.delete({ name, path: "/", secure: true });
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
  for (const name of [BOOTH_COOKIE, API_BOOTH_COOKIE, STAFF_COOKIE, OIDC_TX_COOKIE]) jar.delete({ name, path: "/", secure: true });
}

export async function clear(name: string): Promise<void> {
  (await cookies()).delete({ name, path: "/", secure: true });
}
