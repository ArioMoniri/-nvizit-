import "server-only";

/** First non-empty of the given names; the second name is the one infra/compose/apps.yml sets. */
function required(...names: string[]): string {
  for (const name of names) {
    const v = process.env[name]?.trim();
    if (v) return v;
  }
  throw new Error(`missing environment variable ${names.join(" or ")}`);
}

const list = (name: string, fallback: string) =>
  (process.env[name] ?? fallback)
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);

export const env = {
  publicOrigin: () => required("OPS_PUBLIC_ORIGIN", "PUBLIC_ORIGIN").replace(/\/$/, ""),
  issuer: () => required("OPS_OIDC_ISSUER", "OPS_ISSUER"),
  clientId: () => required("OPS_OIDC_CLIENT_ID", "OPS_CLIENT_ID"),
  clientSecret: () => required("OPS_OIDC_CLIENT_SECRET", "OPS_CLIENT_SECRET"),
  acrValues: () => process.env.OPS_OIDC_ACR_VALUES?.trim() || undefined,
  sessionSecret: () => {
    const s = required("OPS_SESSION_SECRET", "SESSION_SECRET");
    if (s.length < 32) throw new Error("OPS_SESSION_SECRET must be at least 32 characters");
    return s;
  },
  /** services/metrics base URL; a trailing /ops/v1 (as METRICS_BASE_URL carries it) is accepted. */
  metricsUrl: () =>
    required("OPS_METRICS_URL", "METRICS_BASE_URL")
      .replace(/\/$/, "")
      .replace(/\/ops\/v1$/, ""),
  webauthnAmr: () => list("OPS_WEBAUTHN_AMR", "webauthn,hwk,passkey"),
  webauthnAcr: () => list("OPS_WEBAUTHN_ACR", "webauthn,urn:onvizit:acr:webauthn"),
};

/** Absolute session lifetime; the access token is refreshed inside it. */
export const SESSION_MAX_MS = 8 * 60 * 60 * 1000;
