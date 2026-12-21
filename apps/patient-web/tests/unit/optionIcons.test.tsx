import { existsSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { render, screen } from "@testing-library/react";
import { act, fireEvent } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { I18nProvider } from "@/i18n/context";
import { Options } from "@/stage/Dock";
import { ICON_ANIMATION_MS, OPTION_ICON_FILES, iconSrc, optionAnimation, optionIcon } from "@/stage/optionIcons";

const PUBLIC = join(__dirname, "../../public");

describe("option icons (bundled object pictures, mapped by signed code)", () => {
  it("every icon the map names is bundled, small, with the licence beside it", () => {
    for (const name of OPTION_ICON_FILES) {
      const file = join(PUBLIC, iconSrc(name));
      expect(existsSync(file), name).toBe(true);
      expect(statSync(file).size, name).toBeLessThan(12_000);
    }
    expect(readFileSync(join(PUBLIC, "stage/icons/LICENSE.txt"), "utf8")).toMatch(/MIT License/);
  });

  it("the realistic renders replace the faces and the shared toilet: diarrhoea and constipation are told apart", () => {
    expect(optionIcon("penicillin")).toBe("capsules");
    expect(optionIcon("ishal")).toBe("toilet-roll");
    expect(optionIcon("constipation")).toBe("prunes");
    expect(optionIcon("diarrhoea")).not.toBe(optionIcon("constipation"));
    expect(optionIcon("latex")).toBe("gloves");
    const notes = readFileSync(join(PUBLIC, "stage/icons/RENDERS.txt"), "utf8");
    for (const name of ["tablets", "capsules", "sick-bag", "toilet-roll", "prunes", "gloves"]) expect(notes, name).toContain(`${name}.webp`);
  });

  it("only honest pictures: body sites, amounts, times and conditions with no fair object keep the bead", () => {
    expect(optionIcon("hap")).toBe("tablets");
    expect(optionIcon("yanici")).toBe("fire");
    expect(optionIcon("nausea")).toBe("sick-bag");
    for (const code of ["bas", "gogus", "sag_kol", "back", "az", "cok", "gun", "surekli", "diabetes", "hypertension", "kunt", "batici", "stabbing", "a_rh_pozitif", "zz"]) expect(optionIcon(code), code).toBeNull();
  });

  it("a set with pictures: the picture is decorative (the label is the name); the others get the bead, never a flat glyph; selection keeps the mark", () => {
    render(
      <I18nProvider lang="tr">
        <Options label="İlaç" picked={["hap"]} options={[{ code: "hap", label: "Hap" }, { code: "spiral", label: "Spiral" }, { code: "diger", label: "Diğer" }, { code: "yok", label: "Yok" }]} onPick={() => undefined} />
      </I18nProvider>,
    );
    const pill = screen.getByRole("button", { name: "Hap" });
    expect(pill.querySelector("img")).toHaveAttribute("alt", "");
    expect(pill).toHaveAttribute("aria-pressed", "true");
    expect(pill.querySelector('[data-mark="onvizit"]')).not.toBeNull();
    expect(screen.getByRole("button", { name: "Spiral" }).querySelector("svg.sg-gl")).toHaveAttribute("data-glyph", "dot");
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
          <Options label="Alkol" picked={[]} animate={animate} options={[{ code: "her_gun", label: "Her gün" }, { code: "nausea", label: "Bulantı" }]} onPick={(o) => onPick(o.code)} />
        </I18nProvider>,
      );

    it("only the approved two: the glasses clink and pour; nothing else moves", () => {
      expect(optionAnimation("ara_sira")).toBe("clink");
      for (const c of ["haftada_birkac", "her_gun"]) expect(optionAnimation(c)).toBe("pour");
      // `alcohol` is the contact allergen (rubbing alcohol): no drink, no glass, no toast
      expect(optionAnimation("alcohol")).toBeNull();
      expect(optionIcon("alcohol")).toBeNull();
      expect(optionAnimation("nausea")).toBeNull();
      expect(Math.max(...Object.values(ICON_ANIMATION_MS))).toBeLessThanOrEqual(400);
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
        expect(glass.querySelector("img")).toHaveAttribute("data-anim", "pour");
        expect(picked).not.toHaveBeenCalled();
        act(() => void vi.advanceTimersByTime(ICON_ANIMATION_MS.pour));
        expect(picked).toHaveBeenCalledTimes(1);
        // a tile with no movement answers at once
        fireEvent.click(screen.getByRole("button", { name: "Bulantı" }));
        expect(picked).toHaveBeenLastCalledWith("nausea");
      } finally {
        vi.useRealTimers();
      }
    });
  });
});
