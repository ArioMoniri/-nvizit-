import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { expect, test, type Page } from "@playwright/test";
import { FixtureApi } from "./fixtureApi";

/**
 * Owner finding 6 (kit 3f.1, live Chrome visit): Viva's mouth said other words. While a line's voice played, the
 * booth showed the generic muted loop `clips/speaking.mp4`, unrelated to the words. Now:
 *   (a) a line with its own lip-synced video plays that video while its voice plays;
 *   (b) a line without one never shows `speaking.mp4`: her still pose with her mouth driven by that line's own
 *       voice (open with its sounds, closed in its pauses), from her own sprites.
 * `speaking.mp4` is never fetched, in either case.
 */
const KEY = "6".repeat(64);
const MP4 = readFileSync(fileURLToPath(new URL("../../public/stage/clips/check.mp4", import.meta.url)));
const CONSENTS = ["health_data_processing", "ai_processing_cross_border"];
const SPEAKING = "/stage/clips/speaking.mp4";

async function visit(page: Page, video: boolean): Promise<{ speakingFetched: () => boolean }> {
  const api = new FixtureApi({ resumeAt: "question_1", presentation: { host: { intro_lines: [] } }, firstQuestion: { clip_url: `/api/v1/clips/${KEY}.mp3` } });
  await api.install(page);
  let speaking = false;
  page.on("request", (r) => {
    if (new URL(r.url()).pathname === SPEAKING) speaking = true;
  });
  await page.route("**/media/mascot/lines/index.json", (r) => r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ schema: 1, lines: video ? { [KEY]: {} } : {} }) }));
  await page.route(`**/media/mascot/lines/${KEY}.mp4`, (r) => r.fulfill({ status: 200, contentType: "video/mp4", body: MP4 }));
  // Her line's voice: 4 s of syllables (voiced bursts and gaps), so a mouth driven by it opens and closes.
  await page.route(`**/api/v1/clips/${KEY}.mp3`, (r) => r.fulfill({ status: 200, contentType: "audio/wav", body: syllables(4) }));
  await page.route("**/api/v1/clips/fixture.mp3", (r) => r.fulfill({ status: 200, contentType: "audio/wav", body: syllables(1.5) }));
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), CONSENTS);
  await page.goto("/");
  await expect(page.locator(".stg")).toBeVisible({ timeout: 30_000 });
  await expect(page.locator(".sg-line")).toContainText("Ağrı kolunuza", { timeout: 30_000 });
  return { speakingFetched: () => speaking };
}

/** Samples the figure every animation frame for `ms`: the clip shown, the lip video's state, the mouth's shape. */
async function sample(page: Page, ms: number) {
  return page.evaluate(
    ({ ms, key }) =>
      new Promise<{ clip: string; mascot: string; lipPlaying: boolean; mouth: string | null; generic: boolean }[]>((done) => {
        const out: { clip: string; mascot: string; lipPlaying: boolean; mouth: string | null; generic: boolean }[] = [];
        const t0 = performance.now();
        const tick = () => {
          const viva = document.querySelector<HTMLElement>(".sg-viva");
          const lip = viva?.querySelector<HTMLVideoElement>(`video[data-src$="${key}.mp4"]`);
          const generic = [...(viva?.querySelectorAll<HTMLVideoElement>("video[data-src]") ?? [])].some((v) => (v.dataset.src ?? "").endsWith("/speaking.mp4") && !v.paused);
          out.push({ clip: viva?.dataset.clip ?? "", mascot: viva?.dataset.mascot ?? "", lipPlaying: !!lip && !lip.paused && lip.currentTime > 0, mouth: viva?.querySelector<HTMLElement>(".sg-mouth")?.dataset.v ?? null, generic });
          if (performance.now() - t0 < ms) requestAnimationFrame(tick);
          else done(out);
        };
        requestAnimationFrame(tick);
      }),
    { ms, key: KEY },
  );
}

test("finding 6a: a line with its own lip-synced video plays that video with its voice, never the generic loop", async ({ page }) => {
  const v = await visit(page, true);
  await expect.poll(async () => (await sample(page, 400)).some((s) => s.mascot === "speaking" && s.lipPlaying), { timeout: 20_000 }).toBe(true);
  const rec = await sample(page, 1500);
  expect(rec.some((s) => s.generic)).toBe(false);
  expect(v.speakingFetched()).toBe(false);
});

test("finding 6b: a line with no video of its own is said over her still with her mouth on that voice, never the generic loop", async ({ page }) => {
  const v = await visit(page, false);
  await expect.poll(async () => (await sample(page, 400)).some((s) => s.mascot === "speaking" && s.mouth !== null), { timeout: 20_000 }).toBe(true);
  const rec = (await sample(page, 2500)).filter((s) => s.mascot === "speaking");
  expect(rec.length).toBeGreaterThan(10);
  // Her still (no clip) with her mouth layer; the mouth opens with the voice's sounds and closes in its gaps.
  expect(rec.every((s) => s.clip === "still" && s.mouth !== null)).toBe(true);
  const shapes = new Set(rec.map((s) => s.mouth));
  expect(shapes.has("-1")).toBe(true);
  expect([...shapes].some((m) => m !== "-1")).toBe(true);
  expect(rec.some((s) => s.generic)).toBe(false);
  expect(v.speakingFetched()).toBe(false);
});

/** `seconds` of syllable-like sound (16-bit mono 16 kHz): 0.2 s silence, then 120..240 ms tones with 80..140 ms gaps. */
function syllables(seconds: number): Buffer {
  const rate = 16000;
  const n = Math.round(rate * seconds);
  const pcm = new Int16Array(n);
  let i = Math.round(0.2 * rate);
  let k = 0;
  while (i < n - rate * 0.2) {
    const len = Math.round((0.12 + 0.04 * (k % 4)) * rate);
    for (let j = 0; j < len && i + j < n; j++) pcm[i + j] = Math.round(0.45 * 32767 * Math.sin((2 * Math.PI * 180 * j) / rate) * Math.min(1, j / 80, (len - j) / 80));
    i += len + Math.round((0.08 + 0.02 * (k % 4)) * rate);
    k += 1;
  }
  const b = Buffer.alloc(44 + n * 2);
  b.write("RIFF", 0);
  b.writeUInt32LE(36 + n * 2, 4);
  b.write("WAVEfmt ", 8);
  b.writeUInt32LE(16, 16);
  b.writeUInt16LE(1, 20);
  b.writeUInt16LE(1, 22);
  b.writeUInt32LE(rate, 24);
  b.writeUInt32LE(rate * 2, 28);
  b.writeUInt16LE(2, 32);
  b.writeUInt16LE(16, 34);
  b.write("data", 36);
  b.writeUInt32LE(n * 2, 40);
  Buffer.from(pcm.buffer).copy(b, 44);
  return b;
}

test("decision A: a line with no video of its own borrows the Turkish line's video (video_key_tr) under its own voice", async ({ page }) => {
  const TR = "7".repeat(64);
  const api = new FixtureApi({ resumeAt: "question_1", presentation: { host: { intro_lines: [] } }, firstQuestion: { clip_url: `/api/v1/clips/${KEY}.mp3`, video_key_tr: TR } });
  await api.install(page);
  let speaking = false;
  page.on("request", (r) => {
    if (new URL(r.url()).pathname === SPEAKING) speaking = true;
  });
  // The pod has the Turkish line's video only.
  await page.route("**/media/mascot/lines/index.json", (r) => r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ schema: 1, lines: { [TR]: {} } }) }));
  await page.route(`**/media/mascot/lines/${TR}.mp4*`, (r) => r.fulfill({ status: 200, contentType: "video/mp4", body: MP4 }));
  await page.route(`**/api/v1/clips/${KEY}.mp3`, (r) => r.fulfill({ status: 200, contentType: "audio/wav", body: syllables(4) }));
  await page.route("**/api/v1/clips/fixture.mp3", (r) => r.fulfill({ status: 200, contentType: "audio/wav", body: syllables(1.5) }));
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), CONSENTS);
  await page.goto("/");
  await expect(page.locator(".stg")).toBeVisible({ timeout: 30_000 });
  await expect(page.locator(".sg-line")).toContainText("Ağrı kolunuza", { timeout: 30_000 });
  const lent = (ms: number) =>
    page.evaluate(
      ({ ms, tr }) =>
        new Promise<boolean>((done) => {
          const t0 = performance.now();
          const tick = () => {
            const viva = document.querySelector<HTMLElement>(".sg-viva");
            const v = viva?.querySelector<HTMLVideoElement>(`video[data-src*="${tr}.mp4"]`);
            if (viva?.dataset.mascot === "speaking" && v && !v.paused && v.currentTime > 0) return done(true);
            if (performance.now() - t0 < ms) requestAnimationFrame(tick);
            else done(false);
          };
          requestAnimationFrame(tick);
        }),
      { ms, tr: TR },
    );
  await expect.poll(() => lent(400), { timeout: 20_000 }).toBe(true);
  expect(speaking).toBe(false);
});
