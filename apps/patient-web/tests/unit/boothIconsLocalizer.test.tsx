import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { I18nProvider } from "@/i18n/context";
import { Presentation } from "@/lib/presentation";
import { Question } from "@/lib/schemas";
import { BodyMap } from "@/stage/BodyMap";
import { Options } from "@/stage/Dock";
import { FACES, atlas } from "@/stage/bodymap/atlas";
import { MapOffer } from "@/stage/bodymap/offer";
import { isBodySiteItem, siteRollup } from "@/stage/bodymap/sites";

/**
 * v1.0.0: the answer tiles' object pictures show on the booth (with their tap movement on by default), and a pack's
 * body-place question (`pain_sites`, `skin_sites`) opens the body map with the pack's own codes and labels.
 */
const pack = readFileSync(resolve(__dirname, "../../../../content/packs/common.yaml"), "utf8");
const derm = readFileSync(resolve(__dirname, "../../../../content/packs/dermatoloji.yaml"), "utf8");

/** The `options` of one pack item: [code, label]. */
function optionsOf(yaml: string, item: string): [string, string][] {
  const start = yaml.indexOf(`  - id: ${item}\n`);
  expect(start, item).toBeGreaterThan(-1);
  const rest = yaml.slice(start + 1);
  const end = rest.search(/\n {2}- id: /);
  const block = end < 0 ? rest : rest.slice(0, end);
  return [...block.matchAll(/- \{code: ([a-z_0-9]+), text_tr: "([^"]+)"/g)].map((m) => [m[1]!, m[2]!]);
}

const UI = { picked: "{region} seçildi", unpicked: "{region} kaldırıldı", none_yet: "Henüz bir yer seçmediniz.", front: "Ön", back: "Arka", whole_figure: "Bütün vücut resmi", view_head: "Baş ve yüz", view_abdomen: "Karın", view_arm: "Kol", view_leg: "Bacak", view_hand: "El", view_foot: "Ayak", your_right: "Sağınız", your_left: "Solunuz", map_label: "Vücut resmi" };

describe("option icons on the booth", () => {
  it("a pollen tile shows its picture (the allergen code), with the tap movement on by default", () => {
    render(
      <I18nProvider lang="tr">
        <Options label="Alerji" picked={[]} options={[{ code: "pollen", label: "Polen" }, { code: "house_dust", label: "Ev tozu" }, { code: "diger", label: "Diğer" }]} animate onPick={() => undefined} />
      </I18nProvider>,
    );
    const img = screen.getByRole("button", { name: "Polen" }).querySelector("img.sg-gl--obj, img.sg-still");
    expect(img).toHaveAttribute("src", "/stage/icons/blossom.webp");
    expect(screen.getByRole("button", { name: "Ev tozu" }).querySelector("img")).toHaveAttribute("src", "/stage/icons/duster.webp");
    expect(screen.getByRole("group", { name: "Alerji" })).toHaveAttribute("data-motion", "");
  });

  it("the drinking question's tiles show the glasses (the pack's codes)", () => {
    const codes = ["hic", "ara_sira", "haftada_birkac", "her_gun"];
    for (const c of codes) expect(pack).toMatch(new RegExp(`\\{code: ${c},`));
    render(
      <I18nProvider lang="tr">
        <Options label="Alkol" picked={[]} item="alcohol_use" options={codes.map((c) => ({ code: c, label: c }))} onPick={() => undefined} />
      </I18nProvider>,
    );
    expect(codes.map((c) => screen.getByRole("button", { name: c }).querySelector("img")?.getAttribute("src"))).toEqual(["/stage/icons/glass-empty.webp", "/stage/icons/glass-1.webp", "/stage/icons/glass-3.webp", "/stage/icons/glass-7.webp"]);
  });

  it("the stage's presentation turns the pictures and their movement on unless the server says otherwise", () => {
    const p = Presentation.parse({});
    expect(p.options.icons).toBe(true);
    expect(p.stage.icon_animations).toBe(true);
    expect(Presentation.parse({ stage: { icon_animations: false } }).stage.icon_animations).toBe(false);
  });
});

describe("pain_sites opens the body map", () => {
  const pain = optionsOf(pack, "pain_sites");
  const roll = siteRollup("pain_sites")!;

  it("knows the body-place questions and keeps the server's map words on the question", () => {
    expect(isBodySiteItem("pain_sites")).toBe(true);
    expect(isBodySiteItem("skin_sites")).toBe(true);
    expect(isBodySiteItem("onset_unit")).toBe(false);
    expect(Question.shape.body_map.parse({ ui: UI })?.ui.map_label).toBe("Vücut resmi");
    expect(Question.shape.body_map.parse("bad")).toBeUndefined();
  });

  it("a tapped place records as the pack's own option code", () => {
    expect(roll("bas_alin")).toBe("bas");
    expect(roll("goz_sag")).toBe("bas");
    expect(roll("boyun_yan_sol")).toBe("boyun");
    expect(roll("kol_ust_sag")).toBe("sag_kol");
    expect(roll("dirsek_sol")).toBe("sol_kol");
    expect(roll("el_parmak3_sol")).toBe("sol_el");
    expect(roll("karin_alt_sag")).toBe("alt_karin");
    expect(roll("karin_ust_sol")).toBe("karin");
    expect(roll("omuz_sol")).toBe("sol_omuz");
    expect(roll("uyluk_sag")).toBe("sag_bacak");
    expect(roll("topuk_sol")).toBe("sol_ayak");
    expect(roll("yan_sag")).toBe("sag_yan");
    expect(roll("kasik_sol")).toBe("kasik_sol");
  });

  it("every place option of the pack is on the drawing; the rest are keys beside it", () => {
    const regions = pain.map(([code, label]) => ({ code, label }));
    const offer = new MapOffer(regions, [], false, roll);
    const reached = new Set(FACES.flatMap((f) => atlas(false).leaves[f].map((l) => offer.region(l.code)).filter(Boolean)));
    const codes = pain.map(([c]) => c);
    expect(codes.length).toBeGreaterThan(20);
    expect(codes.filter((c) => !reached.has(c))).toEqual(["bogaz", "tum_vucut", "ameliyat_yeri", "diger"]);
    expect(offer.loose().map((r) => r.code)).toEqual(["bogaz", "tum_vucut", "ameliyat_yeri", "diger"]);
    // a part that is one option is picked at once; a part of several zooms
    expect(offer.part("el_sag")).toEqual({ pick: "sag_el" });
    expect(offer.part("bacak_sol")).toEqual({ zoom: "leg_sol" });
  });

  it("skin_sites: every place option is on the drawing too", () => {
    const skin = optionsOf(derm, "skin_sites");
    const offer = new MapOffer(skin.map(([code, label]) => ({ code, label })), [], false, siteRollup("skin_sites"));
    const reached = new Set(FACES.flatMap((f) => atlas(false).leaves[f].map((l) => offer.region(l.code)).filter(Boolean)));
    expect(skin.map(([c]) => c).filter((c) => !reached.has(c))).toEqual(["tum_vucut", "diger"]);
  });

  it("renders the map for pain_sites, its non-place options as keys", () => {
    const onSet = vi.fn();
    const regions = pain.map(([code, label]) => ({ code, label, view: "front", side: "" }));
    render(<BodyMap regions={regions} view="front" picked={[]} ui={UI} item="pain_sites" onSet={onSet} />);
    expect(screen.getByRole("img", { name: "Vücut resmi" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("checkbox", { name: "Tüm vücut" }));
    expect(onSet).toHaveBeenLastCalledWith(["tum_vucut"]);
  });
});
