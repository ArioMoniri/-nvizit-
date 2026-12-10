import type { Lang } from "./index";

/** BCP 47 tag for Intl in the session language, always with Western digits (`-u-nu-latn`). */
export function intlLocale(lang: Lang): string {
  return `${lang === "tr" ? "tr-TR" : lang}-u-nu-latn`;
}

/** Hospital time: booth clocks read Istanbul time, whatever the tablet is set to. */
export const TIME_ZONE = "Europe/Istanbul";

/** Clinical number: no grouping, up to 3 decimals, session-language decimal mark. */
export function fmtNumber(n: number, lang: Lang = "tr"): string {
  return new Intl.NumberFormat(intlLocale(lang), { useGrouping: false, maximumFractionDigits: 3 }).format(n);
}

/** `14:20` in hospital time. */
export function fmtTime(value: string | Date, lang: Lang): string {
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return "—";
  return new Intl.DateTimeFormat(intlLocale(lang), { hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZone: TIME_ZONE }).format(d);
}

/** `10 Aralık` / `10 December` / `10 декабря`, no year. */
export function fmtDayMonth(value: string | Date, lang: Lang): string {
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return "—";
  return new Intl.DateTimeFormat(intlLocale(lang), { day: "numeric", month: "long", timeZone: TIME_ZONE }).format(d);
}
