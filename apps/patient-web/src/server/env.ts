import "server-only";
import { z } from "zod";
import { DEFAULT_TERMS_VERSION } from "@/lib/localize";
import { Department } from "@/lib/schemas";
import type { Deployment } from "@/i18n/legal";

/**
 * BFF configuration. Secrets come from the environment only (k8s secret / compose env file).
 * Read lazily so `next build` does not need runtime secrets.
 */
function required(name: string): string {
  const v = process.env[name];
  if (!v) throw new Error(`missing env ${name}`);
  return v;
}

/** Names match infra/compose/apps.yml (service `patient-web`). */
export const env = {
  /** services/api base including `/api/v1` (e.g. http://api:8000/api/v1); a bare origin gets `/api/v1` appended. */
  apiBaseUrl: () => {
    const base = required("API_BASE_URL").replace(/\/+$/, "");
    return base.endsWith("/api/v1") ? base : `${base}/api/v1`;
  },
  publicOrigin: () => required("PUBLIC_ORIGIN").replace(/\/+$/, ""),
  cookieSecret: () => required("SESSION_SECRET"),
  staffIssuer: () => required("STAFF_ISSUER"),
  staffClientId: () => required("STAFF_CLIENT_ID"),
  staffClientSecret: () => required("STAFF_CLIENT_SECRET"),
  boothIssuer: () => required("BOOTH_ISSUER"),
  boothClientId: () => required("BOOTH_CLIENT_ID"),
  boothClientSecret: () => required("BOOTH_CLIENT_SECRET"),
  inferenceBaseUrl: () => (process.env.INFERENCE_BASE_URL ?? "").replace(/\/+$/, ""),
  internalToken: () => process.env.INTERNAL_TOKEN ?? "",
  // Same rule as the api's research_available: switched on AND an ethics approval reference set.
  researchEnabled: () => process.env.RESEARCH_ENABLED === "true" && (process.env.ETHICS_APPROVAL_REF ?? "").trim() !== "",
  // Fewer confirmation taps (ONVIZIT_LEAN_CONFIRM, default on; signed 2026-12-12, content/packs/SIGNOFF.md
  // "Fewer confirmation taps"). Set to off/false/0 to turn it off.
  leanConfirm: () => !["off", "false", "0"].includes((process.env.ONVIZIT_LEAN_CONFIRM || "on").trim().toLowerCase()),
  termsVersion: () => process.env.TERMS_VERSION ?? DEFAULT_TERMS_VERSION,
  // The api's profile (same variable): it picks the legal texts the booth shows. The BFF runs in the cloud
  // product; the pod has no BFF and says its profile in `GET /booth/presentation`.
  deployment: (): Deployment => ((process.env.ONVIZIT_DEPLOYMENT ?? "").trim().toLowerCase() === "onprem" ? "onprem" : "cloud"),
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
