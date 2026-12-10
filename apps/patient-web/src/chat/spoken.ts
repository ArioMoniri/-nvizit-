import type { Lang } from "@/i18n";
import { norm } from "@/lib/voiceMatch";

/**
 * Deterministic readings of everyday spoken answers ("yedi", "üç gündür", "bir yetmiş beş"). Used for
 * numbers and as the offline fallback of the interpret endpoint; every result is still read back.
 */

const TR_UNITS: Record<string, number> = { sıfır: 0, bir: 1, iki: 2, üç: 3, dört: 4, beş: 5, altı: 6, yedi: 7, sekiz: 8, dokuz: 9 };
const TR_TENS: Record<string, number> = { on: 10, yirmi: 20, otuz: 30, kırk: 40, elli: 50, altmış: 60, yetmiş: 70, seksen: 80, doksan: 90 };
const EN_WORDS: Record<string, number> = {
  zero: 0, one: 1, two: 2, three: 3, four: 4, five: 5, six: 6, seven: 7, eight: 8, nine: 9, ten: 10,
  eleven: 11, twelve: 12, thirteen: 13, fourteen: 14, fifteen: 15, sixteen: 16, seventeen: 17, eighteen: 18, nineteen: 19,
  twenty: 20, thirty: 30, forty: 40, fifty: 50, sixty: 60, seventy: 70, eighty: 80, ninety: 90,
};

/** A run of number words read as a number. `groups` > 1 means "bir yetmiş beş"-style chunks (1 | 75). */
export interface WordNumber {
  value: number;
  groups: number[];
}

/** First spoken number in `text` (Turkish or English words), or null. "iki buçuk" is 2.5. */
export function wordNumber(text: string, lang: Lang): WordNumber | null {
  const toks = norm(text, lang).split(" ");
  const groups: number[] = [];
  let cur: number | null = null;
  let last: "unit" | "ten" | "hundred" | null = null;
  let started = false;
  let half = false;
  const push = () => {
    if (cur != null) groups.push(cur);
    cur = null;
    last = null;
  };
  for (const w of toks) {
    if (lang === "en") {
      const v = EN_WORDS[w];
      if (v !== undefined) {
        started = true;
        if (last === "ten" && v < 10) cur = (cur ?? 0) + v;
        else if (last !== null) {
          push();
          cur = v;
        } else cur = v;
        last = v >= 20 && v % 10 === 0 ? "ten" : "unit";
        continue;
      }
      if (w === "hundred" && cur != null) {
        cur *= 100;
        last = "hundred";
        continue;
      }
    }
    if (lang !== "tr") {
      if (started) break;
      continue;
    }
    const unit = TR_UNITS[w];
    const ten = TR_TENS[w];
    if (unit !== undefined) {
      started = true;
      // A unit after a unit starts a new group ("bir iki" is not a number of its own).
      if (last === "unit") push();
      cur = (cur ?? 0) + unit;
      last = "unit";
    } else if (ten !== undefined) {
      started = true;
      // A tens word after a unit or a tens word starts a new group: "bir | yetmiş beş".
      if (last === "unit" || last === "ten") push();
      cur = (cur ?? 0) + ten;
      last = "ten";
    } else if (w === "yüz") {
      started = true;
      cur = (cur ?? 1) * 100;
      last = "hundred";
    } else if (w === "bin") {
      started = true;
      cur = (cur ?? 1) * 1000;
      last = "hundred";
    } else if (w === "buçuk" && started) {
      half = true;
      break;
    } else if (started) break;
  }
  push();
  if (groups.length === 0) return null;
  const value = groups.length === 1 ? groups[0]! + (half ? 0.5 : 0) : Number.NaN;
  return { value, groups };
}

/**
 * Body height in cm from a spoken answer: "bir yetmiş beş" (1 m 75) and "1,75" both mean 175.
 * Plain numbers pass through.
 */
export function heightCm(value: number | null, words: WordNumber | null): number | null {
  if (words && words.groups.length === 2 && words.groups[0] === 1 && words.groups[1]! < 100) return 100 + words.groups[1]!;
  if (value != null && value > 0.5 && value < 2.6 && !Number.isInteger(value)) return Math.round(value * 100);
  return value;
}

export type DurationUnit = "day" | "week" | "month" | "year";
export interface Duration {
  amount: number;
  unit: DurationUnit;
}

const UNIT_WORDS: [RegExp, DurationUnit][] = [
  [/^(gün|günd|günü|day|дн|ден|день|يوم|أيام)/, "day"],
  [/^(hafta|week|недел|أسبوع|أسابيع)/, "week"],
  [/^(ay|aydır|month|месяц|شهر|أشهر)/, "month"],
  [/^(yıl|sene|year|год|лет|سنة|سنوات)/, "year"],
];

/** "3 gündür", "üç gün önce", "2 weeks ago", "bugün", "dün" → an onset; null when unclear ("aylardır"). */
export function readDuration(text: string, lang: Lang): Duration | null {
  const t = norm(text, lang);
  if (/(^| )(bugün|today|сегодня|اليوم)( |$)/.test(t)) return { amount: 0, unit: "day" };
  if (/(^| )(dün|yesterday|вчера|أمس)( |$)/.test(t)) return { amount: 1, unit: "day" };
  const toks = t.split(" ");
  for (let i = 0; i < toks.length; i++) {
    const tok = toks[i] ?? "";
    const hit = UNIT_WORDS.find(([re]) => re.test(tok));
    if (!hit || i === 0) continue;
    const before = toks.slice(0, i).join(" ");
    const digits = before.match(/(\d+)(?!.*\d)/);
    const amount = digits ? Number(digits[1]) : (wordNumber(before, lang)?.value ?? null);
    // "ay" alone is also "moon"/"month": only with a number in front.
    if (amount != null && Number.isFinite(amount)) return { amount, unit: hit[1] };
  }
  return null;
}

const DAYS: Record<DurationUnit, number> = { day: 1, week: 7, month: 30, year: 365 };

/** ISO day (local calendar) `d` minus a duration. */
export function daysAgo(today: Date, d: Duration): string {
  const x = new Date(today.getFullYear(), today.getMonth(), today.getDate());
  if (d.unit === "month") x.setMonth(x.getMonth() - d.amount);
  else if (d.unit === "year") x.setFullYear(x.getFullYear() - d.amount);
  else x.setDate(x.getDate() - d.amount * DAYS[d.unit]);
  return isoDay(x);
}

export function isoDay(d: Date): string {
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}

/** A day the patient typed or said: "28.11.2026", "2026-11-28", "2 hafta önce", "dün". Never in the future. */
export function readDate(text: string, lang: Lang, today: Date = new Date()): string | null {
  const s = text.trim();
  let iso: string | null = null;
  const m = s.match(/\b(\d{1,2})[./-](\d{1,2})[./-](\d{4})\b/);
  const i = s.match(/\b(\d{4})-(\d{2})-(\d{2})\b/);
  if (i) iso = `${i[1]}-${i[2]}-${i[3]}`;
  else if (m) iso = `${m[3]}-${m[2]!.padStart(2, "0")}-${m[1]!.padStart(2, "0")}`;
  else {
    const d = readDuration(s, lang);
    if (d) iso = daysAgo(today, d);
  }
  if (!iso) return null;
  const date = new Date(`${iso}T12:00:00`);
  if (Number.isNaN(date.getTime()) || isoDay(date) !== iso || iso > isoDay(today)) return null;
  return iso;
}
