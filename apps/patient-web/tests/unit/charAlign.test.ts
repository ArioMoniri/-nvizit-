import { describe, expect, it } from "vitest";
import { alignmentUrl, charAt, estimate, parseAlignment, positionAt, presentClock, presentMs, PRESENT_MAX_MS, project, sentenceStartMs, wordSpans, type CharTiming } from "@/lib/charAlign";
import fixture from "../fixtures/readalong.json";

/**
 * The letter-level read-along against the api's own aligner: the shared fixture is written by
 * services/inference/tests/test_voice_alignment.py (pack lines, their forced alignment, the letter it lights
 * at sampled times, and the estimate for the clip's length).
 */
type Clip = (typeof fixture.clips)[number];
const timingOf = (c: Clip): CharTiming => parseAlignment(c.alignment)!;

describe("charAlign: the same letters as the api's aligner", () => {
  it("reads every clip's timing file", () => {
    for (const c of fixture.clips) {
      const t = timingOf(c);
      expect(t.source).toBe("forced");
      expect(t.starts).toHaveLength(c.alignment.text.length);
    }
  });

  it("lights the letter the aligner says at each sampled time", () => {
    let probes = 0;
    for (const c of fixture.clips) {
      const t = timingOf(c);
      for (const [ms, want] of c.probes) {
        expect(charAt(t, ms!)).toBe(want);
        probes += 1;
      }
    }
    expect(probes).toBeGreaterThan(400);
  });

  it("estimates exactly as the api does (the on-prem voice, no timestamps)", () => {
    for (const c of fixture.clips) {
      const e = estimate(c.alignment.text, c.estimate.duration_ms);
      expect(e.source).toBe("estimated");
      expect(e.starts).toEqual(c.estimate.starts_ms);
      expect(e.ends).toEqual(c.estimate.ends_ms);
    }
  });

  it("refuses a file that is not a timing of its text", () => {
    const good = fixture.clips[0]!.alignment;
    expect(parseAlignment({ ...good, format: "x" })).toBeNull();
    expect(parseAlignment({ ...good, starts_ms: good.starts_ms.slice(1) })).toBeNull();
    expect(parseAlignment({ ...good, starts_ms: [...good.starts_ms].reverse() })).toBeNull();
    expect(parseAlignment({ ...good, source: "guessed" })).toBeNull();
    expect(parseAlignment(null)).toBeNull();
  });

  it("finds a clip's timing file next to it", () => {
    const sha = "ab".repeat(32);
    expect(alignmentUrl(`/api/v1/clips/${sha}.mp3?v=0123`)).toBe(`/api/v1/clips/${sha}.align.json`);
    expect(alignmentUrl("/api/v1/clips/fixture.mp3")).toBeNull();
  });
});

describe("charAlign: the spoken text's times on the shown text", () => {
  it("is the timing itself when the texts are the same", () => {
    const t = timingOf(fixture.clips[1]!);
    expect(project(t, t.text)).toBe(t);
  });

  it("puts a number said as words on the digits shown, in order, never ahead of the voice", () => {
    const spoken = fixture.clips[0]!.alignment.text; // "… başladı ve yirmi dakikadan uzun sürdü mü?"
    const shown = "Göğüs ağrınız dinlenirken başladı ve 20 dakikadan uzun sürdü mü?";
    expect(spoken).toContain("yirmi");
    const t = timingOf(fixture.clips[0]!);
    const p = project(t, shown);
    expect(p.text).toBe(shown);
    expect(p.starts).toEqual([...p.starts].sort((a, b) => a - b));
    // the digits take the time "yirmi" is said
    const yirmi = spoken.indexOf("yirmi");
    const twenty = shown.indexOf("20");
    expect(p.starts[twenty]).toBe(t.starts[yirmi]);
    expect(p.starts[twenty + 1]!).toBeLessThan(t.starts[spoken.indexOf(" dakikadan")]!);
    // a matched word keeps its letters' own times
    const dk = shown.indexOf("dakikadan");
    expect(p.starts[dk]).toBe(t.starts[spoken.indexOf("dakikadan")]);
    // capital or not, punctuation or not, the words still meet
    const upper = project(t, spoken.toLocaleUpperCase("tr"));
    expect(upper.starts[spoken.indexOf("uzun")]).toBe(t.starts[spoken.indexOf("uzun")]);
  });

  it("names the word and the letters being said, and the sentence", () => {
    const text = "Bir. İki üç.";
    const t = estimate(text, 3000);
    const spans = wordSpans(text);
    const at = t.starts[text.indexOf("ü")]! + 1;
    const p = positionAt(t, at, spans, [0, 5]);
    expect(text.slice(...p.word!)).toBe("üç.");
    expect(p.sentence).toBe(1);
    expect(p.now[0]).toBe(text.indexOf("ü"));
    expect(p.now[1]).toBeGreaterThanOrEqual(p.now[0]);
    expect(positionAt(t, 0, spans, [0, 5]).char).toBe(-1);
    // before the first letter's start, nothing is lit, even inside the look-ahead (readalong right-letter, v1.0.1)
    const early = positionAt(t, t.starts[0]! - 1, spans, [0, 5]);
    expect(early.char).toBe(-1);
    expect(early.now[1]).toBeLessThan(early.now[0]);
    expect(sentenceStartMs(t, 4)).toBe(t.starts[5]);
  });

  it("draws a frame's letters for the moment it is seen: a frame ahead, capped, never past the end (readalong in-step, v1.0.1)", () => {
    expect(presentMs(1000, null, 1, 5000)).toBe(1000);
    expect(presentMs(1000, 16, 1, 5000)).toBe(1016);
    expect(presentMs(1000, 200, 1, 5000)).toBe(1000 + PRESENT_MAX_MS);
    expect(presentMs(1000, 20, 1.5, 5000)).toBe(1030);
    expect(presentMs(4990, 40, 1, 5000)).toBe(5000);
    expect(presentMs(1000, 30, 1, Number.NaN)).toBe(1030);
  });

  it("a 50 ms frame at the clip's start lights nothing before the first letter is due, at every voice speed (C-MED v1.0.1)", () => {
    const text = "Bir iki.";
    const starts = Array.from(text, (_, k) => 150 + k * 52);
    const t: CharTiming = { source: "provider", text, starts, ends: starts.map((s) => s + 52) };
    const spans = wordSpans(text);
    for (const rate of [0.8, 1, 1.2, 1.6]) {
      // every frame worked out before the first letter's start less the most a frame is drawn ahead
      for (let ms = 0; ms + PRESENT_MAX_MS * rate < starts[0]!; ms += 5) {
        const p = positionAt(t, presentMs(ms, 50, rate, 5000), spans, [0]);
        expect(p.char).toBe(-1);
        expect(p.now[1]).toBeLessThan(p.now[0]);
      }
      // the clip's very first frame (no frame before it) is drawn for the clock as it is: nothing lit
      expect(positionAt(t, presentMs(0, null, rate, 5000), spans, [0]).char).toBe(-1);
      // and never more than one 50 ms frame of wall time ahead of the voice
      expect(presentMs(400, 50, rate, 5000) - 400).toBeLessThanOrEqual(PRESENT_MAX_MS * rate);
    }
  });

  it("the time drawn never goes back while the clip goes forward, only on a seek (readalong: the letters only move forward)", () => {
    const c = presentClock();
    expect(c(1000, 50, 1, 5000)).toBe(1050);
    // a short frame right after a long one: the clock moved 10 ms, the frame ahead shrank from 50 to 16 ms
    expect(c(1010, 16, 1, 5000)).toBe(1050);
    expect(c(1060, 16, 1, 5000)).toBe(1076);
    // a seek back (read again from a sentence): it follows the clip down
    expect(c(200, 16, 1, 5000)).toBe(216);
  });

  it("a long frame at the clip's start, drawn ahead through the reading's clock, lights nothing before letter 0 is due (C-MED v1.0.1)", () => {
    const text = "Bir iki.";
    const starts = Array.from(text, (_, k) => 150 + k * 52);
    const t: CharTiming = { source: "provider", text, starts, ends: starts.map((s) => s + 52) };
    const spans = wordSpans(text);
    for (const rate of [0.5, 0.8, 1, 1.2, 1.6]) {
      for (const frame of [50, 120, 250, 1000]) {
        const c = presentClock();
        expect(positionAt(t, c(0, null, rate, 5000), spans, [0]).char).toBe(-1);
        // a long frame is drawn at most 50 ms of wall time ahead: still nothing lit while that lands before letter 0
        for (let ms = 5; ms + PRESENT_MAX_MS * rate < starts[0]!; ms += 5) {
          const p = positionAt(t, c(ms, frame, rate, 5000), spans, [0]);
          expect(p.char).toBe(-1);
          expect(p.now[1]).toBeLessThan(p.now[0]);
        }
      }
    }
  });
});

