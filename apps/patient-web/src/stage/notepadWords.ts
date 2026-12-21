import type { Lang } from "@/i18n";

/**
 * RB-62: the notepad's new words, NOT SIGNED. They are listed for the owner in docs/review/rb62-strings.md
 * (Turkish in the formal "siz" form, with the Arabic, English and Russian drafts) and shown only with the
 * `notepad.new_words` presentation setting, which is off until they are signed. Everything else on the
 * notepad is signed text (stage.summary, collected, collectedLive) or the patient's own words.
 */
export interface NotepadWords {
  /** Heading over what is still missing in the sections already reached (skipped, still to check). */
  gaps: (n: number) => string;
  /** Heading over the sections still to come. */
  toCome: string;
}

export const NOTEPAD_WORDS: Record<Lang, NotepadWords> = {
  tr: { gaps: (n) => `Eksik kalanlar (${n})`, toCome: "Sıradaki bölümler" },
  ar: { gaps: (n) => `ما زال ناقصًا (${n})`, toCome: "الأقسام التالية" },
  en: { gaps: (n) => `Still missing (${n})`, toCome: "Sections still to come" },
  ru: { gaps: (n) => `Ещё не заполнено (${n})`, toCome: "Следующие разделы" },
};
