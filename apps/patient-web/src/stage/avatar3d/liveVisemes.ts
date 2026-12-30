import type { Viseme } from "./visemes";

/**
 * Rain demo (off by default): mouth shapes from the voice itself, for a line whose text or timing is not known
 * ahead (a line spoken live). Any language: it listens to the sound, not the words.
 *
 * The voice element is routed through an analyser (Web Audio, in the page: no microphone, nothing leaves the
 * browser). Each frame the spectrum is split into four bands: low (vowel body, 150–900 Hz), mid (open vowels,
 * 900–2200 Hz), high (front vowels, 2200–4000 Hz) and hiss (sibilants, 4000–8000 Hz). Loudness opens the mouth;
 * the balance of the bands picks the shape. Attack and release are time-based, so it reads the same at 11 fps.
 */
export interface LiveVisemes {
  /** The weights now (summing to 1), given the seconds since the last call. */
  read(dt: number): Partial<Record<Viseme, number>>;
  close(): void;
}

/** Shape from band shares (each 0–1, summing to about 1) and openness (0–1). Exported for the unit check. */
export function shapeOf(b: { low: number; mid: number; high: number; hiss: number }, open: number): Partial<Record<Viseme, number>> {
  if (open < 0.04) return { sil: 1 };
  const w: Partial<Record<Viseme, number>> = {};
  const add = (v: Viseme, x: number) => {
    if (x > 0) w[v] = (w[v] ?? 0) + x;
  };
  // Hiss over the rest: s, z, sh, ch.
  if (b.hiss > 0.38) {
    add(b.hiss > 0.55 ? "SS" : "CH", 1);
  } else {
    add("aa", Math.max(0, b.mid - 0.2) * 2.2);
    add("E", Math.max(0, b.high - 0.15) * 1.6);
    add("I", Math.max(0, b.high - 0.3) * 2.0);
    add("O", Math.max(0, b.low - 0.45) * 1.8 * (1 - b.high));
    add("U", Math.max(0, b.low - 0.62) * 2.4 * (1 - b.mid));
    if (Object.keys(w).length === 0) add("nn", 1);
  }
  const total = Object.values(w).reduce((n, x) => n + (x ?? 0), 0) || 1;
  const out: Partial<Record<Viseme, number>> = {};
  for (const [v, x] of Object.entries(w)) out[v as Viseme] = ((x ?? 0) / total) * open;
  out.sil = 1 - open;
  return out;
}

const contexts = new WeakMap<HTMLMediaElement, { ctx: AudioContext; src: MediaElementAudioSourceNode }>();

/** Listens to `audio` (a media element can be routed once; it keeps playing to the speakers). */
export function liveVisemes(audio: HTMLMediaElement): LiveVisemes | null {
  const AC = typeof window !== "undefined" ? (window.AudioContext ?? (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext) : undefined;
  if (!AC) return null;
  let route = contexts.get(audio);
  try {
    if (!route) {
      const ctx = new AC();
      const src = ctx.createMediaElementSource(audio);
      src.connect(ctx.destination);
      route = { ctx, src };
      contexts.set(audio, route);
    }
  } catch {
    return null;
  }
  const { ctx, src } = route;
  if (ctx.state === "suspended") void ctx.resume().catch(() => {});
  const an = ctx.createAnalyser();
  an.fftSize = 1024;
  an.smoothingTimeConstant = 0.35;
  src.connect(an);
  const bins = new Float32Array(an.frequencyBinCount);
  const hz = ctx.sampleRate / an.fftSize;
  const band = (lo: number, hi: number) => {
    let s = 0;
    for (let i = Math.max(1, Math.floor(lo / hz)); i < Math.min(bins.length, Math.ceil(hi / hz)); i++) s += 10 ** (bins[i]! / 10);
    return s;
  };
  let open = 0;
  let peak = 1e-6;
  return {
    read(dt) {
      an.getFloatFrequencyData(bins);
      const low = band(150, 900);
      const mid = band(900, 2200);
      const high = band(2200, 4000);
      const hiss = band(4000, 8000);
      const sum = low + mid + high + hiss;
      // Loudness against a slowly falling peak, so a quiet voice still opens the mouth.
      peak = Math.max(sum, peak * Math.exp(-dt / 3));
      const level = sum > 0 ? Math.min(1, Math.max(0, (10 * Math.log10(sum / peak) + 30) / 26)) : 0;
      // Opens fast (50 ms), closes a little slower (90 ms), whatever the frame rate.
      const k = 1 - Math.exp(-dt / (level > open ? 0.05 : 0.09));
      open += (level - open) * k;
      return sum > 0 ? shapeOf({ low: low / sum, mid: mid / sum, high: high / sum, hiss: hiss / sum }, open) : { sil: 1 };
    },
    close() {
      try {
        src.disconnect(an);
      } catch {
        /* already gone */
      }
    },
  };
}
