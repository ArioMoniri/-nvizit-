/** GPU keep-warm schedule helpers (Europe/Istanbul). Mirrors services/api ops_control.estimate. */
import type { GpuWindow } from "./types";

export const DAYS: ReadonlyArray<{ id: string; short: string }> = [
  { id: "mon", short: "Pzt" },
  { id: "tue", short: "Sal" },
  { id: "wed", short: "Çar" },
  { id: "thu", short: "Per" },
  { id: "fri", short: "Cum" },
  { id: "sat", short: "Cmt" },
  { id: "sun", short: "Paz" },
];

const HHMM = /^([01]\d|2[0-3]):[0-5]\d$/;
const minutes = (hhmm: string) => Number(hhmm.slice(0, 2)) * 60 + Number(hhmm.slice(3, 5));
const round2 = (n: number) => Number(n.toFixed(2));

function dayMinutes(schedule: ReadonlyArray<GpuWindow>, day: string): number {
  const covered = new Set<number>();
  for (const w of schedule) {
    if (!w.days.includes(day) || !HHMM.test(w.start) || !HHMM.test(w.end)) continue;
    for (let m = minutes(w.start); m < minutes(w.end); m++) covered.add(m);
  }
  return covered.size;
}

/** Hours per week the windows cover; overlapping windows on one day count once. */
export function weeklyHours(schedule: ReadonlyArray<GpuWindow>): number {
  return round2(DAYS.reduce((sum, d) => sum + dayMinutes(schedule, d.id), 0) / 60);
}

/** Estimated cost of keeping the GPU warm in the windows at the observed hourly price. */
export function estimatePlan(schedule: ReadonlyArray<GpuWindow>, usdPerHour: number | null | undefined, capUsd: number | null | undefined) {
  const hoursPerWeek = weeklyHours(schedule);
  if (usdPerHour == null) return { hoursPerWeek, usdPerWeek: null, usdPerDayMax: null };
  const maxDay = Math.max(0, ...DAYS.map((d) => dayMinutes(schedule, d.id))) / 60;
  let perDay = maxDay * usdPerHour;
  if (capUsd != null) perDay = Math.min(perDay, capUsd);
  return { hoursPerWeek, usdPerWeek: round2(hoursPerWeek * usdPerHour), usdPerDayMax: round2(perDay) };
}

export function validWindows(schedule: ReadonlyArray<GpuWindow>): boolean {
  return schedule.every((w) => w.days.length > 0 && HHMM.test(w.start) && HHMM.test(w.end) && minutes(w.end) > minutes(w.start));
}

export function scheduleText(schedule: ReadonlyArray<GpuWindow>): string {
  if (!schedule.length) return "Takvim yok (isteğe bağlı açılır)";
  return schedule
    .map((w) => `${DAYS.filter((d) => w.days.includes(d.id)).map((d) => d.short).join(", ")} ${w.start}–${w.end}`)
    .join("; ");
}
