import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ar } from "@/i18n/ar";
import { en } from "@/i18n/en";
import { ru } from "@/i18n/ru";
import { tr } from "@/i18n/tr";
import { MIC_REASON_MS, MicMark } from "@/stage/Dock";
import { poorReason } from "@/stage/hearing";

/**
 * The microphone's «!» mark (owner request 2026-12-24): it never shows without its reason. The reason comes
 * from the same verdict that set the mark (lib/vad.ts: too loud or clipped, too quiet, a clear level over
 * noise), is said in every language, shows by the microphone when it appears, and again on a tap.
 */
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe("why the microphone shows «!»", () => {
  it("maps every poor verdict to its cause, and a good one to none", () => {
    expect(poorReason({ quality: "poor", distance: "close" })).toBe("poorClose");
    expect(poorReason({ quality: "poor", distance: "far" })).toBe("poorFar");
    expect(poorReason({ quality: "poor", distance: "good" })).toBe("poorNoisy");
    expect(poorReason({ quality: "good", distance: "good" })).toBeNull();
    expect(poorReason(null)).toBeNull();
  });

  it("has each reason in tr, en, ar and ru", () => {
    for (const dict of [tr, en, ar, ru]) {
      for (const key of ["poorClose", "poorFar", "poorNoisy"] as const) expect(dict.stage.micReason[key].trim().length).toBeGreaterThan(5);
      expect(dict.stage.heardEdit.trim().length).toBeGreaterThan(1);
    }
    expect(tr.stage.micReason.poorNoisy).toBe("Ortam çok gürültülü; sesiniz net duyulmadı.");
  });

  it("shows the reason when the mark appears, hides it after a while, and a tap on the mark shows it again", () => {
    vi.useFakeTimers();
    render(<MicMark q="poor" goodLabel={tr.stage.hearing.qualityGood} reason={tr.stage.micReason.poorFar} />);
    const mark = screen.getByRole("button", { name: tr.stage.micReason.poorFar });
    expect(screen.getByTestId("mic-reason")).toHaveTextContent(tr.stage.micReason.poorFar);
    expect(screen.getByRole("status")).toHaveTextContent("biraz yaklaşın");
    act(() => vi.advanceTimersByTime(MIC_REASON_MS + 10));
    expect(screen.queryByTestId("mic-reason")).toBeNull();
    fireEvent.click(mark);
    expect(screen.getByTestId("mic-reason")).toHaveTextContent(tr.stage.micReason.poorFar);
    expect(mark).toHaveAttribute("aria-expanded", "true");
  });

  it("a good verdict keeps its quiet check, with no button and no reason", () => {
    render(<MicMark q="good" goodLabel={tr.stage.hearing.qualityGood} reason={null} />);
    expect(screen.getByRole("img", { name: tr.stage.hearing.qualityGood })).toBeInTheDocument();
    expect(screen.queryByRole("button")).toBeNull();
    expect(screen.queryByTestId("mic-reason")).toBeNull();
  });
});
