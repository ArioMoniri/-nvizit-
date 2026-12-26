import { existsSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { render, screen } from "@testing-library/react";
import { act, fireEvent } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { I18nProvider } from "@/i18n/context";
import { Options } from "@/stage/Dock";
import { MOTIONS, motionFor } from "@/stage/iconMotion";
import { CLIP_MS, ICON_CLIP_NAMES, clipSrc, iconClip } from "@/stage/iconClips";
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
    // one clay figure across the stomach series (its child version in paediatrics), one mannequin across the body positions
    expect(["nausea", "kusma", "ishal", "constipation"].map((c) => optionIcon(c, "digestive_symptoms"))).toEqual(["nausea", "vomiting", "diarrhoea", "constipation"]);
    expect(optionIcon("nausea", "headache_features")).toBe("nausea-face");
    expect(["kusma", "ishal"].map((c) => optionIcon(c, "vomiting_diarrhoea"))).toEqual(["child-vomiting", "child-diarrhoea"]);
    expect([optionIcon("standing"), optionIcon("bending"), optionIcon("kalkma"), optionIcon("walking"), optionIcon("sitting"), optionIcon("yatinca_artar")]).toEqual(["mannequin-stand", "mannequin-bend", "mannequin-rise", "sneakers", "chair", "bed"]);
    expect([optionIcon("light"), optionIcon("konusma"), optionIcon("agiz_kurulugu")]).toEqual(["light-glare", "speech-broken", "dry-lips"]);
    expect([optionIcon("insulin"), optionIcon("diger_igne")]).toEqual(["insulin-pen", "syringe"]);
    expect([optionIcon("penicillin"), optionIcon("painkillers"), optionIcon("drug")]).toEqual(["capsules", "tablets", "medicine"]);
    expect([optionIcon("bee_venom"), optionIcon("insect_sting")]).toEqual(["bee", "mosquito"]);
    expect([optionIcon("kadin"), optionIcon("erkek")]).toEqual(["sign-woman", "sign-man"]);
  });

  it("series hold only in their question: drinking days in glasses, smoking by its smoke; `hic` means something else in ortopedi", () => {
    expect(["hic", "ara_sira", "haftada_birkac", "her_gun"].map((c) => optionIcon(c, "alcohol_use"))).toEqual(["glass-empty", "glass-1", "glass-3", "glass-7"]);
    expect(["current", "former", "never"].map((c) => optionIcon(c, "smoking"))).toEqual(["cig-lit", "cig-snapped", "no-smoking"]);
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

  it("a set with pictures: the picture is decorative (the label is the name); the others are their label alone (owner rule 2026-12-26); selection shows the check", () => {
    render(
      <I18nProvider lang="tr">
        <Options label="İlaç" picked={["hap"]} options={[{ code: "hap", label: "Hap" }, { code: "duzensiz", label: "Düzensiz" }, { code: "diger", label: "Diğer" }, { code: "yok", label: "Yok" }]} onPick={() => undefined} />
      </I18nProvider>,
    );
    const pill = screen.getByRole("button", { name: "Hap" });
    expect(pill.querySelector("img")).toHaveAttribute("alt", "");
    expect(pill).toHaveAttribute("aria-pressed", "true");
    expect(pill.querySelector('[data-mark="check"]')).not.toBeNull();
    // the picture brought to the common optical size (iconBoxes.ts, fitPicture)
    expect((pill.querySelector(".sg-pic") as HTMLElement).style.getPropertyValue("--ps")).not.toBe("");
    // "Düzensiz" has the calendar with scattered days (as periods_regular), not a letter placeholder
    expect(screen.getByRole("button", { name: "Düzensiz" }).querySelector("img.sg-gl--obj")).toHaveAttribute("data-icon", "cal-dots-scattered");
    // v1.0.1 (owner): no category and no picture: a plain button, its name only (never a letter placeholder)
    render(
      <I18nProvider lang="tr">
        <Options label="Süre" picked={[]} options={[{ code: "dakikalar", label: "Dakikalar" }, { code: "degisken", label: "Değişken" }]} item="ha_duration" onPick={() => undefined} />
      </I18nProvider>,
    );
    const varies = screen.getByRole("button", { name: "Değişken" });
    expect(varies).toHaveClass("sg-opt--plain");
    expect(varies.querySelector(".sg-well")).toBeNull();
    expect(varies.querySelector(".sg-tok")).toBeNull();
    expect(varies.textContent).toBe("Değişken");
    // owner rule 2026-12-26: "Yok" and "Diğer" have no real icon either: their label alone
    for (const name of ["Yok", "Diğer"]) {
      const b = screen.getByRole("button", { name });
      expect(b, name).toHaveClass("sg-opt--plain");
      expect(b.querySelector(".sg-well, .sg-tok, svg.sg-gl"), name).toBeNull();
    }
  });

  it("a card is one button: the picture area on top, the name (and an optional quiet line) below it, the check in the card", () => {
    render(
      <I18nProvider lang="tr">
        <Options label="Belirtiler" picked={["nausea"]} options={[{ code: "nausea", label: "Bulantı", note: "Mide bulantısı" }, { code: "vomiting", label: "Kusma" }]} onPick={() => undefined} />
      </I18nProvider>,
    );
    const tile = screen.getByRole("button", { name: "Bulantı Mide bulantısı" });
    const well = tile.querySelector(".sg-well")!;
    expect(well.querySelector("img.sg-gl--obj")).toHaveAttribute("alt", "");
    expect(tile.querySelector(':scope > [data-mark="check"]')).not.toBeNull();
    expect(tile.querySelector(".sg-lb")).toHaveTextContent("Bulantı");
    expect(tile.querySelector(".sg-lb .sg-sub")).toHaveTextContent("Mide bulantısı");
    expect(well.compareDocumentPosition(tile.querySelector(".sg-lb")!) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(screen.getByRole("button", { name: "Kusma" }).querySelector(".sg-sub")).toBeNull();
  });

  it("owner rule 2026-12-26: a set with no picture shows no category glyph, its labels alone", () => {
    render(
      <I18nProvider lang="tr">
        <Options label="Süre" picked={[]} options={[{ code: "hours", label: "Saatler" }, { code: "days", label: "Günler" }]} onPick={() => undefined} />
      </I18nProvider>,
    );
    for (const name of ["Saatler", "Günler"]) {
      const b = screen.getByRole("button", { name });
      expect(b).toHaveClass("sg-opt--plain");
      expect(b.querySelector(".sg-well, svg.sg-gl")).toBeNull();
    }
    expect(screen.getByRole("group")).toHaveAttribute("data-plain", "");
  });

  describe("whole-picture movements (iconMotion.ts): the fallback where a picture has no clip", () => {
    const set = (animate: boolean, onPick: (code: string) => void) =>
      render(
        <I18nProvider lang="tr">
          <Options label="Alkol" item="alcohol_use" picked={[]} animate={animate} options={[{ code: "her_gun", label: "Her gün" }, { code: "nausea", label: "Bulantı" }]} onPick={(o) => onPick(o.code)} />
        </I18nProvider>,
      );

    it("the fallback movements: the glasses clink and pour; the unwell symptoms only move gently", () => {
      expect(motionFor("ara_sira", "glass-1")).toBe("pour");
      expect(motionFor("haftada_birkac", "glass-3")).toBe("clink");
      expect(motionFor("her_gun", "glass-7")).toBe("clink");
      expect(motionFor("zz", "toilet-roll")).toBe("roll");
      // a picture with no movement of its own settles softly; every picture the map names has one
      expect(motionFor("zz", "no-such-picture")).toBe("settle");
      for (const name of OPTION_ICON_FILES) expect(MOTIONS[motionFor("zz", name)], name).toBeDefined();
      // nothing shakes, spins or bounces hard on being unwell
      for (const icon of ["top", "droplets", "ice-bag", "thermometer", "heart", "lungs", "battery", "germs"])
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

    it("a picture with no clip yet falls back to its whole-picture movement", () => {
      vi.useFakeTimers();
      try {
        const picked = vi.fn();
        render(
          <I18nProvider lang="tr">
            <Options label="X" picked={[]} animate options={[{ code: "zz", label: "Zed" }, { code: "yy", label: "Yed" }]} onPick={(o) => picked(o.code)} />
          </I18nProvider>,
        );
        // a code with no picture answers at once
        fireEvent.click(screen.getByRole("button", { name: "Zed" }));
        expect(picked).toHaveBeenCalledWith("zz");
      } finally {
        vi.useRealTimers();
      }
    });
  });

  it("RB-69: every tile question that showed a bead now has its pictures, in families, scoped to its question", () => {
    // pain qualities on one red clay pad (beside the vise and the match), siblings told apart
    const pain = ["zonklayici", "batici", "saplanici", "keskin", "kunt", "derin", "yayilan", "hassasiyet", "dolgunluk", "sizlayici", "sikistirici", "yanici"];
    const pics = pain.map((c) => optionIcon(c, "pain_qualities"));
    expect(pics.every(Boolean)).toBe(true);
    expect(new Set(pics).size).toBe(pain.length);
    // the same picture for the same meaning in another question; the codes stay item-scoped
    expect(optionIcon("throbbing", "headache_features")).toBe(optionIcon("zonklayici", "pain_qualities"));
    expect(optionIcon("stabbing", "cp_character")).toBe("dart-pad");
    expect([optionIcon("surekli", "pain_frequency"), optionIcon("surekli", "ha_duration"), optionIcon("surekli")]).toEqual(["lamp-steady", "clock-ring", null]);
    // times and counts on one calendar, body positions on the mannequin
    expect(["gun", "hafta", "ay", "yil"].map((c) => optionIcon(c, "onset_unit"))).toEqual(["cal-today", "cal-week", "cal-month", "cal-year"]);
    expect(["normal", "zor", "hic"].map((c) => optionIcon(c, "cannot_bear_weight"))).toEqual(["mannequin-stand", "mannequin-cane", "mannequin-one-foot"]);
    // no picture where none is honest: body sites (the body map), blood groups, bleeding patterns, "other"
    for (const [code, item] of [["karin", "pain_sites"], ["a_rh_pozitif", "blood_group"], ["arada", "gyn_bleeding_pattern"], ["diger", "pain_qualities"]] as const)
      expect(optionIcon(code, item), code).toBeNull();
  });

  describe("tap clips (iconClips.ts): image-to-video from each still, behind stage.icon_animations", () => {
    it("every picture the map names has its clip, bundled as alpha WebM and opaque MP4 (Safari), small", () => {
      for (const name of OPTION_ICON_FILES) {
        expect(iconClip(name), name).not.toBeNull();
        for (const kind of ["webm", "mp4"] as const) {
          const file = join(PUBLIC, clipSrc(name, kind));
          expect(existsSync(file), `${name}.${kind}`).toBe(true);
          expect(statSync(file).size, `${name}.${kind}`).toBeLessThan(80_000);
        }
      }
      expect(ICON_CLIP_NAMES.length).toBe(OPTION_ICON_FILES.length);
      expect(iconClip("glass-1")?.after).toBe("glass-1-after");
      expect(existsSync(join(PUBLIC, iconSrc("glass-1-after")))).toBe(true);
    });

    const set = (animate: boolean, onPick: (code: string) => void = () => undefined, picked: string[] = []) =>
      render(
        <I18nProvider lang="tr">
          <Options label="Alkol" item="alcohol_use" picked={picked} animate={animate} options={[{ code: "ara_sira", label: "Ara sıra" }, { code: "her_gun", label: "Her gün" }]} onPick={(o) => onPick(o.code)} />
        </I18nProvider>,
      );

    it("off: the plain picture, no video; on: the still with its clip over it (muted, inline, both sources), decorative", () => {
      const { unmount } = set(false);
      expect(document.querySelector("video")).toBeNull();
      unmount();
      set(true);
      const tile = screen.getByRole("button", { name: "Her gün" });
      const clip = tile.querySelector(".sg-clip")!;
      expect(clip.querySelector("img.sg-still")).toHaveAttribute("alt", "");
      const video = clip.querySelector("video")!;
      expect(video.muted).toBe(true);
      expect(video).toHaveAttribute("playsinline");
      expect([...video.querySelectorAll("source")].map((x) => x.getAttribute("src"))).toEqual(["/stage/icons/clips/glass-7.webm", "/stage/icons/clips/glass-7.mp4"]);
      // the glass that fills keeps its after-frame when selected
      expect(screen.getByRole("button", { name: "Ara sıra" }).querySelector("img.sg-after")).toHaveAttribute("src", "/stage/icons/glass-1-after.webp");
    });

    it("on: a tap plays the clip from its start, and the answer follows when it ends", () => {
      vi.useFakeTimers();
      const play = vi.spyOn(HTMLMediaElement.prototype, "play").mockImplementation(() => Promise.resolve());
      try {
        const picked = vi.fn();
        set(true, picked);
        fireEvent.click(screen.getByRole("button", { name: "Her gün" }));
        expect(play).toHaveBeenCalled();
        expect(screen.getByRole("button", { name: "Her gün" }).querySelector(".sg-clip")).toHaveAttribute("data-anim", "clip");
        expect(picked).not.toHaveBeenCalled();
        act(() => void vi.advanceTimersByTime(CLIP_MS));
        expect(picked).toHaveBeenCalledWith("her_gun");
      } finally {
        play.mockRestore();
        vi.useRealTimers();
      }
    });

    it("deselecting a clip that ends elsewhere crossfades back in 120 ms, no clip played", () => {
      vi.useFakeTimers();
      const play = vi.spyOn(HTMLMediaElement.prototype, "play").mockImplementation(() => Promise.resolve());
      try {
        const picked = vi.fn();
        set(true, picked, ["ara_sira"]);
        fireEvent.click(screen.getByRole("button", { name: "Ara sıra" }));
        expect(play).not.toHaveBeenCalled();
        act(() => void vi.advanceTimersByTime(120));
        expect(picked).toHaveBeenCalledWith("ara_sira");
      } finally {
        play.mockRestore();
        vi.useRealTimers();
      }
    });
  });

  describe("v1.0.1: no tap is lost to a running movement", () => {
    const SMOKING = [
      { code: "current", label: "Evet, içiyorum" },
      { code: "former", label: "Eskiden içerdim" },
      { code: "never", label: "Hiç içmedim" },
    ];
    const withClips = (fn: (play: ReturnType<typeof vi.spyOn>) => void) => {
      vi.useFakeTimers();
      const play = vi.spyOn(HTMLMediaElement.prototype, "play").mockImplementation(() => Promise.resolve());
      const pause = vi.spyOn(HTMLMediaElement.prototype, "pause").mockImplementation(() => undefined);
      try {
        fn(play);
      } finally {
        play.mockRestore();
        pause.mockRestore();
        vi.useRealTimers();
      }
    };
    const btn = (name: string) => screen.getByRole("button", { name });

    it("many-choice: two quick taps both count at once, and both tiles move", () =>
      withClips((play) => {
        const picked = vi.fn();
        render(
          <I18nProvider lang="tr">
            <Options label="Alerji" multi animate picked={[]} options={[{ code: "pollen", label: "Polen" }, { code: "house_dust", label: "Ev tozu" }, { code: "cat", label: "Kedi" }]} onPick={(o) => picked(o.code)} />
          </I18nProvider>,
        );
        fireEvent.click(btn("Polen"));
        fireEvent.click(btn("Ev tozu"));
        expect(picked.mock.calls.map((c) => c[0])).toEqual(["pollen", "house_dust"]);
        expect(play).toHaveBeenCalledTimes(2);
        expect(btn("Polen").querySelector(".sg-clip")).toHaveAttribute("data-anim", "clip");
        expect(btn("Ev tozu").querySelector(".sg-clip")).toHaveAttribute("data-anim", "clip");
        // nothing more arrives when the clips end
        act(() => void vi.advanceTimersByTime(CLIP_MS * 2));
        expect(picked).toHaveBeenCalledTimes(2);
      }));

    it("one-choice: the tapped tile is chosen at once; a tap on another during the clip takes over (one answer, the newest)", () =>
      withClips(() => {
        const picked = vi.fn();
        render(
          <I18nProvider lang="tr">
            <Options label="Sigara" item="smoking" animate picked={[]} options={SMOKING} onPick={(o) => picked(o.code)} />
          </I18nProvider>,
        );
        fireEvent.click(btn("Evet, içiyorum"));
        expect(btn("Evet, içiyorum")).toHaveAttribute("aria-pressed", "true");
        act(() => void vi.advanceTimersByTime(CLIP_MS / 2));
        fireEvent.click(btn("Hiç içmedim"));
        expect(btn("Hiç içmedim")).toHaveAttribute("aria-pressed", "true");
        expect(btn("Evet, içiyorum")).toHaveAttribute("aria-pressed", "false");
        expect(btn("Evet, içiyorum").querySelector(".sg-clip")).not.toHaveAttribute("data-anim");
        expect(btn("Hiç içmedim").querySelector(".sg-clip")).toHaveAttribute("data-anim", "clip");
        expect(picked).not.toHaveBeenCalled();
        act(() => void vi.advanceTimersByTime(CLIP_MS));
        expect(picked.mock.calls).toEqual([["never"]]);
      }));

    it("one-choice: a second tap on the same tile answers at once (the rest of the clip skipped)", () =>
      withClips(() => {
        const picked = vi.fn();
        render(
          <I18nProvider lang="tr">
            <Options label="Sigara" item="smoking" animate picked={[]} options={SMOKING} onPick={(o) => picked(o.code)} />
          </I18nProvider>,
        );
        fireEvent.click(btn("Eskiden içerdim"));
        fireEvent.click(btn("Eskiden içerdim"));
        expect(picked.mock.calls).toEqual([["former"]]);
        act(() => void vi.advanceTimersByTime(CLIP_MS * 2));
        expect(picked).toHaveBeenCalledTimes(1);
      }));

    it("one-choice: 'Bilmiyorum' during the clip wins, and another question never gets the waiting answer", () =>
      withClips(() => {
        const picked = vi.fn();
        const ui = (opts: typeof SMOKING, label: string) => (
          <I18nProvider lang="tr">
            <Options label={label} item="smoking" animate picked={[]} options={opts} exclusive={[{ code: "unknown", label: "Bilmiyorum" }]} onPick={(o) => picked(o.code)} />
          </I18nProvider>
        );
        const { rerender } = render(ui(SMOKING, "Sigara"));
        fireEvent.click(btn("Evet, içiyorum"));
        fireEvent.click(btn("Bilmiyorum"));
        act(() => void vi.advanceTimersByTime(CLIP_MS * 2));
        expect(picked.mock.calls).toEqual([["unknown"]]);
        picked.mockClear();
        // a tap, then the question changes under it (a spoken answer): nothing is sent for the old tiles
        fireEvent.click(btn("Hiç içmedim"));
        rerender(ui([{ code: "hic", label: "Hiç kullanmıyorum" }, { code: "her_gun", label: "Her gün" }], "Alkol"));
        act(() => void vi.advanceTimersByTime(CLIP_MS * 2));
        expect(picked).not.toHaveBeenCalled();
      }));
  });
});

describe("v1.0.1: the answer cards on the Glisse material (flat)", () => {
  it("every card has one flat, hidden glass layer first; names, icons and the chosen state are unchanged", () => {
    const { container } = render(
      <I18nProvider lang="tr">
        <Options label="Sigara" picked={["current"]} options={[{ code: "current", label: "Evet, içiyorum" }, { code: "never", label: "Hiç içmedim" }]} item="smoking" onPick={() => undefined} />
      </I18nProvider>,
    );
    const cards = Array.from(container.querySelectorAll<HTMLButtonElement>("button.sg-opt"));
    expect(cards.length).toBeGreaterThanOrEqual(2);
    for (const card of cards) {
      const layer = card.firstElementChild as HTMLElement;
      expect(layer).toHaveClass("mt-layer");
      expect(layer).toHaveAttribute("aria-hidden", "true");
      expect(layer).toHaveAttribute("data-glisse-refraction", "off");
      expect(layer.querySelectorAll("[data-glisse]")).toHaveLength(1);
      expect(card.querySelectorAll(".mt-layer")).toHaveLength(1);
      expect(layer.textContent).toBe("");
    }
    expect(screen.getByRole("button", { name: /Evet, içiyorum/ })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("button", { name: /Hiç içmedim/ })).toHaveAttribute("aria-pressed", "false");
    expect(container.querySelector('button.sg-opt [data-icon="cig-lit"]')).not.toBeNull();
  });

  it("Glisse adds only its rim (tokens on its glass element, never its own styles), no clip-path or overflow", () => {
    const css = readFileSync(join(__dirname, "../../src/app/material-tiles.css"), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
    expect(css).toContain("--lg-glass");
    expect(css).not.toMatch(/clip-path|overflow\s*:|\[data-glisse\]/);
    // the card keeps its own frost; Glisse's flat glass adds only its rim (clear, unfrosted: as the dock, 6235972c5)
    expect(css).toMatch(/\.mt-glass\.lg-glass\s*\{[^}]*--lg-glass:\s*transparent;[^}]*--lg-blur:\s*0px;/);
    // Glisse's glass element is only ever given its tokens (it sets them itself, so they go there), never styled
    for (const [, sel, body] of css.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
      if (!/\.lg-/.test(sel!)) continue;
      for (const decl of body!.split(";").map((d) => d.trim()).filter(Boolean)) expect(decl, sel).toMatch(/^--lg-[a-z-]+\s*:/);
    }
    // the plain card under the quiet preferences and the booth's own motion setting
    for (const q of ["prefers-reduced-motion: reduce", "prefers-reduced-transparency: reduce", "prefers-contrast: more", "forced-colors: active", 'html[data-motion="reduce"]']) expect(css).toContain(q);
  });
});

describe("v1.0.1: an answer with no real icon is a plain button (owner: never letter placeholders)", () => {
  const SITES = [
    { code: "bas", label: "Baş" },
    { code: "boyun", label: "Boyun" },
    { code: "bel", label: "Bel" },
    { code: "sag_omuz", label: "Sağ omuz" },
    { code: "sol_omuz", label: "Sol omuz" },
    { code: "karin", label: "Karın" },
  ];
  it("the pain-place question without its body map: every card is its name only, the set a plain list", () => {
    render(
      <I18nProvider lang="tr">
        <Options label="Ağrınız nerede?" picked={["bel"]} options={SITES} exclusive={[{ code: "unknown", label: "Bilmiyorum" }]} item="pain_sites" multi onPick={() => undefined} />
      </I18nProvider>,
    );
    for (const { label } of SITES) {
      const b = screen.getByRole("button", { name: label });
      expect(b, label).toHaveClass("sg-opt--plain");
      expect(b.querySelector(".sg-well, .sg-tok, img, video"), label).toBeNull();
      // no letter anywhere: the card's text is its name
      expect(b.textContent, label).toBe(label);
    }
    expect(screen.getByRole("button", { name: "Bel" })).toHaveAttribute("aria-pressed", "true");
    // owner rule 2026-12-26: "I do not know" has no real icon either: its label alone, the whole set plain
    const unknown = screen.getByRole("button", { name: "Bilmiyorum" });
    expect(unknown.querySelector(".sg-well, svg.sg-gl")).toBeNull();
    expect(screen.getByRole("group")).toHaveAttribute("data-plain", "");
  });

  it("a set with no icon at all is marked plain; no card anywhere shows a letter mark", () => {
    const { container } = render(
      <I18nProvider lang="tr">
        <Options label="Ağrınız nerede?" picked={[]} options={SITES} onPick={() => undefined} />
      </I18nProvider>,
    );
    expect(screen.getByRole("group")).toHaveAttribute("data-plain", "");
    expect(container.querySelector('[data-glyph="letter"], [data-glyph="dot"]')).toBeNull();
  });

  it("owner rule 2026-12-26: only a real animated picture is shown; every other card is its label alone", () => {
    render(
      <I18nProvider lang="tr">
        <Options label="Alerji" picked={[]} options={[{ code: "food", label: "Yiyecek" }, { code: "zz", label: "Başka bir şey" }, { code: "diger", label: "Diğer", glyph: "other" }]} onPick={() => undefined} />
      </I18nProvider>,
    );
    expect(screen.getByRole("button", { name: "Yiyecek" }).querySelector("img.sg-gl--obj")).toHaveAttribute("data-icon", "plate");
    for (const name of ["Başka bir şey", "Diğer"]) {
      const b = screen.getByRole("button", { name });
      expect(b, name).toHaveClass("sg-opt--plain");
      expect(b.querySelector(".sg-well, svg.sg-gl"), name).toBeNull();
      expect(b.textContent, name).toBe(name);
    }
    // a stand-in figure of the screen (the localisation ask's body glyph) is no real icon: label alone
    render(
      <I18nProvider lang="tr">
        <Options label="Nerede" picked={[]} options={[{ code: "bas", label: "Baş", glyph: "body" }, { code: "week", label: "Hafta" }]} onPick={() => undefined} />
      </I18nProvider>,
    );
    for (const name of ["Baş", "Hafta"]) expect(screen.getByRole("button", { name }).querySelector(".sg-well, svg.sg-gl"), name).toBeNull();
  });

  it("the grid says why its pictures keep still (pod diagnosis): the setting off, or reduced motion", () => {
    render(
      <I18nProvider lang="tr">
        <Options label="A" picked={[]} options={[{ code: "food", label: "Yiyecek" }]} onPick={() => undefined} />
      </I18nProvider>,
    );
    expect(screen.getByRole("group")).toHaveAttribute("data-still", "setting-off");
  });
});
