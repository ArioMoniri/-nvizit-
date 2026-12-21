import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { BodyMap } from "@/stage/BodyMap";
import { VIEWS, drawnCodes, viewsOf } from "@/stage/bodyMapShapes";
import type { LocaliseRegion } from "@/lib/schemas";

/**
 * RB-59: the body map. The figure is drawn in code; it holds exactly the localisation overlay's region codes
 * (the "whole head / abdomen / body" ones are keys beside it), every tap target is large, the regions are
 * checkboxes reachable by keyboard, a tap is read back, and the figure is never mirrored on a right-to-left page.
 */
const overlay = readFileSync(resolve(__dirname, "../../../../content/overlays/localisation_tr.yaml"), "utf8");
const overlayCodes = new Set([...overlay.matchAll(/^- code: (\S+)$/gm)].map((m) => m[1]!));
const LOOSE = new Set(["bas_tum", "karin_tum", "tum_vucut"]);
const UI = { picked: "{region} seçildi", unpicked: "{region} kaldırıldı", none_yet: "Henüz bir yer seçmediniz.", front: "Ön", back: "Arka", whole_figure: "Bütün vücut resmi", view_head: "Baş ve yüz", view_abdomen: "Karın", view_arm: "Kol", view_leg: "Bacak", your_right: "Sağınız", your_left: "Solunuz", map_label: "Vücut resmi" };
const R = (code: string, label: string, view = "head", side = "orta"): LocaliseRegion => ({ code, label, view, side });

describe("the figure", () => {
  it("draws exactly the overlay's regions (the whole-part ones are keys)", () => {
    expect(overlayCodes.size).toBeGreaterThan(80);
    const drawn = drawnCodes();
    expect([...overlayCodes].filter((c) => !drawn.has(c) && !LOOSE.has(c))).toEqual([]);
    expect([...drawn].filter((c) => !overlayCodes.has(c))).toEqual([]);
  });

  it("every block is at least 52 units both ways (over 48 px at the smallest drawn width of 300 px)", () => {
    for (const [name, spec] of Object.entries(VIEWS)) {
      expect(spec.width).toBe(320);
      for (const blocks of Object.values(spec.faces)) for (const b of blocks ?? []) expect(Math.min(b.w, b.h), `${name} ${b.code ?? b.zoom?.view}`).toBeGreaterThanOrEqual(52);
    }
  });

  it("no two blocks of one face overlap", () => {
    for (const [name, spec] of Object.entries(VIEWS))
      for (const blocks of Object.values(spec.faces)) {
        const list = blocks ?? [];
        for (const [i, a] of list.entries())
          for (const b of list.slice(i + 1)) {
            const apart = a.x + a.w <= b.x || b.x + b.w <= a.x || a.y + a.h <= b.y || b.y + b.h <= a.y;
            expect(apart, `${name}: ${a.code ?? a.zoom?.view} and ${b.code ?? b.zoom?.view}`).toBe(true);
          }
      }
  });

  it("the front views put the patient's right on the viewer's left", () => {
    const at = (code: string) => VIEWS.head.faces.front!.find((b) => b.code === code)!.x;
    expect(at("bas_sakak_sag")).toBeLessThan(at("bas_sakak_sol"));
    expect(viewsOf("sirt_sag")).toEqual(["front"]);
    const back = VIEWS.front.faces.back!;
    expect(back.find((b) => b.code === "sirt_sag")!.x).toBeGreaterThan(back.find((b) => b.code === "sirt_sol")!.x);
  });
});

describe("BodyMap", () => {
  const regions = [R("bas_sakak_sag", "Sağ şakak", "head", "sag"), R("bas_alin", "Alın"), R("bas_tum", "Bütün baş")];

  it("offers checkboxes with the regions' names, toggles on tap and on Enter, and reads the name back", () => {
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
    // "The whole head" is not drawn: a key beside the figure.
    fireEvent.click(screen.getByRole("checkbox", { name: "Bütün baş" }));
    expect(onToggle).toHaveBeenLastCalledWith("bas_tum");
  });

  it("only offered regions can be picked; the rest of the figure is faint", () => {
    render(<BodyMap regions={regions} view="head" picked={[]} ui={UI} onToggle={() => undefined} />);
    expect(screen.queryByRole("checkbox", { name: /göz/i })).toBeNull();
    expect(screen.getAllByRole("checkbox")).toHaveLength(3);
  });

  it("opens a zoom view from the whole figure and goes back", () => {
    const body = [R("karin_gobek", "Göbeğin çevresi", "abdomen"), R("gogus_orta", "Göğsün ortası", "front")];
    render(<BodyMap regions={body} view="front" picked={[]} ui={UI} onToggle={() => undefined} />);
    expect(screen.getByRole("checkbox", { name: "Göğsün ortası" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Baş ve yüz" })).toBeNull(); // nothing offered there
    fireEvent.click(screen.getByRole("button", { name: "Karın" }));
    expect(screen.getByRole("checkbox", { name: "Göbeğin çevresi" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Bütün vücut resmi/ }));
    expect(screen.getByRole("checkbox", { name: "Göğsün ortası" })).toBeInTheDocument();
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
