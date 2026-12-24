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
 * A hospital is full of tones: monitor beeps, alarms, the mains hum. Loud and low in zero crossings, they
 * pass the energy test like a voice, and a monitor beeping twice a second would read as someone speaking
 * twice a second, so the end-of-answer pause would never come. A frame is therefore speech only when its
 * spectrum (the last 64 ms, `Tonality`) has the shape of a voice: at least `minPeaks` harmonic peaks (a
 * beep or a pure tone has one, a two-tone alarm two) and its lowest peak in the voice's range,
 * `minF0Hz`..`maxF0Hz` (a mains hum sits at 50 or 60 Hz, an alarm's lowest tone above it). Level plays no
 * part, so a quiet or an elderly voice is heard as before; the answer's own end (stage/turn.ts) has a
 * safety net besides, for any sound that still looks like a voice.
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
  /** Harmonic peaks a voiced frame has at least (a pure tone or a beep has one, a two-tone alarm two). */
  minPeaks: number;
  /** The lowest peak of a voice lies in this range (Hz): a mains hum is under it, an alarm's tone over it. */
  minF0Hz: number;
  maxF0Hz: number;
}

export const VAD_DEFAULTS: VadOptions = { marginDb: 9, minDb: -60, zcrMax: 0.42, onset: 2, hangover: 10, minPeaks: 3, minF0Hz: 70, maxF0Hz: 600 };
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

/** In-place radix-2 FFT of `re`/`im` (length a power of two). */
function fft(re: Float64Array, im: Float64Array): void {
  const n = re.length;
  for (let i = 1, j = 0; i < n; i++) {
    let bit = n >> 1;
    for (; j & bit; bit >>= 1) j ^= bit;
    j ^= bit;
    if (i < j) {
      [re[i], re[j]] = [re[j]!, re[i]!];
      [im[i], im[j]] = [im[j]!, im[i]!];
    }
  }
  for (let len = 2; len <= n; len <<= 1) {
    const ang = (-2 * Math.PI) / len;
    const wr = Math.cos(ang);
    const wi = Math.sin(ang);
    for (let i = 0; i < n; i += len) {
      let cr = 1;
      let ci = 0;
      for (let k = 0; k < len / 2; k++) {
        const a = i + k;
        const b = a + len / 2;
        const tr = re[b]! * cr - im[b]! * ci;
        const ti = re[b]! * ci + im[b]! * cr;
        re[b] = re[a]! - tr;
        im[b] = im[a]! - ti;
        re[a] = re[a]! + tr;
        im[a] = im[a]! + ti;
        const nr = cr * wr - ci * wi;
        ci = cr * wi + ci * wr;
        cr = nr;
      }
    }
  }
}

/** What the spectrum of the last 64 ms looks like: its peaks (frequency and share of the energy). */
export interface Spectrum {
  peaks: number;
  lowestHz: number | null;
  /** Every peak, low to high: its frequency (Hz, interpolated between bins) and its share of the band's energy. */
  list: { hz: number; share: number }[];
}

/**
 * The spectral shape of the last ~64 ms of the microphone (a Hann window over a ring of samples, long enough
 * to resolve the harmonics of a 70 Hz voice). A peak is a local maximum whose ±2 bins hold at least
 * `PEAK_SHARE` (0.3 %) of the energy between 40 Hz and 5 kHz: a voice's harmonics (an older voice's steep
 * tilt still gives three or more), a tone, a beep's tone and its overtones; the Hann window's own sidelobes
 * (-31 dB, under 0.1 %) and a room's noise under a voice are below it.
 */
const PEAK_SHARE = 0.003;
export class Tonality {
  private readonly n: number;
  private readonly ring: Float64Array;
  private readonly win: Float64Array;
  private readonly re: Float64Array;
  private readonly im: Float64Array;
  private at = 0;
  constructor(private readonly rate: number) {
    let n = 1;
    while (n < rate * 0.064) n <<= 1;
    this.n = n;
    this.ring = new Float64Array(n);
    this.win = Float64Array.from({ length: n }, (_, i) => 0.5 - 0.5 * Math.cos((2 * Math.PI * i) / (n - 1)));
    this.re = new Float64Array(n);
    this.im = new Float64Array(n);
  }

  /** Take a frame into the window (always, so the window is current when a frame is judged). */
  push(frame: ArrayLike<number>): void {
    for (let i = 0; i < frame.length; i++) {
      this.ring[this.at] = frame[i] ?? 0;
      this.at = (this.at + 1) % this.n;
    }
  }

  /** The peaks of the window as it stands. */
  read(): Spectrum {
    const { n, re, im } = this;
    for (let i = 0; i < n; i++) {
      re[i] = this.ring[(this.at + i) % n]! * this.win[i]!;
      im[i] = 0;
    }
    fft(re, im);
    const hz = this.rate / n;
    const lo = Math.max(2, Math.floor(40 / hz));
    const hi = Math.min(n / 2 - 3, Math.ceil(5000 / hz));
    const p = new Float64Array(hi + 3);
    let total = 0;
    for (let k = lo - 2; k <= hi + 2; k++) {
      p[k] = re[k]! * re[k]! + im[k]! * im[k]!;
      if (k >= lo && k <= hi) total += p[k]!;
    }
    if (total <= 0) return { peaks: 0, lowestHz: null, list: [] };
    const list: { hz: number; share: number }[] = [];
    for (let k = lo; k <= hi; k++) {
      const v = p[k]!;
      if (!(v > p[k - 1]! && v >= p[k + 1]! && v >= p[k - 2]! && v >= p[k + 2]!)) continue;
      const e = p[k - 2]! + p[k - 1]! + v + p[k + 1]! + p[k + 2]!;
      if (e < PEAK_SHARE * total) continue;
      // Parabolic interpolation on the log power: the peak's frequency between bins.
      const a = Math.log(p[k - 1]! + 1e-30);
      const b = Math.log(v + 1e-30);
      const c = Math.log(p[k + 1]! + 1e-30);
      const d = a - 2 * b + c;
      const off = d < 0 ? (0.5 * (a - c)) / d : 0;
      list.push({ hz: (k + Math.max(-0.5, Math.min(0.5, off))) * hz, share: e / total });
    }
    return { peaks: list.length, lowestHz: list[0]?.hz ?? null, list };
  }
}

/**
 * Whether a spectrum has the shape of a voice: a harmonic series on one fundamental F0 in the voice's range
 * (`minF0Hz`..`maxF0Hz`), with at least three of its first four harmonics present (a voice has every harmonic;
 * a monitor's square-wave beep has only the odd ones, so its 2nd and 4th are missing, and a tone has one) and
 * that series holding most of the peaks' energy (`HARMONIC_SHARE`; the mains hum on 50 Hz leaves half of its
 * peaks off any series in the range). The fundamental itself may be weak or missing (a small loudspeaker or
 * microphone), as long as the series is there.
 */
const HARMONIC_SHARE = 0.7;
export function voiceShaped(sp: Spectrum, opt: Pick<VadOptions, "minPeaks" | "minF0Hz" | "maxF0Hz"> = VAD_DEFAULTS): boolean {
  if (sp.list.length < opt.minPeaks) return false;
  const all = sp.list.reduce((t, x) => t + x.share, 0);
  const strong = [...sp.list].sort((x, y) => y.share - x.share).slice(0, 6);
  const near = (hz: number, h: number, f0: number) => Math.abs(hz - h * f0) <= Math.max(24, 0.03 * h * f0);
  for (const pk of strong) {
    for (let h = 1; h <= 4; h++) {
      const f0 = pk.hz / h;
      if (f0 < opt.minF0Hz || f0 > opt.maxF0Hz) continue;
      let first = 0;
      for (let k = 1; k <= 4; k++) if (sp.list.some((x) => near(x.hz, k, f0))) first += 1;
      if (first < 3) continue;
      const on = sp.list.reduce((t, x) => (near(x.hz, Math.max(1, Math.round(x.hz / f0)), f0) ? t + x.share : t), 0);
      if (on >= HARMONIC_SHARE * all) return true;
    }
  }
  return false;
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
  /**
   * This frame by itself has a voice in it (loud over the room, voice-shaped), whatever `speech` holds through
   * its onset and hangover. A run of these is sustained speech (#443: a beep is one or two frames).
   */
  voiced: boolean;
}

export class Vad {
  noiseDb = NOISE_START_DB;
  speech = false;
  private run = 0;
  private power = 0;
  private frames = 0;
  private clipped = 0;
  private samples = 0;
  private readonly tonality: Tonality;
  /**
   * `rate`: the samples' rate (Hz), for the spectrum. A frame that is loud and low in zero crossings but has
   * no voice's shape (a beep, a tone, an alarm, a hum) is not speech, and it does not lift the room's floor.
   */
  constructor(
    private readonly opt: VadOptions = VAD_DEFAULTS,
    rate = 16000,
  ) {
    this.tonality = new Tonality(rate);
  }

  /** One frame (any length; 20 ms is the design). */
  step(frame: ArrayLike<number>): VadState {
    const f = frameFeatures(frame);
    const db = dbOf(f.power);
    this.tonality.push(frame);
    const loudLow = db > Math.max(this.opt.minDb, this.noiseDb + this.opt.marginDb) && f.zcr < this.opt.zcrMax;
    const voiced = loudLow && voiceShaped(this.tonality.read(), this.opt);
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
    // The floor is the room between sounds: a loud sound that is not a voice (a beep, an alarm) does not
    // lift it, or a voice that starts over the room would no longer stand out of it.
    if (!loudLow) {
      const rate = db < this.noiseDb ? 0.3 : 0.05;
      const floor = powerOf(this.noiseDb);
      this.noiseDb = dbOf(floor + rate * (f.power - floor));
    }
    return { speech: this.speech, db, noiseDb: this.noiseDb, ended, voiced };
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
