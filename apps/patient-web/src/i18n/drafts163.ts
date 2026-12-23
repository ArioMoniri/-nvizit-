import type { Lang } from "./index";

/**
 * Owner decision 163 (2026-12-23): the on-prem research screen's first line names the reading data ("…ve metinleri
 * okuma süreniz gibi ekran kullanım bilgileriniz"). The Turkish is signed and shown (`tr.legal.onprem.research`,
 * revision 163). The en/ar/ru lines below are AI drafts on the basis of decision 144 (Arabic in the formal plural,
 * Russian with "Вы") that nobody has confirmed yet: they are NOT in the dictionaries and the booth never shows
 * them. Until they are confirmed, an en/ar/ru patient keeps the line signed in decision 149.
 *
 * To sign one: put the line into `legal.onprem.research.details[0]` of that language's dictionary, set its
 * `revision.signoff` (role, date, decision) and take `approved_sha256` from `researchTextSha256("onprem", dict)`
 * (src/lib/consentText.ts), then flip the language here and record the sign-off in content/packs/SIGNOFF.md.
 */
export const READING_DATA_SIGNED: Readonly<Record<Lang, boolean>> = { tr: true, en: false, ar: false, ru: false };

export const READING_DATA_DRAFTS: Readonly<Record<Exclude<Lang, "tr">, { before: string; draft: string; review: string }>> = {
  en: {
    before: "A copy of your talk is kept for research on the hospital's server.",
    draft: "A copy of your talk and information on how you use the screen, such as how long you take to read the texts, are kept for research on the hospital's server.",
    review: "ai_draft_unconfirmed",
  },
  ar: {
    before: "تُحفظ نسخة من مقابلتكم لأغراض البحث على خادم المستشفى.",
    draft: "تُحفظ نسخة من مقابلتكم، ومعلومات عن استخدامكم للشاشة مثل المدة التي تستغرقونها في قراءة النصوص، لأغراض البحث على خادم المستشفى.",
    review: "ai_draft_unconfirmed",
  },
  ru: {
    before: "Для исследования на сервере больницы сохраняется копия Вашей беседы.",
    draft: "Для исследования на сервере больницы сохраняются копия Вашей беседы и сведения о том, как Вы пользуетесь экраном, например сколько времени Вы читаете тексты.",
    review: "ai_draft_unconfirmed",
  },
};
