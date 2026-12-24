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

describe("RB-51 claymorphic answer options", () => {
  const clay = css("clay.css");

  it("changes only the look: no size, grid or placement rule, so targets keep their ≥ 48 px", () => {
    for (const rule of ["min-height", "grid-template", "grid-column", "font-size"]) expect(clay).not.toContain(rule);
    // The only spacing rule gives the grid room for the shadows inside and takes it back outside.
    expect(clay).toContain("padding: 0.35rem 0.4rem 0.75rem;\n  margin: -0.35rem -0.4rem -0.75rem;");
    expect(clay.match(/\b(padding|margin)\s*:/g)).toHaveLength(2);
    // An icon-less tile shows a small accent bead, never the fallback as a solid black disc.
    expect(clay).toMatch(/\.sg-gl\[data-glyph="dot"\] \{\s*width: 1\.15rem;\s*height: 1\.15rem;\s*margin-block: 0\.4rem;\s*color: #c3d6f6;/);
  });

  it("has pressed, chosen, focus, reduced-motion, contrast and right-to-left states", () => {
    expect(clay).toContain(".sg-opt:active");
    expect(clay).toContain('.sg-opt[aria-pressed="true"]');
    expect(clay).toContain(".sg-opt--none[aria-pressed=\"true\"]::before");
    expect(clay).toContain(":focus-visible");
    expect(clay).toContain("prefers-reduced-motion: reduce");
    expect(clay).toContain("prefers-contrast: more");
    expect(clay).toContain('[dir="rtl"]');
  });

  it("is loaded after the stage it refines", () => {
    const layout = readFileSync(resolve(app, "layout.tsx"), "utf8");
    expect(layout.indexOf('"./clay.css"')).toBeGreaterThan(layout.indexOf('"./stage.css"'));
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
  it("Vida is heard through his own cached clip or, for a told confirmation, his live voice (decision 202); his line without either, and a host line the api gave Vela, are Vela's", () => {
    const q: Line = { id: 1, text: "İlacın adını hatırlıyor musunuz?", question: true, source: "followup" };
    expect(heardVoice("colleague", "/api/v1/clips/vida-1.mp3")).toBe("colleague");
    expect(heardVoice("colleague", q.clip)).toBe("vela");
    // Owner decision 202: a told confirmation has no clip; the api had Vida say it live (`tts` "vida"): his.
    expect(heardVoice("colleague", null, "vida")).toBe("colleague");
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
