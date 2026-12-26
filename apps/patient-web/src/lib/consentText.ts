import { tr } from "@/i18n/tr";
import type { Dict } from "@/i18n";
import { legalFor, type Deployment } from "@/i18n/legal";
import type { ConsentScope } from "@/lib/schemas";
import { sha256Hex as plainSha256 } from "@/lib/sha256";

/** Scopes the API's consent endpoint takes; research has its own screen (P9). */
export type ProcessingScope = Exclude<ConsentScope, "research">;

function scopeText(t: Dict, d: Deployment, scope: ProcessingScope): readonly [string, string] {
  const c = legalFor(t, d).consent;
  switch (scope) {
    case "health_data_processing":
      return [t.consent.scopeHealth, c.scopeHealthHint];
    case "ai_processing_cross_border":
      return [t.consent.scopeAi, c.scopeAiHint];
    case "voice_recording":
      return [t.consent.scopeVoice, c.scopeVoiceHint];
  }
}

/**
 * Exact text the patient was shown for a scope, in the language and deployment variant it was shown in: the
 * aydınlatma metni plus that checkbox's label and hint. Its sha256 goes to the api, so it must match the screen.
 */
export function consentText(scope: ProcessingScope, d: Deployment, t: Dict = tr): string {
  const c = legalFor(t, d).consent;
  return [t.consent.textTitle, ...c.short, ...c.text, ...scopeText(t, d, scope)].join("\n");
}

/** Exact text shown on the research screen, in the language and deployment variant it was shown in. */
export function researchText(d: Deployment, t: Dict = tr): string {
  const r = legalFor(t, d).research;
  return [t.research.title, t.research.body, t.research.detailsTitle, ...r.details, r.consent].join("\n");
}

/**
 * The research screen's own line for the read-aloud passage (label and hint), in the language shown.
 * Hashed on its own: the api stores it as the `research_passage` consent, apart from the research text.
 */
export function passageConsentText(d: Deployment, t: Dict = tr): string {
  return [t.research.passageConsent, legalFor(t, d).research.passageConsentHint].join("\n");
}

export async function sha256Hex(text: string): Promise<string> {
  // A booth over plain http has no Web Crypto: the same hash, computed in plain code.
  if (typeof crypto === "undefined" || !crypto.subtle) return plainSha256(text);
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, "0")).join("");
}

/**
 * The sha256 the research text is signed under (`legal.onprem.research.revision.approved_sha256`): the module helper
 * a sign-off takes its hash from, the same digest the api stores as the research consent's `text_sha256`.
 */
export async function researchTextSha256(d: Deployment, t: Dict = tr): Promise<string> {
  return sha256Hex(researchText(d, t));
}

/** The signed revision of the research text in this deployment, or null where none is recorded (the cloud). */
export function researchRevision(d: Deployment, t: Dict = tr): Dict["legal"]["onprem"]["research"]["revision"] | null {
  return d === "onprem" ? t.legal.onprem.research.revision : null;
}

/**
 * True when the research text this booth would show is the one signed: its sign-off names a role, a date and a
 * decision, and the text hashes to `approved_sha256`. An edit that was not signed (or the old text after a new
 * revision) is refused: the research screen does not offer joining with it.
 */
export async function researchApproved(d: Deployment, t: Dict = tr): Promise<boolean> {
  const rev = researchRevision(d, t);
  if (rev === null) return true;
  const s = rev.signoff;
  if (s.role.trim() === "" || !/^\d{4}-\d{2}-\d{2}$/.test(s.at) || s.decision.trim() === "") return false;
  return (await researchTextSha256(d, t)) === rev.approved_sha256;
}

export async function consentHashes(scopes: readonly ProcessingScope[], d: Deployment, t: Dict = tr): Promise<Record<string, string>> {
  const entries = await Promise.all(scopes.map(async (s) => [s, await sha256Hex(consentText(s, d, t))] as const));
  return Object.fromEntries(entries);
}
