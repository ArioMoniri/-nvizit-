import type { Lang } from "./index";

/**
 * Owner decision 163 (2026-12-23): the on-prem research screen's first line names the reading data ("…ve metinleri
 * okuma süreniz gibi ekran kullanım bilgileriniz"). The Turkish is signed in decision 163; the en/ar/ru
 * translations (Arabic in the formal plural, Russian with "Вы") in owner decision 170, on the AI-draft basis of
 * decision 144. Every language now shows its signed line from its own dictionary
 * (`legal.onprem.research.details[0]`, pinned by `revision.approved_sha256`).
 *
 * `READING_DATA_BEFORE` keeps the decision-149 line each language showed before, which the booth now refuses.
 * A future change of the line: put it into the dictionary, set its `revision.signoff` (role, date, decision) and
 * take `approved_sha256` from `researchTextSha256("onprem", dict)` (src/lib/consentText.ts), then record the
 * sign-off in content/packs/SIGNOFF.md.
 */
export const READING_DATA_SIGNED: Readonly<Record<Lang, boolean>> = { tr: true, en: true, ar: true, ru: true };

export const READING_DATA_BEFORE: Readonly<Record<Lang, string>> = {
  tr: "Görüşmenizin bir kopyası araştırma için hastanenin sunucusunda saklanır.",
  en: "A copy of your talk is kept for research on the hospital's server.",
  ar: "تُحفظ نسخة من مقابلتكم لأغراض البحث على خادم المستشفى.",
  ru: "Для исследования на сервере больницы сохраняется копия Вашей беседы.",
};
