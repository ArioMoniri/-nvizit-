/**
 * How open a character's mouth is while a voice clip plays: the clip's mouth envelope, one level (0..9) per
 * 20 ms, read on the voice's own clock (`audio.currentTime`). A line with no lip-synced video is said over the
 * idle loop with this mouth (stage/MouthLayer.tsx), so the lips move while she talks and only then, in every
 * language and for live speech too, without a video per line.
 *
 * Where an envelope comes from, first that answers:
 *   1. the pod's media pack: `/media/mascot/mouth/<clip key>.json`, made at clip build time
 *      (services/inference voice/mouth.py; the pod's browser then decodes nothing);
 *   2. the clip itself, decoded here (an OfflineAudioContext) with the same rule: live speech, the cloud
 *      booth, a clip newer than the pack;
 *   3. nothing: the caller reads the live playback level instead (lib/voiceClock `voiceLevel`).
 *
 * The rule (keep it identical to services/inference/src/onvizit_inference/voice/mouth.py): mono 16 kHz,
 * frames of 20 ms, RMS in dBFS; top = the 95th percentile of the frames above -60 dBFS, bottom =
 * max(top - 30, -55); level = (dB - bottom) / (top - bottom) clamped to 0..1; it closes more slowly than it
 * opens (level_i >= 0.6 level_{i-1}); quantised to 0..9.
 */
import { keyOf } from "./voiceClock";

export const FPS = 50;
export const RATE = 16000;
const HOP = RATE / FPS;
const GATE_DB = -60;
const RANGE_DB = 30;
const BOTTOM_DB = -55;
const RELEASE = 0.6;
/** The mouth leads the sound by this much: lips shape a syllable just before it is heard. */
export const LEAD_S = 0.02;
export const MOUTH_BASE = "/media/mascot/mouth";

export interface Envelope {
  fps: number;
  levels: Uint8Array;
}

/** The envelope of mono 16 kHz samples (-1..1). */
export function envelopeOf(samples: ArrayLike<number>): Envelope {
  const n = Math.ceil(samples.length / HOP);
  const db = new Float64Array(n);
  for (let i = 0; i < n; i++) {
    const end = Math.min(samples.length, (i + 1) * HOP);
    let sum = 0;
    for (let j = i * HOP; j < end; j++) sum += samples[j]! * samples[j]!;
    const len = end - i * HOP;
    const rms = len > 0 ? Math.sqrt(sum / len) : 0;
    db[i] = 20 * Math.log10(Math.max(rms, 1e-5));
  }
  const levels = new Uint8Array(n);
  const loud = [...db].filter((d) => d > GATE_DB).sort((a, b) => a - b);
  if (loud.length === 0) return { fps: FPS, levels };
  const top = loud[Math.floor(0.95 * (loud.length - 1))]!;
  const bottom = Math.max(top - RANGE_DB, BOTTOM_DB);
  const span = Math.max(top - bottom, 1e-6);
  let prev = 0;
  for (let i = 0; i < n; i++) {
    let v = Math.max(0, Math.min(1, (db[i]! - bottom) / span));
    v = Math.max(v, RELEASE * prev);
    prev = v;
    levels[i] = pyRound(v * 9);
  }
  return { fps: FPS, levels };
}

/** Python's round() (half to even), so both implementations quantise alike. */
function pyRound(x: number): number {
  const f = Math.floor(x);
  const d = x - f;
  if (Math.abs(d - 0.5) < 1e-12) return f % 2 === 0 ? f : f + 1;
  return Math.round(x);
}

/** The envelope of a pod file (`{"schema": 1, "fps": 50, "levels": "0013…"}`), or null when it is not one. */
export function parseEnvelope(doc: unknown): Envelope | null {
  if (!doc || typeof doc !== "object") return null;
  const { schema, fps, levels } = doc as { schema?: unknown; fps?: unknown; levels?: unknown };
  if (schema !== 1 || typeof fps !== "number" || fps <= 0 || typeof levels !== "string" || !/^[0-9]*$/.test(levels)) return null;
  return { fps, levels: Uint8Array.from(levels, (c) => c.charCodeAt(0) - 48) };
}

/** The level (0..9) at the voice's time `t` (seconds); 0 outside the clip. */
export function levelAt(env: Envelope, t: number): number {
  const i = Math.floor((t + LEAD_S) * env.fps);
  return i >= 0 && i < env.levels.length ? env.levels[i]! : 0;
}

type Fetcher = typeof fetch;
const cache = new Map<string, Promise<Envelope | null>>();
const ready = new Map<string, Envelope | null>();
/** The pod answers for its envelopes: after misses with no hit (the cloud booth has none), it is not asked. */
let podMisses = 0;
let podHits = 0;

/** Decodes a clip to mono 16 kHz samples; null where the browser cannot. */
async function decode(bytes: ArrayBuffer): Promise<Float32Array | null> {
  const Ctx = typeof window !== "undefined" ? (window.OfflineAudioContext ?? (window as unknown as { webkitOfflineAudioContext?: typeof OfflineAudioContext }).webkitOfflineAudioContext) : undefined;
  if (!Ctx) return null;
  const buf = await new Ctx(1, 1, RATE).decodeAudioData(bytes);
  const mono = new Float32Array(buf.length);
  for (let c = 0; c < buf.numberOfChannels; c++) {
    const ch = buf.getChannelData(c);
    for (let i = 0; i < mono.length; i++) mono[i]! += ch[i]! / buf.numberOfChannels;
  }
  return mono;
}

async function load(url: string, fetcher: Fetcher): Promise<Envelope | null> {
  const key = keyOf(url);
  if (key && (podHits > 0 || podMisses < 3)) {
    try {
      const res = await fetcher(`${MOUTH_BASE}/${key}.json`, { credentials: "same-origin" });
      const env = res.ok ? parseEnvelope(await res.json()) : null;
      if (env) {
        podHits += 1;
        return env;
      }
      podMisses += 1;
    } catch {
      podMisses += 1;
    }
  }
  try {
    const res = await fetcher(url, { credentials: "same-origin" });
    if (!res.ok) return null;
    const samples = await decode(await res.arrayBuffer());
    return samples ? envelopeOf(samples) : null;
  } catch {
    return null;
  }
}

/**
 * Starts loading the envelope of a clip (also warms the clip itself in the HTTP cache for the player): call it
 * as soon as the line is known, so the mouth is ready when the voice starts. Resolves to null when none can be
 * had (the caller then follows the live level).
 */
export function primeEnvelope(url: string, fetcher: Fetcher = (...a) => fetch(...a)): Promise<Envelope | null> {
  const id = clipId(url);
  let p = cache.get(id);
  if (!p) {
    p = load(url, fetcher).then((env) => {
      ready.set(id, env);
      return env;
    });
    cache.set(id, p);
  }
  return p;
}

/** The envelope of a clip, if loaded (undefined: still loading or never asked; null: none to be had). */
export function envelopeFor(url: string | null | undefined): Envelope | null | undefined {
  return url ? ready.get(clipId(url)) : undefined;
}

/** A clip's identity: its address without the origin (the player reports absolute addresses). */
function clipId(url: string): string {
  // The path and query only: an absolute address loses its scheme and host, a relative one is kept as is.
  return url.replace(/^[a-z][a-z0-9+.-]*:\/\/[^/?#]*/i, "").split("#", 1)[0] || "/";
}

/** Tests only. */
export function resetEnvelopes(): void {
  cache.clear();
  ready.clear();
  podMisses = 0;
  podHits = 0;
}
