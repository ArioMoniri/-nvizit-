import { TIME_ZONE } from "@/i18n/format";

/** Part of the day by the hospital clock: picks the intro greeting and its background tint. */
export type Daypart = "morning" | "day" | "evening" | "night";

const hourFmt = new Intl.DateTimeFormat("en-GB", { hour: "numeric", hourCycle: "h23", timeZone: TIME_ZONE });

/** morning 05–11, day 11–17, evening 17–22, night 22–05 (Europe/Istanbul). */
export function daypartAt(d: Date): Daypart {
  if (Number.isNaN(d.getTime())) return "day";
  const h = Number(hourFmt.format(d));
  if (h >= 5 && h < 11) return "morning";
  if (h >= 11 && h < 17) return "day";
  if (h >= 17 && h < 22) return "evening";
  return "night";
}
