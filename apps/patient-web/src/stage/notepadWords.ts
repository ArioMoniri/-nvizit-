import type { Lang } from "@/i18n";

/**
 * RB-62: the notepad's new words, NOT SIGNED. They are listed for the owner in docs/review/rb62-strings.md
 * (Turkish in the formal "siz" form, with the Arabic, English and Russian drafts) and shown only with the
 * `notepad.new_words` presentation setting, which is off until they are signed. Everything else on the
 * notepad is signed text (stage.summary, collected, collectedLive) or the patient's own words; with the
 * setting off each of these places falls back to a signed status word (named per key below).
 */
export interface NotepadWords {
  /** Heading over what is still missing in the sections already reached (skipped, still to check). */
  gaps: (n: number) => string;
  /** Heading over the sections still to come. */
  toCome: string;
  /** The tag of a section passed over with something missing (off: "Kontrol edilecek", else "Atlandı"). */
  open: string;
  /** After "Atlandı" on a skipped row: what happens next (off: "Atlandı" alone). */
  skippedNext: string;
  /** On a row told in the story and not yet checked, over the patient's words (off: "Kontrol edilecek"). */
  toldCheck: string;
  /** Under the title when someone answers for the patient: a parent for a child, or another person. */
  proxy: { child: string; other: string };
}

export const NOTEPAD_WORDS: Record<Lang, NotepadWords> = {
  tr: {
    gaps: (n) => `Eksik kalanlar (${n})`,
    toCome: "Sıradaki bölümler",
    open: "Eksik kaldı",
    skippedNext: "Sonunda özetinizde ekleyebilirsiniz",
    toldCheck: "Anlattınız, birlikte kontrol edeceğiz",
    proxy: { child: "Çocuğunuz için verdiğiniz yanıtlar", other: "Hasta adına verdiğiniz yanıtlar" },
  },
  ar: {
    gaps: (n) => `ما زال ناقصًا (${n})`,
    toCome: "الأقسام التالية",
    open: "ما زال ناقصًا",
    skippedNext: "يمكنكم إضافته في ملخصكم في النهاية",
    toldCheck: "ذكرتم ذلك، وسنتحقق منه معكم",
    proxy: { child: "إجاباتكم عن طفلكم", other: "إجاباتكم نيابةً عن المريض" },
  },
  en: {
    gaps: (n) => `Still missing (${n})`,
    toCome: "Sections still to come",
    open: "Incomplete",
    skippedNext: "You can add it in your summary at the end",
    toldCheck: "You told us this; we will check it together",
    proxy: { child: "Your answers for your child", other: "Your answers for the patient" },
  },
  ru: {
    gaps: (n) => `Ещё не заполнено (${n})`,
    toCome: "Следующие разделы",
    open: "Не завершено",
    skippedNext: "Вы сможете добавить это в сводке в конце",
    toldCheck: "Вы это рассказали, мы проверим это вместе",
    proxy: { child: "Ваши ответы за ребёнка", other: "Ваши ответы за пациента" },
  },
};
