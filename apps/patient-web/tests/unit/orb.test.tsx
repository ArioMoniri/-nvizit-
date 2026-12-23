import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { act, render } from "@testing-library/react";
import { resetFrameGuard } from "@onvizit/ui/brand";
import { OrbIntro, resetIntro } from "@/brand/OrbIntro";
import { OrbWipe } from "@/brand/OrbWipe";

/** Owner decision 156: the booth's welcome orb and its onboarding wipe, in the motion they are given. */

type Made = { target: string; keyframes: Keyframe[]; options: KeyframeAnimationOptions; finish: () => void };
let made: Made[] = [];

beforeEach(() => {
  made = [];
  // jsdom has no Web Animations: a recording stand-in whose `finished` resolves when the test says.
  (Element.prototype as unknown as { animate: unknown }).animate = function animate(this: Element, keyframes: Keyframe[], options: KeyframeAnimationOptions) {
    let done = () => undefined as void;
    const finished = new Promise<void>((r) => (done = r));
    const duration = Number(options.duration ?? 0);
    const delay = Number(options.delay ?? 0);
    const a = { finished, cancel: () => undefined, effect: { getComputedTiming: () => ({ endTime: delay + duration }) } };
    made.push({ target: this.className.toString(), keyframes, options, finish: done });
    return a;
  };
});

afterEach(() => {
  delete (Element.prototype as unknown as { animate?: unknown }).animate;
  delete window.__ONVIZIT_ORB__;
  delete document.documentElement.dataset.motion;
  resetFrameGuard();
  resetIntro();
});

describe("the welcome orb", () => {
  it("full motion: the lockup, the flight to Viva and her resolve, 2.2 s of transform and opacity", () => {
    window.__ONVIZIT_ORB__ = "full";
    render(
      <>
        <div className="sg-viva" />
        <OrbIntro greeting="Merhaba, hoş geldiniz! Ben Viva." />
      </>,
    );
    const intro = document.querySelector(".ob-intro")!;
    expect(intro.getAttribute("data-mode")).toBe("full");
    expect(intro.getAttribute("aria-hidden")).toBe("true");
    expect(made.map((m) => m.target)).toEqual(expect.arrayContaining(["ob-intro__flyer", "ob-intro__wash", "sg-viva"]));
    const ends = made.map((m) => Number(m.options.delay ?? 0) + Number(m.options.duration));
    expect(Math.max(...ends)).toBeLessThanOrEqual(2500);
    const props = new Set(made.flatMap((m) => m.keyframes.flatMap((k) => Object.keys(k).filter((p) => p !== "offset"))));
    expect([...props].sort()).toEqual(["opacity", "transform"]);
    // Viva is handed back to the stage's own styles once she has resolved.
    expect(made.find((m) => m.target === "sg-viva")!.options.fill).toBe("backwards");
  });

  it("reduced motion: the lockup holds with a still orb, then one 120 ms cross-fade, and it is gone", async () => {
    window.__ONVIZIT_ORB__ = "full";
    document.documentElement.dataset.motion = "reduce";
    render(
      <>
        <div className="sg-viva" />
        <OrbIntro greeting="Merhaba" />
      </>,
    );
    expect(document.querySelector(".ob-intro")!.getAttribute("data-mode")).toBe("still");
    expect(made).toHaveLength(1);
    expect(made[0]).toMatchObject({ target: "ob-intro", options: { delay: 1400, duration: 120, easing: "linear" } });
    expect(made.some((m) => m.target === "sg-viva")).toBe(false);
    for (const o of document.querySelectorAll(".ob-orb")) expect(o.hasAttribute("data-still")).toBe(true);
    await act(async () => {
      made[0]!.finish();
      await Promise.resolve();
    });
    expect(document.querySelector(".ob-intro")).toBeNull();
  });

  it("a slow screen (the frame guard) takes the reduced path", () => {
    window.__ONVIZIT_ORB__ = "still";
    render(<OrbIntro greeting="Merhaba" />);
    expect(document.querySelector(".ob-intro")!.getAttribute("data-mode")).toBe("still");
  });
});

describe("the onboarding wipe", () => {
  function Page({ step }: { step: string }) {
    return (
      <>
        <div className="sg-viva" />
        <OrbWipe step={step} content=".turn" />
        <div className="turn" key={step} />
      </>
    );
  }

  it("full motion: a 420 ms disc from Viva and the next page rising in; not on the first page", () => {
    window.__ONVIZIT_ORB__ = "full";
    const { rerender } = render(<Page step="tc" />);
    expect(made).toHaveLength(0);
    rerender(<Page step="appt" />);
    const disc = made.find((m) => m.target === "ob-wipe")!;
    expect(disc.options).toMatchObject({ duration: 420, easing: "cubic-bezier(.4,0,.2,1)" });
    expect(made.find((m) => m.target === "turn")!.options).toMatchObject({ delay: 200, duration: 220 });
  });

  it("reduced motion: a 120 ms cross-fade of the content only", () => {
    window.__ONVIZIT_ORB__ = "full";
    document.documentElement.dataset.motion = "reduce";
    const { rerender } = render(<Page step="tc" />);
    rerender(<Page step="appt" />);
    expect(made.map((m) => [m.target, m.options.duration])).toEqual([["turn", 120]]);
  });
});
