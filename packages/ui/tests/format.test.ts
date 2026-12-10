import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import {
  deltaTone,
  describeDelta,
  fmtClinical,
  fmtClinicalText,
  fmtDate,
  fmtDeltaPoints,
  fmtDuration,
  fmtNumber,
  fmtPercent,
  fmtRelativeAge,
  fmtTime,
  NBSP,
} from "../src/format";
import { parseClinicalInput, parseClinicalNumber } from "../src/components/NumberUnitField";

const at = new Date("2026-12-09T11:20:00Z"); // 14:20 in Istanbul (UTC+3)

describe("tr-TR formatting", () => {
  it("fmtPercent puts % first", () => {
    expect(fmtPercent(0.82)).toBe("%82");
    expect(fmtPercent(82, { scale: "percent" })).toBe("%82");
    expect(fmtPercent(0.825, { digits: 1 })).toBe("%82,5");
    expect(fmtPercent(Number.NaN)).toBe("—");
  });
  it("fmtTime is 24h Istanbul", () => {
    expect(fmtTime(at)).toBe("14:20");
    expect(fmtTime("2026-12-09T21:05:00Z")).toBe("00:05");
  });
  it("fmtDate spells the Turkish month", () => {
    expect(fmtDate(at)).toBe("9 Aralık 2026");
    expect(fmtDate("2026-03-01T09:00:00Z")).toBe("1 Mart 2026");
  });
  it("fmtClinical never groups and keeps number+unit together", () => {
    expect(fmtClinicalText(1200, "mg")).toBe(`1200${NBSP}mg`);
    expect(fmtClinicalText(37.5, "°C")).toBe(`37,5${NBSP}°C`);
    expect(fmtClinicalText(12, "%")).toBe("%12");
    const html = renderToStaticMarkup(fmtClinical(12480, "mL"));
    expect(html).toContain("white-space:nowrap");
    expect(html).toContain(`12480${NBSP}mL`);
    expect(html).not.toContain("12.480");
  });
  it("fmtNumber groups counts the Turkish way", () => {
    expect(fmtNumber(12480)).toBe("12.480");
  });
  it("fmtDeltaPoints shows direction; tone follows meaning", () => {
    expect(fmtDeltaPoints(3)).toBe(`▲ 3${NBSP}puan`);
    expect(fmtDeltaPoints(-2)).toBe(`▼ 2${NBSP}puan`);
    expect(fmtDeltaPoints(0)).toBe("= değişmedi");
    expect(deltaTone(3, "good-up")).toBe("good");
    expect(deltaTone(3, "good-down")).toBe("bad");
    expect(deltaTone(-3, "good-down")).toBe("good");
    expect(deltaTone(0, "good-up")).toBe("neutral");
    expect(describeDelta(-4)).toBe("4 puan azaldı");
  });
  it("fmtRelativeAge", () => {
    expect(fmtRelativeAge(new Date(at.getTime() - 10_000), at)).toBe("az önce");
    expect(fmtRelativeAge(new Date(at.getTime() - 5 * 60_000), at)).toMatch(/^5 dk\.? önce$/);
    expect(fmtRelativeAge(new Date(at.getTime() - 86400_000), at)).toBe("dün");
    expect(fmtRelativeAge(new Date("2026-01-02T09:00:00Z"), at)).toBe("2 Ocak 2026");
  });
  it("fmtDuration", () => {
    expect(fmtDuration(260_000)).toBe(`4${NBSP}dk 20${NBSP}sn`);
    expect(fmtDuration(3_900_000)).toBe(`1${NBSP}sa 5${NBSP}dk`);
  });
  it("fmtDeltaPoints and describeDelta group thousands", () => {
    expect(fmtDeltaPoints(-3800, { unit: "ms" })).toBe(`▼ 3.800${NBSP}ms`);
    expect(fmtDeltaPoints(12480)).toBe(`▲ 12.480${NBSP}puan`);
    expect(fmtDeltaPoints(0.2)).toBe("= değişmedi");
    expect(describeDelta(-3800, { unit: "ms" })).toBe("3.800 ms azaldı");
  });
  it("parseClinicalNumber reads tr-TR: comma decimal, dot thousands", () => {
    expect(parseClinicalNumber("37,5")).toBe(37.5);
    expect(parseClinicalNumber("120")).toBe(120);
    expect(parseClinicalNumber("")).toBeNull();
    expect(parseClinicalNumber("1.000")).toBe(1000);
    expect(parseClinicalNumber("12.345")).toBe(12345);
    expect(parseClinicalNumber("1.234.567")).toBe(1234567);
    expect(parseClinicalNumber("1.200,5")).toBe(1200.5);
    expect(parseClinicalNumber("1 000")).toBe(1000);
    expect(parseClinicalNumber("1.20,5")).toBeNaN();
    expect(parseClinicalNumber("1,2,3")).toBeNaN();
    expect(parseClinicalNumber("abc")).toBeNaN();
  });
  it("parseClinicalInput flags a dot that cannot be a thousands separator as ambiguous", () => {
    expect(parseClinicalInput("37.5")).toEqual({ kind: "ambiguous", suggestion: 37.5 });
    expect(parseClinicalInput("0.500")).toEqual({ kind: "ambiguous", suggestion: 0.5 });
    expect(parseClinicalInput("1.000")).toEqual({ kind: "ok", value: 1000 });
    expect(parseClinicalNumber("37.5")).toBeNaN();
  });
});

describe("locativeSuffix", () => {
  it("follows the spoken number", async () => {
    const { locativeSuffix } = await import("../src/format");
    expect(locativeSuffix("14:20:05")).toBe("'te");
    expect(locativeSuffix("14:20")).toBe("'de");
    expect(locativeSuffix("14:30")).toBe("'da");
    expect(locativeSuffix("14:40")).toBe("'ta");
    expect(locativeSuffix("14:00")).toBe("'te");
    expect(locativeSuffix("09:00")).toBe("'da");
    expect(locativeSuffix(100)).toBe("'de");
    expect(locativeSuffix(6)).toBe("'da");
  });
});
