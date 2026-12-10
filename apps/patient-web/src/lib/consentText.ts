import { tr } from "@/i18n/tr";
import type { ConsentScope } from "@/lib/schemas";

/** Scopes the API's consent endpoint takes; research has its own screen (P9). */
export type ProcessingScope = Exclude<ConsentScope, "research">;

const SCOPE_TEXT: Record<ProcessingScope, readonly [string, string]> = {
  health_data_processing: [tr.consent.scopeHealth, tr.consent.scopeHealthHint],
  ai_processing_cross_border: [tr.consent.scopeAi, tr.consent.scopeAiHint],
  voice_recording: [tr.consent.scopeVoice, tr.consent.scopeVoiceHint],
};

/** Exact text the patient was shown for a scope: the aydınlatma metni plus that checkbox's label and hint. */
export function consentText(scope: ProcessingScope): string {
  return [tr.consent.textTitle, ...tr.consent.short, ...tr.consent.text, ...SCOPE_TEXT[scope]].join("\n");
}

/** Exact text shown on the research screen. */
export function researchText(): string {
  return [tr.research.title, tr.research.body, tr.research.detailsTitle, ...tr.research.details, tr.research.consent].join("\n");
}

export async function sha256Hex(text: string): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, "0")).join("");
}

export async function consentHashes(scopes: readonly ProcessingScope[]): Promise<Record<string, string>> {
  const entries = await Promise.all(scopes.map(async (s) => [s, await sha256Hex(consentText(s))] as const));
  return Object.fromEntries(entries);
}
