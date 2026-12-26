import { readFileSync, readdirSync, statSync } from "node:fs";
import { join, resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { focusView } from "@/stage/BodyMap";
import { spotCodes, spotHeading, spotOffer, spotWordsReady } from "@/stage/SpotStep";

const R = (code: string, label: string) => ({ code, label, view: "front", side: "" });
const PAIN = ["bas", "boyun", "gogus", "sirt", "bel", "karin", "alt_karin", "sag_yan", "sol_yan", "kasik_sag", "sag_kalca", "sol_kalca", "sag_kol", "sag_diz", "tum_vucut", "ameliyat_yeri", "diger", "bogaz"];
const regions = PAIN.map((c) => R(c, c));

describe("the spot step (owner decision 2026-12-26, C-MED's conditions)", () => {
  const offer = spotOffer("pain_sites", regions, false);

  it("never opens for the whole body, the surgery site, other, the throat or the chest; keeps the picked order", () => {
    expect(spotCodes("pain_sites", ["tum_vucut", "sag_kalca", "gogus", "ameliyat_yeri", "bel", "diger", "bogaz", "sag_yan"], offer)).toEqual(["sag_kalca", "bel", "sag_yan"]);
    expect(spotCodes("pain_sites", ["karin_yaygin", "her_yer", "cinsel_bolge", "genital"], offer)).toEqual([]);
  });

  it("opens the flank and the outer hip on the FRONT face, the low back and the back on the back", () => {
    expect(focusView(offer, "sag_yan")).toMatchObject({ face: "front", view: "abd" });
    expect(focusView(offer, "sol_kalca")).toMatchObject({ face: "front" });
    expect(focusView(offer, "bel")).toMatchObject({ face: "back", view: "abd" });
    expect(focusView(offer, "sirt")).toMatchObject({ face: "back" });
    expect(focusView(offer, "sag_diz")).toMatchObject({ face: "front", view: "leg", side: "sag" });
  });

  it("shows only with every signed word; the heading is the card's name in the signed line", () => {
    const ui = { heading: "{region} · …", skip: "Bilmiyorum / Atla", outside: "?", outside_yes: "Evet", outside_no: "Hayır" };
    expect(spotWordsReady(ui)).toBe(true);
    expect(spotWordsReady({ ...ui, outside: " " })).toBe(false);
    expect(spotWordsReady(undefined)).toBe(false);
    expect(spotHeading(ui, "Sağ yan (böğür)")).toBe("Sağ yan (böğür) · …");
  });

  it("no red flag, routing or summary rule reads the point (code stays the only input)", () => {
    const root = resolve(__dirname, "../../../../packages/protocols/src");
    const files: string[] = [];
    const walk = (d: string) => {
      for (const n of readdirSync(d)) {
        const p = join(d, n);
        if (statSync(p).isDirectory()) walk(p);
        else if (/\.(py|ya?ml|json)$/.test(n)) files.push(p);
      }
    };
    walk(root);
    expect(files.length).toBeGreaterThan(10);
    const readers = files.filter((f) => /["'.\[]spots?["'\]]?\b|\bspots?\s*[:=]/.test(readFileSync(f, "utf8")));
    expect(readers).toEqual([]);
  });
});
