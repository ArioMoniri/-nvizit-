/** Pure checks on OIDC claims. Kept free of server imports so they can be unit-tested. */

/** `researcher` opens the "Araştırma" screen only (anonymised transcripts and voice-converted clips). */
export const OPS_ROLES = ["platform_operator", "content_author", "content_reviewer", "auditor", "researcher"] as const;
export type OpsRole = (typeof OPS_ROLES)[number];

export type Refusal = "webauthn" | "role";

export function usedWebAuthn(claims: Record<string, unknown>, amrAllowed: string[], acrAllowed: string[]): boolean {
  const amrRaw = claims.amr;
  const amr = Array.isArray(amrRaw) ? amrRaw.filter((v): v is string => typeof v === "string") : typeof amrRaw === "string" ? [amrRaw] : [];
  const acr = typeof claims.acr === "string" ? claims.acr : null;
  return amr.some((m) => amrAllowed.includes(m)) || (acr !== null && acrAllowed.includes(acr));
}

/** Reads `realm_access.roles` from a JWT payload without verifying it (the token came straight from the token endpoint). */
export function rolesFromAccessToken(token: string): OpsRole[] {
  const part = token.split(".")[1];
  if (!part) return [];
  try {
    const payload = JSON.parse(Buffer.from(part, "base64url").toString("utf8")) as { realm_access?: { roles?: unknown } };
    const roles = Array.isArray(payload.realm_access?.roles) ? payload.realm_access.roles : [];
    return OPS_ROLES.filter((r) => roles.includes(r));
  } catch {
    return [];
  }
}

export function checkLogin(
  idClaims: Record<string, unknown>,
  accessToken: string,
  amrAllowed: string[],
  acrAllowed: string[],
): { ok: true; roles: OpsRole[] } | { ok: false; reason: Refusal } {
  const accessClaims = (() => {
    try {
      return JSON.parse(Buffer.from(accessToken.split(".")[1] ?? "", "base64url").toString("utf8")) as Record<string, unknown>;
    } catch {
      return {};
    }
  })();
  if (!usedWebAuthn(idClaims, amrAllowed, acrAllowed) && !usedWebAuthn(accessClaims, amrAllowed, acrAllowed)) {
    return { ok: false, reason: "webauthn" };
  }
  const roles = rolesFromAccessToken(accessToken);
  if (!roles.length) return { ok: false, reason: "role" };
  return { ok: true, roles };
}
