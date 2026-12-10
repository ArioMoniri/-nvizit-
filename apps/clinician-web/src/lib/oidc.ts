import "server-only";
import { fromBase64Url, nowSeconds, toBase64Url, type ClinicianSession } from "./session";
import type { ServerEnv } from "./env";

interface Discovery {
  issuer: string;
  authorization_endpoint: string;
  token_endpoint: string;
  end_session_endpoint?: string;
  revocation_endpoint?: string;
}

interface TokenResponse {
  access_token: string;
  expires_in: number;
  refresh_token: string;
  refresh_expires_in?: number;
  id_token?: string;
}

let discoveryCache: { issuer: string; at: number; value: Promise<Discovery> } | null = null;

export function discovery(env: ServerEnv): Promise<Discovery> {
  if (discoveryCache && discoveryCache.issuer === env.oidcIssuer && Date.now() - discoveryCache.at < 3_600_000) {
    return discoveryCache.value;
  }
  const value = fetch(`${env.oidcIssuer}/.well-known/openid-configuration`, { cache: "no-store" }).then(async (r) => {
    if (!r.ok) throw new Error(`OIDC discovery failed with ${r.status}`);
    const doc = (await r.json()) as Discovery;
    if (doc.issuer !== env.oidcIssuer) throw new Error("OIDC issuer mismatch");
    return doc;
  });
  discoveryCache = { issuer: env.oidcIssuer, at: Date.now(), value };
  value.catch(() => {
    discoveryCache = null;
  });
  return value;
}

export function randomToken(bytes = 32): string {
  return toBase64Url(crypto.getRandomValues(new Uint8Array(bytes)));
}

export async function pkceChallenge(verifier: string): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(verifier));
  return toBase64Url(new Uint8Array(digest));
}

export function redirectUri(env: ServerEnv): string {
  return `${env.appOrigin}/auth/callback`;
}

function decodeJwtPayload(jwt: string): Record<string, unknown> {
  const part = jwt.split(".")[1];
  if (!part) throw new Error("Malformed token");
  return JSON.parse(new TextDecoder().decode(fromBase64Url(part))) as Record<string, unknown>;
}

function clientAuth(env: ServerEnv): Record<string, string> {
  return { client_id: env.oidcClientId, client_secret: env.oidcClientSecret };
}

async function tokenRequest(env: ServerEnv, body: Record<string, string>): Promise<TokenResponse> {
  const { token_endpoint } = await discovery(env);
  const res = await fetch(token_endpoint, {
    method: "POST",
    headers: { "content-type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({ ...body, ...clientAuth(env) }),
    cache: "no-store",
  });
  if (!res.ok) throw new Error(`Token endpoint returned ${res.status}`);
  return (await res.json()) as TokenResponse;
}

export class AccessDenied extends Error {}

/**
 * Builds the session from a token response. Tokens come straight from the token endpoint over TLS
 * with client authentication (OIDC Core 3.1.3.7), so claims are checked but signatures are not re-verified.
 */
function sessionFromTokens(env: ServerEnv, tokens: TokenResponse, expectedNonce: string | null): ClinicianSession {
  const access = decodeJwtPayload(tokens.access_token);
  if (access.iss !== env.oidcIssuer) throw new AccessDenied("issuer");
  if (expectedNonce !== null) {
    if (!tokens.id_token) throw new AccessDenied("id_token");
    const id = decodeJwtPayload(tokens.id_token);
    const aud = Array.isArray(id.aud) ? id.aud : [id.aud];
    if (id.iss !== env.oidcIssuer || !aud.includes(env.oidcClientId) || id.nonce !== expectedNonce) {
      throw new AccessDenied("id_token claims");
    }
  }
  const realmAccess = access.realm_access as { roles?: unknown } | undefined;
  const roles = Array.isArray(realmAccess?.roles) ? (realmAccess.roles as unknown[]) : [];
  if (!roles.includes(env.requiredRole)) throw new AccessDenied("role");

  const deptCode = typeof access.department === "string" ? access.department : null;
  const deptName = typeof access.department_name === "string" ? access.department_name : null;
  const now = nowSeconds();
  return {
    sub: String(access.sub ?? ""),
    name: typeof access.name === "string" ? access.name : String(access.preferred_username ?? ""),
    department: deptCode ? { code: deptCode, name_tr: deptName ?? deptCode } : null,
    accessToken: tokens.access_token,
    accessExpiresAt: now + tokens.expires_in,
    refreshToken: tokens.refresh_token,
    refreshExpiresAt: now + (tokens.refresh_expires_in && tokens.refresh_expires_in > 0 ? tokens.refresh_expires_in : 8 * 3600),
  };
}

export async function exchangeCode(env: ServerEnv, code: string, verifier: string, nonce: string): Promise<ClinicianSession> {
  const tokens = await tokenRequest(env, {
    grant_type: "authorization_code",
    code,
    code_verifier: verifier,
    redirect_uri: redirectUri(env),
  });
  return sessionFromTokens(env, tokens, nonce);
}

export async function refreshSession(env: ServerEnv, session: ClinicianSession): Promise<ClinicianSession> {
  const tokens = await tokenRequest(env, { grant_type: "refresh_token", refresh_token: session.refreshToken });
  return sessionFromTokens(env, tokens, null);
}

export async function revokeRefreshToken(env: ServerEnv, refreshToken: string): Promise<void> {
  const { revocation_endpoint } = await discovery(env);
  if (!revocation_endpoint) return;
  await fetch(revocation_endpoint, {
    method: "POST",
    headers: { "content-type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({ token: refreshToken, token_type_hint: "refresh_token", ...clientAuth(env) }),
    cache: "no-store",
  });
}
