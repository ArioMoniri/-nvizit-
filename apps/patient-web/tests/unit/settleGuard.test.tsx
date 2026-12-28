import { useRef } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { createShiftTracker, SETTLE_CAP_MS, SHIFT_WINDOW_MS, tileMoving, useSettledTaps } from "../../src/stage/settleGuard";

/**
 * Patient safety (C-MED, v1.0.0): a tap on an answer tile while the tiles move into place is ignored, never
 * posted as the neighbour that slid under the finger. jsdom has no Web Animations, so the animations are stubbed.
 */
type Fake = { playState: string; pending: boolean; transitionProperty?: string; effect: { getComputedTiming: () => object; getKeyframes?: () => object[] } };
const transition = (prop: string, localTime = 200, endTime = 760, progress = 0.3): Fake => ({ playState: "running", pending: false, transitionProperty: prop, effect: { getComputedTiming: () => ({ localTime, endTime, progress }) } });
const animation = (frames: object[], localTime = 100, endTime: number = 340): Fake => ({ playState: "running", pending: false, effect: { getComputedTiming: () => ({ localTime, endTime, progress: 0.3 }), getKeyframes: () => frames } });
const stub = (el: Element, list: Fake[]) => Object.defineProperty(el, "getAnimations", { configurable: true, value: () => list });

function Tray({ onPick }: { onPick: (v: string) => void }) {
  const ref = useRef<HTMLDivElement>(null);
  useSettledTaps(ref);
  return (
    <div ref={ref} data-testid="host">
      <div className="sg-glass sg-dock" data-testid="dock">
        <button type="button" className="sg-opt" onClick={() => onPick("baski")}>
          Baskı
        </button>
        <button type="button" className="sg-key sg-yes" onClick={() => onPick("yes")}>
          Evet
        </button>
      </div>
    </div>
  );
}
const tap = (el: Element) => {
  fireEvent.pointerDown(el);
  fireEvent.click(el, { detail: 1 });
};

afterEach(cleanup);

describe("tileMoving", () => {
  it("is true while an ancestor slides or resizes, false once it settles", () => {
    const dock = document.createElement("div");
    const tile = document.createElement("button");
    dock.append(tile);
    stub(tile, []);
    stub(dock, [transition("inset-inline-start")]);
    expect(tileMoving(tile)).toBe(true);
    stub(dock, [transition("width")]);
    expect(tileMoving(tile)).toBe(true);
    stub(dock, [{ ...transition("left"), playState: "finished" }]);
    expect(tileMoving(tile)).toBe(false);
  });
  it("ignores colour, opacity and glow, endless ambient motion, and the tile's own press transition", () => {
    const dock = document.createElement("div");
    const tile = document.createElement("button");
    dock.append(tile);
    stub(dock, [transition("opacity"), transition("box-shadow"), transition("--glow"), animation([{ transform: "translateY(2px)" }], 100, Infinity)]);
    stub(tile, [transition("transform")]);
    expect(tileMoving(tile)).toBe(false);
  });
  it("counts the tile's own entrance (a keyframe animation of its transform)", () => {
    const tile = document.createElement("button");
    stub(tile, [animation([{ opacity: "0", transform: "translateY(0.5rem) scale(0.94)" }, {}])]);
    expect(tileMoving(tile)).toBe(true);
  });
  it("has a hard upper bound: a motion older than the cap, or not yet started, never blocks", () => {
    const dock = document.createElement("div");
    const tile = document.createElement("button");
    dock.append(tile);
    stub(tile, []);
    stub(dock, [transition("left", SETTLE_CAP_MS + 1, 60_000)]);
    expect(tileMoving(tile)).toBe(false);
    stub(dock, [{ ...transition("left"), pending: true }]);
    expect(tileMoving(tile)).toBe(false);
  });
});

describe("useSettledTaps", () => {
  it("a tap on a moving option tile or yes/no key posts nothing; the next tap once settled posts the tile tapped", async () => {
    const onPick = vi.fn();
    render(<Tray onPick={onPick} />);
    const dock = screen.getByTestId("dock");
    const opt = screen.getByText("Baskı");
    const yes = screen.getByText("Evet");
    stub(dock, [transition("inset-inline-start")]);
    tap(opt);
    tap(yes);
    expect(onPick).not.toHaveBeenCalled();
    stub(dock, []);
    await new Promise((r) => setTimeout(r, SHIFT_WINDOW_MS + 100)); // settled: the tiles appeared over 500 ms ago
    tap(opt);
    expect(onPick).toHaveBeenCalledTimes(1);
    expect(onPick).toHaveBeenLastCalledWith("baski");
  });
  it("an ignored tap is not kept for later, and the keyboard is never blocked", () => {
    const onPick = vi.fn();
    render(<Tray onPick={onPick} />);
    const dock = screen.getByTestId("dock");
    const yes = screen.getByText("Evet");
    stub(dock, [transition("width")]);
    tap(yes);
    stub(dock, []);
    expect(onPick).not.toHaveBeenCalled();
    stub(dock, [transition("width")]);
    fireEvent.click(yes, { detail: 0 });
    expect(onPick).toHaveBeenCalledWith("yes");
  });
});

/** The stage's barge-in on a press in the dock (StageScreen `patientActs`): her line is cut unless the guard voids it. */
function CuttingTray({ onPick, onCut }: { onPick: (v: string) => void; onCut: () => void }) {
  const ref = useRef<HTMLDivElement>(null);
  const voidedTap = useRef(false);
  useSettledTaps(ref, voidedTap);
  return (
    <div ref={ref} data-testid="host" onPointerDownCapture={() => voidedTap.current || onCut()}>
      <div className="sg-glass sg-dock" data-testid="dock">
        <button type="button" className="sg-opt" onClick={() => onPick("baski")}>
          Baskı
        </button>
      </div>
    </div>
  );
}

describe("useSettledTaps with barge-in (C-BARGEIN)", () => {
  it("a press the guard voids does not cut her line; the tap once settled cuts it and answers", async () => {
    const onPick = vi.fn();
    const onCut = vi.fn();
    render(<CuttingTray onPick={onPick} onCut={onCut} />);
    const dock = screen.getByTestId("dock");
    const opt = screen.getByText("Baskı");
    stub(dock, [transition("inset-inline-start")]);
    tap(opt);
    expect(onPick).not.toHaveBeenCalled();
    expect(onCut).not.toHaveBeenCalled(); // her voice goes on: nothing was answered
    stub(dock, []);
    await new Promise((r) => setTimeout(r, SHIFT_WINDOW_MS + 100));
    tap(opt);
    expect(onCut).toHaveBeenCalledTimes(1);
    expect(onPick).toHaveBeenCalledWith("baski");
  });
});

describe("createShiftTracker (an instant reflow: the microphone card arriving above settled tiles)", () => {
  const setup = () => {
    let t = 0;
    let top = 100;
    const root = document.createElement("div");
    const tile = document.createElement("button");
    tile.className = "sg-opt";
    root.append(tile);
    tile.getBoundingClientRect = () => ({ left: 10, top, width: 200, height: 80, right: 210, bottom: top + 80, x: 10, y: top, toJSON: () => ({}) }) as DOMRect;
    const tr = createShiftTracker(() => root, () => t);
    return { tr, tile, at: (ms: number) => (t = ms), push: (px: number) => (top += px) };
  };
  it("a tile pushed down counts as moving for the window after the shift, then is tappable", () => {
    const { tr, tile, at, push } = setup();
    at(0);
    tr.sample();
    at(1000);
    tr.sample();
    expect(tr.shifted(tile)).toBe(false);
    push(120); // the card appears: one frame, no animation
    at(1016);
    tr.sample();
    at(1200);
    expect(tr.shifted(tile)).toBe(true);
    at(1016 + SHIFT_WINDOW_MS + 1);
    expect(tr.shifted(tile)).toBe(false);
  });
  it("a shift in the very frame of the tap is caught by the measure at the tap", () => {
    const { tr, tile, at, push } = setup();
    at(0);
    tr.sample();
    push(90);
    at(5);
    expect(tr.shifted(tile)).toBe(true);
  });
  it("has the same hard cap: a tile that keeps shifting for longer than the cap is tappable", () => {
    const { tr, tile, at, push } = setup();
    at(0);
    tr.sample();
    for (let ms = 16; ms <= SETTLE_CAP_MS + 200; ms += 16) {
      push(1.5);
      at(ms);
      tr.sample();
    }
    expect(tr.shifted(tile)).toBe(false);
  });
  it("a move the patient made by scrolling the tray is not a shift", () => {
    const { tr, tile, at, push } = setup();
    at(0);
    tr.sample();
    at(500);
    tr.scrolled();
    push(-60);
    at(516);
    tr.sample();
    expect(tr.shifted(tile)).toBe(false);
  });
});

describe("the tile's own press feedback is not a shift (proof run 51950112756)", () => {
  it("a key scaled by its :active press, its layout box unchanged, is tappable", () => {
    let t = 0;
    let scale = 1;
    const root = document.createElement("div");
    const holder = document.createElement("div");
    const tile = document.createElement("button");
    tile.className = "sg-key sg-yes";
    holder.append(tile);
    root.append(holder);
    holder.getBoundingClientRect = () => ({ left: 0, top: 500, width: 400, height: 100, right: 400, bottom: 600, x: 0, y: 500, toJSON: () => ({}) }) as DOMRect;
    Object.defineProperty(tile, "offsetParent", { get: () => holder });
    Object.defineProperty(tile, "offsetLeft", { get: () => 10 });
    Object.defineProperty(tile, "offsetTop", { get: () => 10 });
    Object.defineProperty(tile, "offsetWidth", { get: () => 180 });
    Object.defineProperty(tile, "offsetHeight", { get: () => 72 });
    // What the transform does to the drawn box: smaller, around its centre.
    tile.getBoundingClientRect = () => ({ left: 10 + 90 * (1 - scale), top: 510 + 36 * (1 - scale), width: 180 * scale, height: 72 * scale, right: 0, bottom: 0, x: 0, y: 0, toJSON: () => ({}) }) as DOMRect;
    const tr = createShiftTracker(() => root, () => t);
    tr.sample();
    t = 1000;
    tr.sample();
    scale = 0.955; // the finger comes down
    t = 1010;
    expect(tr.shifted(tile)).toBe(false);
  });
});

describe("a microphone card that keeps coming and going (a quiet patient, a weak microphone)", () => {
  const rig = () => {
    let t = 0;
    let top = 100;
    const root = document.createElement("div");
    const tile = document.createElement("button");
    tile.className = "sg-opt";
    root.append(tile);
    tile.getBoundingClientRect = () => ({ left: 10, top, width: 200, height: 80, right: 210, bottom: top + 80, x: 10, y: top, toJSON: () => ({}) }) as DOMRect;
    const tr = createShiftTracker(() => root, () => t);
    return { tr, tile, run: (from: number, to: number, toggleEvery: number) => {
      const open: number[] = [];
      for (let ms = from; ms <= to; ms += 16) {
        if (Math.floor(ms / toggleEvery) !== Math.floor((ms - 16) / toggleEvery)) top = top === 100 ? 220 : 100;
        t = ms;
        tr.sample();
        if (!tr.shifted(tile)) open.push(ms);
      }
      return open;
    } };
  };
  it("toggling every 3 s: tappable again 500 ms after each move, for most of every cycle", () => {
    const { run } = rig();
    const open = run(0, 30_000, 3000);
    for (let c = 1; c < 10; c++) {
      const start = c * 3000;
      expect(open.some((ms) => ms > start + SHIFT_WINDOW_MS && ms < start + 3000), `cycle ${c} reopens`).toBe(true);
      expect(open.some((ms) => ms > start && ms < start + SHIFT_WINDOW_MS - 20), `cycle ${c} blocks just after the move`).toBe(false);
    }
    expect(open.length / (30_000 / 16)).toBeGreaterThan(0.8);
  });
  it("toggling faster than the window (every 300 ms): the 2 s cap makes the tile tappable while it keeps moving", () => {
    const { run } = rig();
    const open = run(0, 6000, 300);
    expect(open.some((ms) => ms > 300 + SETTLE_CAP_MS && ms < 6000)).toBe(true);
  });
});

describe("what is and is not a shift (C-MED)", () => {
  const rig = () => {
    let t = 0;
    const parent = { left: 0, top: 500 };
    const own = { dx: 0, dy: 0, scale: 1 };
    let offsetTop = 10;
    const root = document.createElement("div");
    const holder = document.createElement("div");
    const tile = document.createElement("button");
    tile.className = "sg-opt";
    holder.append(tile);
    root.append(holder);
    holder.getBoundingClientRect = () => ({ left: parent.left, top: parent.top, width: 400, height: 300, right: 0, bottom: 0, x: 0, y: 0, toJSON: () => ({}) }) as DOMRect;
    Object.defineProperty(tile, "offsetParent", { get: () => holder });
    Object.defineProperty(tile, "offsetLeft", { get: () => 10 });
    Object.defineProperty(tile, "offsetTop", { get: () => offsetTop });
    Object.defineProperty(tile, "offsetWidth", { get: () => 180 });
    Object.defineProperty(tile, "offsetHeight", { get: () => 72 });
    tile.getBoundingClientRect = () => ({ left: parent.left + 10 + own.dx, top: parent.top + offsetTop + own.dy, width: 180 * own.scale, height: 72 * own.scale, right: 0, bottom: 0, x: 0, y: 0, toJSON: () => ({}) }) as DOMRect;
    const tr = createShiftTracker(() => root, () => t);
    tr.sample();
    t = 1000;
    tr.sample();
    return { tr, tile, parent, own, setOffsetTop: (v: number) => (offsetTop = v), at: (ms: number) => (t = ms) };
  };
  it("a hover lift on the tile itself (its own transform) is not a shift", () => {
    const r = rig();
    r.own.dy = -4;
    r.own.scale = 1.02;
    r.at(1010);
    expect(r.tr.shifted(r.tile)).toBe(false);
  });
  it("a translate of an ancestor (the dock sliding) is a shift", () => {
    const r = rig();
    r.parent.left = 120;
    r.at(1010);
    expect(r.tr.shifted(r.tile)).toBe(true);
  });
  it("a reflow (a card above pushing the tile down) is a shift", () => {
    const r = rig();
    r.setOffsetTop(130);
    r.at(1010);
    expect(r.tr.shifted(r.tile)).toBe(true);
  });
});

describe("a tile that has just appeared (the grid replacing the hand-over tiles, C-VIVA 51950589746)", () => {
  const mk = (root: Element, top: number) => {
    const tile = document.createElement("button");
    tile.className = "sg-opt";
    tile.getBoundingClientRect = () => ({ left: 10, top, width: 200, height: 80, right: 210, bottom: top + 80, x: 10, y: top, toJSON: () => ({}) }) as DOMRect;
    root.append(tile);
    return tile;
  };
  it("is not tappable in the 500 ms after it appears, then is", () => {
    let t = 0;
    const root = document.createElement("div");
    const tr = createShiftTracker(() => root, () => t);
    tr.sample();
    t = 1000;
    const tile = mk(root, 100);
    tr.sample();
    t = 1030;
    expect(tr.shifted(tile)).toBe(true);
    t = 1000 + SHIFT_WINDOW_MS + 20;
    expect(tr.shifted(tile)).toBe(false);
  });
  it("a tile first seen at the tap itself is not tappable", () => {
    const t = 5000;
    const root = document.createElement("div");
    const tr = createShiftTracker(() => root, () => t);
    expect(tr.shifted(mk(root, 100))).toBe(true);
  });
  it("tiles replaced over and over (every 200 ms) become tappable after the 2 s cap", () => {
    let t = 0;
    const root = document.createElement("div");
    const tr = createShiftTracker(() => root, () => t);
    let open = false;
    for (let ms = 0; ms <= 4000; ms += 200) {
      root.replaceChildren();
      const tile = mk(root, 100);
      t = ms;
      tr.sample();
      t = ms + 16;
      if (ms > SETTLE_CAP_MS + 100 && !tr.shifted(tile)) open = true;
    }
    expect(open).toBe(true);
  });
});

/** The onset strip (C-MED 2026-12-26, ships with 218 reading A): its cells and its own «Bilmiyorum» key are guarded. */
function OnsetTray({ onPick }: { onPick: (v: string) => void }) {
  const ref = useRef<HTMLDivElement>(null);
  useSettledTaps(ref);
  return (
    <div ref={ref}>
      <div className="sg-glass sg-dock" data-testid="dock">
        <div className="chatx-onset" role="radiogroup">
          <button type="button" role="radio" aria-checked={false} className="chatx-onset__cell" onClick={() => onPick("weeks")}>
            Birkaç hafta önce
          </button>
          <button type="button" role="radio" aria-checked={false} className="chatx-onset__cell" onClick={() => onPick("months")}>
            Birkaç ay önce ya da daha da önce
          </button>
        </div>
        <div className="sg-onset-unknown">
          <div className="sg-row">
            <button type="button" className="sg-key sg-key--quiet" onClick={() => onPick("unknown")}>
              Bilmiyorum
            </button>
          </div>
        </div>
      </div>
      <div className="sg-row">
        <button type="button" className="sg-key sg-key--quiet" onClick={() => onPick("other-quiet")}>
          Atla
        </button>
      </div>
    </div>
  );
}

describe("the onset strip and its «Bilmiyorum» key are answer tiles (C-MED, with 218)", () => {
  it("a tap on a moving onset cell or on its «Bilmiyorum» posts nothing; settled, each posts its own code once", async () => {
    const onPick = vi.fn();
    render(<OnsetTray onPick={onPick} />);
    const dock = screen.getByTestId("dock");
    const weeks = screen.getByText("Birkaç hafta önce");
    const months = screen.getByText("Birkaç ay önce ya da daha da önce");
    const unknown = screen.getByText("Bilmiyorum");
    stub(dock, [transition("height")]);
    tap(weeks);
    tap(months);
    tap(unknown);
    expect(onPick).not.toHaveBeenCalled();
    stub(dock, []);
    await new Promise((r) => setTimeout(r, SHIFT_WINDOW_MS + 100));
    tap(weeks);
    tap(months);
    tap(unknown);
    expect(onPick.mock.calls.map((c) => c[0])).toEqual(["weeks", "months", "unknown"]);
  });
  it("another dock's quiet key stays outside the guard", () => {
    const onPick = vi.fn();
    render(<OnsetTray onPick={onPick} />);
    stub(screen.getByTestId("dock"), [transition("height")]);
    tap(screen.getByText("Atla"));
    expect(onPick).toHaveBeenCalledWith("other-quiet");
  });
});
