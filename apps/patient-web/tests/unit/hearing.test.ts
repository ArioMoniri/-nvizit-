import { describe, expect, it } from "vitest";
import { Backchannel, FRAME_MS, Framer, Vad, distanceOf, qualityOf, type VadState } from "@/lib/vad";
import { canonicalNumbers, digitsToWords, dropScaleEcho, wordsToDigits } from "@/lib/numbersTr";
import { readNumber } from "@/chat/answer";
import { distanceHint, hearingLine } from "@/stage/hearing";
import { initialMascot, mascotReducer, frame, MANIFEST, type MascotSettings } from "@/stage/mascot";
import { ANSWER_MAX_MS, COMMIT_PAUSE_MS, ECHO_TAIL_MS, initialTurn, isAsideEcho, phaseOf, turnReducer, type TurnSettings, type TurnState } from "@/stage/turn";
import type { Question } from "@/lib/schemas";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { DICTS, LANGS } from "@/i18n";
import { DEFAULT_PRESENTATION, Presentation } from "@/lib/presentation";

const RATE = 16000;
const N = (RATE * FRAME_MS) / 1000;

/** Deterministic white noise (a small LCG + Box-Muller) of RMS `db` dBFS. */
function noise(seconds: number, db: number, seed = 7): Float32Array {
  const out = new Float32Array(Math.round(seconds * RATE));
  let s = seed;
  const rnd = () => ((s = (s * 1664525 + 1013904223) >>> 0) + 0.5) / 2 ** 32;
  const sigma = 10 ** (db / 20);
  for (let i = 0; i < out.length; i += 2) {
    const r = Math.sqrt(-2 * Math.log(rnd()));
    const a = 2 * Math.PI * rnd();
    out[i] = sigma * r * Math.cos(a);
    if (i + 1 < out.length) out[i + 1] = sigma * r * Math.sin(a);
  }
  return out;
}

/** A voiced, speech-like sound: harmonics of 140 Hz (amplitude 1/h) at RMS `db` dBFS. */
function voice(seconds: number, db: number): Float32Array {
  const out = new Float32Array(Math.round(seconds * RATE));
  const power = [1, 2, 3, 4].reduce((p, h) => p + 0.5 / (h * h), 0);
  const amp = 10 ** (db / 20) / Math.sqrt(power);
  for (let i = 0; i < out.length; i++) {
    const t = i / RATE;
    let v = 0;
    for (let h = 1; h <= 4; h++) v += Math.sin(2 * Math.PI * 140 * h * t + h) / h;
    out[i] = amp * v;
  }
  return out;
}

const join = (...parts: Float32Array[]) => {
  const out = new Float32Array(parts.reduce((n, p) => n + p.length, 0));
  let at = 0;
  for (const p of parts) {
    out.set(p, at);
    at += p.length;
  }
  return out;
};
const add = (a: Float32Array, b: Float32Array) => a.map((v, i) => v + (b[i] ?? 0));

/** Run the detector and the nod over `audio`, in 20 ms frames; what it decided, frame by frame. */
function listen(audio: Float32Array) {
  const vad = new Vad();
  const bc = new Backchannel();
  const states: VadState[] = [];
  const nods: number[] = [];
  for (let i = 0; i + N <= audio.length; i += N) {
    const st = vad.step(audio.subarray(i, i + N));
    states.push(st);
    if (bc.step(st, (i / RATE) * 1000)) nods.push((i / RATE) * 1000);
  }
  return { states, nods, ended: states.flatMap((s) => (s.ended ? [s.ended] : [])) };
}

describe("voice activity: speech, not loudness, moves her", () => {
  it("silence: no speech and no nod, however long", () => {
    const { states, nods } = listen(new Float32Array(RATE * 10));
    expect(states.some((s) => s.speech)).toBe(false);
    expect(nods).toEqual([]);
  });

  it("a quiet room and a loud hiss: no speech and no nod", () => {
    const { states, nods } = listen(join(noise(3, -60), noise(3, -20, 11)));
    expect(states.some((s) => s.speech)).toBe(false);
    expect(nods).toEqual([]);
  });

  it("speech: heard while it lasts, and she nods once at the pause after a phrase", () => {
    const room = () => noise(0.6, -55, 3);
    const audio = join(room(), add(voice(2, -24), noise(2, -55, 4)), room(), add(voice(0.5, -24), noise(0.5, -55, 5)), room());
    const { states, nods, ended } = listen(audio);
    const speechMs = states.filter((s) => s.speech).length * FRAME_MS;
    // 2.5 s of voice, plus the hangover of each stretch.
    expect(speechMs).toBeGreaterThan(2300);
    expect(speechMs).toBeLessThan(3200);
    // One nod, at the pause after the 2 s phrase (never after the short one: 0.5 s is not a phrase).
    expect(nods).toHaveLength(1);
    expect(nods[0]!).toBeGreaterThan(2600);
    expect(nods[0]!).toBeLessThan(3000);
    expect(ended).toHaveLength(2);
  });

  it("measures level and SNR of a stretch of speech within 2 dB", () => {
    for (const snr of [25, 15, 10]) {
      const { ended } = listen(join(noise(1, -24 - snr, 1), add(voice(2, -24), noise(2, -24 - snr, 2)), noise(0.5, -24 - snr, 3)));
      expect(ended).toHaveLength(1);
      expect(ended[0]!.snrDb).toBeGreaterThan(snr - 2);
      expect(ended[0]!.snrDb).toBeLessThan(snr + 2);
      expect(Math.abs(ended[0]!.rmsDb - 10 * Math.log10(10 ** -2.4 + 10 ** ((-24 - snr) / 10)))).toBeLessThan(1);
    }
  });

  it("the nod waits its gap: two phrases close together give one nod", () => {
    const room = () => noise(0.4, -55, 9);
    const phrase = () => add(voice(1.5, -24), noise(1.5, -55, 10));
    const { nods } = listen(join(room(), phrase(), room(), phrase(), room()));
    expect(nods).toHaveLength(1);
  });

  it("frames a block of any size into 20 ms frames, keeping the rest", () => {
    const f = new Framer(48000);
    const sizes = [...f.frames(new Float32Array(4096))].map((x) => x.length);
    expect(sizes).toEqual(Array(4).fill(960));
    expect([...f.frames(new Float32Array(4096))]).toHaveLength(4);
  });
});

/** A sine of `hz` at peak `amp`, `seconds` long. */
const sine = (seconds: number, hz: number, amp: number) => Float32Array.from({ length: Math.round(seconds * RATE) }, (_, i) => amp * Math.sin((2 * Math.PI * hz * i) / RATE));
/** A patient monitor's beep, as Chromium's fake microphone plays it: 60 ms of 400 Hz then a fading tail, twice a second. */
function beeps(seconds: number, amp = 0.3, hz = 400): Float32Array {
  const out = new Float32Array(Math.round(seconds * RATE));
  for (let i = 0; i < out.length; i++) {
    const t = (i / RATE) % 0.5;
    const env = t < 0.06 ? 1 : Math.exp(-(t - 0.06) / 0.03);
    out[i] = amp * env * Math.sin((2 * Math.PI * hz * i) / RATE);
  }
  return out;
}
/**
 * Chromium's fake microphone, as captured from it (the e2e default): a 400 Hz square-ish beep, its odd
 * harmonics (1.2, 2, 2.8, 3.6 kHz) at 1/h, 60 ms then a fading tail, twice a second.
 */
function squareBeeps(seconds: number, amp = 0.3): Float32Array {
  const out = new Float32Array(Math.round(seconds * RATE));
  for (let i = 0; i < out.length; i++) {
    const t = (i / RATE) % 0.5;
    const env = t < 0.06 ? 1 : Math.exp(-(t - 0.06) / 0.03);
    let v = 0;
    for (let h = 1; h <= 11; h += 2) v += Math.sin((2 * Math.PI * 400 * h * i) / RATE) / h;
    out[i] = amp * env * v;
  }
  return out;
}
/** A medium-priority alarm: three 150 ms pulses (880 Hz with two overtones), 100 ms apart, every 2.5 s. */
function alarm(seconds: number, amp = 0.2): Float32Array {
  const out = new Float32Array(Math.round(seconds * RATE));
  for (let i = 0; i < out.length; i++) {
    const t = (i / RATE) % 2.5;
    const on = t < 0.75 && t % 0.25 < 0.15;
    if (!on) continue;
    const x = (2 * Math.PI * 880 * i) / RATE;
    out[i] = amp * (Math.sin(x) + 0.5 * Math.sin(2 * x) + 0.33 * Math.sin(3 * x));
  }
  return out;
}
/** The mains hum: 50 Hz and its overtones, steady. */
const hum = (seconds: number, amp = 0.1) =>
  Float32Array.from({ length: Math.round(seconds * RATE) }, (_, i) => amp * [1, 2, 3, 4].reduce((v, h) => v + Math.sin((2 * Math.PI * 50 * h * i) / RATE) / h, 0));
/** The hearing kit's voice (e2e hearingKit `voiceWav`): six harmonics of 140 Hz at syllable rate, peak `peak`. */
const kitVoice = (seconds: number, peak: number) =>
  Float32Array.from({ length: Math.round(seconds * RATE) }, (_, i) => {
    const t = i / RATE;
    let v = 0;
    for (let h = 1; h <= 6; h++) v += Math.sin(2 * Math.PI * 140 * h * t + h) / h;
    return Math.max(-1, Math.min(1, v * (0.4 + 0.6 * Math.max(0, Math.sin(2 * Math.PI * 4 * t))) * peak));
  });
/** An older man's quiet voice: 95 Hz with a steep tilt (1/h²) and a little jitter, at RMS `db`. */
function oldVoice(seconds: number, db: number): Float32Array {
  const out = new Float32Array(Math.round(seconds * RATE));
  let phase = 0;
  for (let i = 0; i < out.length; i++) {
    const t = i / RATE;
    phase += (2 * Math.PI * 95 * (1 + 0.03 * Math.sin(2 * Math.PI * 3 * t))) / RATE;
    let v = 0;
    for (let h = 1; h <= 8; h++) v += Math.sin(h * phase) / (h * h);
    out[i] = v * (0.5 + 0.5 * Math.max(0, Math.sin(2 * Math.PI * 3.5 * t)));
  }
  const rms = Math.sqrt(out.reduce((p, v) => p + v * v, 0) / out.length);
  const k = 10 ** (db / 20) / rms;
  return out.map((v) => v * k);
}
const speechOf = (audio: Float32Array) => listen(audio).states.filter((s) => s.speech).length * FRAME_MS;

describe("a beep, a tone, an alarm or a hum is not a voice (a hospital is full of them)", () => {
  const room = (s: number) => noise(s, -60, 21);
  it("a monitor beeping twice a second (Chromium's fake microphone): never speech", () => {
    expect(speechOf(add(beeps(6), room(6)))).toBe(0);
  });
  it("Chromium's fake microphone, a square-wave beep with its odd harmonics: never speech", () => {
    expect(speechOf(add(squareBeeps(6), room(6)))).toBe(0);
  });
  it("a 1 kHz tone, held: never speech", () => {
    expect(speechOf(add(sine(5, 1000, 0.1), room(5)))).toBe(0);
  });
  it("a monitor's alarm (three pulses of a harmonic tone, every 2.5 s): never speech", () => {
    expect(speechOf(add(alarm(7.5), room(7.5)))).toBe(0);
  });
  it("white noise, soft or loud: never speech", () => {
    expect(speechOf(noise(4, -30, 23))).toBe(0);
    expect(speechOf(noise(4, -12, 29))).toBe(0);
  });
  it("the mains hum: never speech", () => {
    expect(speechOf(add(hum(5), room(5)))).toBe(0);
  });
  it("a voice is still a voice: the hearing kit's voices, loud and very quiet, and an older man's quiet voice", () => {
    for (const v of [kitVoice(1.2, 0.3), kitVoice(1.2, 0.004)]) {
      const ms = speechOf(join(new Float32Array(RATE * 0.4), v, new Float32Array(RATE)));
      expect(ms).toBeGreaterThan(900);
      expect(ms).toBeLessThan(1700);
    }
    const ms = speechOf(join(room(0.5), add(oldVoice(2, -45), room(2)), room(1)));
    expect(ms).toBeGreaterThan(1600);
    expect(ms).toBeLessThan(2500);
  });
  it("a voice over the beeps is heard, and the stretch still ends when the voice does", () => {
    const voiceThenBeeps = add(join(room(0.5), kitVoice(1.2, 0.3), new Float32Array(RATE * 3.3)), add(squareBeeps(5, 0.2), room(5)));
    const { states, ended } = listen(voiceThenBeeps);
    const speech = states.flatMap((s, i) => (s.speech ? [i * FRAME_MS] : []));
    expect(speech.length * FRAME_MS).toBeGreaterThan(900);
    // The voice ends at 1.7 s; the hangover is 200 ms; after that the beeps never reopen it.
    expect(Math.max(...speech)).toBeLessThan(2100);
    expect(ended).toHaveLength(1);
  });
});

describe("hearing: the distance hint and her line", () => {
  it("too far, good, too close from level and SNR", () => {
    expect(distanceOf({ rmsDb: -45, snrDb: 30, clippingPct: 0 })).toBe("far");
    expect(distanceOf({ rmsDb: -30, snrDb: 6, clippingPct: 0 })).toBe("far");
    expect(distanceOf({ rmsDb: -22, snrDb: 25, clippingPct: 0 })).toBe("good");
    expect(distanceOf({ rmsDb: -4, snrDb: 30, clippingPct: 0 })).toBe("close");
    expect(distanceOf({ rmsDb: -12, snrDb: 30, clippingPct: 4 })).toBe("close");
    expect(qualityOf({ rmsDb: -20, snrDb: 6, clippingPct: 0 })).toBe("poor");
  });

  it("each poor verdict has its line; a good one has none", () => {
    expect(hearingLine({ quality: "good", distance: "good", reason: "ok" })).toBeNull();
    expect(hearingLine({ quality: "poor", distance: "far", reason: "quiet" })).toBe("hearing_quiet");
    // A far voice for another reason, and the booth's own far reading (no reason), still ask her to come closer.
    expect(hearingLine({ quality: "poor", distance: "far", reason: "noisy" })).toBe("hearing_far");
    expect(hearingLine({ quality: "poor", distance: "far" })).toBe("hearing_far");
    expect(hearingLine({ quality: "poor", distance: "close", reason: "clipped" })).toBe("hearing_close");
    expect(hearingLine({ quality: "poor", distance: "good", reason: "noisy" })).toBe("hearing_noisy");
    expect(hearingLine({ quality: "poor", distance: "good", reason: "low_confidence" })).toBe("hearing_unclear");
    expect(distanceHint({ quality: "good", distance: "good" })).toBeNull();
    expect(distanceHint({ quality: "poor", distance: "far" })).toBe("far");
  });

  it("she nods while taking notes and leans in to hear even after a red flag, never smiles then", () => {
    const settings: MascotSettings = { clips: true, penSound: false, penVolume: 0, rate: 1 };
    const writing = mascotReducer(initialMascot, { type: "turn", phase: "hearing" });
    expect(writing.playing).toBe("listening_notes");
    expect(mascotReducer(writing, { type: "react", clip: "nod", has: true }).reaction).toBe("nod");
    const serious = mascotReducer(initialMascot, { type: "serious" });
    expect(mascotReducer(serious, { type: "react", clip: "nod", has: true }).reaction).toBeNull();
    const lean = mascotReducer(serious, { type: "react", clip: "lean_in", has: true });
    expect(lean.reaction).toBe("lean_in");
    // Her own clip, once, short (filmed 2026-12-23).
    const f = frame(lean, settings);
    expect(f.src).toBe("/stage/clips/lean_in.mp4");
    expect(f.loop).toBe(false);
    expect((f.to ?? MANIFEST.clips.lean_in!.duration) - f.from).toBeLessThan(2.5);
    // Without it in the manifest, her turn back toward the patient stands in, a short part of it.
    const rest = Object.fromEntries(Object.entries(MANIFEST.clips).filter(([k]) => k !== "lean_in" && k !== "cup_ear"));
    const g = frame(lean, settings, { ...MANIFEST, clips: rest as typeof MANIFEST.clips });
    expect(g.src).toBe("/stage/clips/lookback.mp4");
    expect(g.loop).toBe(false);
    expect((g.to ?? 0) - g.from).toBeLessThan(2.5);
  });
});

describe("voice turn: the detector decides when the patient speaks", () => {
  const settings: TurnSettings = { colleagueMode: "off", handoverLine: "", returnLine: "", bargeIn: true };
  const asking: TurnState = { ...initialTurn, expects: true };
  it("a loud room is not the patient: no hearing pose without detected speech", () => {
    let st = asking;
    for (let i = 0; i < 10; i++) st = turnReducer(st, { type: "level", level: 0.9, speech: false, at: i * 60, settings });
    expect(st.voiced).toBe(false);
    expect(phaseOf(st)).toBe("listening");
  });
  it("detected speech, even soft, is the patient", () => {
    const st = turnReducer(asking, { type: "level", level: 0.08, speech: true, at: 0, settings });
    expect(st.voiced).toBe(true);
    expect(phaseOf(st)).toBe("hearing");
  });
  it("what was heard poorly is dropped unsent", () => {
    const st = turnReducer({ ...asking, heard: "hıı", lastVoiceAt: 0 }, { type: "drop" });
    expect(st.heard).toBe("");
    expect(turnReducer(st, { type: "tick", at: 10_000 }).outbox).toBeNull();
  });
});

describe("the answer's safety net: no sound holds an answer open", () => {
  const settings: TurnSettings = { colleagueMode: "off", handoverLine: "", returnLine: "", bargeIn: true };
  const asking: TurnState = { ...initialTurn, expects: true };
  /** The turn over `ms` of time: a level reading every 20 ms (`speech(at)`), the words at `wordsAt`, a tick every 200 ms. */
  function run(ms: number, speech: (at: number) => boolean, words: [number, string][], opts: { story?: boolean; maxMs?: number } = {}) {
    let st = asking;
    let sentAt: number | null = null;
    for (let at = 0; at <= ms && sentAt === null; at += 20) {
      st = turnReducer(st, { type: "level", level: 0.5, speech: speech(at), at, settings });
      for (const [w, text] of words) if (w === at) st = turnReducer(st, { type: "heard", text, at, settings });
      if (at % 200 === 0) st = turnReducer(st, { type: "tick", at, ...opts });
      if (st.outbox !== null) sentAt = at;
    }
    return { st, sentAt };
  }
  it("a patient's pause still ends the answer, as before", () => {
    const { st, sentAt } = run(10_000, (at) => at < 1500, [[1600, "hayır"]]);
    expect(st.outbox).toBe("hayır");
    expect(sentAt!).toBeGreaterThanOrEqual(1600 + COMMIT_PAUSE_MS);
    expect(sentAt!).toBeLessThan(1600 + COMMIT_PAUSE_MS + 300);
  });
  it("the patient speaking on is never cut early, even with the same words: only the length cap ends it", () => {
    const { st, sentAt } = run(30_000, () => true, [[1600, "hayır"]]);
    expect(st.outbox).toBe("hayır");
    expect(sentAt!).toBeGreaterThanOrEqual(ANSWER_MAX_MS);
    expect(sentAt!).toBeLessThan(ANSWER_MAX_MS + 300);
  });
  it("words that keep changing over a sound that never stops: the answer ends at its length cap (voice.answer_max_s)", () => {
    const words: [number, string][] = Array.from({ length: 40 }, (_, i) => [1000 + i * 1000, `söz ${"ve ".repeat(i)}`.trim()]);
    const { st, sentAt } = run(60_000, () => true, words);
    expect(st.outbox).not.toBeNull();
    expect(sentAt!).toBeGreaterThanOrEqual(ANSWER_MAX_MS);
    expect(sentAt!).toBeLessThan(ANSWER_MAX_MS + 300);
    // The cap is the pod's setting.
    expect(run(60_000, () => true, words, { maxMs: 8000 }).sentAt!).toBeLessThan(8300);
  });
  it("a voice with no words long before the answer does not start the cap's clock (T3-VERIFY D1)", () => {
    const words: [number, string][] = [
      [25_600, "hayır"],
      [26_400, "hayır hiç"],
      [27_200, "hayır hiç yayılmıyor"],
    ];
    const { st, sentAt } = run(40_000, (at) => at < 500 || (at >= 25_000 && at < 28_000), words);
    expect(st.outbox).toBe("hayır hiç yayılmıyor");
    // The usual pause after the voice ends at 28 s, never the cap at the first word.
    expect(sentAt!).toBeGreaterThanOrEqual(28_000 + COMMIT_PAUSE_MS);
    expect(sentAt!).toBeLessThan(28_000 + COMMIT_PAUSE_MS + 300);
  });
  it("the open story gets four times the cap", () => {
    expect(run(60_000, () => true, [[1600, "üç gündür başım ağrıyor"]], { story: true }).sentAt).toBeNull();
    const words: [number, string][] = Array.from({ length: 100 }, (_, i) => [1000 + i * 1000, `söz ${"ve ".repeat(i)}`.trim()]);
    const { sentAt } = run(120_000, () => true, words, { story: true });
    expect(sentAt!).toBeGreaterThanOrEqual(4 * ANSWER_MAX_MS);
    expect(sentAt!).toBeLessThan(4 * ANSWER_MAX_MS + 300);
  });
  it("a voice over a monitor's beeps: the detector hears the voice, and the answer ends at the pause after it", () => {
    const audio = add(join(noise(0.5, -60, 41), kitVoice(1.2, 0.3), new Float32Array(RATE * 6.3)), add(squareBeeps(8, 0.2), noise(8, -60, 43)));
    const vad = new Vad();
    let st = asking;
    let sentAt: number | null = null;
    for (let i = 0, at = 0; i + N <= audio.length && sentAt === null; i += N, at += FRAME_MS) {
      const v = vad.step(audio.subarray(i, i + N));
      st = turnReducer(st, { type: "level", level: 0.5, speech: v.speech, at, settings });
      // The speech service's words come back at the end of the utterance.
      if (at === 1800) st = turnReducer(st, { type: "heard", text: "hayır", at, settings });
      if (at % 200 === 0) st = turnReducer(st, { type: "tick", at });
      if (st.outbox !== null) sentAt = at;
    }
    expect(st.outbox).toBe("hayır");
    // The voice ends at 1.7 s, the detector's hangover 0.2 s, then the usual 1.8 s pause: never the safety net.
    expect(sentAt!).toBeLessThan(1700 + 200 + COMMIT_PAUSE_MS + 400);
  });
});

describe("numbers: words and digits mean the same (the speech round trip's misses)", () => {
  const misses: [string, string][] = [
    ["Ağrınızı sıfır ile on arasında puanlar mısınız?", "Ağrınızı 0 ile 10 arasında puanlar mısınız?"],
    ["Ağrım yedi.", "Ağrım 7."],
    ["Ateşim otuz dokuz derece.", "Ateşim 39 derece."],
  ];
  it.each(misses)("%s ↔ %s", (said, heard) => {
    expect(wordsToDigits(said)).toBe(heard);
    expect(digitsToWords(heard)).toBe(said);
    expect(canonicalNumbers(said)).toBe(canonicalNumbers(heard));
  });

  it("reads compound numbers and keeps what is not surely one", () => {
    expect(wordsToDigits("iki yüz otuz dokuz")).toBe("239");
    expect(wordsToDigits("bin dokuz yüz seksen")).toBe("1980");
    expect(wordsToDigits("otuz yedi buçuk")).toBe("37,5");
    expect(wordsToDigits("bir haftadır onda biri")).toBe("bir haftadır onda biri");
    expect(wordsToDigits("bir yetmiş beş")).toBe("bir 75");
    expect(digitsToWords("3'ten fazla B12")).toBe("3'ten fazla B12");
    expect(canonicalNumbers("Bir hafta")).toBe(canonicalNumbers("1 hafta"));
  });

  const scale: Question = { item_id: "pain", kind: "scale", text_tr: "", help_tr: null, options: [], unit: null, allow_skip: false, allow_unknown: false, tier: "T2", clip_url: null, group_id: null, min: null, max: null };
  it.each(["yedi", "7", "sıfır ile on arasında yedi", "0 ile 10 arasında 7", "on üzerinden yedi", "10 üzerinden 7"])("a 0–10 score: %s is 7", (said) => {
    expect(dropScaleEcho(said).trim()).toMatch(/^(yedi|7)$/);
    expect(readNumber({ ...scale, min: 0, max: 10 }, said, "tr")).toEqual({ value: 7, inRange: true });
  });

  it("a temperature in words or digits", () => {
    const fever: Question = { ...scale, kind: "number", min: 34, max: 43 };
    expect(readNumber(fever, "otuz dokuz", "tr")?.value).toBe(39);
    expect(readNumber(fever, "39", "tr")?.value).toBe(39);
  });
});

/**
 * Owner decision 162 (2026-12-23, clinician role) signed the hearing lines and the hint and meter words as
 * drafted (Turkish; en/ar/ru on the AI-draft basis of decision 144): `hearing.prompts` is on at install and her
 * lines are the signed phrases of content/phrases (content/phrases/SIGNOFF.md, docs/review/signoff-162-hearing.md).
 */
describe("hearing lines: signed under owner decision 162 and shown", () => {
  const ROOT = resolve(__dirname, "../../../..");
  const phraseOf = (lang: string, id: string) => {
    const text = readFileSync(resolve(ROOT, "content/phrases", `ui_phrases_${lang}.yaml`), "utf8");
    const at = text.indexOf(`- id: ${id}\n`);
    expect(at).toBeGreaterThan(-1);
    return JSON.parse(/\n\s+text(?:_tr)?: ("(?:[^"\\]|\\.)*")/.exec(text.slice(at))![1]!) as string;
  };
  const KEYS = ["hearing_far", "hearing_close", "hearing_noisy", "hearing_unclear"] as const;
  const WORDS = ["far", "close", "meter", "qualityGood", "qualityPoor"] as const;
  const WORDS_SHA256: Record<(typeof LANGS)[number], string> = {
    tr: "245eee3b3b348e2c9a3dcf7da0dd59714e5a96b2413390f52a32ece76aa8e761",
    en: "ea2d2785acb843226a61cad2fe9594277abf9274ddb66f127a2d630a04f95913",
    ar: "14f993f3fdb7b112662cd8e5dc05b811f553d818a3787995ac4c3811c2f65208",
    ru: "cc144380d5a540e75efe001b12f0363571b50c8b6c7c7ab9a5e0692935ff24fe",
  };

  it("is on at install: a booth whose pod says nothing shows the hint and says the lines", () => {
    expect(DEFAULT_PRESENTATION.hearing.prompts).toBe(true);
    expect(Presentation.parse({ hearing: {} }).hearing.prompts).toBe(true);
    // The pod may still turn it off.
    expect(Presentation.parse({ hearing: { prompts: false } }).hearing.prompts).toBe(false);
  });

  it.each(LANGS)("%s: her four lines are the signed phrases the api serves", (lang) => {
    for (const k of KEYS) expect(DICTS[lang].chat.phrases[k]).toBe(phraseOf(lang, k));
  });

  it.each(LANGS)("%s: the louder-speech line (owner approval 2026-12-26) is the phrase the api serves", (lang) => {
    expect(DICTS[lang].chat.phrases.hearing_quiet).toBe(phraseOf(lang, "hearing_quiet"));
  });

  it.each(LANGS)("%s: the hint and the meter's names are the signed words", (lang) => {
    const h = DICTS[lang].stage.hearing;
    const lines = WORDS.map((k) => [`stage.hearing.${k}`, h[k]]);
    expect(createHash("sha256").update(JSON.stringify(lines)).digest("hex")).toBe(WORDS_SHA256[lang]);
    expect(Object.keys(h).sort()).toEqual([...WORDS].sort());
  });
});

describe("her aside heard back is never the answer (T3-VERIFY D2)", () => {
  const far = "Sizi tam duyamadım, biraz daha yakından konuşur musunuz?";
  const unclear = "Sizi tam anlayamadım, bir kez daha söyler misiniz?";
  it("while she says it: any text made only of her words is hers", () => {
    expect(isAsideEcho("sizi tam duyamadım", far, true, null)).toBe(true);
    expect(isAsideEcho("Sizi tam duyamadım. Biraz daha yakından konuşur musunuz", far, true, null)).toBe(true);
  });
  it("other words over her line are the patient's (a barge-in)", () => {
    expect(isAsideEcho("evet", far, true, null)).toBe(false);
    expect(isAsideEcho("sizi duyamadım evet", far, true, null)).toBe(false);
    expect(isAsideEcho("", far, true, null)).toBe(false);
  });
  it("just after she stops: her words still are hers, a one-word answer that happens to be hers is the patient's", () => {
    expect(isAsideEcho(unclear, unclear, false, 1500)).toBe(true);
    expect(isAsideEcho("bir kez daha", unclear, false, ECHO_TAIL_MS)).toBe(true);
    expect(isAsideEcho("bir", unclear, false, 500)).toBe(false);
  });
  it("later, or a line that never sounded: nothing is an echo", () => {
    expect(isAsideEcho(unclear, unclear, false, ECHO_TAIL_MS + 1)).toBe(false);
    expect(isAsideEcho(unclear, unclear, false, null)).toBe(false);
  });
});
