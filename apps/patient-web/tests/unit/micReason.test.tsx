import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ar } from "@/i18n/ar";
import { en } from "@/i18n/en";
import { ru } from "@/i18n/ru";
import { tr } from "@/i18n/tr";
import { MIC_REASON_GAP_MS, MIC_REASON_MS, MicMark, MicReasonTip, useMicReason } from "@/stage/Dock";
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

  it("opens on its own at most once a minute for the same reason (owner, demo bundle 12); a tap still shows it", () => {
    vi.useFakeTimers();
    const reason = tr.stage.micReason.poorClose;
    const view = render(<MicMark q="poor" goodLabel={tr.stage.hearing.qualityGood} reason={reason} />);
    expect(screen.getByTestId("mic-reason")).toBeInTheDocument();
    act(() => vi.advanceTimersByTime(MIC_REASON_MS + 10));
    // the verdict comes and goes, and comes back within the minute: no second pop-up
    view.rerender(<MicMark q="poor" goodLabel={tr.stage.hearing.qualityGood} reason={null} />);
    view.rerender(<MicMark q="poor" goodLabel={tr.stage.hearing.qualityGood} reason={reason} />);
    expect(screen.queryByTestId("mic-reason")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: reason }));
    expect(screen.getByTestId("mic-reason")).toBeInTheDocument();
    // after the minute it may open on its own again
    view.rerender(<MicMark q="poor" goodLabel={tr.stage.hearing.qualityGood} reason={null} />);
    act(() => vi.advanceTimersByTime(MIC_REASON_GAP_MS));
    view.rerender(<MicMark q="poor" goodLabel={tr.stage.hearing.qualityGood} reason={reason} />);
    expect(screen.getByTestId("mic-reason")).toBeInTheDocument();
  });

  it("in its own lane: waits while the island is out, and the mark never draws it", () => {
    vi.useFakeTimers();
    const reason = tr.stage.micReason.poorNoisy;
    function Booth({ free }: { free: boolean }) {
      const tip = useMicReason(reason, free);
      return (
        <div className="stg">
          <MicMark q="poor" goodLabel={tr.stage.hearing.qualityGood} reason={reason} tip={tip} />
          <MicReasonTip reason={reason} open={tip.open} />
        </div>
      );
    }
    const view = render(<Booth free={false} />);
    expect(screen.queryByTestId("mic-reason")).toBeNull();
    view.rerender(<Booth free />);
    const lane = screen.getByTestId("mic-reason");
    expect(lane).toHaveClass("sg-qmark-tip--lane");
    expect(screen.getAllByTestId("mic-reason")).toHaveLength(1);
    expect(view.container.querySelector(".stg")).toHaveAttribute("data-tip");
    act(() => vi.advanceTimersByTime(MIC_REASON_MS + 10));
    expect(screen.queryByTestId("mic-reason")).toBeNull();
    expect(view.container.querySelector(".stg")).not.toHaveAttribute("data-tip");
  });
});
