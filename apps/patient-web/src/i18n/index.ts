import { ar } from "./ar";
import { en } from "./en";
import { ru } from "./ru";
import { tr, type Dict } from "./tr";

export type { Dict } from "./tr";

/** Booth languages the client has dictionaries for; the api decides which of them are enabled. */
export const LANGS = ["tr", "en", "ar", "ru"] as const;
export type Lang = (typeof LANGS)[number];
export type Dir = "ltr" | "rtl";

export const DICTS: Record<Lang, Dict> = { tr, en, ar, ru };

/** Own-language names, used when the api's language list is unavailable. */
export const AUTONYMS: Record<Lang, string> = { tr: "Türkçe", en: "English", ar: "العربية", ru: "Русский" };

export function isLang(code: unknown): code is Lang {
  return typeof code === "string" && (LANGS as readonly string[]).includes(code);
}

/** Unknown or missing codes fall back to Turkish (older api without `language`). */
export function toLang(code: unknown): Lang {
  return isLang(code) ? code : "tr";
}

export function dirOf(lang: Lang): Dir {
  return lang === "ar" ? "rtl" : "ltr";
}

export function dictFor(lang: Lang): Dict {
  return DICTS[lang];
}
