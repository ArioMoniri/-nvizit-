import { readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { expect, test, type Page, type Route } from "@playwright/test";
import { FixtureApi } from "./fixtureApi";
import { envelopeOf, LEAD_S } from "../../src/lib/mouthEnvelope";

/**
 * Voice and video in sync (owner: "lips moving while she talks and only then"), measured in the booth itself:
 * the start offset (the first sound -> the mouth's first motion, at most 80 ms), the end offset (the last sound
 * -> the mouth still, at most 120 ms) and the drift over a 20 s line (at most 80 ms), for
 *   - a Turkish line with its own lip-synced video (the video follows the voice's clock),
 *   - an English line without one (her idle face, the mouth from the clip's envelope, decoded in the booth),
 *   - a line said live (POST /api/v1/tts; the mouth from the live clip's envelope),
 * at the kiosk's landscape (1280x800) and portrait (1080x1920) sizes.
 *
 * The voice is a synthetic 20 s "speech" (bursts of a voiced tone, short gaps, two longer pauses), so the
 * sound's start and end are known exactly; the line video is the host's speaking loop made 20 s long
 * (tests/fixtures/media/line20.mp4). The booth's own players are sampled every animation frame.
 */
const KEY = "5".repeat(64);
const LINE_MP4 = readFileSync(fileURLToPath(new URL("../fixtures/media/line20.mp4", import.meta.url)));
const CONSENTS = ["health_data_processing", "ai_processing_cross_border"];
const RATE = 16000;
const START_MS = 80;
const END_MS = 120;
const DRIFT_MS = 80;

/** 20 s of syllables: 0.3 s silence, then voiced bursts (110..260 ms) and gaps (50..140 ms), two 450 ms pauses. */
function speech(seed: number): Float32Array {
  const out = new Float32Array(Math.round(20 * RATE));
  let s = seed;
  const rnd = () => ((s = (s * 1103515245 + 12345) % 2147483648) / 2147483648);
  let i = Math.round(0.3 * RATE);
  const end = out.length - Math.round(0.5 * RATE);
  let n = 0;
  while (i < end) {
    const len = Math.min(end - i, Math.round((0.11 + 0.15 * rnd()) * RATE));
    const amp = 0.25 + 0.35 * rnd();
    const f = 150 + 80 * rnd();
    for (let j = 0; j < len; j++) out[i + j] = amp * Math.sin((2 * Math.PI * f * j) / RATE) * Math.min(1, j / 80, (len - j) / 80);
    i += len;
    n += 1;
    i += Math.round((n % 23 === 0 ? 0.45 : 0.05 + 0.09 * rnd()) * RATE);
  }
  return out;
}

function wav(samples: Float32Array): Buffer {
  const b = Buffer.alloc(44 + samples.length * 2);
  b.write("RIFF", 0);
  b.writeUInt32LE(36 + samples.length * 2, 4);
  b.write("WAVEfmt ", 8);
  b.writeUInt32LE(16, 16);
  b.writeUInt16LE(1, 20);
  b.writeUInt16LE(1, 22);
  b.writeUInt32LE(RATE, 24);
  b.writeUInt32LE(RATE * 2, 28);
  b.writeUInt16LE(2, 32);
  b.writeUInt16LE(16, 34);
  b.write("data", 36);
  b.writeUInt32LE(samples.length * 2, 40);
  samples.forEach((x, k) => b.writeInt16LE(Math.round(Math.max(-1, Math.min(1, x)) * 32767), 44 + k * 2));
  return b;
}

/** A file served as the pod's gateway serves it: with byte ranges, so the player can seek in it. */
function ranged(route: Route, body: Buffer, type: string) {
  const m = /bytes=(\d+)-(\d*)/.exec(route.request().headers()["range"] ?? "");
  if (!m) return route.fulfill({ status: 200, contentType: type, body, headers: { "accept-ranges": "bytes" } });
  const from = Number(m[1]);
  const to = m[2] ? Math.min(Number(m[2]), body.length - 1) : body.length - 1;
  return route.fulfill({ status: 206, contentType: type, body: body.subarray(from, to + 1), headers: { "accept-ranges": "bytes", "content-range": `bytes ${from}-${to}/${body.length}` } });
}

interface Sample {
  w: number;
  src: string;
  at: number;
  paused: boolean;
  ended: boolean;
  ready: number;
  /** The painted clip of her figure, its time and whether it plays. */
  clip: string;
  vt: number;
  vp: boolean;
  /** The talking mouth's shape (-1 closed), or null where there is no mouth layer. */
  mouth: number | null;
  /** The voice's time the mouth layer drew that shape for (it updates in its own animation frame). */
  mat: number | null;
}

/** The voice's time of what this frame shows: the mouth layer's own stamp where it draws, else the player's. */
const shownAt = (x: Sample) => (x.mouth !== null && x.mat !== null ? x.mat : x.at);

/** Records the booth's voice player and her figure every animation frame. */
async function probe(page: Page) {
  await page.addInitScript(() => {
    const players: HTMLAudioElement[] = [];
    const Native = window.Audio;
    window.Audio = function (src?: string) {
      const a = new Native(src);
      players.push(a);
      return a;
    } as unknown as typeof Audio;
    window.Audio.prototype = Native.prototype;
    const samples: unknown[] = [];
    (window as unknown as { __av: unknown[] }).__av = samples;
    const tick = () => {
      const a = players.at(-1);
      const fig = document.querySelector(".sg-viva");
      const v = fig?.querySelector<HTMLVideoElement>("video.is-on:not(.is-under)") ?? null;
      const m = fig?.querySelector<HTMLElement>(".sg-mouth") ?? null;
      if (a)
        samples.push({
          w: performance.now(),
          src: a.currentSrc,
          at: a.currentTime,
          paused: a.paused,
          ended: a.ended,
          ready: a.readyState,
          clip: v?.dataset.src ?? "",
          vt: v?.currentTime ?? 0,
          vp: v?.paused ?? true,
          mouth: m ? Number(m.dataset.v) : null,
          state: (fig as HTMLElement | null)?.dataset.mascot ?? "",
          source: m?.dataset.source ?? "",
          mat: m?.dataset.at ? Number(m.dataset.at) : null,
          phase: document.querySelector<HTMLElement>(".stg")?.dataset.phase ?? "",
          line: document.querySelector(".sg-line")?.textContent?.slice(0, 24) ?? "",
        });
      requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  });
}

/** The first and last voiced moment of a clip (seconds), from its envelope. */
function voiced(samples: Float32Array): { t0: number; t1: number; env: ReturnType<typeof envelopeOf> } {
  const env = envelopeOf(samples);
  const lv = [...env.levels];
  const first = lv.findIndex((l) => l >= 2);
  const last = lv.length - 1 - [...lv].reverse().findIndex((l) => l >= 2);
  return { t0: first / env.fps, t1: (last + 1) / env.fps, env };
}

interface Result {
  /** The voice's time when the mouth first moved, less the sound's start (ms): late if positive. */
  start_ms: number;
  /** The voice's time of the last frame still closed before that, less the sound's start (ms). */
  closed_ms: number;
  /** How long after the sound's end the mouth was last seen moving (ms; after the voice ended: wall time). */
  end_ms: number;
  /** The largest offset between the mouth and the voice over the line (ms). */
  drift_ms: number;
  /** The longest an open or moving mouth was shown while the voice stood still (ms). */
  frozen_ms: number;
  /** The frame interval of the page while it was measured (ms, median): what a change can be seen within. */
  frame_ms: number;
}

const isLine = (x: Sample) => x.clip.includes("/media/mascot/lines/");
/** The mouth moves in this frame: her voice-driven mouth is open, or a talking clip plays (her line video, or
 * the free-running speaking loop of a booth before the voice-driven mouth). */
function talking(x: Sample, prev: Sample | undefined): boolean {
  if (x.mouth !== null && x.mouth >= 0) return true;
  if (x.vp || !prev || x.vt === prev.vt) return false;
  return isLine(x) || x.clip.endsWith("/speaking.mp4");
}

function frameMs(s: Sample[]): number {
  const d = s.slice(1).map((x, k) => x.w - s[k]!.w).sort((p, q) => p - q);
  return d[Math.floor(d.length / 2)] ?? 0;
}

/**
 * Start and end on the voice's own clock, so they hold at any frame rate (a change shows at the next frame):
 * `start_ms` is the voice's time of the first frame with the mouth moving, less the sound's start; `closed_ms`
 * the voice's time of the last frame before it, still closed: below 80 ms, no frame painted after the sound's
 * first 80 ms showed a still mouth. `end_ms`: the voice's time of the last frame with the mouth moving, less
 * the sound's end (after the voice ended: plus the wall time since).
 */
function startEnd(s: Sample[], t0: number, t1: number): { start_ms: number; closed_ms: number; end_ms: number } {
  const k = s.findIndex((x, i) => i > 0 && talking(x, s[i - 1]));
  const first = s[k]!;
  const prev = s[k - 1]!;
  const ended = s.findIndex((x) => x.ended);
  let end = -Infinity;
  for (let i = 1; i < s.length; i++) {
    if (!talking(s[i]!, s[i - 1])) continue;
    end = Math.max(end, ended >= 0 && i > ended ? s[i]!.w - s[ended]!.w + (s[ended]!.at - t1) * 1000 : (shownAt(s[i]!) - t1) * 1000);
  }
  // A line video moving before its voice: how far ahead it was.
  const ahead = isLine(first) && first.vt > first.at ? (first.at - first.vt) * 1000 : 0;
  return { start_ms: Math.min((shownAt(first) - t0) * 1000, ahead || Infinity), closed_ms: (shownAt(prev) - t0) * 1000, end_ms: end };
}

/** A Turkish line with its lip-synced video: the video's time against the voice's. */
function lineVideoResult(s: Sample[], t0: number, t1: number): Result {
  const both = s.filter((x) => isLine(x) && !x.vp && !x.paused && x.at > 0.2);
  const offsets = both.map((x) => Math.abs(x.vt - x.at) * 1000).sort((a, b) => a - b);
  return { ...startEnd(s, t0, t1), drift_ms: offsets[Math.floor(0.98 * (offsets.length - 1))] ?? Infinity, frozen_ms: frozen(s), frame_ms: frameMs(s) };
}

/** A line without one: her mouth's shape against the voice's envelope at the voice's time. */
function mouthResult(s: Sample[], t0: number, t1: number, env: ReturnType<typeof envelopeOf>): Result {
  // The lag between the shown mouth and the envelope on the voice's clock, at the start and at the end of the
  // line: drift is how far it moved over the 20 s.
  const lag = (from: number, to: number) => {
    const win = s.filter((x, i) => !x.paused && shownAt(x) >= from && shownAt(x) <= to && i > 0);
    let best = 0;
    let bestMiss = Infinity;
    for (let d = -0.2; d <= 0.2001; d += 0.01) {
      const miss = win.filter((x) => talking(x, s[s.indexOf(x) - 1]) !== ((env.levels[Math.floor((shownAt(x) + LEAD_S + d) * env.fps)] ?? 0) >= 2)).length;
      if (miss < bestMiss || (miss === bestMiss && Math.abs(d) < Math.abs(best))) [best, bestMiss] = [d, miss];
    }
    return best * 1000;
  };
  const early = lag(t0, t0 + 5);
  const late = lag(t1 - 5, t1);
  return { ...startEnd(s, t0, t1), drift_ms: Math.max(Math.abs(early), Math.abs(late)), frozen_ms: frozen(s), frame_ms: frameMs(s) };
}

/** The longest time an open or moving mouth was shown while the voice did not advance (a stall): 0 wanted. */
function frozen(s: Sample[]): number {
  let worst = 0;
  let since: number | null = null;
  for (let k = 1; k < s.length; k++) {
    const x = s[k]!;
    const still = x.at === s[k - 1]!.at && x.at > 0 && !x.ended;
    const showing = (x.mouth !== null && x.mouth >= 0) || (isLine(x) && !x.vp);
    if (still && showing) {
      since ??= s[k - 1]!.w;
      worst = Math.max(worst, x.w - since);
    } else since = null;
  }
  return worst;
}

/** A real line of the media pack (AV_REAL: its clip, its envelope from voice/mouth.py, its line video). */
interface Real {
  lang: string;
  audio: string;
  video: string | null;
  levels: string;
  duration: number;
}

async function run(page: Page, kind: "video" | "mouth" | "live", real?: Real): Promise<Result> {
  const audio = speech(kind === "video" ? 7 : kind === "mouth" ? 11 : 13);
  const synthetic = voiced(audio);
  const env = real ? { fps: 50, levels: Uint8Array.from(real.levels, (c) => c.charCodeAt(0) - 48) } : synthetic.env;
  const lv = [...env.levels];
  const t0 = real ? lv.findIndex((l) => l >= 2) / 50 : synthetic.t0;
  const t1 = real ? (lv.length - [...lv].reverse().findIndex((l) => l >= 2)) / 50 : synthetic.t1;
  const body = real ? readFileSync(real.audio) : wav(audio);
  const clipLength = real ? real.duration : audio.length / RATE;
  const lineVideo = real?.video ? readFileSync(real.video) : LINE_MP4;
  const lang = (real?.lang ?? (kind === "mouth" ? "en" : "tr")) as "tr" | "en" | "ar" | "ru";
  const clip = kind === "live" ? null : `/api/v1/clips/${KEY}.mp3`;
  const api = new FixtureApi({ resumeAt: "question_1", language: lang, presentation: { host: { intro_lines: [] } }, firstQuestion: { clip_url: clip } });
  await api.install(page);
  await probe(page);
  // Every other line of the turn (the resume line) is a short silence: only the measured line speaks.
  await page.route("**/api/v1/clips/*.mp3*", (r) => r.fulfill({ status: 200, contentType: "audio/wav", body: wav(new Float32Array(RATE / 2)) }));
  await page.route("**/media/mascot/mouth/*.json", (r) => r.fulfill({ status: 404, body: "" }));
  let liveUrl = "";
  if (kind === "live") {
    await page.route("**/api/v1/tts", async (r) => {
      const text = String((r.request().postDataJSON() as { text_tr?: string }).text_tr ?? "");
      const id = text.startsWith("Ağrı kolunuza") ? "question" : `other-${text.length}`;
      if (id === "question") liveUrl = `/api/v1/clips/live-${id}.mp3`;
      await r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ clip_url: `/api/v1/clips/live-${id}.mp3`, speaker: "viva" }) });
    });
    await page.route("**/api/v1/clips/live-question.mp3*", (r) => ranged(r, body, real ? "audio/mpeg" : "audio/wav"));
  } else {
    await page.route(`**/api/v1/clips/${KEY}.mp3*`, (r) => ranged(r, body, real ? "audio/mpeg" : "audio/wav"));
  }
  if (kind === "video") {
    await page.route("**/media/mascot/lines/index.json", (r) => r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ schema: 1, lines: { [KEY]: {} } }) }));
    await page.route(`**/media/mascot/lines/${KEY}.mp4`, (r) => ranged(r, lineVideo, "video/mp4"));
  }
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), CONSENTS);
  await page.goto("/");
  await expect(page.locator(".stg")).toBeVisible({ timeout: 30_000 });
  const mine = (src: string) => (kind === "live" ? !!liveUrl && src.endsWith(liveUrl) : src.includes(KEY));
  // The line is said to its end, then a second more (her face at rest after it).
  await expect.poll(async () => (await page.evaluate(() => (window as unknown as { __av: Sample[] }).__av)).some((x) => mine(x.src) && x.ended), { timeout: 50_000, intervals: [500] }).toBe(true);
  await page.waitForTimeout(1000);
  const all = await page.evaluate(() => (window as unknown as { __av: Sample[] }).__av);
  const from = all.findIndex((x) => mine(x.src));
  const s = all.slice(from);
  if (process.env.AV_DUMP_DIR) writeFileSync(`${process.env.AV_DUMP_DIR}/${kind}-${real?.lang ?? "syn"}-${page.viewportSize()?.width}.json`, JSON.stringify({ t0, t1, levels: [...env.levels].join(""), s: all }));
  // A line video is made frame for frame with its clip: its lips start with the clip's first frame and end
  // with its last, so its window is the whole clip.
  return kind === "video" ? lineVideoResult(s, 0, clipLength) : mouthResult(s, t0, t1, env);
}

for (const size of [
  { width: 1280, height: 800 },
  { width: 1080, height: 1920 },
]) {
  test.describe(`voice and video in sync at ${size.width}x${size.height}`, () => {
    test.use({ viewport: size });
    for (const kind of ["video", "mouth", "live"] as const) {
      const label = { video: "a Turkish line with its lip-synced video", mouth: "an English line without one", live: "a line said live" }[kind];
      test(`${label}: starts with the voice, ends with it, no drift`, async ({ page }, info) => {
        test.setTimeout(120_000);
        const r = await run(page, kind);
        await info.attach(`av-sync-${kind}-${size.width}x${size.height}.json`, { body: JSON.stringify(r), contentType: "application/json" });
        console.log(`av-sync ${kind} ${size.width}x${size.height} ${JSON.stringify(r)}`);
        expect(r.start_ms, "the mouth before the voice").toBeGreaterThanOrEqual(-START_MS);
        expect(r.closed_ms, "a still mouth painted after the sound's first 80 ms").toBeLessThan(START_MS);
        expect(r.end_ms, "the mouth after the voice").toBeLessThanOrEqual(END_MS);
        expect(r.drift_ms, "drift over 20 s").toBeLessThanOrEqual(DRIFT_MS);
        expect(r.frozen_ms, "an open mouth on a voice that does not move").toBeLessThanOrEqual(120);
      });
    }
  });
}

// Real lines of the media pack, one per language, where AV_REAL names them (a measurement for the audit, with
// the pack's own clips and line video: AV_REAL=<json list of Real>). The Turkish one has its line video.
for (const real of process.env.AV_REAL ? (JSON.parse(readFileSync(process.env.AV_REAL, "utf8")) as Real[]) : []) {
  test(`a real ${real.lang} line of the media pack${real.video ? " with its line video" : ""}`, async ({ page }, info) => {
    test.setTimeout(120_000);
    const kind = real.video ? "video" : "mouth";
    const r = await run(page, kind, real);
    await info.attach(`av-sync-real-${real.lang}.json`, { body: JSON.stringify(r), contentType: "application/json" });
    console.log(`av-sync real-${real.lang} ${kind} ${JSON.stringify(r)}`);
  });
}
