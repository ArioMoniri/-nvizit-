import { describe, expect, it } from "vitest";
import { existsSync, readFileSync, statSync } from "node:fs";
import { resolve } from "node:path";
import { render } from "@testing-library/react";
import { ISLAND_SPRING, NoteNotch, notchKeyframes } from "@/stage/Notch";
import { BAR_WEIGHTS, SpeakerCard, meterBars } from "@/stage/Voice";
import { TAP_GAPS, TAP_SHARE, noteSound } from "@/stage/tablet";
import { frame, initialMascot, mascotReducer } from "@/stage/mascot";
import { heardVoice, type Line } from "@/stage/turn";

const app = resolve(__dirname, "../../src/app");
const pub = resolve(__dirname, "../../public");
const css = (f: string) => readFileSync(resolve(app, f), "utf8");

describe("option cards: one shape for every answer, picture and name inside (RB-68 round 11)", () => {
  const tiles = css("tiles.css");
  const stage = css("stage.css");

  it("one predictable grid: equal columns and rows, a scrolling box around it with a labelled bar for more", () => {
    expect(stage).toMatch(/\.sg-grid \{[^}]*--cols: 2;[^}]*grid-template-columns: repeat\(var\(--cols\), minmax\(0, 1fr\)\);[^}]*grid-auto-rows: 1fr;/);
    // owner decision 2026-12-26: the grid in fine units (optionFit.ts gridUnits), so a short last row stretches
    expect(tiles).toMatch(/\.stg \.sg-grid \{\s*grid-template-columns: repeat\(var\(--units, var\(--cols, 2\)\), minmax\(0, 1fr\)\);\s*grid-auto-rows: 1fr;/);
    // the box around the grid scrolls; the grid itself has no height limit, which would squeeze its equal rows
    expect(tiles).toMatch(/\.stg \.sg-optwrap > \.sg-scroll \{[^}]*overflow-y: auto;[^}]*padding: 0\.55rem;\s*margin: -0\.55rem -0\.55rem 0;/);
    expect(stage + tiles).not.toMatch(/\.sg-grid(\[[^\]]*\])* \{[^}]*max-height/);
    // columns are the layout's (Dock.tsx, optionFit.ts), never a stylesheet guess per screen
    expect(tiles).not.toMatch(/--cols: [0-9]/);
    // more below: a labelled bar of its own; no card is faded
    expect(tiles).not.toMatch(/mask-image/);
    expect(tiles).toMatch(/\.stg \.sg-optwrap > \.sg-more \{[^}]*width: 100%;[^}]*border-radius: var\(--r-key\);[^}]*background: var\(--card\);/);
    // no orphan is centred or stretched over a row, no card lies on its side, none goes one per row
    for (const css of [stage, tiles]) {
      expect(css).not.toMatch(/justify-self: center|grid-column: 1 \/ -1/);
      expect(css).not.toMatch(/grid-template-columns: 1fr;/);
    }
    expect(tiles).not.toMatch(/\.sg-opt[^{]*\{[^}]*flex-direction: row/);
  });

  it("the card is the button on the page: one radius, padding and picture height; the name below, never cut or grey", () => {
    expect(tiles).toMatch(/\.stg \.sg-opt \{[^}]*flex-direction: column;[^}]*padding: 0\.6rem 0\.6rem 0\.8rem;[^}]*border-radius: var\(--r-tile\);[^}]*background: var\(--card\);/);
    // two layers, not three: no tray behind the cards
    expect(tiles).toMatch(/\.stg \.sg-dock\[data-d="opts"\] \{\s*background: none;\s*box-shadow: none;/);
    // the picture area: one height per screen times the size step, which grows with the text
    expect(tiles).toMatch(/\.stg \.sg-well \{[^}]*height: calc\(var\(--pic\) \* var\(--pf, 1\)\);/);
    expect(tiles).toMatch(/--pic: calc\(var\(--pic0\) \* var\(--pz\)\);/);
    expect(tiles).toMatch(/\.stg\[data-iz="1"\] \{\s*--pz: 1\.15;/);
    expect(tiles).toMatch(/\.stg\[data-iz="2"\] \{\s*--pz: 1\.3;/);
    // the pictures at one optical size and centre; the neutral marks as pebbles at the same size, in ink
    expect(tiles).toMatch(/\.stg \.sg-pic \{[^}]*transform: scale\(var\(--ps, 1\)\) translate\(var\(--pdx, 0%\), var\(--pdy, 0%\)\);/);
    expect(tiles).toMatch(/\.stg \.sg-tok \{[^}]*height: 72%;[^}]*border-radius: 50%;[^}]*box-shadow: none;[^}]*color: var\(--ink\);/);
    expect(tiles).not.toMatch(/data-glyph="dot"/);
    expect(tiles).not.toMatch(/line-clamp|text-overflow/);
    // every name in full ink: no grey "quiet" or keyboard names
    expect(tiles).not.toMatch(/sg-opt--quiet \.sg-lb|sg-opt--kb/);
    expect(tiles).toMatch(/\.stg \.sg-lb \{[^}]*color: var\(--ink\);[^}]*overflow-wrap: normal;[^}]*text-wrap: balance;/);
    expect(tiles).toMatch(/\.stg \.sg-grid\[data-break\]:not\(\[data-fit\]\) \.sg-lb \{\s*overflow-wrap: anywhere;/);
    // the keys below and the bar share one radius and the surface; a key's name never wraps (the keys stack)
    expect(tiles).toMatch(/\.sg-optfoot > :is\(\.sg-key, \.sg-live\) \{[^}]*border-radius: var\(--r-key\);[^}]*white-space: nowrap;/);
    expect(tiles).toMatch(/\.sg-optfoot \{\s*flex-wrap: wrap;/);
  });

  it("chosen, pressed, focus, reduced-motion, contrast and forced-colour states on the whole card", () => {
    // ONE border inside the edge, no outer halo: the chosen card keeps its size
    expect(tiles).toMatch(/\.stg \.sg-opt\[aria-pressed="true"\] \{[^}]*background: var\(--card-on\);[^}]*inset 0 0 0 0\.172rem var\(--sg-accent\),\s*0 10px/);
    expect(tiles).not.toMatch(/0 0 0 0\.25rem rgba\(26, 102, 224/);
    expect(tiles).toContain(".stg .sg-opt:active:not(:disabled) {");
    expect(tiles).toContain(":focus-visible");
    expect(tiles).toContain("prefers-reduced-motion: reduce");
    expect(tiles).toContain("prefers-contrast: more");
    expect(tiles).toContain("forced-colors: active");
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
  it("hotfix 1.0.0a: a native-style island: a pill that appears compact, springs open from itself and back, nothing travels", () => {
    const rest = { w: 92, h: 38 };
    const open = { w: 300, h: 52 };
    const k = notchKeyframes(rest, open);
    expect(k[0]).toMatchObject({ opacity: 0, offset: 0 });
    expect(k.at(-1)).toMatchObject({ opacity: 0, offset: 1 });
    expect(k.map((f) => f.width)).toEqual(["92px", "92px", "300px", "300px", "92px", "92px"]);
    expect(k.map((f) => f.height)).toEqual(["38px", "38px", "52px", "52px", "38px", "38px"]);
    // Always a pill: the radius is half the height at every frame.
    for (const f of k) expect(f.borderRadius).toBe(`${Math.round(Number(String(f.height).replace("px", "")) / 2)}px`);
    // It grows from itself (scale with the size), never a translation: no layout jump.
    for (const f of k) expect(String(f.transform)).toMatch(/^scale\([0-9.]+\)$/);
    expect(k[0]!.easing).toBe(ISLAND_SPRING);
    const offsets = k.map((f) => Number(f.offset));
    expect([...offsets].sort((a, b) => a - b)).toEqual(offsets);
  });

  it("a section's moment holds open to the end (no settle back)", () => {
    const k = notchKeyframes({ w: 92, h: 38 }, { w: 380, h: 56 }, true);
    expect(k.at(-2)).toMatchObject({ opacity: 1, width: "380px", height: "56px", borderRadius: "28px" });
    expect(k.at(-1)).toMatchObject({ opacity: 0, offset: 1 });
    for (const f of k) expect(String(f.transform)).not.toMatch(/translate/);
  });

  it("the island is a black pill centred under the top row, in the system font, on one line; reduced motion only fades", () => {
    const notch = css("notch.css");
    const main = /\.stg \.sg-chip\.sg-notch \{([^}]*)\}/.exec(notch)![1]!;
    expect(main).toMatch(/background: #000;/);
    expect(main).toMatch(/border-radius: 999px;/);
    expect(main).toMatch(/margin-inline: auto;/);
    expect(main).toMatch(/white-space: nowrap;/);
    expect(main).toMatch(/-apple-system, BlinkMacSystemFont/);
    expect(main).toMatch(/max-width: calc\(100vw - 1\.5rem\)/);
    expect(notch).toMatch(/@media \(prefers-reduced-motion: reduce\) \{\s*\.stg \.sg-chip\.sg-notch \{\s*transition: opacity/);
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
  it("Vida is heard through his own cached clip or, for a told confirmation, his live voice (decision 202); his line without either, and a host line the api gave Vela, are Vela's", () => {
    const q: Line = { id: 1, text: "İlacın adını hatırlıyor musunuz?", question: true, source: "followup" };
    expect(heardVoice("colleague", "/api/v1/clips/vida-1.mp3")).toBe("colleague");
    expect(heardVoice("colleague", q.clip)).toBe("vela");
    // Owner decision 202: a told confirmation has no clip; the api had Vida say it live (`tts` "vida"): his.
    expect(heardVoice("colleague", null, "vida")).toBe("colleague");
    // Hotfix 1.0.0a: a told confirmation with no video of Viva's is planned for Vela (`hostLine`); Vida says it: his.
    expect(heardVoice("vela", null, "vida")).toBe("colleague");
    expect(heardVoice("host", null, "vida")).toBe("colleague");
    expect(heardVoice("colleague", null, "vela")).toBe("vela");
    expect(heardVoice("host", q.clip)).toBe("host");
    expect(heardVoice("host", null, "vela")).toBe("vela");
    // Owner addendum 2026-12-22, item 7: her clip could not be played here and Vela said it live (#318).
    expect(heardVoice("host", "/api/v1/clips/viva-1.mp3", "vela")).toBe("vela");
    expect(heardVoice("host", "/api/v1/clips/viva-1.mp3")).toBe("host");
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

  it("Vida with her tablet, Vela as a small sound-wave badge with no face, both on the glass; never a picture", () => {
    const vida = render(<SpeakerCard speaker="vida" name="Vida" live level={() => 0} />).container.querySelector(".sg-who")!;
    expect(vida).toHaveAttribute("data-speaker", "vida");
    expect(vida).toHaveAttribute("data-live");
    expect(vida.querySelector(".tab")).not.toBeNull();
    expect(vida.querySelector(".sg-wave.is-live")).not.toBeNull();
    expect(vida.querySelector("img, video, svg")).toBeNull();
    const vela = render(<SpeakerCard speaker="vela" name="Vela soruyor" live={false} level={() => 0} />).container.querySelector(".sg-who")!;
    expect(vela).toHaveTextContent("Vela soruyor");
    expect(vela.querySelector(".av .wv i")).not.toBeNull();
    expect(vela.closest(".sg-glass.sg-cast")).toHaveAttribute("data-speaker", "vela");
    expect(vida.closest(".sg-glass.sg-cast")).toHaveAttribute("data-speaker", "vida");
    expect(vela.querySelector(".sg-wave.is-live")).toBeNull();
    expect(vela.querySelector("img, video, svg")).toBeNull();
  });
});
