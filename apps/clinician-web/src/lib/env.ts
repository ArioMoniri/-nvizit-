/** Server-only configuration. Read lazily so `next build` does not require runtime secrets. */

export interface ServerEnv {
  apiBaseUrl: string;
  appOrigin: string;
  oidcIssuer: string;
  oidcClientId: string;
  oidcClientSecret: string;
  sessionSecret: string;
  requiredRole: string;
}

function required(name: string): string {
  const value = process.env[name];
  if (!value) throw new Error(`Missing required environment variable ${name}`);
  return value;
}

export function serverEnv(): ServerEnv {
  return {
    apiBaseUrl: required("API_BASE_URL").replace(/\/+$/, ""),
    appOrigin: required("APP_ORIGIN").replace(/\/+$/, ""),
    oidcIssuer: required("OIDC_ISSUER").replace(/\/+$/, ""),
    oidcClientId: required("OIDC_CLIENT_ID"),
    oidcClientSecret: required("OIDC_CLIENT_SECRET"),
    sessionSecret: sessionSecret(),
    requiredRole: process.env.OIDC_REQUIRED_ROLE ?? "clinician",
  };
}

export function sessionSecret(): string {
  const secret = required("SESSION_SECRET");
  if (secret.length < 32) throw new Error("SESSION_SECRET must be at least 32 characters");
  return secret;
}
