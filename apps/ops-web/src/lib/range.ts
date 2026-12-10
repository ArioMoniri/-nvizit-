import type { RangeName } from "./types";

export const RANGE_PARAM = "aralik";

/** URL value ↔ API range. Turkish slugs in the address bar, API names on the wire. */
const SLUG_TO_RANGE: Record<string, RangeName> = { gun: "day", hafta: "week", ay: "month", "6a": "6m" };
const RANGE_TO_SLUG: Record<RangeName, string> = { day: "gun", week: "hafta", month: "ay", "6m": "6a" };

export const RANGE_OPTIONS: ReadonlyArray<{ value: RangeName; label: string }> = [
  { value: "day", label: "Gün" },
  { value: "week", label: "Hafta" },
  { value: "month", label: "Ay" },
  { value: "6m", label: "6A" },
];

/** Phrases used inside sentences: "Bugün", "Bu hafta", ... */
export const RANGE_PHRASE: Record<RangeName, string> = {
  day: "Bugün",
  week: "Son 7 günde",
  month: "Son 30 günde",
  "6m": "Son 6 ayda",
};

export function rangeFromParam(value: string | null | undefined): RangeName {
  return (value && SLUG_TO_RANGE[value]) || "day";
}

export function rangeToParam(range: RangeName): string {
  return RANGE_TO_SLUG[range];
}
