import type { Lang } from "@/i18n";

/**
 * RB-62: the notepad's new words, NOT SIGNED. They are listed for the owner in docs/review/rb62-strings.md
 * (Turkish in the formal "siz" form, with the Arabic, English and Russian drafts) and shown only with the
 * `notepad.new_words` presentation setting, which is off until they are signed. Everything else on the
 * notepad is signed text (stage.summary, collected, collectedLive) or the patient's own words; with the
 * setting off each of these places falls back to a signed status word (named per key below).
 */
export interface NotepadWords {
  /** Heading over what is still missing in the sections already reached (skipped, still to check); off: the
   * signed status words of what it holds, "Atlandı · Kontrol edilecek (3)". */
  gaps: (n: number) => string;
  /** Heading over the sections still to come. */
  toCome: string;
  /** The button over the patient's answers, below the section rows (off: the signed "Yanıtlarınız"). */
  answers: string;
  /** After "Atlandı" on a skipped row: what happens next (off: "Atlandı" alone). */
  skippedNext: string;
  /** On a row told in the story and not yet checked, over the patient's words (off: "Kontrol edilecek"). */
  toldCheck: string;
  /**
   * Round 4: the chip of a row told and not yet checked, in a section's row and in the missing box: what
   * happens, not who checks (off: "Kontrol edilecek", which read as the patient's mistake).
   */
  again: string;
  /** Under the title when someone answers for the patient: a parent for a child, or another person. */
  proxy: { child: string; other: string };
}

export const NOTEPAD_WORDS: Record<Lang, NotepadWords> = {
  tr: {
    gaps: (n) => `Eksik kalanlar (${n})`,
    toCome: "Sıradaki bölümler",
    answers: "Verdiğiniz yanıtlar",
    skippedNext: "Sonunda özetinizde ekleyebilirsiniz",
    toldCheck: "Anlattınız, birlikte kontrol edeceğiz",
    again: "Tekrar sorulacak",
    proxy: { child: "Çocuğunuz için verdiğiniz yanıtlar", other: "Hasta adına verdiğiniz yanıtlar" },
  },
  ar: {
    gaps: (n) => `ما زال ناقصًا (${n})`,
    toCome: "الأقسام التالية",
    answers: "إجاباتكم",
    skippedNext: "يمكنكم إضافته في ملخصكم في النهاية",
    toldCheck: "ذكرتم ذلك، وسنتحقق منه معكم",
    again: "سنسأل عنه مجددًا",
    proxy: { child: "إجاباتكم عن طفلكم", other: "إجاباتكم نيابةً عن المريض" },
  },
  en: {
    gaps: (n) => `Still missing (${n})`,
    toCome: "Sections still to come",
    answers: "The answers you gave",
    skippedNext: "You can add it in your summary at the end",
    toldCheck: "You told us this; we will check it together",
    again: "We will ask again",
    proxy: { child: "Your answers for your child", other: "Your answers for the patient" },
  },
  ru: {
    gaps: (n) => `Ещё не заполнено (${n})`,
    toCome: "Следующие разделы",
    answers: "Ваши ответы",
    skippedNext: "Вы сможете добавить это в сводке в конце",
    toldCheck: "Вы это рассказали, мы проверим это вместе",
    again: "Спросим ещё раз",
    proxy: { child: "Ваши ответы за ребёнка", other: "Ваши ответы за пациента" },
  },
};
