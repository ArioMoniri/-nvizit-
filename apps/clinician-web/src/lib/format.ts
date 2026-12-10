/** tr-TR formatting. Every figure is rendered with tabular numerals by the stylesheet. */

export const TIME_ZONE = "Europe/Istanbul";

const clinicalNumber = new Intl.NumberFormat("tr-TR", { useGrouping: false, maximumFractionDigits: 2 });

/** Number and unit for clinical values: no thousands grouping, Turkish decimal comma. */
export function fmtClinical(value: number, unit: string): { number: string; unit: string; text: string } {
  const number = clinicalNumber.format(value);
  const trimmedUnit = unit.trim();
  return { number, unit: trimmedUnit, text: trimmedUnit ? `${number} ${trimmedUnit}` : number };
}

const timeFmt = new Intl.DateTimeFormat("tr-TR", { hour: "2-digit", minute: "2-digit", timeZone: TIME_ZONE });
const dateFmt = new Intl.DateTimeFormat("tr-TR", { day: "numeric", month: "long", year: "numeric", timeZone: TIME_ZONE });
const dayMonthFmt = new Intl.DateTimeFormat("tr-TR", { day: "numeric", month: "long", timeZone: TIME_ZONE });
const weekdayFmt = new Intl.DateTimeFormat("tr-TR", { weekday: "long", timeZone: TIME_ZONE });
const isoDayFmt = new Intl.DateTimeFormat("en-CA", { year: "numeric", month: "2-digit", day: "2-digit", timeZone: TIME_ZONE });

export function fmtTime(iso: string | Date): string {
  return timeFmt.format(typeof iso === "string" ? new Date(iso) : iso);
}

export function fmtDate(iso: string | Date): string {
  return dateFmt.format(typeof iso === "string" ? new Date(iso) : iso);
}

/** "Salı, 9 Aralık" */
export function fmtWeekdayDayMonth(date: Date): string {
  const weekday = weekdayFmt.format(date);
  return `${weekday.charAt(0).toLocaleUpperCase("tr-TR")}${weekday.slice(1)}, ${dayMonthFmt.format(date)}`;
}

export function fmtDayMonth(date: Date): string {
  return dayMonthFmt.format(date);
}

/** Calendar day (YYYY-MM-DD) in the hospital's time zone. */
export function isoDay(date: Date): string {
  return isoDayFmt.format(date);
}

/** Monday of the hospital-local week containing `date`, as YYYY-MM-DD. */
export function weekStartIsoDay(date: Date): string {
  const day = isoDay(date);
  const utcNoon = new Date(`${day}T12:00:00Z`);
  const weekday = (utcNoon.getUTCDay() + 6) % 7;
  utcNoon.setUTCDate(utcNoon.getUTCDate() - weekday);
  return utcNoon.toISOString().slice(0, 10);
}

/** "7 dk 40 sn", "45 sn", "1 sa 3 dk" */
export function fmtDuration(totalSeconds: number): string {
  const s = Math.max(0, Math.round(totalSeconds));
  const hours = Math.floor(s / 3600);
  const minutes = Math.floor((s % 3600) / 60);
  const seconds = s % 60;
  if (hours > 0) return minutes > 0 ? `${hours} sa ${minutes} dk` : `${hours} sa`;
  if (minutes > 0) return seconds > 0 ? `${minutes} dk ${seconds} sn` : `${minutes} dk`;
  return `${seconds} sn`;
}

/** "0:12" for audio offsets. */
export function fmtClock(ms: number): string {
  const total = Math.max(0, Math.floor(ms / 1000));
  const minutes = Math.floor(total / 60);
  const seconds = total % 60;
  return `${minutes}:${seconds.toString().padStart(2, "0")}`;
}

/** "az önce", "3 dk önce", "2 sa önce", "9 Aralık 2026" */
export function fmtRelativeAge(iso: string, now: number): string {
  const ageS = Math.max(0, Math.round((now - new Date(iso).getTime()) / 1000));
  if (ageS < 45) return "az önce";
  if (ageS < 3600) return `${Math.max(1, Math.round(ageS / 60))} dk önce`;
  if (ageS < 86400) return `${Math.round(ageS / 3600)} sa önce`;
  return fmtDate(iso);
}

const ONES = ["", "bir", "iki", "üç", "dört", "beş", "altı", "yedi", "sekiz", "dokuz"];
const TENS = ["", "on", "yirmi", "otuz", "kırk", "elli", "altmış", "yetmiş", "seksen", "doksan"];

/** The last word a Turkish speaker says when reading the integer aloud. */
function lastSpokenWord(n: number): string {
  if (n === 0) return "sıfır";
  if (n % 10 !== 0) return ONES[n % 10] ?? "";
  if (n % 100 !== 0) return TENS[Math.floor((n % 100) / 10)] ?? "";
  if (n % 1000 !== 0) return "yüz";
  if (n % 1_000_000 !== 0) return "bin";
  return "milyon";
}

/**
 * Third-person possessive suffix after a numeral, with apostrophe: 1'i, 2'si, 3'ü, 6'sı, 10'u, 40'ı.
 * Follows vowel harmony and the buffer consonant of the spoken form.
 */
export function withPossessive(n: number): string {
  const word = lastSpokenWord(Math.abs(Math.trunc(n)));
  const vowels = word.match(/[aeıioöuü]/g) ?? ["e"];
  const last = vowels[vowels.length - 1];
  const harmony: Record<string, string> = { a: "ı", ı: "ı", e: "i", i: "i", o: "u", u: "u", ö: "ü", ü: "ü" };
  const vowel = harmony[last ?? "e"] ?? "i";
  const endsInVowel = /[aeıioöuü]$/.test(word);
  return `${n}'${endsInVowel ? "s" : ""}${vowel}`;
}
