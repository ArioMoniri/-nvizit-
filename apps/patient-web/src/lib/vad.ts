/**
 * Voice activity in the booth: is the patient speaking right now, how loud, how far over the room, and
 * how was the last stretch of speech heard. Pure (no DOM, no timers): `useStt` feeds it the microphone's
 * samples in 20 ms frames, the stage reads what it decided.
 *
 * The detector is an energy + zero-crossing VAD with an adaptive noise floor, the same as the server's
 * hearing service (services/inference voice/hearing.py), so the booth's hint and the server's verdict
 * read one scale. A frame is speech when its energy is `marginDb` over the floor (and over `minDb`) and
 * its zero-crossing rate is under `zcrMax` (broadband hiss crosses zero on about every other sample,
 * voiced speech far less). Speech starts after `onset` speech frames in a row (one click is not speech)
 * and ends after `hangover` quiet frames. The floor follows the room between words: down at once, up
 * slowly, never lifted by a word.
 *
 * Why not a model (WebRTC-VAD or Silero ported to the browser): both are bundleable (a WASM build of the
 * WebRTC GMM, an ONNX Silero of ~2 MB with onnxruntime-web), but the booth needs only "is there a voice,
 * how loud, over what room" for animation and a distance hint, at a 20 ms cadence on a kiosk; the server
 * transcribes the words. This one has no download, no WASM, no worker, runs the same in the server's
 * Python and is tested on synthetic audio of known SNR (docs/speech-adapters.md, "Hearing").
 */

export interface VadOptions {
  marginDb: number;
  minDb: number;
  zcrMax: number;
  onset: number;
  hangover: number;
}

export const VAD_DEFAULTS: VadOptions = { marginDb: 9, minDb: -60, zcrMax: 0.42, onset: 2, hangover: 10 };
/** A frame of 20 ms: the window of the detector at any sample rate. */
export const FRAME_MS = 20;
const SILENCE_DB = -100;
const NOISE_START_DB = -65;
const CLIP = 0.99;
const MAX_SNR_DB = 60;

export function dbOf(power: number): number {
  return power <= 0 ? SILENCE_DB : Math.max(SILENCE_DB, 10 * Math.log10(power));
}

function powerOf(db: number): number {
  return 10 ** (db / 10);
}

/** Mean square, zero-crossing rate and clipped samples of one frame of samples in [-1, 1]. */
export function frameFeatures(x: ArrayLike<number>): { power: number; zcr: number; clipped: number } {
  const n = x.length;
  if (n === 0) return { power: 0, zcr: 0, clipped: 0 };
  let sum = 0;
  let crossings = 0;
  let clipped = 0;
  let prev = x[0] ?? 0;
  for (let i = 0; i < n; i++) {
    const v = x[i] ?? 0;
    sum += v * v;
    if (i > 0 && prev < 0 !== v < 0) crossings += 1;
    if (v >= CLIP || v <= -CLIP) clipped += 1;
    prev = v;
  }
  return { power: sum / n, zcr: crossings / Math.max(1, n - 1), clipped };
}

/** One stretch of speech, as the booth heard it (the same numbers as the server's `hearing` event). */
export interface Heard {
  rmsDb: number;
  noiseDb: number;
  snrDb: number;
  clippingPct: number;
  speechMs: number;
}

export interface VadState {
  /** The patient is speaking (after onset, through the hangover). */
  speech: boolean;
  /** This frame's level (dBFS) and the room's (the floor). */
  db: number;
  noiseDb: number;
  /** A stretch of speech that ended with this frame, else null. */
  ended: Heard | null;
}

export class Vad {
  noiseDb = NOISE_START_DB;
  speech = false;
  private run = 0;
  private power = 0;
  private frames = 0;
  private clipped = 0;
  private samples = 0;
  constructor(private readonly opt: VadOptions = VAD_DEFAULTS) {}

  /** One frame (any length; 20 ms is the design). */
  step(frame: ArrayLike<number>): VadState {
    const f = frameFeatures(frame);
    const db = dbOf(f.power);
    const voiced = db > Math.max(this.opt.minDb, this.noiseDb + this.opt.marginDb) && f.zcr < this.opt.zcrMax;
    let ended: Heard | null = null;
    if (!this.speech) {
      this.run = voiced ? this.run + 1 : 0;
      if (this.run >= this.opt.onset) {
        this.speech = true;
        this.run = 0;
      }
    } else {
      this.run = voiced ? 0 : this.run + 1;
      if (this.run >= this.opt.hangover) {
        this.speech = false;
        this.run = 0;
        ended = this.take();
      }
    }
    if (voiced && (this.speech || this.run > 0)) {
      this.power += f.power;
      this.frames += 1;
      this.clipped += f.clipped;
      this.samples += frame.length;
    }
    if (!voiced) {
      const rate = db < this.noiseDb ? 0.3 : 0.05;
      const floor = powerOf(this.noiseDb);
      this.noiseDb = dbOf(floor + rate * (f.power - floor));
    }
    return { speech: this.speech, db, noiseDb: this.noiseDb, ended };
  }

  private take(): Heard | null {
    const frames = this.frames;
    const out =
      frames < this.opt.onset
        ? null
        : (() => {
            const speech = this.power / frames;
            const noise = powerOf(this.noiseDb);
            const snr = noise <= 0 ? MAX_SNR_DB : 10 * Math.log10(Math.max(speech - noise, 1e-12) / noise);
            return {
              rmsDb: round1(dbOf(speech)),
              noiseDb: round1(this.noiseDb),
              snrDb: round1(Math.max(-20, Math.min(MAX_SNR_DB, snr))),
              clippingPct: Math.round((10000 * this.clipped) / Math.max(1, this.samples)) / 100,
              speechMs: frames * FRAME_MS,
            };
          })();
    this.power = this.frames = this.clipped = this.samples = 0;
    return out;
  }
}

function round1(v: number): number {
  return Math.round(v * 10) / 10;
}

/** The `hearing.*` defaults of the settings registry (the server's verdict uses the panel's values). */
export interface HearingThresholds {
  quietDb: number;
  loudDb: number;
  minSnrDb: number;
  maxClippingPct: number;
}
export const HEARING_DEFAULTS: HearingThresholds = { quietDb: -34, loudDb: -8, minSnrDb: 12, maxClippingPct: 1 };

export type Distance = "far" | "good" | "close";

/** Too far / good / too close, from level and SNR together (as the server's `assess`). */
export function distanceOf(h: Pick<Heard, "rmsDb" | "snrDb" | "clippingPct">, t: HearingThresholds = HEARING_DEFAULTS): Distance {
  if (h.clippingPct > t.maxClippingPct || h.rmsDb > t.loudDb) return "close";
  if (h.rmsDb < t.quietDb || (h.snrDb < t.minSnrDb && h.rmsDb < t.quietDb + 10)) return "far";
  return "good";
}

export function qualityOf(h: Pick<Heard, "rmsDb" | "snrDb" | "clippingPct">, t: HearingThresholds = HEARING_DEFAULTS): "good" | "poor" {
  return distanceOf(h, t) === "good" && h.snrDb >= t.minSnrDb ? "good" : "poor";
}

/**
 * When she nods: only at a pause in the patient's own speech, after a phrase of at least `phraseMs`,
 * and at most once every `gapMs`. Never on a timer, never on what the page shows: no speech, no nod.
 */
export class Backchannel {
  private spoken = 0;
  private last: number | null = null;
  constructor(
    private readonly phraseMs = 1200,
    private readonly gapMs = 6000,
  ) {}

  /** Feed each frame's decision; true when she should nod now. */
  step(state: Pick<VadState, "speech" | "ended">, at: number): boolean {
    if (state.speech) {
      this.spoken += FRAME_MS;
      return false;
    }
    if (!state.ended) return false;
    const phrase = this.spoken;
    this.spoken = 0;
    if (phrase < this.phraseMs) return false;
    if (this.last !== null && at - this.last < this.gapMs) return false;
    this.last = at;
    return true;
  }

  reset(): void {
    this.spoken = 0;
  }
}

/** Split a block of samples (`ScriptProcessor` hands 4096) into frames of `FRAME_MS` at `rate`; the rest waits. */
export class Framer {
  private carry: Float32Array = new Float32Array(0);
  constructor(private readonly rate: number) {}

  *frames(block: Float32Array): Generator<Float32Array> {
    const size = Math.max(1, Math.round((this.rate * FRAME_MS) / 1000));
    const data = new Float32Array(this.carry.length + block.length);
    data.set(this.carry, 0);
    data.set(block, this.carry.length);
    let at = 0;
    for (; at + size <= data.length; at += size) yield data.subarray(at, at + size);
    this.carry = data.slice(at);
  }
}
