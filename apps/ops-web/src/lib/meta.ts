import { TIME_ZONE } from "@onvizit/ui/format";

/** "Salı, 9 Aralık" in Europe/Istanbul. */
export function dayLabel(at: Date | string): string {
  const d = at instanceof Date ? at : new Date(at);
  if (Number.isNaN(d.getTime())) return "—";
  const weekday = new Intl.DateTimeFormat("tr-TR", { weekday: "long", timeZone: TIME_ZONE }).format(d);
  const date = new Intl.DateTimeFormat("tr-TR", { day: "numeric", month: "long", timeZone: TIME_ZONE }).format(d);
  return `${weekday}, ${date}`;
}

/** Meta line: "Salı, 9 Aralık · Tüm bölümler · 42 önvizit". Parts that are unknown are left out. */
export function metaLine(at: Date | string | null, ...parts: Array<string | null | undefined | false>): string {
  return [at ? dayLabel(at) : null, ...parts].filter(Boolean).join(" · ");
}
