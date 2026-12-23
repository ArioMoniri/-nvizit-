import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, render } from "@testing-library/react";
import { resetFrameGuard } from "@onvizit/ui/brand";
import { OrbTcFill } from "@/brand/OrbTcFill";
import { ORB_FILL, OrbFillSchedule } from "@/brand/orbFillSchedule";

/**
 * The colourful Ö of the T.C. screen (owner request after decision 156): when it fills (on arrival, then
 * every 25–40 s while idle; never while typing, held back by a notice, the lookup, her hand over her eyes or
 * the welcome orb; never once the screen has gone) and how (transform and opacity only, about 2 s).
 */

describe("the fill's schedule", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  const make = (random = () => 0.5) => {
    const play = vi.fn();
    const cancel = vi.fn();
    const s = new OrbFillSchedule({ play, cancel, random });
    return { s, play, cancel };
  };

  it("arrival: once, shortly after the screen arrived", () => {
    const { s, play } = make();
    s.start();
    vi.advanceTimersByTime(ORB_FILL.arrivalMs - 1);
    expect(play).not.toHaveBeenCalled();
    vi.advanceTimersByTime(1);
    expect(play).toHaveBeenCalledTimes(1);
    expect(s.isPlaying).toBe(true);
    // Nothing else starts while it plays.
    vi.advanceTimersByTime(60_000);
    expect(play).toHaveBeenCalledTimes(1);
    s.stop();
  });

  it("idle: the next fill is 25–40 s after the last one ended, at random", () => {
    for (const [r, wait] of [
      [0, 25_000],
      [0.5, 32_500],
      [1, 40_000],
    ] as const) {
      const { s, play } = make(() => r);
      s.start();
      vi.advanceTimersByTime(ORB_FILL.arrivalMs);
      expect(play).toHaveBeenCalledTimes(1);
      vi.advanceTimersByTime(ORB_FILL.durationMs);
      s.ended();
      vi.advanceTimersByTime(wait - 1);
      expect(play, `random ${r}`).toHaveBeenCalledTimes(1);
      vi.advanceTimersByTime(1);
      expect(play, `random ${r}`).toHaveBeenCalledTimes(2);
      s.ended();
      // And again, every interval, for as long as the screen is idle.
      vi.advanceTimersByTime(wait);
      expect(play).toHaveBeenCalledTimes(3);
      s.stop();
    }
  });

  it("the intervals over many fills all lie within 25–40 s", () => {
    let seed = 7;
    const random = () => ((seed = (seed * 16807) % 2147483647) - 1) / 2147483646;
    const starts: number[] = [];
    const s = new OrbFillSchedule({
      random,
      play: () => {
        starts.push(Date.now());
        setTimeout(() => s.ended(), ORB_FILL.durationMs);
      },
    });
    s.start();
    vi.advanceTimersByTime(30 * 60_000);
    s.stop();
    expect(starts.length).toBeGreaterThan(40);
    const gaps = starts.slice(1).map((t, i) => t - starts[i]! - ORB_FILL.durationMs);
    expect(Math.min(...gaps)).toBeGreaterThanOrEqual(25_000);
    expect(Math.max(...gaps)).toBeLessThanOrEqual(40_000);
    // Random, not a fixed beat.
    expect(new Set(gaps).size).toBeGreaterThan(10);
  });

  it("typing: no fill within 10 s of the last key; a key stops a running fill at once", () => {
    const { s, play, cancel } = make(() => 0);
    s.start();
    // Keys before the arrival fill: it waits for 10 s of quiet.
    vi.advanceTimersByTime(300);
    s.key();
    vi.advanceTimersByTime(4_000);
    s.key();
    vi.advanceTimersByTime(ORB_FILL.typingQuietMs - 1);
    expect(play).not.toHaveBeenCalled();
    vi.advanceTimersByTime(1);
    expect(play).toHaveBeenCalledTimes(1);
    // A key while it fills: it stops now, and the next is a whole idle interval away.
    s.key();
    expect(cancel).toHaveBeenCalledTimes(1);
    expect(s.isPlaying).toBe(false);
    vi.advanceTimersByTime(24_999);
    expect(play).toHaveBeenCalledTimes(1);
    vi.advanceTimersByTime(1);
    expect(play).toHaveBeenCalledTimes(2);
    s.ended();
    // A key just before the next one is due pushes it 10 s past that key.
    vi.advanceTimersByTime(24_000);
    s.key();
    vi.advanceTimersByTime(9_999);
    expect(play).toHaveBeenCalledTimes(2);
    vi.advanceTimersByTime(1);
    expect(play).toHaveBeenCalledTimes(3);
    s.stop();
  });

  it("an error notice, the lookup, her hand over her eyes, the welcome orb and a hidden page hold it back", () => {
    for (const reason of ["notice", "busy", "eyes", "intro", "hidden"] as const) {
      const { s, play, cancel } = make(() => 0);
      s.hold(reason, true);
      s.start();
      vi.advanceTimersByTime(120_000);
      expect(play, reason).not.toHaveBeenCalled();
      expect(s.nextAt).toBeNull();
      s.hold(reason, false);
      // The screen settles first.
      vi.advanceTimersByTime(ORB_FILL.settleMs - 1);
      expect(play, reason).not.toHaveBeenCalled();
      vi.advanceTimersByTime(1);
      expect(play, reason).toHaveBeenCalledTimes(1);
      // Held while it fills: it stops at once.
      s.hold(reason, true);
      expect(cancel, reason).toHaveBeenCalledTimes(1);
      s.stop();
    }
  });

  it("two holds at once: it waits for both to clear", () => {
    const { s, play } = make();
    s.start();
    s.hold("notice", true);
    s.hold("eyes", true);
    s.hold("notice", false);
    vi.advanceTimersByTime(60_000);
    expect(play).not.toHaveBeenCalled();
    s.hold("eyes", false);
    vi.advanceTimersByTime(ORB_FILL.settleMs);
    expect(play).toHaveBeenCalledTimes(1);
    s.stop();
  });

  it("never on another screen: once stopped nothing plays, whatever happens next", () => {
    const { s, play, cancel } = make();
    s.start();
    vi.advanceTimersByTime(ORB_FILL.arrivalMs);
    expect(play).toHaveBeenCalledTimes(1);
    // The screen moves on while it fills: it stops at once.
    s.stop();
    expect(cancel).toHaveBeenCalledTimes(1);
    s.ended();
    s.key();
    s.hold("notice", true);
    s.hold("notice", false);
    vi.advanceTimersByTime(10 * 60_000);
    expect(play).toHaveBeenCalledTimes(1);
    expect(s.nextAt).toBeNull();
  });
});

type Made = { target: string; keyframes: Keyframe[]; options: KeyframeAnimationOptions; cancelled: () => boolean };

describe("the fill in the view", () => {
  let made: Made[] = [];
  let finish: (() => void)[] = [];
  beforeEach(() => {
    made = [];
    finish = [];
    vi.useFakeTimers();
    (Element.prototype as unknown as { animate: unknown }).animate = function animate(this: Element, keyframes: Keyframe[], options: KeyframeAnimationOptions) {
      let done = () => undefined as void;
      let cancelled = false;
      const finished = new Promise<void>((r) => (done = r));
      finish.push(done);
      made.push({ target: this.className.toString(), keyframes, options, cancelled: () => cancelled });
      return { finished, cancel: () => (cancelled = true), effect: { getComputedTiming: () => ({ endTime: Number(options.delay ?? 0) + Number(options.duration ?? 0) }) } };
    };
  });
  afterEach(() => {
    vi.useRealTimers();
    delete (Element.prototype as unknown as { animate?: unknown }).animate;
    delete window.__ONVIZIT_ORB__;
    delete document.documentElement.dataset.motion;
    resetFrameGuard();
  });

  it("full motion: the logo, then a 2.5 s glass fill of transform and opacity only, ending in the still logo", async () => {
    window.__ONVIZIT_ORB__ = "full";
    render(
      <div className="stg">
        <OrbTcFill keys={0} notice={false} busy={false} />
      </div>,
    );
    const el = document.querySelector("[data-testid='orb-tc-fill']")!;
    expect(el.getAttribute("aria-hidden")).toBe("true");
    // The Önvizit logo, still, with no words of its own on the page.
    expect(el.querySelector(".ob-wm .ob-glyph")).not.toBeNull();
    expect(el.textContent).toBe("nvizit");
    expect(made).toHaveLength(0);
    await act(async () => vi.advanceTimersByTime(ORB_FILL.arrivalMs));
    expect(el.getAttribute("data-fill")).toBe("playing");
    const ends = made.map((m) => Number(m.options.delay ?? 0) + Number(m.options.duration));
    expect(Math.max(...ends)).toBeGreaterThanOrEqual(2000);
    expect(Math.max(...ends)).toBeLessThanOrEqual(2800);
    const props = new Set(made.flatMap((m) => m.keyframes.flatMap((k) => Object.keys(k).filter((p) => p !== "offset"))));
    expect([...props].sort()).toEqual(["opacity", "transform"]);
    // The glass rocks, the liquid sloshes and rises, waves run on it (rough, then calm).
    expect(made.map((m) => m.target)).toEqual(expect.arrayContaining(["ob-fill", "ob-fill__glass", "ob-fill__tilt", "ob-fill__level", "ob-fill__wave ob-fill__wave--rough", "ob-fill__wave ob-fill__wave--calm", "ob-fill__swirl"]));
    // The rocking is a damped spring: it swings both ways, each swing smaller, and comes to rest.
    const rock = made.find((m) => m.target === "ob-fill__glass")!.keyframes.map((k) => Number(/rotate\((-?[\d.]+)deg\)/.exec(String(k.transform))![1]));
    expect(rock[0]).toBe(0);
    expect(rock.at(-1)).toBe(0);
    const swings = rock.slice(1, -1);
    expect(Math.max(...swings.map(Math.abs))).toBeLessThanOrEqual(8);
    for (let k = 1; k < swings.length; k += 1) {
      expect(Math.sign(swings[k]!)).toBe(-Math.sign(swings[k - 1]!));
      expect(Math.abs(swings[k]!)).toBeLessThan(Math.abs(swings[k - 1]!));
    }
    // The liquid ends over the brim (the Ö full of colour, as the logo).
    expect(String(made.find((m) => m.target === "ob-fill__level")!.keyframes.at(-1)!.transform)).toMatch(/translateY\(-/);
    // The overlay ends at opacity 0: what remains is the still logo beneath it.
    const overlay = made.find((m) => m.target === "ob-fill")!;
    expect(overlay.keyframes.at(-1)).toMatchObject({ opacity: 0 });
    await act(async () => {
      for (const f of finish) f();
    });
    expect(el.getAttribute("data-fill")).toBe("idle");
  });

  it("a key or an error notice stops a running fill at once", async () => {
    window.__ONVIZIT_ORB__ = "full";
    const view = render(<OrbTcFill keys={0} notice={false} busy={false} />);
    await act(async () => vi.advanceTimersByTime(ORB_FILL.arrivalMs));
    expect(made.length).toBeGreaterThan(0);
    view.rerender(<OrbTcFill keys={1} notice={false} busy={false} />);
    expect(made.every((m) => m.cancelled())).toBe(true);
    expect(document.querySelector("[data-testid='orb-tc-fill']")!.getAttribute("data-fill")).toBe("idle");
    // A notice: none while it stands, even long after the typing.
    view.rerender(<OrbTcFill keys={1} notice busy={false} />);
    const before = made.length;
    await act(async () => vi.advanceTimersByTime(5 * 60_000));
    expect(made.length).toBe(before);
  });

  it("her hand over her eyes (data-eyes on her figure) holds it back", async () => {
    window.__ONVIZIT_ORB__ = "full";
    render(
      <div className="stg">
        <div className="sg-viva" data-eyes="covered" />
        <OrbTcFill keys={0} notice={false} busy={false} />
      </div>,
    );
    await act(async () => vi.advanceTimersByTime(60_000));
    expect(made).toHaveLength(0);
    await act(async () => {
      document.querySelector(".sg-viva")!.setAttribute("data-eyes", "open");
      await Promise.resolve();
    });
    await act(async () => vi.advanceTimersByTime(ORB_FILL.settleMs));
    expect(made.length).toBeGreaterThan(0);
  });

  it("the welcome orb covers the page: the arrival fill waits until it has gone", async () => {
    window.__ONVIZIT_ORB__ = "full";
    const intro = document.createElement("div");
    intro.className = "ob-intro";
    document.body.appendChild(intro);
    render(<OrbTcFill keys={0} notice={false} busy={false} />);
    await act(async () => vi.advanceTimersByTime(10_000));
    expect(made).toHaveLength(0);
    intro.remove();
    await act(async () => vi.advanceTimersByTime(200 + ORB_FILL.settleMs));
    expect(made.length).toBeGreaterThan(0);
  });

  it("reduced motion or a slow screen: the still logo, never a fill", async () => {
    for (const set of [() => (document.documentElement.dataset.motion = "reduce"), () => (window.__ONVIZIT_ORB__ = "still")]) {
      set();
      const view = render(<OrbTcFill keys={0} notice={false} busy={false} />);
      await act(async () => vi.advanceTimersByTime(5 * 60_000));
      expect(made).toHaveLength(0);
      expect(document.querySelector("[data-testid='orb-tc-fill'] .ob-glyph")).not.toBeNull();
      expect(document.querySelector("[data-testid='orb-tc-fill']")!.getAttribute("data-motion")).toBe("still");
      view.unmount();
      delete document.documentElement.dataset.motion;
      delete window.__ONVIZIT_ORB__;
    }
  });
});

describe("the T.C. digit slots", () => {
  let shakes: number;
  beforeEach(() => {
    shakes = 0;
    (Element.prototype as unknown as { animate: unknown }).animate = function animate(this: Element) {
      if (this.classList.contains("sg-tc")) shakes += 1;
      return { cancel: () => undefined, finished: Promise.resolve() };
    };
  });
  afterEach(() => {
    delete (Element.prototype as unknown as { animate?: unknown }).animate;
    delete document.documentElement.dataset.motion;
  });

  it("11 cells, 3-3-3-2, the digits in theirs, the next one lit; the label is the screen reader's only text", async () => {
    const { TcSlots } = await import("@/stage/TcSlots");
    const view = render(<TcSlots digits="1234" length={11} label="T.C. kimlik numarası. 4/11 hane girildi" shake={0} />);
    const row = view.getByRole("img", { name: "T.C. kimlik numarası. 4/11 hane girildi" });
    const cells = [...row.querySelectorAll("i")];
    expect(cells).toHaveLength(11);
    expect(cells.map((c) => c.textContent)).toEqual(["1", "2", "3", "4", "", "", "", "", "", "", ""]);
    expect(cells.map((c) => c.className)).toEqual(["is-f", "is-f", "is-f", "is-f", "is-c", "", "", "", "", "", ""]);
    expect(cells.flatMap((c, i) => (c.hasAttribute("data-g") ? [i] : []))).toEqual([3, 6, 9]);
    expect(shakes).toBe(0);
  });

  it("a refused number shakes the row once; reduced motion: no shake", async () => {
    const { TcSlots } = await import("@/stage/TcSlots");
    const view = render(<TcSlots digits="" length={11} label="x" shake={0} />);
    view.rerender(<TcSlots digits="" length={11} label="x" shake={1} />);
    expect(shakes).toBe(1);
    view.unmount();
    const before = window.matchMedia;
    window.matchMedia = ((q: string) => ({ matches: q.includes("reduce"), media: q, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {}, onchange: null, dispatchEvent: () => false })) as unknown as typeof window.matchMedia;
    try {
      const v2 = render(<TcSlots digits="" length={11} label="x" shake={0} />);
      await act(async () => undefined);
      v2.rerender(<TcSlots digits="" length={11} label="x" shake={2} />);
      await act(async () => undefined);
      expect(shakes).toBe(1);
    } finally {
      window.matchMedia = before;
    }
  });
});
