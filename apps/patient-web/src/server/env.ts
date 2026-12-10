import "server-only";
import { z } from "zod";
import { Department } from "@/lib/schemas";

/**
 * BFF configuration. Secrets come from the environment only (k8s secret / compose env file).
 * Read lazily so `next build` does not need runtime secrets.
 */
function required(name: string): string {
  const v = process.env[name];
  if (!v) throw new Error(`missing env ${name}`);
  return v;
}

export const env = {
  apiBaseUrl: () => required("API_BASE_URL").replace(/\/+$/, ""),
  publicOrigin: () => required("PUBLIC_ORIGIN").replace(/\/+$/, ""),
  cookieSecret: () => required("BOOTH_COOKIE_SECRET"),
  staffIssuer: () => required("STAFF_OIDC_ISSUER"),
  staffClientId: () => required("STAFF_OIDC_CLIENT_ID"),
  staffClientSecret: () => required("STAFF_OIDC_CLIENT_SECRET"),
  boothIssuer: () => required("BOOTH_OIDC_ISSUER"),
  boothClientId: () => required("BOOTH_OIDC_CLIENT_ID"),
  boothClientSecret: () => required("BOOTH_OIDC_CLIENT_SECRET"),
  inferenceBaseUrl: () => (process.env.INFERENCE_BASE_URL ?? "").replace(/\/+$/, ""),
  internalToken: () => process.env.INTERNAL_TOKEN ?? "",
  researchEnabled: () => process.env.RESEARCH_ENABLED === "true",
  termsVersion: () => process.env.TERMS_VERSION ?? "kvkk-aydinlatma-v1",
  departments: (): Department[] => {
    const raw = process.env.BOOTH_DEPARTMENTS;
    if (!raw) return [];
    try {
      const parsed = z.array(Department).safeParse(JSON.parse(raw));
      return parsed.success ? parsed.data : [];
    } catch {
      return [];
    }
  },
};

/** Patient session idle timeout (ms). Matches the client idle reset. */
export const IDLE_MS = 10 * 60 * 1000;
/** Staff sign-in is short: it only lasts until a patient session is started. */
export const STAFF_MS = 15 * 60 * 1000;
