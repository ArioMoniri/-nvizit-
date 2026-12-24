import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { HOLD_MS, LATE_MS, MAX_OFFSET_S, RESYNC_OFFSET_S, SEEK_OFFSET_S, followVoice } from "@/lib/voiceClock";
import { initialMascot, mascotReducer } from "@/stage/mascot";

/** A media element as far as the clock uses it: time, rate, readiness, play/pause and events. */
class FakeMedia extends EventTarget {
  currentTime = 0;
  playbackRate = 1;
  paused = true;
  ended = false;
  readyState = 4;
  duration = 5;
  src = "";
  currentSrc = "";
  plays = 0;
  play(): Promise<void> {
    this.paused = false;
    this.plays += 1;
    return Promise.resolve();
  }
  pause(): void {
    this.paused = true;
  }
  fire(type: string): void {
    this.dispatchEvent(new Event(type));
  }
}

const asVideo = (m: FakeMedia) => m as unknown as HTMLVideoElement;
const asAudio = (m: FakeMedia) => m as unknown as HTMLAudioElement;

describe("the lips follow the voice (lib/voiceClock)", () => {
  let frames: FrameRequestCallback[];
  beforeEach(() => {
    vi.useFakeTimers();
    frames = [];
    vi.spyOn(window, "requestAnimationFrame").mockImplementation((cb) => frames.push(cb));
    vi.spyOn(window, "cancelAnimationFrame").mockImplementation(() => undefined);
  });
  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });
  const step = () => frames.splice(0).forEach((cb) => cb(0));

  it("a voice whose \"playing\" came before the lips were set on it (its time still 0): they start when its time moves", () => {
    const video = new FakeMedia();
    const voice = new FakeMedia();
    voice.paused = false; // asked to play and "playing" already fired, its time not yet moved
    const stop = followVoice(asVideo(video), asAudio(voice), () => undefined);
    step();
    expect(video.plays).toBe(0); // not ahead of the voice
    voice.currentTime = 0.02;
    step();
    expect(video.plays).toBe(1); // the frame its time moves: the lips start (a small offset is taken up by pace)
    stop();
  });

  it("waits for the voice, starts with it, and is put back on its time when they drift apart", () => {
    const video = new FakeMedia();
    const voice = new FakeMedia();
    const stop = followVoice(asVideo(video), asAudio(voice), () => undefined);
    expect(video.plays).toBe(0); // not before the voice is asked to play
    voice.paused = false;
    voice.fire("play");
    expect(video.plays).toBe(0); // asked to play, still loading: the lips wait, on its time
    voice.currentTime = 0.05;
    voice.fire("playing");
    expect(video.plays).toBe(1); // heard: the lips start with it
    voice.currentTime = 1.0;
    video.currentTime = 0.94; // a little behind: it catches up by playing a little faster, no seek
    step();
    expect(video.currentTime).toBe(0.94);
    expect(video.playbackRate).toBeGreaterThan(1);
    video.currentTime = 1.0 - SEEK_OFFSET_S - 0.2; // far behind (a stalled decoder): it jumps to the voice
    step();
    expect(Math.abs(video.currentTime - voice.currentTime)).toBeLessThanOrEqual(MAX_OFFSET_S);
    voice.playbackRate = 0.9; // the booth's speech rate, once in step
    step();
    expect(video.playbackRate).toBeCloseTo(0.9);
    voice.fire("pause");
    expect(video.paused).toBe(true);
    stop();
  });

  it("a video not ready in time gives the line to the generic loop, once", () => {
    const video = new FakeMedia();
    video.readyState = 1; // nothing decoded: its time does not move
    const voice = new FakeMedia();
    const late = vi.fn();
    followVoice(asVideo(video), asAudio(voice), late);
    voice.paused = false;
    voice.currentTime = 0.1;
    voice.fire("playing");
    vi.advanceTimersByTime(LATE_MS + 10);
    expect(late).toHaveBeenCalledTimes(1);
    expect(video.paused).toBe(true);
    video.fire("waiting");
    vi.advanceTimersByTime(LATE_MS + 10);
    expect(late).toHaveBeenCalledTimes(1);
  });

  it("a line said live (its clip missing here) never gets the lips made for the clip", () => {
    const key = "a".repeat(64);
    const video = new FakeMedia();
    video.src = `/media/mascot/lines/${key}.mp4`;
    const voice = new FakeMedia();
    voice.src = "/api/v1/clips/" + "b".repeat(64) + ".mp3"; // the live answer's clip
    const late = vi.fn();
    followVoice(asVideo(video), asAudio(voice), late);
    voice.paused = false;
    voice.fire("play");
    expect(late).toHaveBeenCalledTimes(1);
    expect(video.plays).toBe(0);
    const own = new FakeMedia();
    own.src = `/api/v1/clips/${key}.mp3`;
    const ok = vi.fn();
    followVoice(asVideo(video), asAudio(own), ok);
    own.paused = false;
    own.fire("play");
    own.fire("playing");
    expect(ok).not.toHaveBeenCalled();
    expect(video.plays).toBe(1);
  });

  it("resyncs a drift beyond 80 ms: faster pace beyond 80 ms, a jump beyond 0.3 s, one jump at a time", () => {
    const video = new FakeMedia();
    const voice = new FakeMedia();
    followVoice(asVideo(video), asAudio(voice), () => undefined);
    voice.paused = false;
    voice.currentTime = 0.02;
    voice.fire("playing");
    voice.currentTime = 2.0;
    video.currentTime = 2.0 - RESYNC_OFFSET_S - 0.02; // 100 ms behind: catches up faster, no jump
    step();
    expect(video.currentTime).toBeCloseTo(1.9);
    expect(video.playbackRate).toBeGreaterThanOrEqual(1.15);
    video.currentTime = 2.05; // 50 ms ahead: a gentle slow-down
    step();
    expect(video.playbackRate).toBeCloseTo(0.92);
    video.currentTime = 2.0 - SEEK_OFFSET_S - 0.05; // far behind: one jump
    step();
    expect(video.currentTime).toBe(2.0);
    video.currentTime = 1.5;
    step(); // a second jump right after is not made: the first is let settle
    expect(video.currentTime).toBe(1.5);
  });

  it("a stalled voice stops the lips at once and takes the line video off after HOLD_MS; it comes back on the voice's time", () => {
    const video = new FakeMedia();
    const voice = new FakeMedia();
    const held = vi.fn();
    let now = 1000;
    vi.spyOn(performance, "now").mockImplementation(() => now);
    followVoice(asVideo(video), asAudio(voice), () => undefined, held);
    voice.paused = false;
    voice.currentTime = 0.05;
    voice.fire("playing");
    voice.currentTime = 1.0;
    video.currentTime = 1.0;
    step();
    expect(video.paused).toBe(false);
    voice.readyState = 2; // the voice's data has not come
    step();
    expect(video.paused).toBe(true);
    expect(held).not.toHaveBeenCalled();
    now += HOLD_MS + 5;
    step();
    expect(held).toHaveBeenLastCalledWith(true);
    voice.readyState = 4;
    voice.currentTime = 1.2;
    step();
    expect(held).toHaveBeenLastCalledWith(false);
    expect(video.paused).toBe(false);
    expect(video.currentTime).toBe(1.2);
  });

  it("a voice still loading before it starts is no stall", () => {
    const video = new FakeMedia();
    const voice = new FakeMedia();
    const held = vi.fn();
    followVoice(asVideo(video), asAudio(voice), () => undefined, held);
    voice.paused = false;
    voice.readyState = 1;
    voice.fire("play");
    vi.advanceTimersByTime(HOLD_MS * 3);
    step();
    expect(held).not.toHaveBeenCalled();
    expect(video.plays).toBe(0);
  });

  it("decision A: a Turkish line video lent to a line in another language follows that line's own voice", () => {
    const tr = "a".repeat(64);
    const video = new FakeMedia();
    video.src = `/media/mascot/lines/${tr}.mp4?lent=1`;
    const voice = new FakeMedia();
    voice.src = "/api/v1/clips/" + "e".repeat(64) + ".mp3"; // the English line's own clip
    const late = vi.fn();
    followVoice(asVideo(video), asAudio(voice), late);
    voice.paused = false;
    voice.fire("play"); // primed on the voice's time, not refused
    expect(late).not.toHaveBeenCalled();
    voice.fire("playing"); // heard: the lips play
    expect(late).not.toHaveBeenCalled();
    expect(video.plays).toBe(1);
    // Not lent: the same video under another voice is refused, as before.
    const own = new FakeMedia();
    own.src = `/media/mascot/lines/${tr}.mp4`;
    const refused = vi.fn();
    followVoice(asVideo(own), asAudio(voice), refused);
    voice.fire("play");
    expect(refused).toHaveBeenCalledTimes(1);
  });

  it("the reducer drops the late line's video for this line only, unlike a failed one", () => {
    const speaking = mascotReducer(initialMascot, { type: "turn", phase: "speaking", lip: "/media/mascot/lines/a.mp4" });
    expect(speaking.lip).toBe("/media/mascot/lines/a.mp4");
    const late = mascotReducer(speaking, { type: "late", clip: "/media/mascot/lines/a.mp4" });
    expect(late.lip).toBeNull();
    expect(late.failed).not.toContain("/media/mascot/lines/a.mp4");
  });
});
