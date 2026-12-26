import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render } from "@testing-library/react";
import { Mascot } from "@/stage/Mascot";
import { COLLEAGUE_CLIPS, MANIFEST, colleagueFrame, type Frame, type MascotSettings } from "@/stage/mascot";
import { LINE_VIDEO_BASE } from "@/stage/lineVideos";
import { SWITCH_MS } from "@/stage/loopSeam";

/**
 * Owner 2026-12-24: no snap between Viva's videos. A new clip is decoded before the switch, goes on top
 * hidden, and fades in over what is showing only once its first frame is painted; a rest between two lines
 * never shows the first line's last frame again; the colleague's own character video plays while he is
 * introduced.
 */
const settings: MascotSettings = { clips: true, penSound: false, penVolume: 0, rate: 1 };
const L1 = `${LINE_VIDEO_BASE}/aaaa.mp4`;
const L2 = `${LINE_VIDEO_BASE}/bbbb.mp4`;
const still = MANIFEST.still.host;
const line = (src: string): Frame => ({ state: "speaking", still, clip: "speaking", src, loop: false, from: 0, rate: 1, volume: 0 });
const rest: Frame = { state: "idle", still, clip: null, src: null, loop: false, from: 0, rate: 1, volume: 0 };

const el = (src: string) => document.querySelector<HTMLVideoElement>(`video[data-src="${src}"]`)!;
const on = (src: string) => el(src)?.classList.contains("is-on") ?? false;
const stillOn = () => document.querySelector("img")!.classList.contains("is-on");

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

function mockMedia() {
  vi.spyOn(HTMLMediaElement.prototype, "play").mockImplementation(() => Promise.resolve());
  vi.spyOn(HTMLMediaElement.prototype, "pause").mockImplementation(() => undefined);
}

describe("switching between Viva's videos", () => {
  it("the crossfade is 120-200 ms", () => {
    expect(SWITCH_MS).toBeGreaterThanOrEqual(120);
    expect(SWITCH_MS).toBeLessThanOrEqual(200);
  });

  it("warm: the turn's line videos load while she rests on her still, before their voice starts", () => {
    mockMedia();
    render(<Mascot className="sg-viva" frame={rest} preload={[L1, L2]} warm />);
    expect(el(L1)).not.toBeNull();
    expect(el(L2)).not.toBeNull();
    expect(el(L1).preload).toBe("auto");
    // Hidden until asked for and painted: the still is what shows.
    expect(on(L1) || on(L2)).toBe(false);
    expect(stillOn()).toBe(true);
  });

  it("not warm (clips off): nothing is loaded at rest", () => {
    mockMedia();
    render(<Mascot className="sg-viva" frame={rest} preload={[L1, L2]} />);
    expect(document.querySelector("video[data-src]")).toBeNull();
  });

  it("the next clip stays hidden until its first frame is painted; the one before stays whole under it", () => {
    mockMedia();
    const { rerender } = render(<Mascot className="sg-viva" frame={line(L1)} preload={[L2]} warm />);
    act(() => void fireEvent.loadedData(el(L1)));
    expect(on(L1)).toBe(true);
    rerender(<Mascot className="sg-viva" frame={line(L2)} preload={[L2]} warm />);
    // Asked for, not painted yet: never a blank or poster frame, the last one holds.
    expect(on(L2)).toBe(false);
    expect(el(L2).style.transition).toContain("0ms");
    expect(on(L1)).toBe(true);
    expect(stillOn()).toBe(false);
    act(() => void fireEvent.seeked(el(L2)));
    act(() => void fireEvent.loadedData(el(L2)));
    // Painted: it fades in on top, the one before stays up whole under it until the fade is over.
    expect(on(L2)).toBe(true);
    expect(el(L2).style.transition).toContain(`${SWITCH_MS}ms`);
    expect(el(L1).classList.contains("is-under")).toBe(true);
    expect(Number(el(L2).style.zIndex)).toBeGreaterThan(Number(el(L1).style.zIndex));
  });

  it("a rest between two lines never shows the first line's last frame again", () => {
    mockMedia();
    const { rerender } = render(<Mascot className="sg-viva" frame={line(L1)} preload={[L2]} warm />);
    act(() => void fireEvent.loadedData(el(L1)));
    expect(on(L1)).toBe(true);
    rerender(<Mascot className="sg-viva" frame={rest} preload={[L2]} warm />);
    expect(stillOn()).toBe(true);
    expect(on(L1)).toBe(false);
    // It fades out over the still (no cut).
    expect(el(L1).style.transition).toContain(`${SWITCH_MS}ms`);
    rerender(<Mascot className="sg-viva" frame={line(L2)} preload={[L2]} warm />);
    // The next line is not painted yet: the still holds, and line 1 does not come back.
    expect(on(L1)).toBe(false);
    expect(on(L2)).toBe(false);
    expect(stillOn()).toBe(true);
    act(() => void fireEvent.loadedData(el(L2)));
    expect(on(L2)).toBe(true);
    expect(on(L1)).toBe(false);
  });
});

describe("Vida introduced: his own character video", () => {
  it("while he is introduced his idle loop plays, not his still with a mouth", () => {
    const f = colleagueFrame(false, settings, [], MANIFEST, undefined, true);
    expect(f.src).toBe(MANIFEST.clips.colleague_idle.file);
    expect(f.loop).toBe(true);
    expect(f.still).toBe(MANIFEST.still.colleague);
    // Otherwise his still, with no mouth over it (hotfix 1.0.0a).
    expect(colleagueFrame(false, settings, []).src).toBeNull();
  });

  it("his video is loaded ahead, and a broken one leaves his still", () => {
    expect(COLLEAGUE_CLIPS).toEqual([MANIFEST.clips.colleague_idle.file, MANIFEST.clips.colleague_speaking.file]);
    expect(colleagueFrame(false, settings, ["colleague_idle"], MANIFEST, undefined, true).src).toBeNull();
    expect(colleagueFrame(false, { ...settings, clips: false }, [], MANIFEST, undefined, true).src).toBeNull();
  });
});
