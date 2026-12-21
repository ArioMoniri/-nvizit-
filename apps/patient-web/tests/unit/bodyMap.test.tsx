import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { BodyMap } from "@/stage/BodyMap";
import { SHOTS, VIEWS, drawnCodes, shotOf } from "@/stage/bodyMapShapes";
import { initialZoom, zoomReducer } from "@/stage/bodyMapZoom";
import type { LocaliseRegion } from "@/lib/schemas";

/**
 * RB-59: the body map. Line art on the vendored open-source outline; it holds exactly the localisation
 * overlay's region codes (the "whole head / abdomen / body" ones are keys beside it), every hit area is over
 * 48 px at the smallest drawn width, the regions are checkboxes reachable by keyboard, a tap is read back, the
 * camera zooms in and out, and the figure is never mirrored on a right-to-left page.
 */
const overlay = readFileSync(resolve(__dirname, "../../../../content/overlays/localisation_tr.yaml"), "utf8");
const overlayCodes = new Set([...overlay.matchAll(/^- code: (\S+)$/gm)].map((m) => m[1]!));
const LOOSE = new Set(["bas_tum", "karin_tum", "tum_vucut"]);
const UI = { picked: "{region} seçildi", unpicked: "{region} kaldırıldı", none_yet: "Henüz bir yer seçmediniz.", front: "Ön", back: "Arka", whole_figure: "Bütün vücut resmi", view_head: "Baş ve yüz", view_abdomen: "Karın", view_arm: "Kol", view_leg: "Bacak", view_hand: "El", view_foot: "Ayak", your_right: "Sağınız", your_left: "Solunuz", map_label: "Vücut resmi" };
const R = (code: string, label: string, view = "head", side = "orta"): LocaliseRegion => ({ code, label, view, side });

describe("the figure", () => {
  it("draws exactly the overlay's regions (the whole-part ones are keys)", () => {
    expect(overlayCodes.size).toBeGreaterThan(80);
    const drawn = drawnCodes();
    expect([...overlayCodes].filter((c) => !drawn.has(c) && !LOOSE.has(c))).toEqual([]);
    expect([...drawn].filter((c) => !overlayCodes.has(c))).toEqual([]);
  });

  it("every hit area is at least 48 px both ways at the view's smallest drawn width", () => {
    for (const { view, shot } of SHOTS()) {
      const px = VIEWS[view].minWidth / (shot.crop.w * 1.06);
      for (const b of shot.blocks) expect(Math.min(b.w, b.h) * px, `${view} ${b.code ?? b.zoom?.view}`).toBeGreaterThanOrEqual(48);
    }
  });

  it("no two hit areas of a shot overlap, and every one lies in its camera's crop", () => {
    for (const { view, shot } of SHOTS()) {
      const c = shot.crop;
      for (const [i, a] of shot.blocks.entries()) {
        expect(a.x >= c.x - 1 && a.y >= c.y - 1 && a.x + a.w <= c.x + c.w + 1 && a.y + a.h <= c.y + c.h + 1, `${view} ${a.code ?? a.zoom?.view}`).toBe(true);
        for (const b of shot.blocks.slice(i + 1)) {
          const apart = a.x + a.w <= b.x + 0.01 || b.x + b.w <= a.x + 0.01 || a.y + a.h <= b.y + 0.01 || b.y + b.h <= a.y + 0.01;
          expect(apart, `${view}: ${a.code ?? a.zoom?.view} and ${b.code ?? b.zoom?.view}`).toBe(true);
        }
      }
    }
  });

  it("the front views put the patient's right on the viewer's left, the back views on the right", () => {
    const x = (code: string, view: "head" | "front", face: "front" | "back") => shotOf(view, face, null)!.blocks.find((b) => b.code === code)!.x;
    expect(x("bas_sakak_sag", "head", "front")).toBeLessThan(x("bas_sakak_sol", "head", "front"));
    expect(x("sirt_sag", "front", "back")).toBeGreaterThan(x("sirt_sol", "front", "back"));
    expect(shotOf("arm", "front", "sag")!.crop.x).toBeLessThan(shotOf("arm", "front", "sol")!.crop.x);
  });

  it("the abdomen holds its nine regions and the groin", () => {
    const codes = shotOf("abdomen", "front", null)!.blocks.map((b) => b.code);
    expect(codes).toHaveLength(11);
  });
});

describe("the camera", () => {
  it("zooms whole → region → whole, one move at a time", () => {
    let z = initialZoom("front");
    z = zoomReducer(z, { type: "zoom", to: { view: "head", face: "front", side: null }, origin: { x: 0.5, y: 0.1 } });
    expect(z).toMatchObject({ phase: "leaving", motion: "in", next: { view: "head" }, origin: { x: 0.5, y: 0.1 } });
    expect(zoomReducer(z, { type: "zoom", to: { view: "abdomen", face: "front", side: null } })).toBe(z); // busy
    z = zoomReducer(z, { type: "swap" });
    expect(z).toMatchObject({ phase: "entering", cam: { view: "head" }, next: null });
    z = zoomReducer(z, { type: "settle" });
    expect(z).toMatchObject({ phase: "idle", motion: null, cam: { view: "head" } });
    z = zoomReducer(z, { type: "out" });
    expect(z).toMatchObject({ phase: "leaving", motion: "out", next: { view: "front", face: "front" } });
    z = zoomReducer(zoomReducer(z, { type: "swap" }), { type: "settle" });
    expect(z.cam.view).toBe("front");
    expect(zoomReducer(z, { type: "out" })).toBe(z); // already whole
  });

  it("turns front ↔ back with its own motion", () => {
    let z = zoomReducer(initialZoom("front"), { type: "turn", face: "back" });
    expect(z).toMatchObject({ motion: "turn", next: { face: "back", view: "front" } });
    z = zoomReducer(zoomReducer(z, { type: "swap" }), { type: "settle" });
    expect(z.cam.face).toBe("back");
    expect(zoomReducer(z, { type: "turn", face: "back" })).toBe(z);
  });
});

describe("BodyMap", () => {
  const regions = [R("bas_sakak_sag", "Sağ şakak", "head", "sag"), R("bas_alin", "Alın"), R("bas_tum", "Bütün baş")];

  it("offers checkboxes with the plain names, toggles on tap and on Enter, and reads the name back", () => {
    const onToggle = vi.fn();
    const { rerender } = render(<BodyMap regions={regions} view="head" picked={[]} ui={UI} onToggle={onToggle} />);
    const temple = screen.getByRole("checkbox", { name: "Sağ şakak" });
    expect(temple).toHaveAttribute("aria-checked", "false");
    expect(screen.getByText("Henüz bir yer seçmediniz.")).toBeInTheDocument();
    fireEvent.click(temple);
    expect(onToggle).toHaveBeenLastCalledWith("bas_sakak_sag");
    expect(screen.getByText("Sağ şakak seçildi")).toBeInTheDocument();
    rerender(<BodyMap regions={regions} view="head" picked={["bas_sakak_sag"]} ui={UI} onToggle={onToggle} />);
    expect(screen.getByRole("checkbox", { name: "Sağ şakak" })).toHaveAttribute("aria-checked", "true");
    const brow = screen.getByRole("checkbox", { name: "Alın" });
    expect(brow).toHaveAttribute("tabindex", "0");
    fireEvent.keyDown(brow, { key: "Enter" });
    expect(onToggle).toHaveBeenLastCalledWith("bas_alin");
    fireEvent.click(screen.getByRole("checkbox", { name: "Bütün baş" }));
    expect(onToggle).toHaveBeenLastCalledWith("bas_tum");
  });

  it("only offered regions can be picked", () => {
    render(<BodyMap regions={regions} view="head" picked={[]} ui={UI} onToggle={() => undefined} />);
    expect(screen.queryByRole("checkbox", { name: /göz/i })).toBeNull();
    expect(screen.getAllByRole("checkbox")).toHaveLength(3);
  });

  it("zooms into a part from the whole figure and back out", () => {
    vi.useFakeTimers();
    const body = [R("karin_gobek", "Göbeğin çevresi", "abdomen"), R("gogus_orta", "Göğsün ortası", "front")];
    render(<BodyMap regions={body} view="front" picked={[]} ui={UI} onToggle={() => undefined} />);
    expect(screen.getByRole("checkbox", { name: "Göğsün ortası" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Baş ve yüz" })).toBeNull(); // nothing offered there
    const settle = () => {
      act(() => void vi.advanceTimersByTime(300)); // leaving → entering
      act(() => void vi.advanceTimersByTime(300)); // entering → idle
    };
    fireEvent.click(screen.getByRole("button", { name: "Karın" }));
    settle();
    expect(screen.getByRole("checkbox", { name: "Göbeğin çevresi" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Bütün vücut resmi/ }));
    settle();
    expect(screen.getByRole("checkbox", { name: "Göğsün ortası" })).toBeInTheDocument();
    vi.useRealTimers();
  });

  it("is never mirrored on a right-to-left page", () => {
    const { container } = render(
      <div dir="rtl">
        <BodyMap regions={regions} view="head" picked={[]} ui={UI} onToggle={() => undefined} />
      </div>,
    );
    expect(container.querySelector(".sg-bm")).toHaveAttribute("dir", "ltr");
  });
});

describe("Kramer mode", () => {
  it("a tap fills its zone and every zone above it", () => {
    const onSet = vi.fn();
    const regions = [R("bas_alin", "Alın", "head"), { ...R("gogus_orta", "Göğsün ortası", "front"), zone: 2 }, { ...R("uyluk_sag", "Sağ uyluk", "leg", "sag"), zone: 3 }];
    regions[0] = { ...regions[0]!, zone: 1 };
    render(<BodyMap regions={regions} view="front" picked={[]} ui={UI} onToggle={() => undefined} onSet={onSet} />);
    fireEvent.click(screen.getByRole("checkbox", { name: "Göğsün ortası" }));
    expect(onSet).toHaveBeenLastCalledWith(["bas_alin", "gogus_orta"]);
  });
});
