import { afterEach, describe, expect, it, vi } from "vitest";
import { act, render } from "@testing-library/react";
import { FlatGlass, KeyGlass, MaterialLayer, SheetGlass, countFrames, quietMaterial, resetMaterial, useBend } from "@/stage/material";
import { Glass } from "@/stage/Glass";

/** v1.0.1, owner's pick B: Glisse is the material; the bend only on the Island and the open sheets, after a frame check. */

afterEach(() => {
  resetMaterial(null);
  delete window.__ONVIZIT_BEND__;
  delete window.__ONVIZIT_KEYFROST__;
  delete document.documentElement.dataset.motion;
  vi.useRealTimers();
});

const refraction = (root: ParentNode) => [...root.querySelectorAll("[data-glisse-refraction]")].map((e) => e.getAttribute("data-glisse-refraction"));

describe("the Glisse material", () => {
  it("keys, dock and flat glass never bend, even once the check has passed", () => {
    resetMaterial(true);
    const { container } = render(
      <>
        <KeyGlass />
        <FlatGlass />
        <MaterialLayer kind="flat" />
      </>,
    );
    expect(refraction(container)).toEqual(["off", "off", "off"]);
  });

  it("the Island and the sheets bend only after the check has passed", () => {
    resetMaterial(false);
    const { container } = render(
      <>
        <MaterialLayer kind="bend" />
        <SheetGlass />
      </>,
    );
    expect(refraction(container)).toEqual(["off", "off"]);
    act(() => resetMaterial(true));
    expect(refraction(container)).toEqual(["on", "on"]);
  });

  it("reduced motion keeps the frost without the bend; a test may force it", () => {
    document.documentElement.dataset.motion = "reduce";
    expect(quietMaterial()).toBe(true);
    function Probe() {
      return <i data-bend={String(useBend())} />;
    }
    const { container } = render(<Probe />);
    expect(container.querySelector("i")!.getAttribute("data-bend")).toBe("false");
    resetMaterial(null);
    window.__ONVIZIT_BEND__ = "on";
    const again = render(<Probe />);
    expect(again.container.querySelector("i")!.getAttribute("data-bend")).toBe("true");
  });

  // Owner, v1.0.1 ("only on slow screens"): the keys' backdrop blur goes only where the frame check fails.
  async function frostAfterCheck(frameMs: number, motion?: string) {
    vi.useFakeTimers();
    if (motion) document.documentElement.dataset.motion = motion;
    let t = 0;
    const raf = vi.spyOn(window, "requestAnimationFrame").mockImplementation((cb) => {
      t += frameMs;
      queueMicrotask(() => cb(t));
      return 0;
    });
    function Probe() {
      useBend();
      return null;
    }
    render(<Probe />);
    expect(document.documentElement.dataset.keyFrost).toBeUndefined();
    await act(async () => {
      vi.advanceTimersByTime(3000);
      for (let i = 0; i < 400 && t < 1100; i++) await Promise.resolve();
    });
    raf.mockRestore();
    return document.documentElement.dataset.keyFrost;
  }

  it("the keys keep their frost on a screen that keeps up", async () => {
    expect(await frostAfterCheck(16.7)).toBeUndefined();
  });

  it("a screen that fails the frame check drops the keys' frost, reduced motion or not", async () => {
    expect(await frostAfterCheck(40)).toBe("off");
    resetMaterial(null);
    expect(await frostAfterCheck(16.7, "reduce")).toBeUndefined();
  });

  it("a test may force the keys' frost", () => {
    window.__ONVIZIT_KEYFROST__ = "off";
    window.__ONVIZIT_BEND__ = "on";
    function Probe() {
      useBend();
      return null;
    }
    render(<Probe />);
    expect(document.documentElement.dataset.keyFrost).toBe("off");
  });

  it("counts frames by requestAnimationFrame", async () => {
    let t = 0;
    const raf = vi.spyOn(window, "requestAnimationFrame").mockImplementation((cb) => {
      t += 16.7;
      queueMicrotask(() => cb(t));
      return 0;
    });
    expect(await countFrames(500)).toBeGreaterThan(55);
    raf.mockRestore();
  });

  it("our glass: the tray is flat Glisse, the thick sheet may bend, the rest keeps its own lens", () => {
    resetMaterial(true);
    const { container } = render(
      <>
        <Glass variant="tray" className="t">x</Glass>
        <Glass variant="thick" className="k">y</Glass>
        <Glass className="p">z</Glass>
      </>,
    );
    const t = container.querySelector(".t")!;
    const k = container.querySelector(".k")!;
    const p = container.querySelector(".p")!;
    expect(t.classList.contains("has-mt")).toBe(true);
    expect(t.querySelector(".mt-layer")!.getAttribute("data-glisse-refraction")).toBe("off");
    expect(k.querySelector(".mt-layer")!.getAttribute("data-glisse-refraction")).toBe("on");
    expect(p.classList.contains("has-mt")).toBe(false);
    expect(p.querySelector(".mt-layer")).toBeNull();
    // The words stay where they were: text and the plate are untouched.
    expect(t.textContent).toBe("x");
    expect(t.querySelector(".sg-plate")).not.toBeNull();
  });
});
