import { describe, expect, it } from "vitest";
import { daypartAt } from "@/lib/daypart";

/** Istanbul is UTC+3 all year: the hospital clock, whatever the tablet's own time zone says. */
const ist = (hhmm: string) => new Date(`2026-12-10T${hhmm}:00+03:00`);

describe("daypartAt (Europe/Istanbul)", () => {
  it.each([
    ["04:59", "night"],
    ["05:00", "morning"],
    ["10:59", "morning"],
    ["11:00", "day"],
    ["16:59", "day"],
    ["17:00", "evening"],
    ["21:59", "evening"],
    ["22:00", "night"],
    ["00:00", "night"],
  ] as const)("%s → %s", (hhmm, part) => {
    expect(daypartAt(ist(hhmm))).toBe(part);
  });

  it("uses hospital time, not the host's: 06:30 UTC is already 09:30 in Istanbul", () => {
    expect(daypartAt(new Date(Date.UTC(2026, 11, 10, 6, 30)))).toBe("morning");
    expect(daypartAt(new Date(Date.UTC(2026, 11, 10, 1, 30)))).toBe("night");
    expect(daypartAt(new Date(Date.UTC(2026, 11, 10, 14, 0)))).toBe("evening");
  });

  it("an invalid date falls back to a neutral daypart", () => {
    expect(daypartAt(new Date(Number.NaN))).toBe("day");
  });
});
