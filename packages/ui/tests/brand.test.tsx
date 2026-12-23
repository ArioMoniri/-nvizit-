import { afterEach, describe, expect, it, vi } from "vitest";
import { act, render } from "@testing-library/react";
import { renderToStaticMarkup } from "react-dom/server";
import { BrandMark, BrandOrb, OrbHalo, haloPath, judgeFrames, orbTier, p95, resetFrameGuard, runFrameGuard, startFrameGuard, useOrbMotion } from "../src/brand";

/** A fake requestAnimationFrame that steps the clock by the given frame times. */
function fakeRaf(frames: number[]) {
  let t = 0;
  let i = 0;
  const queue: ((t: number) => void)[] = [];
  return {
    raf: (cb: (t: number) => void) => {
      queue.push(cb);
      return queue.length;
    },
    caf: () => undefined,
    /** Runs frames until the queue is empty or the frame list ends. */
    flush() {
      while (queue.length) {
        const cb = queue.shift()!;
        cb(t);
        t += frames[Math.min(i, frames.length - 1)]!;
        i += 1;
        if (i > 5000) break;
      }
    },
  };
}

function setReducedMotion(on: boolean) {
  window.matchMedia = ((query: string) =>
    ({
      matches: on && query.includes("prefers-reduced-motion"),
      media: query,
      onchange: null,
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
      addListener: () => undefined,
      removeListener: () => undefined,
      dispatchEvent: () => false,
    }) as MediaQueryList) as typeof window.matchMedia;
}

afterEach(() => {
  setReducedMotion(false);
  delete window.__ONVIZIT_ORB__;
  resetFrameGuard();
  vi.restoreAllMocks();
});

describe("frame guard", () => {
  it("p95 is the nearest-rank 95th percentile", () => {
    expect(p95([])).toBe(0);
    expect(p95([16.7])).toBe(16.7);
    const xs = Array.from({ length: 100 }, (_, i) => i + 1);
    expect(p95(xs)).toBe(95);
    expect(p95([...xs].reverse())).toBe(95);
  });

  it("a 60 fps screen stays full; p95 over 20 ms turns it still", () => {
    expect(judgeFrames(Array(60).fill(16.7)).slow).toBe(false);
    // Mostly smooth with a few long frames: p95 decides, not the mean.
    const spiky = [...Array(56).fill(16.7), 40, 40, 40, 40];
    expect(judgeFrames(spiky).p95).toBe(40);
    expect(judgeFrames(spiky).slow).toBe(true);
    const fine = [...Array(58).fill(16.7), 40, 40];
    expect(judgeFrames(fine).slow).toBe(false);
    expect(judgeFrames(Array(40).fill(25)).slow).toBe(true);
    // Hardly any frames in the window: as slow as it gets.
    expect(judgeFrames([300, 300, 300].slice(0, 1)).slow).toBe(true);
  });

  it("samples the first second of frames and judges them", async () => {
    const smooth = fakeRaf([16.7]);
    const a = runFrameGuard({ raf: smooth.raf, caf: smooth.caf });
    smooth.flush();
    const ra = await a.done;
    expect(ra.slow).toBe(false);
    expect(ra.frames).toBeGreaterThanOrEqual(59);
    expect(ra.frames).toBeLessThanOrEqual(61);

    const slow = fakeRaf([33.4]);
    const b = runFrameGuard({ raf: slow.raf, caf: slow.caf });
    slow.flush();
    const rb = await b.done;
    expect(rb.slow).toBe(true);
    expect(rb.p95).toBeCloseTo(33.4);
  });

  it("a slow first second turns every orb and halo on the page still", async () => {
    const slow = fakeRaf([45]);
    const spy = vi.spyOn(window, "requestAnimationFrame").mockImplementation(slow.raf as typeof window.requestAnimationFrame);
    const { container } = render(
      <>
        <BrandOrb size={120} />
        <OrbHalo />
      </>,
    );
    expect(container.querySelector(".ob-orb")!.hasAttribute("data-still")).toBe(false);
    expect(container.querySelectorAll("animate").length).toBeGreaterThan(0);
    await act(async () => {
      slow.flush();
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(spy).toHaveBeenCalled();
    expect(container.querySelector(".ob-orb")!.hasAttribute("data-still")).toBe(true);
    expect(container.querySelector(".ob-halo")!.hasAttribute("data-still")).toBe(true);
    expect(container.querySelectorAll("animate, animateTransform")).toHaveLength(0);
    expect(document.documentElement.dataset.orbMotion).toBe("still");
  });

  it("a smooth first second keeps the motion", async () => {
    const smooth = fakeRaf([16.7]);
    vi.spyOn(window, "requestAnimationFrame").mockImplementation(smooth.raf as typeof window.requestAnimationFrame);
    const { container } = render(<BrandOrb size={120} />);
    await act(async () => {
      smooth.flush();
      await Promise.resolve();
    });
    expect(container.querySelector(".ob-orb")!.hasAttribute("data-still")).toBe(false);
  });

  it("the test seam forces a mode without sampling", () => {
    window.__ONVIZIT_ORB__ = "still";
    const raf = vi.spyOn(window, "requestAnimationFrame");
    startFrameGuard();
    expect(raf).not.toHaveBeenCalled();
    expect(document.documentElement.dataset.orbMotion).toBe("still");
  });
});

describe("reduced motion", () => {
  function Probe() {
    return <output>{useOrbMotion()}</output>;
  }

  it("prefers-reduced-motion: a still orb, a still halo, no SMIL", () => {
    window.__ONVIZIT_ORB__ = "full";
    setReducedMotion(true);
    const { container, getByText } = render(
      <>
        <Probe />
        <BrandOrb size={200} />
        <OrbHalo />
        <BrandMark variant="wordmark" live size={40} />
      </>,
    );
    expect(getByText("still")).toBeTruthy();
    for (const orb of container.querySelectorAll(".ob-orb")) expect(orb.hasAttribute("data-still")).toBe(true);
    expect(container.querySelector(".ob-halo")!.hasAttribute("data-still")).toBe(true);
    expect(container.querySelectorAll("animate, animateTransform")).toHaveLength(0);
  });

  it('html[data-motion="reduce"] counts as reduced motion', () => {
    window.__ONVIZIT_ORB__ = "full";
    document.documentElement.dataset.motion = "reduce";
    const { getByText } = render(<Probe />);
    expect(getByText("still")).toBeTruthy();
    delete document.documentElement.dataset.motion;
  });

  it("no reduced motion and a smooth screen: full motion", () => {
    window.__ONVIZIT_ORB__ = "full";
    const { getByText, container } = render(
      <>
        <Probe />
        <OrbHalo />
      </>,
    );
    expect(getByText("full")).toBeTruthy();
    expect(container.querySelectorAll('animate[attributeName="d"]')).toHaveLength(3);
    expect(container.querySelectorAll('animate[attributeName="stop-color"]')).toHaveLength(3);
  });

  it('shape="panel": a clean panel (tint and edge light, no outline to morph); still under reduced motion', () => {
    window.__ONVIZIT_ORB__ = "full";
    const view = render(<OrbHalo shape="panel" hollow={false} className="ob-halo--dock" />);
    const panel = view.container.querySelector(".ob-halo")!;
    expect(panel.getAttribute("data-shape")).toBe("panel");
    expect(panel.getAttribute("aria-hidden")).toBe("true");
    expect(panel.hasAttribute("data-still")).toBe(false);
    expect(panel.querySelector("svg")).toBeNull();
    expect([...panel.children].map((c) => c.className)).toEqual(["ob-halo__tint", "ob-halo__edge"]);
    view.unmount();
    setReducedMotion(true);
    const still = render(<OrbHalo shape="panel" hollow={false} />);
    expect(still.container.querySelector(".ob-halo")!.hasAttribute("data-still")).toBe(true);
  });
});

describe("the mark", () => {
  it("the wordmark is one image named Önvizit, never Onvizit", () => {
    const html = renderToStaticMarkup(<BrandMark variant="wordmark" size={30} />);
    expect(html).toContain('role="img"');
    expect(html).toContain('aria-label="Önvizit"');
    expect(html).toContain(">nvizit<");
    expect(html).not.toMatch(/Onvizit/);
    // The Ö: a body and two dots, all orbs.
    const { container } = render(<BrandMark variant="wordmark" size={30} />);
    expect(container.querySelectorAll(".ob-glyph > g")).toHaveLength(3);
  });

  it("glyph and icon are decorative unless titled", () => {
    const { container } = render(
      <>
        <BrandMark variant="glyph" size={28} />
        <BrandMark variant="icon" size={16} title="Önvizit" />
      </>,
    );
    expect(container.querySelector(".ob-glyph")!.getAttribute("aria-hidden")).toBe("true");
    expect(container.querySelector(".ob-icon")!.getAttribute("aria-label")).toBe("Önvizit");
  });

  it("the favicon size is the simplified orb (one layer and a rim)", () => {
    const small = renderToStaticMarkup(<BrandMark variant="icon" size={16} />);
    const big = renderToStaticMarkup(<BrandMark variant="icon" size={64} />);
    expect((small.match(/<circle/g) ?? []).length).toBe(3);
    expect((big.match(/<circle/g) ?? []).length).toBeGreaterThan(6);
  });

  it("orb tiers follow the size", () => {
    expect(orbTier(16)).toBe("tiny");
    expect(orbTier(24)).toBe("tiny");
    expect(orbTier(60)).toBe("small");
    expect(orbTier(480)).toBe("full");
  });

  it("halo outlines share one command structure, so they morph", () => {
    const shape = (d: string) => d.replace(/-?\d+(\.\d+)?/g, "n");
    expect(shape(haloPath(0))).toBe(shape(haloPath(2.6)));
    expect(haloPath(0)).not.toBe(haloPath(2.6));
    expect(haloPath(1.3).endsWith("Z")).toBe(true);
  });
});
