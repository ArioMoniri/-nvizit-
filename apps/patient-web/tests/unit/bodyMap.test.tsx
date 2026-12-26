import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { BodyMap } from "@/stage/BodyMap";
import { FACES, ROLLUP, atlas, boothOf, inView, type Face, type ViewKey } from "@/stage/bodymap/atlas";
import { MapOffer } from "@/stage/bodymap/offer";
import { siteRollup } from "@/stage/bodymap/sites";
import type { LocaliseRegion } from "@/lib/schemas";

/**
 * RB-59, owner decision 135: the body map (the approved prototype r8 in the booth). The drawing holds exactly the
 * localisation overlay's region codes (the "whole head / abdomen / body" ones and the middle of the low back are keys
 * beside it; the finer hand and
 * foot parts roll up to them), the patient's right is on the viewer's left in every front view and on the right in
 * every back view (never mirrored for Arabic), what the question offers decides what can be tapped, and the words
 * are the server's. The hit test, the halo, the target sizes, the picker and the repeat guard run in a browser:
 * tests/e2e/bodyMapCoverage.spec.ts and tests/e2e/bodyMap.spec.ts.
 */
const overlay = readFileSync(resolve(__dirname, "../../../../content/overlays/localisation_tr.yaml"), "utf8");
const overlayCodes = new Set([...overlay.matchAll(/^- code: (\S+)$/gm)].map((m) => m[1]!));
const LOOSE = new Set(["bas_tum", "karin_tum", "tum_vucut"]);
const UI = { picked: "{region} seçildi", unpicked: "{region} kaldırıldı", none_yet: "Henüz bir yer seçmediniz.", front: "Ön", back: "Arka", whole_figure: "Bütün vücut resmi", view_head: "Baş ve yüz", view_abdomen: "Karın", view_arm: "Kol", view_leg: "Bacak", view_hand: "El", view_foot: "Ayak", your_right: "Sağınız", your_left: "Solunuz", map_label: "Vücut resmi", side_right: "Sağ tarafta", side_left: "Sol tarafta", side_both: "İki tarafta da" };
const R = (code: string, label: string, view = "head", side = "orta"): LocaliseRegion => ({ code, label, view, side });

/** The centre of a booth code's area on a face (display coordinates), from a dense grid over the drawing. */
function centre(f: Face, code: string, child = false): [number, number] | null {
  const A = atlas(child);
  let sx = 0;
  let sy = 0;
  let n = 0;
  for (let y = -50; y < 1100; y += 1.5)
    for (let x = 0; x < 600; x += 1.5) {
      if (!A.inSil(f, x, y)) continue;
      if (boothOf(A.leafAt(f, x, y).code) !== code) continue;
      sx += x;
      sy += y;
      n++;
    }
  return n ? [sx / n, sy / n] : null;
}

describe("the drawing", () => {
  it("draws exactly the overlay's regions (the whole-part ones are keys; finer parts roll up)", () => {
    expect(overlayCodes.size).toBeGreaterThan(80);
    const drawn = new Set(FACES.flatMap((f) => atlas(false).leaves[f].map((l) => boothOf(l.code))));
    expect([...overlayCodes].filter((c) => !drawn.has(c) && !LOOSE.has(c))).toEqual(["bel_orta"]);
    expect([...drawn].filter((c) => !overlayCodes.has(c))).toEqual([]);
    const child = new Set(FACES.flatMap((f) => atlas(true).leaves[f].map((l) => boothOf(l.code))));
    expect(child).toEqual(drawn);
  });

  it("rolls the finer hand codes up as the prototype's table (decision 135), the review fixes included", () => {
    expect(boothOf("el_tenar_sag")).toBe("basparmak_sag");
    expect(boothOf("el_hipotenar_sol")).toBe("el_avuc_sol");
    for (const n of [2, 3, 4, 5]) expect(boothOf(`el_parmak${n}_sag`)).toBe("parmaklar_sag");
    expect(boothOf("bas_ense_sag")).toBe("bas_ense");
    expect(boothOf("boyun_arka_sol")).toBe("boyun_arka");
    expect(boothOf("taban_dis_sag")).toBe("taban_sag"); // the sole's outer edge is the sole
    expect(boothOf("asil_sol")).toBe("topuk_sol");
    expect(Object.keys(ROLLUP).length).toBeGreaterThan(15);
  });

  it("draws the neck's two sides (review fix); the middle of the low back is a key beside the drawing", () => {
    expect(centre("front", "boyun_yan_sag")).not.toBeNull();
    expect(centre("front", "boyun_yan_sol")).not.toBeNull();
    expect(centre("back", "bel_orta")).toBeNull();
    const o = new MapOffer([R("bel_orta", "Belin ortası", "back"), R("bel_sag", "Belin sağı", "back", "sag"), R("bel_sol", "Belin solu", "back", "sol")]);
    expect(o.loose().map((r) => r.code)).toEqual(["bel_orta"]);
  });

  it("puts the patient's right on the viewer's left from the front and on the right from the back, in every view", () => {
    const left = (f: Face, a: string, b: string) => centre(f, a)![0] < centre(f, b)![0];
    for (const child of [false, true]) {
      const c = (f: Face, a: string) => centre(f, a, child)![0];
      expect(c("front", "bas_sakak_sag")).toBeLessThan(c("front", "bas_sakak_sol"));
      expect(c("front", "gogus_sag")).toBeLessThan(c("front", "gogus_sol"));
      expect(c("front", "karin_alt_sag")).toBeLessThan(c("front", "karin_alt_sol"));
      expect(c("front", "kol_ust_sag")).toBeLessThan(c("front", "kol_ust_sol"));
      expect(c("front", "diz_sag")).toBeLessThan(c("front", "diz_sol"));
      expect(c("back", "sirt_sag")).toBeGreaterThan(c("back", "sirt_sol"));
      expect(c("back", "bas_yan_sag")).toBeGreaterThan(c("back", "bas_yan_sol"));
      expect(c("back", "kalca_sag")).toBeGreaterThan(c("back", "kalca_sol"));
    }
    // the hand: palm view as the figure from the front, back view as from the back; the thumb on the outer side
    expect(left("hpalm", "el_avuc_sag", "el_avuc_sol")).toBe(true);
    expect(left("hback", "el_ustu_sol", "el_ustu_sag")).toBe(true);
    expect(centre("hpalm", "basparmak_sag")![0]).toBeGreaterThan(centre("hpalm", "parmaklar_sag")![0] - 60);
    // the foot from above: the right foot on the viewer's left, its big toe toward the middle; the sole from below
    expect(left("ftop", "ayak_ustu_sag", "ayak_ustu_sol")).toBe(true);
    expect(left("fsole", "taban_sol", "taban_sag")).toBe(true);
  });

  it("draws the flank and the outer hip on the FRONT face too (owner, C-MED 2026-12-26): same codes, patient's right on the viewer's left", () => {
    const pain = siteRollup("pain_sites")!;
    for (const child of [false, true]) {
      const A = atlas(child);
      for (const [leaf, code] of [["yan_sag", "sag_yan"], ["yan_sol", "sol_yan"], ["kalca_sag", "sag_kalca"], ["kalca_sol", "sol_kalca"]] as const) {
        const at = centre("front", leaf, child);
        expect(at, `front ${leaf} (child ${child})`).not.toBeNull();
        // a front tap there records that leaf on the front face, which rolls up to the card's code
        const hit = A.leafAt("front", at![0], at![1]);
        expect(hit.code).toBe(leaf);
        expect(pain(hit.code)).toBe(code);
        expect(centre("back", leaf, child), `back ${leaf} stays`).not.toBeNull();
      }
      const c = (a: string) => centre("front", a, child)![0];
      expect(c("yan_sag")).toBeLessThan(c("yan_sol"));
      expect(c("kalca_sag")).toBeLessThan(c("kalca_sol"));
      // the strip lies along the outline, outside the abdomen's own right column
      expect(c("yan_sag")).toBeLessThan(c("karin_yan_sag"));
      expect(c("kalca_sag")).toBeLessThan(c("kasik_sag"));
    }
  });

  it("frames every view of every face (a box to fit the camera on)", () => {
    const A = atlas(false);
    for (const f of FACES) {
      const views: ViewKey[] = f === "front" || f === "back" ? ["whole", "head", "chest", "abd", "arm_sag", "arm_sol", "leg_sag", "leg_sol"] : /^f/.test(f) ? ["foot_sag", "foot_sol"] : ["hand_sag", "hand_sol"];
      for (const K of views) expect(A.box[f][K], `${f} ${K}`).toBeTruthy();
    }
    expect(inView("abd", "bel_sag", "bel_g")).toBe("bel_sag");
  });
});

describe("what a question offers", () => {
  it("a hand question: each part of the hand records as its booth code, with the signed broader name until the finer one is signed", () => {
    const o = new MapOffer([R("parmaklar_sag", "Sağ elin parmakları", "hand", "sag"), R("basparmak_sag", "Sağ başparmak", "hand", "sag"), R("el_avuc_sag", "Sağ avuç içi", "hand", "sag")]);
    expect(o.region("el_parmak3_sag")).toBe("parmaklar_sag");
    expect(o.region("el_tenar_sag")).toBe("basparmak_sag");
    expect(o.label(o.region("el_parmak2_sag")!)).toBe("Sağ elin parmakları");
    expect(o.region("el_bilegi_sag")).toBeNull(); // drawn, not offered: inert
    const signed = new MapOffer([R("parmaklar_sag", "Sağ elin parmakları", "hand", "sag")], [{ code: "el_parmak2_sag", label: "İşaret parmağı" }]);
    expect(signed.region("el_parmak2_sag")).toBe("el_parmak2_sag");
    expect(signed.label("el_parmak2_sag")).toBe("İşaret parmağı");
    expect(signed.region("el_parmak3_sag")).toBe("parmaklar_sag");
    expect(signed.booth(["el_parmak2_sag", "parmaklar_sag"])).toEqual(["parmaklar_sag"]);
    expect(signed.displayOf("parmaklar_sag")).toContain("el_parmak2_sag");
  });

  it("the whole figure zooms into a part with offered regions, picks a summary at once, else is inert", () => {
    const o = new MapOffer([R("bas_tum", "Bütün baş"), R("boyun_on", "Boynun önü", "front"), R("el_sag", "Sağ el", "arm", "sag"), R("kol_ust_sag", "Sağ üst kol", "arm", "sag")]);
    expect(o.part("bas")).toEqual({ zoom: "head" });
    expect(o.region("bas_alin")).toBe("bas_tum"); // a part of the head falls back to the whole head
    expect(o.region("boyun_on")).toBe("boyun_on");
    expect(o.part("el_sag")).toEqual({ pick: "el_sag" });
    expect(o.part("kol_sag")).toEqual({ zoom: "arm_sag" });
    expect(o.part("kol_sol")).toBeNull();
    expect(o.loose().map((r) => r.code)).toEqual(["bas_tum"]);
  });

  it("an arm question: the wrist in the hand view, the rest of the hand as the whole hand", () => {
    const o = new MapOffer([R("el_bilegi_sag", "Sağ el bileği", "arm", "sag"), R("el_sag", "Sağ el", "arm", "sag")]);
    expect(o.part("el_sag")).toEqual({ zoom: "hand_sag" });
    expect(o.region("el_bilegi_sag")).toBe("el_bilegi_sag");
    expect(o.region("el_parmak4_sag")).toBe("el_sag");
  });
});

describe("BodyMap", () => {
  it("shows the signed words: no choice yet, the map's name, the keys for a whole part", () => {
    const onSet = vi.fn();
    const regions = [R("bas_sakak_sag", "Sağ şakak", "head", "sag"), R("bas_alin", "Alın"), R("bas_tum", "Bütün baş")];
    const { rerender } = render(<BodyMap regions={regions} view="head" picked={[]} ui={UI} onSet={onSet} />);
    expect(screen.getByText("Henüz bir yer seçmediniz.")).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "Vücut resmi" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("checkbox", { name: "Bütün baş" }));
    expect(onSet).toHaveBeenLastCalledWith(["bas_tum"]);
    rerender(<BodyMap regions={regions} view="head" picked={["bas_tum", "bas_sakak_sag"]} ui={UI} onSet={onSet} />);
    // every pick is a chip; its × (a pressed toggle with the region's name) removes it, and the removal is said
    const x = screen.getByRole("button", { name: "Sağ şakak", pressed: true });
    fireEvent.click(x);
    expect(onSet).toHaveBeenLastCalledWith(["bas_tum"]);
    expect(screen.getAllByText("Sağ şakak kaldırıldı").length).toBeGreaterThan(0);
  });

  it("is never mirrored on a right-to-left page", () => {
    const { container } = render(
      <div dir="rtl">
        <BodyMap regions={[R("bas_alin", "Alın")]} view="head" picked={[]} ui={UI} onSet={() => undefined} />
      </div>,
    );
    expect(container.querySelector(".sg-bm")).toHaveAttribute("dir", "ltr");
  });

  it("Kramer mode: a pick fills its zone and every zone above it", () => {
    const onSet = vi.fn();
    const regions = [{ ...R("bas_tum", "Bütün baş", "head"), zone: 1 }, { ...R("karin_tum", "Bütün karın", "front"), zone: 3 }, { ...R("gogus_orta", "Göğsün ortası", "front"), zone: 2 }];
    render(<BodyMap regions={regions} view="front" picked={[]} ui={UI} onSet={onSet} />);
    fireEvent.click(screen.getByRole("checkbox", { name: "Bütün karın" }));
    expect(onSet).toHaveBeenLastCalledWith(["bas_tum", "karin_tum", "gogus_orta"]);
  });
});
