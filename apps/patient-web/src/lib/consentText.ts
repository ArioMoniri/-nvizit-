import { tr } from "@/i18n/tr";
import type { Dict } from "@/i18n";
import type { ConsentScope } from "@/lib/schemas";

/** Scopes the API's consent endpoint takes; research has its own screen (P9). */
export type ProcessingScope = Exclude<ConsentScope, "research">;

function scopeText(t: Dict, scope: ProcessingScope): readonly [string, string] {
  switch (scope) {
    case "health_data_processing":
      return [t.consent.scopeHealth, t.consent.scopeHealthHint];
    case "ai_processing_cross_border":
      return [t.consent.scopeAi, t.consent.scopeAiHint];
    case "voice_recording":
      return [t.consent.scopeVoice, t.consent.scopeVoiceHint];
  }
}

/**
 * Exact text the patient was shown for a scope, in the language it was shown in: the aydınlatma metni
 * plus that checkbox's label and hint. Its sha256 goes to the api, so it must match the screen.
 */
export function consentText(scope: ProcessingScope, t: Dict = tr): string {
  return [t.consent.textTitle, ...t.consent.short, ...t.consent.text, ...scopeText(t, scope)].join("\n");
}

/** Exact text shown on the research screen, in the language it was shown in. */
export function researchText(t: Dict = tr): string {
  return [t.research.title, t.research.body, t.research.detailsTitle, ...t.research.details, t.research.consent].join("\n");
}

/**
 * The research screen's own line for the read-aloud passage (label and hint), in the language shown.
 * Hashed on its own: the api stores it as the `research_passage` consent, apart from the research text.
 */
export function passageConsentText(t: Dict = tr): string {
  return [t.research.passageConsent, t.research.passageConsentHint].join("\n");
}

export async function sha256Hex(text: string): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, "0")).join("");
}

export async function consentHashes(scopes: readonly ProcessingScope[], t: Dict = tr): Promise<Record<string, string>> {
  const entries = await Promise.all(scopes.map(async (s) => [s, await sha256Hex(consentText(s, t))] as const));
  return Object.fromEntries(entries);
}
