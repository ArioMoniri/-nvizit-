import "server-only";
import * as oidc from "openid-client";
import { checkLogin, rolesFromAccessToken, type Refusal } from "./claims";
import { env } from "./env";
import type { OpsSession } from "./session";

let config: Promise<oidc.Configuration> | null = null;

function opsConfig(): Promise<oidc.Configuration> {
  if (!config) {
    const url = new URL(env.issuer());
    // Plain http is only accepted for an in-cluster / compose / test issuer.
    const options = url.protocol === "http:" ? { execute: [oidc.allowInsecureRequests] } : undefined;
    config = oidc.discovery(url, env.clientId(), env.clientSecret(), undefined, options);
    config.catch(() => {
      config = null;
    });
  }
  return config;
}

export const redirectUri = () => `${env.publicOrigin()}/bff/auth/callback`;

export async function buildLoginUrl() {
  const c = await opsConfig();
  const verifier = oidc.randomPKCECodeVerifier();
  const state = oidc.randomState();
  const nonce = oidc.randomNonce();
  const params: Record<string, string> = {
    redirect_uri: redirectUri(),
    scope: "openid profile",
    code_challenge: await oidc.calculatePKCECodeChallenge(verifier),
    code_challenge_method: "S256",
    state,
    nonce,
  };
  const acr = env.acrValues();
  if (acr) params.acr_values = acr;
  return { url: oidc.buildAuthorizationUrl(c, params), verifier, state, nonce };
}

type LoginResult = { ok: true; session: Omit<OpsSession, "exp"> } | { ok: false; reason: Refusal };

export async function completeLogin(currentUrl: URL, verifier: string, state: string, nonce: string): Promise<LoginResult> {
  const c = await opsConfig();
  const tokens = await oidc.authorizationCodeGrant(c, currentUrl, {
    pkceCodeVerifier: verifier,
    expectedState: state,
    expectedNonce: nonce,
    idTokenExpected: true,
  });
  const claims = tokens.claims();
  if (!claims) throw new Error("no id token");
  const check = checkLogin(claims as Record<string, unknown>, tokens.access_token, env.webauthnAmr(), env.webauthnAcr());
  if (!check.ok) return check;
  const name =
    (typeof claims.name === "string" && claims.name) ||
    (typeof claims.preferred_username === "string" && claims.preferred_username) ||
    claims.sub;
  return {
    ok: true,
    session: {
      sub: claims.sub,
      name,
      roles: check.roles,
      access_token: tokens.access_token,
      refresh_token: tokens.refresh_token ?? null,
      access_exp: Date.now() + (tokens.expiresIn() ?? 60) * 1000,
    },
  };
}

export async function refresh(session: OpsSession): Promise<OpsSession | null> {
  if (!session.refresh_token) return null;
  try {
    const tokens = await oidc.refreshTokenGrant(await opsConfig(), session.refresh_token);
    // WebAuthn was proven at login; a refresh only re-reads the roles (they can be revoked meanwhile).
    const roles = rolesFromAccessToken(tokens.access_token);
    if (!roles.length) return null;
    return {
      ...session,
      roles,
      access_token: tokens.access_token,
      refresh_token: tokens.refresh_token ?? session.refresh_token,
      access_exp: Date.now() + (tokens.expiresIn() ?? 60) * 1000,
    };
  } catch {
    return null;
  }
}

export async function logoutUrl(): Promise<URL | null> {
  try {
    const c = await opsConfig();
    if (!c.serverMetadata().end_session_endpoint) return null;
    return oidc.buildEndSessionUrl(c, { post_logout_redirect_uri: `${env.publicOrigin()}/giris` });
  } catch {
    return null;
  }
}
