import { existsSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { I18nProvider } from "@/i18n/context";
import { Options } from "@/stage/Dock";
import { OPTION_ICON_FILES, iconSrc, optionIcon } from "@/stage/optionIcons";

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

  it("only honest pictures: body sites, amounts, times and conditions with no fair object keep the bead", () => {
    expect(optionIcon("hap")).toBe("pill");
    expect(optionIcon("yanici")).toBe("fire");
    expect(optionIcon("nausea")).toBe("nauseated");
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
});
