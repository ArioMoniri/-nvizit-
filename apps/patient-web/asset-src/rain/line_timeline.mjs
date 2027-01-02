// Rain offline render (demo, CI only): the mouth and motion timeline of one spoken line, per video frame.
//
//   node --experimental-strip-types line_timeline.mjs line.wav "text" 24 out.json
//
// Mouth: the booth's own viseme timeline (src/stage/avatar3d/visemes.ts: the line's letters placed on the stretches
// of sound in its clip), sampled at 240 Hz against time, then a short critically damped follow (about 60 ms) so each
// shape eases into the next, then read at the video frame rate. Also written: where each phrase starts (for nods,
// brows and blinks at phrase starts) and the loudness per frame (for small emphasis).
import { readFileSync, writeFileSync } from "node:fs";
import { envelope, timeline, weightsAt, VISEMES } from "../../src/stage/avatar3d/visemes.ts";

const [wavPath, text, fpsArg, outPath] = process.argv.slice(2);
const fps = Number(fpsArg) || 24;

/** A PCM16 WAV (espeak-ng's output) as mono floats. */
function readWav(buf) {
  let p = 12;
  let rate = 22050;
  let ch = 1;
  let data = null;
  while (p + 8 <= buf.length) {
    const id = buf.toString("ascii", p, p + 4);
    const size = buf.readUInt32LE(p + 4);
    if (id === "fmt ") {
      ch = buf.readUInt16LE(p + 10);
      rate = buf.readUInt32LE(p + 12);
    } else if (id === "data") data = buf.subarray(p + 8, p + 8 + Math.min(size, buf.length - p - 8));
    p += 8 + size + (size & 1);
  }
  const n = Math.floor(data.length / 2 / ch);
  const out = new Float32Array(n);
  for (let i = 0; i < n; i++) out[i] = data.readInt16LE(i * 2 * ch) / 32768;
  return { samples: out, rate };
}

const { samples, rate } = readWav(readFileSync(wavPath));
const duration = samples.length / rate;
const step = 0.01;
const env = envelope(samples, rate, step);
const segs = timeline(text, duration, { data: env, step });

// 240 Hz, critically damped follow (time constant ~35 ms, settles in ~60-100 ms), then frame samples.
const HZ = 240;
const tau = 0.035;
const cur = Object.fromEntries(VISEMES.map((v) => [v, v === "sil" ? 1 : 0]));
const vel = Object.fromEntries(VISEMES.map((v) => [v, 0]));
const total = Math.ceil((duration + 0.6) * fps);
const frames = [];
let next = 0;
for (let i = 0; next < total; i++) {
  const t = i / HZ;
  const want = weightsAt(segs, t);
  const dt = 1 / HZ;
  const w = 1 / tau;
  for (const v of VISEMES) {
    const x = cur[v];
    const target = want[v] ?? 0;
    // Critically damped spring towards the target.
    const a = w * w * (target - x) - 2 * w * vel[v];
    vel[v] += a * dt;
    cur[v] = x + vel[v] * dt;
  }
  while (next < total && next / fps <= t) {
    const f = {};
    for (const v of VISEMES) if (v !== "sil" && cur[v] > 0.01) f[v] = Math.round(Math.min(1, cur[v]) * 1000) / 1000;
    const k = Math.min(env.length - 1, Math.floor(next / fps / step));
    frames.push({ w: f, loud: Math.round((env[k] ?? 0) * 1000) / 1000 });
    next++;
  }
}
const peak = Math.max(...frames.map((f) => f.loud), 1e-6);
for (const f of frames) f.loud = Math.round((f.loud / peak) * 1000) / 1000;
// Phrase starts: a sound after at least 0.18 s of silence (or the first one).
const phrases = [];
let lastEnd = -1;
for (const s of segs) {
  if (s.v === "sil") continue;
  if (lastEnd < 0 || s.t0 - lastEnd > 0.18) phrases.push(Math.round(s.t0 * 1000) / 1000);
  lastEnd = s.t1;
}
writeFileSync(outPath, JSON.stringify({ fps, duration, frames, phrases, segments: segs.length }));
console.log(`TIMELINE duration=${duration.toFixed(2)}s frames=${frames.length} segments=${segs.length} phrases=${phrases.length}`);
