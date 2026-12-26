/**
 * «Çok yaşayın!» (owner feature, v1.0.1, wording approved 2026-12-26): when the relay tells the booth the patient
 * sneezed (`{"type": "sound", "kind": "sneeze"}`, services/inference voice/sneeze.py), Viva says it over the open
 * question as an aside, and the same question stays open. The speech service heard no words in it, so it is never an
 * answer and changes nothing in the visit (no turn event, no triage).
 *
 * Whether she says it: the setting `voice.bless_sneeze` is on (on at install), speech is allowed, the line has
 * text in the visit's language (English, Arabic and Russian, signed 2026-12-26, are empty until applied with
 * content/phrases: she stays quiet in them until then), she is not speaking herself (a sneeze over her own line is let
 * pass), and she has not said it in the last `BLESS_GAP_MS` (one blessing per burst of sneezes).
 */

/** One blessing per burst: none within this long of the last. */
export const BLESS_GAP_MS = 10_000;

export interface BlessContext {
  enabled: boolean;
  text: string;
  /** A line of hers is playing or about to (her own voice: she lets the sneeze pass). */
  speaking: boolean;
  now: number;
  /** When she last said it (`-Infinity`: not yet this visit). */
  lastAt: number;
}

export function mayBless(c: BlessContext): boolean {
  return c.enabled && !!c.text.trim() && !c.speaking && c.now - c.lastAt >= BLESS_GAP_MS;
}
