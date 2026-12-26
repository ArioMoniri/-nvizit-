/**
 * The pack's body-place questions on the body map (`pain_sites`, `skin_sites`): a tapped leaf of the drawing
 * records as the pack's own option code (its signed label), never a finer place. A code the drawing has no
 * place for ("Tüm vücut", "Ameliyat yeri", "Diğer", "Boğaz") stays a key beside the map (MapOffer.loose).
 */
import { boothOf, sideOf } from "./atlas";

type Rule = readonly [RegExp, string];

/** `{s}` is the leaf's side (sag / sol). First match wins; the booth code first rolls the finer hand and foot up. */
const PAIN: readonly Rule[] = [
  [/^(bas_|goz_|kulak_|yanak_|cene_|burun$|agiz$)/, "bas"],
  [/^boyun_/, "boyun"],
  [/^gogus_/, "gogus"],
  [/^sirt_/, "sirt"],
  [/^bel_/, "bel"],
  [/^yan_(sag|sol)$/, "{s}_yan"],
  [/^karin_alt_/, "alt_karin"],
  [/^karin_/, "karin"],
  [/^kasik_(sag|sol)$/, "kasik_{s}"],
  [/^omuz_/, "{s}_omuz"],
  [/^(kol_ust|dirsek|onkol)_/, "{s}_kol"],
  [/^(el_|basparmak_|parmaklar_)/, "{s}_el"],
  [/^kalca_/, "{s}_kalca"],
  [/^diz_/, "{s}_diz"],
  [/^(uyluk|baldir)_/, "{s}_bacak"],
  [/^(ayak_|taban_|topuk_)/, "{s}_ayak"],
];

const SKIN: readonly Rule[] = [
  [/^bas_(tepe|ense|yan_)/, "sacli_deri"],
  [/^(bas_|goz_|kulak_|yanak_|cene_|burun$|agiz$)/, "yuz"],
  [/^boyun_/, "boyun"],
  [/^(gogus_|sirt_|bel_|yan_|karin_)/, "govde"],
  [/^(omuz|kol_ust|dirsek|onkol)_/, "{s}_kol"],
  [/^parmaklar_/, "parmak_arasi"],
  [/^(el_|basparmak_)/, "{s}_el"],
  [/^(kalca|uyluk|diz|baldir)_/, "{s}_bacak"],
  [/^(ayak_|taban_|topuk_)/, "{s}_ayak"],
];

const RULES: Readonly<Record<string, readonly Rule[]>> = { pain_sites: PAIN, skin_sites: SKIN };

/** Whether a question's options are body places the map can draw. */
export const isBodySiteItem = (item: string) => item in RULES;

/** The rollup of one question: an atlas leaf → the pack's option code (null: no place of that question). */
export function siteRollup(item: string): ((leaf: string) => string | null) | undefined {
  const rules = RULES[item];
  if (!rules) return undefined;
  return (leaf: string) => {
    const b = boothOf(leaf);
    const side = sideOf(b) ?? sideOf(leaf);
    for (const [re, code] of rules) {
      if (!re.test(b)) continue;
      if (code.includes("{s}")) return side ? code.replace("{s}", side) : null;
      return code;
    }
    return null;
  };
}
