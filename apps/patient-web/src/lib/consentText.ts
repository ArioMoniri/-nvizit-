import { tr } from "@/i18n/tr";
import type { Dict } from "@/i18n";
import { legalFor, type Deployment } from "@/i18n/legal";
import type { ConsentScope } from "@/lib/schemas";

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
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, "0")).join("");
}

export async function consentHashes(scopes: readonly ProcessingScope[], d: Deployment, t: Dict = tr): Promise<Record<string, string>> {
  const entries = await Promise.all(scopes.map(async (s) => [s, await sha256Hex(consentText(s, d, t))] as const));
  return Object.fromEntries(entries);
}
