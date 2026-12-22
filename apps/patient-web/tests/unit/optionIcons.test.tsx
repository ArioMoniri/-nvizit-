import { existsSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { render, screen } from "@testing-library/react";
import { act, fireEvent } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { I18nProvider } from "@/i18n/context";
import { Options } from "@/stage/Dock";
import { MOTIONS, motionFor } from "@/stage/iconMotion";
import { LAYERED } from "@/stage/itemMotion";
import { OPTION_ICON_FILES, iconSrc, optionIcon } from "@/stage/optionIcons";

const PUBLIC = join(__dirname, "../../public");

describe("option icons (bundled object pictures, mapped by signed code)", () => {
  it("every icon the map names is bundled, small, and listed with how it was made", () => {
    const notes = readFileSync(join(PUBLIC, "stage/icons/RENDERS.txt"), "utf8");
    for (const name of OPTION_ICON_FILES) {
      const file = join(PUBLIC, iconSrc(name));
      expect(existsSync(file), name).toBe(true);
      expect(statSync(file).size, name).toBeLessThan(16_000);
      expect(notes, name).toContain(`${name}.webp`);
    }
    // no third-party picture is left (the Fluent fallback and its licence are gone)
    expect(existsSync(join(PUBLIC, "stage/icons/LICENSE.txt"))).toBe(false);
    expect(OPTION_ICON_FILES.length).toBeGreaterThanOrEqual(75);
  });

  it("pairs are one object in two states, told apart at a glance (icon-concepts-verified.md)", () => {
    expect([optionIcon("nausea"), optionIcon("kusma")]).toEqual(["sick-bag", "sick-bag-open"]);
    expect([optionIcon("ishal"), optionIcon("constipation")]).toEqual(["toilet-roll", "toilet-roll-lock"]);
    expect([optionIcon("standing"), optionIcon("walking"), optionIcon("sitting"), optionIcon("yatinca_artar")]).toEqual(["stand-marks", "sneakers", "chair", "bed"]);
    expect([optionIcon("insulin"), optionIcon("diger_igne")]).toEqual(["insulin-pen", "syringe"]);
    expect([optionIcon("penicillin"), optionIcon("painkillers"), optionIcon("drug")]).toEqual(["capsules", "tablets", "medicine"]);
    expect([optionIcon("bee_venom"), optionIcon("insect_sting")]).toEqual(["bee", "mosquito"]);
    expect([optionIcon("kadin"), optionIcon("erkek")]).toEqual(["sign-woman", "sign-man"]);
  });

  it("series hold only in their question: drinking days in glasses, smoking by its smoke; `hic` means something else in ortopedi", () => {
    expect(["hic", "ara_sira", "haftada_birkac", "her_gun"].map((c) => optionIcon(c, "alcohol_use"))).toEqual(["glass-empty", "glass-1", "glass-3", "glass-7"]);
    expect(["current", "former", "never"].map((c) => optionIcon(c, "smoking"))).toEqual(["cig-lit", "cig-out", "ashtray"]);
    expect(optionIcon("hic", "bearing_weight")).toBeNull();
    expect(optionIcon("never")).toBeNull();
  });

  it("allergen-list codes find their icons (allergens_tr.yaml)", () => {
    const lexicon = readFileSync(join(__dirname, "../../../../content/lexicon/allergens_tr.yaml"), "utf8");
    for (const [code, icon] of [["bee_venom", "bee"], ["insect_sting", "mosquito"], ["house_dust", "duster"], ["laundry_detergent", "detergent"], ["fabric_softener", "softener"], ["animal_dander", "pet-bowl"], ["alcohol", "rubbing-alcohol"], ["smoke", "cig-lit"], ["penicillin", "capsules"]] as const) {
      expect(lexicon, code).toContain(`code: ${code},`);
      expect(optionIcon(code), code).toBe(icon);
    }
  });

  it("only honest pictures: body sites, amounts, times and pain qualities with no fair object keep the bead", () => {
    expect(optionIcon("hap")).toBe("tablets");
    expect(optionIcon("yanici")).toBe("match");
    for (const code of ["bas", "gogus", "sag_kol", "back", "az", "cok", "gun", "surekli", "kunt", "batici", "stabbing", "a_rh_pozitif", "zz", "tree_nuts", "hazelnut"]) expect(optionIcon(code), code).toBeNull();
  });

  it("a set with pictures: the picture is decorative (the label is the name); the others get the bead, never a flat glyph; selection keeps the mark", () => {
    render(
      <I18nProvider lang="tr">
        <Options label="İlaç" picked={["hap"]} options={[{ code: "hap", label: "Hap" }, { code: "duzensiz", label: "Düzensiz" }, { code: "diger", label: "Diğer" }, { code: "yok", label: "Yok" }]} onPick={() => undefined} />
      </I18nProvider>,
    );
    const pill = screen.getByRole("button", { name: "Hap" });
    expect(pill.querySelector("img")).toHaveAttribute("alt", "");
    expect(pill).toHaveAttribute("aria-pressed", "true");
    expect(pill.querySelector('[data-mark="onvizit"]')).not.toBeNull();
    expect(screen.getByRole("button", { name: "Düzensiz" }).querySelector("svg.sg-gl")).toHaveAttribute("data-glyph", "dot");
    expect(screen.getByRole("button", { name: "Yok" }).querySelector("svg.sg-gl")).toHaveAttribute("data-glyph", "none");
  });

  it("a tile is one button: the square holds the picture and the check, the name (and an optional quiet line) sits below", () => {
    render(
      <I18nProvider lang="tr">
        <Options label="Belirtiler" picked={["nausea"]} options={[{ code: "nausea", label: "Bulantı", note: "Mide bulantısı" }, { code: "vomiting", label: "Kusma" }]} onPick={() => undefined} />
      </I18nProvider>,
    );
    const tile = screen.getByRole("button", { name: "Bulantı Mide bulantısı" });
    const well = tile.querySelector(".sg-well")!;
    expect(well.querySelector("img.sg-gl--obj")).toHaveAttribute("alt", "");
    expect(well.querySelector('[data-mark="onvizit"]')).not.toBeNull();
    expect(tile.querySelector(".sg-lb")).toHaveTextContent("Bulantı");
    expect(tile.querySelector(".sg-lb .sg-sub")).toHaveTextContent("Mide bulantısı");
    expect(well.compareDocumentPosition(tile.querySelector(".sg-lb")!) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(screen.getByRole("button", { name: "Kusma" }).querySelector(".sg-sub")).toBeNull();
  });

  it("a set with no picture keeps its glyphs as before", () => {
    render(
      <I18nProvider lang="tr">
        <Options label="Süre" picked={[]} options={[{ code: "hours", label: "Saatler" }, { code: "days", label: "Günler" }]} onPick={() => undefined} />
      </I18nProvider>,
    );
    expect(screen.getByRole("button", { name: "Saatler" }).querySelector("svg.sg-gl")).toHaveAttribute("data-glyph", "time");
  });

  describe("tap movements (stage.icon_animations)", () => {
    const set = (animate: boolean, onPick: (code: string) => void) =>
      render(
        <I18nProvider lang="tr">
          <Options label="Alkol" item="alcohol_use" picked={[]} animate={animate} options={[{ code: "her_gun", label: "Her gün" }, { code: "nausea", label: "Bulantı" }]} onPick={(o) => onPick(o.code)} />
        </I18nProvider>,
      );

    it("every picture moves; the glasses clink and pour; the unwell symptoms only move gently", () => {
      expect(motionFor("ara_sira", "glass-1")).toBe("pour");
      expect(motionFor("haftada_birkac", "glass-3")).toBe("clink");
      expect(motionFor("her_gun", "glass-7")).toBe("clink");
      expect(motionFor("ishal", "toilet-roll")).toBe("roll");
      expect(motionFor("nausea", "sick-bag")).toBe("puff");
      // a picture with no movement of its own settles softly; every picture the map names has one
      expect(motionFor("zz", "no-such-picture")).toBe("settle");
      for (const name of OPTION_ICON_FILES) expect(MOTIONS[motionFor("zz", name)], name).toBeDefined();
      // nothing shakes, spins or bounces hard on being unwell
      for (const icon of ["sick-bag", "sick-bag-open", "toilet-roll", "toilet-roll-lock", "top", "droplets", "ice-bag", "thermometer", "heart", "lungs", "battery", "germs"])
        expect(["settle", "puff", "roll", "drop", "pulse", "breathe", "tilt"], icon).toContain(motionFor("zz", icon));
      for (const [name, m] of Object.entries(MOTIONS)) {
        expect(m.ms, name).toBeLessThanOrEqual(400);
        // transform only (compositor): no filter, mask, opacity jank or layout property in any frame
        for (const f of m.frames(1)) expect(Object.keys(f).sort(), name).toEqual(["offset", "transform"]);
      }
    });

    it("off (the default): the answer goes at once and the picture keeps still", () => {
      const picked = vi.fn();
      set(false, picked);
      fireEvent.click(screen.getByRole("button", { name: "Her gün" }));
      expect(picked).toHaveBeenCalledWith("her_gun");
      expect(screen.getByRole("button", { name: "Her gün" }).querySelector("img[data-anim]")).toBeNull();
    });

    it("on, but the device asks for reduced motion: the answer goes at once, nothing moves", () => {
      const mm = vi.spyOn(window, "matchMedia").mockImplementation(
        (query: string) => ({ matches: query.includes("reduce"), media: query, onchange: null, addEventListener: () => undefined, removeEventListener: () => undefined, addListener: () => undefined, removeListener: () => undefined, dispatchEvent: () => false }) as MediaQueryList,
      );
      try {
        const picked = vi.fn();
        set(true, picked);
        fireEvent.click(screen.getByRole("button", { name: "Her gün" }));
        expect(picked).toHaveBeenCalledWith("her_gun");
        expect(screen.getByRole("button", { name: "Her gün" }).querySelector("img[data-anim]")).toBeNull();
      } finally {
        mm.mockRestore();
      }
    });

    it("on: the picture moves, and the answer follows when the movement is over (a second tap is the same tap)", () => {
      vi.useFakeTimers();
      try {
        const picked = vi.fn();
        set(true, picked);
        const glass = screen.getByRole("button", { name: "Her gün" });
        fireEvent.click(glass);
        fireEvent.click(glass);
        expect(glass.querySelector("img")).toHaveAttribute("data-anim", "clink");
        expect(picked).not.toHaveBeenCalled();
        act(() => void vi.advanceTimersByTime(MOTIONS.clink.ms));
        expect(picked).toHaveBeenCalledTimes(1);
        // every picture moves: the sick bag puffs, then its answer goes
        fireEvent.click(screen.getByRole("button", { name: "Bulantı" }));
        expect(screen.getByRole("button", { name: "Bulantı" }).querySelector("img")).toHaveAttribute("data-anim", "puff");
        act(() => void vi.advanceTimersByTime(MOTIONS.puff.ms));
        expect(picked).toHaveBeenLastCalledWith("nausea");
      } finally {
        vi.useRealTimers();
      }
    });
  });

  describe("prototype A: item-level movements from layers (itemMotion.ts, GSAP)", () => {
    const set = (animate: boolean) =>
      render(
        <I18nProvider lang="tr">
          <Options label="Alkol" item="alcohol_use" picked={[]} animate={animate} options={[{ code: "ara_sira", label: "Ara sıra" }, { code: "ishal", label: "İshal" }, { code: "her_gun", label: "Her gün" }]} onPick={() => undefined} />
        </I18nProvider>,
      );

    it("off: the plain picture; on: the glass and the roll as layers, all decorative; others stay one picture", () => {
      const { unmount } = set(false);
      expect(screen.getByRole("button", { name: "Ara sıra" }).querySelector("img.sg-gl--obj")).toHaveAttribute("data-icon", "glass-1");
      expect(document.querySelector(".sg-layers")).toBeNull();
      unmount();
      set(true);
      const glass = screen.getByRole("button", { name: "Ara sıra" }).querySelector(".sg-layers")!;
      expect([...glass.querySelectorAll("img")].map((i) => i.dataset.part)).toEqual(["glass", "wine"]);
      expect(glass.querySelector('[data-part="stream"]')).not.toBeNull();
      for (const img of document.querySelectorAll(".sg-layers img")) expect(img).toHaveAttribute("alt", "");
      expect([...screen.getByRole("button", { name: "İshal" }).querySelectorAll(".sg-layers img")].map((i) => (i as HTMLElement).dataset.part)).toEqual(["sheet", "roll"]);
      expect(screen.getByRole("button", { name: "Her gün" }).querySelector("img.sg-gl--obj")).toHaveAttribute("data-icon", "glass-7");
    });

    it("on: a tap plays the item movement on the layers, then the answer goes", () => {
      vi.useFakeTimers();
      try {
        const picked = vi.fn();
        render(
          <I18nProvider lang="tr">
            <Options label="Alkol" item="alcohol_use" picked={[]} animate options={[{ code: "ara_sira", label: "Ara sıra" }]} onPick={(o) => picked(o.code)} />
          </I18nProvider>,
        );
        fireEvent.click(screen.getByRole("button", { name: "Ara sıra" }));
        expect(document.querySelector(".sg-layers")).toHaveAttribute("data-anim", "glass-1");
        expect(picked).not.toHaveBeenCalled();
        act(() => void vi.advanceTimersByTime(LAYERED["glass-1"]!.ms));
        expect(picked).toHaveBeenCalledWith("ara_sira");
      } finally {
        vi.useRealTimers();
      }
    });
  });
});
