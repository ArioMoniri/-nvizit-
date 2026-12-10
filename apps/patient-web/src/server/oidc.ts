import "server-only";
import * as oidc from "openid-client";
import { env } from "./env";

/** Keycloak clients: `staff` realm (authorization code + PKCE) and `booth` realm (client credentials). */

const configs = new Map<string, Promise<oidc.Configuration>>();

function discover(issuer: string, clientId: string, secret: string): Promise<oidc.Configuration> {
  const cacheKey = `${issuer}|${clientId}`;
  let c = configs.get(cacheKey);
  if (!c) {
    const url = new URL(issuer);
    // Plain http means the in-cluster / compose address. Keycloak still advertises its public issuer
    // there (tokens carry that `iss`, which the api expects), so discovery's issuer check cannot hold:
    // read the metadata from the trusted internal address and keep its advertised issuer.
    c = url.protocol === "http:" ? internalConfig(url, clientId, secret) : oidc.discovery(url, clientId, secret);
    c.catch(() => configs.delete(cacheKey));
    configs.set(cacheKey, c);
  }
  return c;
}

async function internalConfig(issuer: URL, clientId: string, secret: string): Promise<oidc.Configuration> {
  const res = await fetch(new URL(`${issuer.pathname.replace(/\/$/, "")}/.well-known/openid-configuration`, issuer), {
    headers: { Accept: "application/json" },
    cache: "no-store",
  });
  if (!res.ok) throw new Error(`oidc discovery ${res.status}`);
  const config = new oidc.Configuration((await res.json()) as oidc.ServerMetadata, clientId, secret);
  oidc.allowInsecureRequests(config);
  return config;
}

export const staffConfig = () => discover(env.staffIssuer(), env.staffClientId(), env.staffClientSecret());
const boothConfig = () => discover(env.boothIssuer(), env.boothClientId(), env.boothClientSecret());

export const redirectUri = () => `${env.publicOrigin()}/bff/auth/callback`;

export async function buildLoginUrl(): Promise<{ url: URL; verifier: string; state: string; nonce: string }> {
  const config = await staffConfig();
  const verifier = oidc.randomPKCECodeVerifier();
  const state = oidc.randomState();
  const nonce = oidc.randomNonce();
  const url = oidc.buildAuthorizationUrl(config, {
    redirect_uri: redirectUri(),
    scope: "openid profile",
    code_challenge: await oidc.calculatePKCECodeChallenge(verifier),
    code_challenge_method: "S256",
    state,
    nonce,
    // Every patient starts with a fresh staff sign-in; never reuse an SSO session at the booth.
    prompt: "login",
    max_age: "0",
  });
  return { url, verifier, state, nonce };
}

export async function completeLogin(currentUrl: URL, verifier: string, state: string, nonce: string) {
  const config = await staffConfig();
  const tokens = await oidc.authorizationCodeGrant(config, currentUrl, {
    pkceCodeVerifier: verifier,
    expectedState: state,
    expectedNonce: nonce,
    idTokenExpected: true,
  });
  const claims = tokens.claims();
  if (!claims) throw new Error("no id token");
  const name =
    (typeof claims.given_name === "string" && claims.given_name) ||
    (typeof claims.name === "string" && claims.name) ||
    (typeof claims.preferred_username === "string" && claims.preferred_username) ||
    "";
  return { sub: claims.sub, name, access_token: tokens.access_token, expires_in: tokens.expiresIn() };
}

let boothToken: { value: string; exp: number } | null = null;

/** Booth device credential (client credentials grant), cached until 30 s before expiry. */
export async function boothAccessToken(): Promise<string> {
  if (boothToken && boothToken.exp > Date.now() + 30_000) return boothToken.value;
  const tokens = await oidc.clientCredentialsGrant(await boothConfig());
  boothToken = { value: tokens.access_token, exp: Date.now() + (tokens.expiresIn() ?? 60) * 1000 };
  return boothToken.value;
}
