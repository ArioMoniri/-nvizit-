import { describe, expect, it, vi } from "vitest";
import { READ_SYLLABLES_PER_S, atRate, normal, pauseAfter, readingGuide, readingMs, readingWeights, spread, syllables, wordAt, wordsOf } from "@/stage/readAlong";
import type { WordTiming } from "@/stage/scene";

/** RB-64b: the word lit while the story is read, from the clip's position or the reading guide. */
const SENTENCE = "Üç gündür, başım ağrıyor. 2 kez kustum!";

describe("the alignment", () => {
  it("weighs a word by its syllables and the pause after it, as the api does", () => {
    const words = wordsOf(SENTENCE);
    // The same weights as services/api/tests/test_research_timing.py.
    expect(words.map(syllables)).toEqual([1, 2, 2, 3, 2, 1, 2]);
    expect(words.map(pauseAfter)).toEqual([0, 1, 0, 2, 0, 0, 2]);
    expect(readingWeights(words)).toEqual([1, 3, 2, 5, 2, 1, 4]);
    expect(syllables("—")).toBe(1);
    expect(pauseAfter("dedi.”")).toBe(2);
    expect(normal("Şikâyetiniz,")).toBe("sikayetiniz");
    expect(normal("İLAÇ")).toBe("ilac");
    expect(normal("IŞIK")).toBe("ısık");
  });

  it("shares the length out in order, the same times as the api's proportional alignment", () => {
    const timed = spread(wordsOf(SENTENCE), 1600);
    expect(timed.map((t) => [t.start_ms, t.end_ms])).toEqual([
      [0, 89],
      [89, 356],
      [356, 533],
      [533, 978],
      [978, 1156],
      [1156, 1244],
      [1244, 1600],
    ]);
    expect(timed.map((t) => t.word_index)).toEqual([0, 1, 2, 3, 4, 5, 6]);
    expect(spread([], 1000)).toEqual([]);
  });

  it("lights the last word that has started: none before the first, the last one after the end", () => {
    const timed = spread(wordsOf(SENTENCE), 1600);
    expect(wordAt(timed, -1)).toBe(-1);
    expect(wordAt(timed, 0)).toBe(0);
    expect(wordAt(timed, 88)).toBe(0);
    expect(wordAt(timed, 89)).toBe(1);
    expect(wordAt(timed, 1000)).toBe(4);
    expect(wordAt(timed, 99_999)).toBe(6);
    expect(wordAt([], 500)).toBe(-1);
  });
});

describe("the voice speed", () => {
  const timed = spread(wordsOf(SENTENCE), 1600);

  it.each([0.8, 1.0, 1.2, 1.6])("a clip's word times fall on the wall clock divided by the rate (%s)", (rate) => {
    const wall = atRate(timed, rate);
    wall.forEach((w, i) => {
      expect(w.start_ms).toBe(Math.round(timed[i]!.start_ms / rate));
      expect(w.end_ms).toBe(Math.round(timed[i]!.end_ms / rate));
    });
    // The clip's own position (media time) lights the same word at any speed: after `wallMs` of playing at
    // `rate` the clip is at `wallMs * rate`, and the word lit there is the word the wall-clock times give.
    for (const wallMs of [0, 150, 400, 700, 900]) expect(wordAt(timed, wallMs * rate)).toBe(wordAt(wall, wallMs));
  });

  it("a nonsense rate is speed 1", () => {
    expect(atRate(timed, 0)).toEqual(timed);
    expect(atRate(timed, Number.NaN)).toEqual(timed);
  });

  it("the guide's length: the syllables at a calm reading pace, shorter as the voice speeds up", () => {
    const words = wordsOf(SENTENCE);
    expect(readingMs(words, 1)).toBe(Math.round((18 / READ_SYLLABLES_PER_S) * 1000));
    expect(readingMs(words, 1.6)).toBeLessThan(readingMs(words, 1.2));
    expect(readingMs(words, 0.8)).toBeGreaterThan(readingMs(words, 1.2));
    expect(readingMs(words, 0.8) / readingMs(words, 1.6)).toBeCloseTo(2, 2);
  });
});

describe("the reading guide at the table", () => {
  const take = { sessionId: "s1", n: 2, storySha256: "a".repeat(64), text: SENTENCE };
  const flush = () => new Promise((r) => setTimeout(r, 0));

  it("asks the api once for the take's times over its length at the patient's speed, then lights each word on time", async () => {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "performance"] });
    try {
      const asked: unknown[] = [];
      const guide = readingGuide({
        rate: () => 1.6,
        align: async (sid, body) => {
          asked.push([sid, body]);
          return { words: [0, 1, 2].map((i) => ({ word_index: i, start_ms: i * 300, end_ms: i * 300 + 250 })) };
        },
      });
      const seen: WordTiming[] = [];
      const stop = guide.subscribe(take, (e) => seen.push(e));
      expect(asked).toEqual([["s1", { story_sha256: take.storySha256, n: 2, duration_ms: readingMs(wordsOf(SENTENCE), 1.6) }]]);
      await vi.advanceTimersByTimeAsync(10);
      expect(seen.map((e) => e.word_index)).toEqual([0]);
      await vi.advanceTimersByTimeAsync(300);
      expect(seen.map((e) => e.word_index)).toEqual([0, 1]);
      stop();
      await vi.advanceTimersByTimeAsync(1000);
      expect(seen.map((e) => e.word_index)).toEqual([0, 1]);
    } finally {
      vi.useRealTimers();
    }
  });

  it("without the api's answer it shares the length out here; with no text or hash it lights nothing", async () => {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "performance"] });
    try {
      const guide = readingGuide({ rate: () => 1, align: () => Promise.reject(new Error("403")) });
      const seen: number[] = [];
      guide.subscribe(take, (e) => seen.push(e.word_index));
      await vi.advanceTimersByTimeAsync(readingMs(wordsOf(SENTENCE), 1) + 10);
      expect(seen).toEqual([0, 1, 2, 3, 4, 5, 6]);
      const none: number[] = [];
      guide.subscribe({ sessionId: "s1", n: 1 }, (e) => none.push(e.word_index));
      guide.subscribe({ ...take, text: "  " }, (e) => none.push(e.word_index));
      await vi.advanceTimersByTimeAsync(10_000);
      expect(none).toEqual([]);
    } finally {
      vi.useRealTimers();
    }
    await flush();
  });

  it("ignores word indexes that are not the sentence's", async () => {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "performance"] });
    try {
      const guide = readingGuide({ rate: () => 1, align: async () => ({ words: [{ word_index: 40, start_ms: 0, end_ms: 1 }, { word_index: -1, start_ms: 0, end_ms: 1 }, { word_index: 1, start_ms: 5, end_ms: 9 }] }) });
      const seen: number[] = [];
      guide.subscribe(take, (e) => seen.push(e.word_index));
      await vi.advanceTimersByTimeAsync(50);
      expect(seen).toEqual([1]);
    } finally {
      vi.useRealTimers();
    }
  });
});
