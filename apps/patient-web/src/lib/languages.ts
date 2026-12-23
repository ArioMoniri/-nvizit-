import { toLang } from "@/i18n";
import type { LanguageInfo } from "@/lib/schemas";

/** What the booth offers when the language list cannot be loaded (older api): Turkish only. */
export const TURKISH_ONLY: LanguageInfo[] = [{ code: "tr", name: "Türkçe", dir: "ltr", reviewed: true }];

/** Enabled languages the client also has a dictionary for, in api order; Turkish always available. The api lists
 *  only the languages installed on its server (pack translations and booth texts) and switched on there. */
export function usableLanguages(list: readonly LanguageInfo[]): LanguageInfo[] {
  const known = list.filter((l) => toLang(l.code) === l.code);
  return known.some((l) => l.code === "tr") ? known : [...TURKISH_ONLY, ...known];
}
