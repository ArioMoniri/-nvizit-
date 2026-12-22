import { describe, expect, it } from "vitest";
import { existsSync, readFileSync, statSync } from "node:fs";
import { resolve } from "node:path";
import { render } from "@testing-library/react";
import { NoteNotch, notchKeyframes } from "@/stage/Notch";
import { BAR_WEIGHTS, SpeakerCard, meterBars } from "@/stage/Voice";
import { TAP_GAPS, TAP_SHARE, noteSound } from "@/stage/tablet";
import { frame, initialMascot, mascotReducer } from "@/stage/mascot";
import { heardVoice, type Line } from "@/stage/turn";

const app = resolve(__dirname, "../../src/app");
const pub = resolve(__dirname, "../../public");
const css = (f: string) => readFileSync(resolve(app, f), "utf8");

describe("option tiles in the look of the owner's reference cards", () => {
  const tiles = css("tiles.css");

  it("a set with pictures shows soft cards: near square, the object filling them, bigger by fewer per row, scrolling, never shrinking", () => {
    // the card is as wide as its column and almost square; the object fills it but for a small margin
    expect(tiles).toMatch(/\.sg-grid\[data-pics\] \.sg-well \{[^}]*aspect-ratio: 1 \/ 0\.9;[^}]*padding: 6%;/);
    expect(tiles).toMatch(/\.sg-grid\[data-pics\] \.sg-well \.sg-gl--obj \{\s*width: 100%;\s*height: 100%;/);
    // three options on a portrait screen: two per row and the third centred, so no card gets small
    expect(tiles).toMatch(/\[data-pics\]\[data-n="3"\] \{\s*grid-template-columns: repeat\(2, 1fr\);/);
    // the grid scrolls in the tray (stage.css) instead of shrinking the cards; larger text gives room back
    expect(css("stage.css")).toMatch(/\.sg-grid \{[^}]*overflow-y: auto;/);
    expect(tiles).toMatch(/\.stg\[data-tz="2"\] \.sg-dock\[data-d="opts"\] \.sg-grid\[data-pics\] \{\s*max-height: 36vh;/);
    // the patient's picture size: one card per row at the largest stop on a portrait screen
    expect(tiles).toMatch(/\.stg\[data-iz="2"\] \.sg-grid\[data-pics\] \{\s*grid-template-columns: 1fr;/);
    // the grid keeps room for the focus ring inside and takes it back at the top and sides, never at the end
    expect(tiles).toContain("padding: 0.4rem;\n  margin: -0.4rem -0.4rem 0;");
    // An icon-less tile shows a small accent bead, never the fallback as a solid black disc.
    expect(tiles).toMatch(/\.sg-gl\[data-glyph="dot"\] \{\s*width: 1\.15rem;\s*height: 1\.15rem;\s*color: #c3d6f6;/);
  });

  it("the card has no outline: a warm surface lit from above with a gentle shadow under it; no clay rim", () => {
    expect(tiles).toContain("--well: #f2f1ee;");
    expect(tiles).not.toMatch(/drop-shadow|clay/);
    expect(tiles).not.toMatch(/\[data-pics\][^{]*\{[^}]*(outline|border):/);
    expect(tiles).toMatch(/\.sg-grid\[data-pics\] \.sg-well \{[^}]*background: linear-gradient\(180deg, #f7f6f3 0%, #efeee9 100%\);[^}]*inset 0 1px 0 rgba\(255, 255, 255, 0\.95\)/);
    // the chosen card: an accent wash, a 3 px ring and a soft halo
    expect(tiles).toMatch(/\.sg-grid\[data-pics\] \.sg-opt\[aria-pressed="true"\] \.sg-well \{[^}]*inset 0 0 0 0\.19rem var\(--sg-accent\),\s*0 0 0 0\.3rem rgba\(26, 102, 224, 0\.13\)/);
    const stage = css("stage.css");
    expect(stage).toMatch(/\.sg-well \{[^}]*min-height: 6\.25rem;[^}]*border-radius: var\(--r-in\);/);
    expect(stage).toContain("--r-in: 1.5rem;");
  });

  it("chosen is quiet: a 2 px accent ring on the square and the check; pressed, focus, reduced-motion, contrast and right-to-left states", () => {
    expect(tiles).toMatch(/\.sg-opt\[aria-pressed="true"\] \.sg-well \{\s*box-shadow: inset 0 0 0 0\.125rem var\(--sg-accent\);/);
    expect(tiles).toContain(":active:not(:disabled) .sg-well");
    expect(tiles).toContain('.sg-opt--none[aria-pressed="true"]::before');
    expect(tiles).toContain(":focus-visible");
    expect(tiles).toContain("prefers-reduced-motion: reduce");
    expect(tiles).toContain("prefers-contrast: more");
    expect(tiles).toContain("forced-colors: active");
    expect(tiles).toContain('[dir="rtl"]');
  });

  it("is loaded after the stage it refines", () => {
    const layout = readFileSync(resolve(app, "layout.tsx"), "utf8");
    expect(layout.indexOf('"./tiles.css"')).toBeGreaterThan(layout.indexOf('"./stage.css"'));
    expect(existsSync(resolve(app, "clay.css"))).toBe(false);
  });
});

describe("RB-52 Arabic font", () => {
  const ar = css("arabic.css");

  it("is bundled with the app, with its licence, in four weights; nothing is fetched from elsewhere", () => {
    for (const w of [400, 500, 600, 700]) {
      const f = `${pub}/stage/fonts/IBMPlexSansArabic-${w}.woff2`;
      expect(existsSync(f)).toBe(true);
      expect(statSync(f).size).toBeLessThan(80 * 1024);
      expect(ar).toContain(`/stage/fonts/IBMPlexSansArabic-${w}.woff2`);
    }
    expect(readFileSync(`${pub}/stage/fonts/IBMPlexSansArabic-LICENSE.txt`, "utf8")).toContain("SIL Open Font License");
    expect(ar).not.toMatch(/url\(\s*["']?(https?:)?\/\//);
  });

  it("covers the Arabic blocks only and joins the stacks only where the language is Arabic", () => {
    for (const range of ar.match(/unicode-range:[^;]+;/g) ?? []) {
      expect(range).toContain("U+0600-06FF");
      expect(range).not.toMatch(/U\+00|U\+04|U\+20[1-9A-F]/);
    }
    expect(ar).toMatch(/\.stg :lang\(ar\)[^{]*\{\s*font-family: "Inter Stage", "Onvizit Arabic"/);
    expect(ar).toMatch(/letter-spacing: 0/);
  });
});

describe("RB-53 the note notch", () => {
  it("opens and settles in place: every frame is centred at the top, nothing travels", () => {
    const k = notchKeyframes(48, 260);
    expect(k[0]).toMatchObject({ opacity: 0, offset: 0 });
    expect(k.at(-1)).toMatchObject({ opacity: 0, offset: 1 });
    expect(k.map((f) => f.width)).toEqual(["48px", "48px", "260px", "260px", "48px", "48px"]);
    for (const f of k) expect(String(f.transform)).toMatch(/^translate\(-50%, [-0-9.]+r?e?m?\) scale\([0-9.]+\)$/);
    const offsets = k.map((f) => Number(f.offset));
    expect([...offsets].sort((a, b) => a - b)).toEqual(offsets);
  });

  it("a section's moment holds open to the end (no settle back); still centred at the top", () => {
    const k = notchKeyframes(48, 300, true);
    expect(k.at(-2)).toMatchObject({ opacity: 1, width: "300px" });
    expect(k.at(-1)).toMatchObject({ opacity: 0, offset: 1 });
    for (const f of k) expect(String(f.transform)).toMatch(/^translate\(-50%, /);
  });

  it("keeps the chip's contract; a section's moment is the same notch (one confirmation), never a second line", () => {
    const note = { id: 2, title: "Not alındı", label: "Alerji", mode: "fly" as const, ms: 1500 };
    const moment = { n: 1, text: "Şikâyetiniz tamam", rewarded: true, ripple: true, ms: 2600 };
    const { container, rerender } = render(<NoteNotch note={note} moment={null} />);
    const n = container.querySelector(".sg-notch")!;
    expect(n).toHaveClass("sg-chip");
    expect(n).toHaveAttribute("data-note", "fly");
    expect(n).toHaveAttribute("aria-hidden", "true");
    expect(n).toHaveTextContent("Not alındı");
    expect(n).toHaveTextContent("Alerji");
    expect(n).not.toHaveAttribute("data-tier");
    expect(n.querySelector(".sg-won")).toBeNull();
    // The milestone: the notch's fuller form carries the section's line and the green disc.
    rerender(<NoteNotch note={note} moment={moment} />);
    expect(container.querySelector(".sg-notch")).toHaveAttribute("data-tier", "milestone");
    expect(container.querySelectorAll(".sg-won")).toHaveLength(1);
    expect(container.querySelector(".sg-notch .sg-won")).toHaveTextContent("Şikâyetiniz tamam");
    expect(container.querySelector(".sg-notch .sg-won svg .dc")).not.toBeNull();
    // In place (no motion, or after a red flag): the section is only named, in ink, never green.
    rerender(<NoteNotch note={{ ...note, mode: "stay" }} moment={{ ...moment, rewarded: false }} />);
    expect(container.querySelector(".sg-notch")).toHaveAttribute("data-tier", "section");
    expect(container.querySelector(".sg-notch")).toHaveClass("is-on");
    expect(container.querySelector(".sg-won svg")).toBeNull();
    rerender(<NoteNotch note={{ ...note, id: 4, title: "Boş bırakıldı", label: "", mode: "skip" }} moment={null} />);
    expect(container.querySelector(".sg-notch .dash")).not.toBeNull();
    expect(container.querySelector(".sg-notch svg")).toBeNull();
  });
});

describe("RB-54 Vida's tablet", () => {
  it("no pen while the patient answers Vida; Viva (and Vela's questions) keep the pen", () => {
    expect(noteSound(true)).toBe("tablet");
    expect(noteSound(false)).toBe("pen");
    const writing = mascotReducer(initialMascot, { type: "turn", phase: "hearing" });
    const settings = { clips: true, penVolume: 0.15, rate: 1 };
    expect(frame(writing, { ...settings, penSound: noteSound(false) === "pen" }).volume).toBeGreaterThan(0);
    expect(frame(writing, { ...settings, penSound: noteSound(true) === "pen" }).volume).toBe(0);
  });

  it("taps are sparse, irregular and softer than the pen", () => {
    expect(TAP_SHARE).toBeLessThan(1);
    expect(Math.min(...TAP_GAPS)).toBeGreaterThanOrEqual(120);
    expect(new Set(TAP_GAPS).size).toBe(TAP_GAPS.length);
    expect(TAP_GAPS.reduce((a, b) => a + b, 0)).toBeGreaterThan(4000);
  });
});

describe("RB-55 who is speaking", () => {
  it("Vida is heard only through her own cached clip; her line without one, and a host line the api gave Vela, are Vela's", () => {
    const q: Line = { id: 1, text: "İlacın adını hatırlıyor musunuz?", question: true, source: "followup" };
    expect(heardVoice("colleague", "/api/v1/clips/vida-1.mp3")).toBe("colleague");
    expect(heardVoice("colleague", q.clip)).toBe("vela");
    expect(heardVoice("colleague", null, "vida")).toBe("vela");
    expect(heardVoice("host", q.clip)).toBe("host");
    expect(heardVoice("host", null, "vela")).toBe("vela");
    expect(heardVoice("host", "/api/v1/clips/viva-1.mp3", "vela")).toBe("host");
    expect(heardVoice("vela", "/api/v1/clips/x.mp3")).toBe("vela");
  });

  it("the meter follows the level: flat in silence, taller when louder, never in lockstep", () => {
    expect(meterBars(0, 500).every((h) => h === 0)).toBe(true);
    const soft = meterBars(0.3, 500);
    const loud = meterBars(0.9, 500);
    expect(loud.reduce((a, b) => a + b)).toBeGreaterThan(soft.reduce((a, b) => a + b));
    expect(new Set(loud).size).toBeGreaterThan(1);
    expect(loud).toHaveLength(BAR_WEIGHTS.length);
    expect(Math.max(...meterBars(5, 0))).toBeLessThanOrEqual(1);
  });

  it("Vida with her tablet, Vela as a voice with no face; never a picture", () => {
    const vida = render(<SpeakerCard speaker="vida" name="Vida" live level={() => 0} />).container.querySelector(".sg-who")!;
    expect(vida).toHaveAttribute("data-speaker", "vida");
    expect(vida).toHaveAttribute("data-live");
    expect(vida.querySelector(".tab")).not.toBeNull();
    expect(vida.querySelector(".sg-wave.is-live")).not.toBeNull();
    expect(vida.querySelector("img, video, svg")).toBeNull();
    const vela = render(<SpeakerCard speaker="vela" name="Vela soruyor" live={false} level={() => 0} />).container.querySelector(".sg-who")!;
    expect(vela).toHaveTextContent("Vela soruyor");
    expect(vela.querySelector(".vox")).not.toBeNull();
    expect(vela.querySelector(".sg-wave.is-live")).toBeNull();
    expect(vela.querySelector("img, video, svg")).toBeNull();
  });
});
