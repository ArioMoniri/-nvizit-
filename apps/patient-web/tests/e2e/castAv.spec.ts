import { expect, test, type Page } from "@playwright/test";
import { FixtureApi, STAGE_PRESENTATION } from "./fixtureApi";

/**
 * The pre-visit's three characters, with their voices and their faces (owner decisions 103, 104, 164):
 * - Vida, on video (`colleague.mode: video`): seen while he is introduced and while he asks his question in his
 *   own clip; his mouth moves with that clip only, Viva's stays closed meanwhile; he leaves the stage after.
 * - Vela: voice only. While her line plays there is no figure of her, Vida is not on the stage either, and no
 *   mouth moves on screen.
 * The booth's players are sampled every animation frame (the voice's address, the figures' mouths).
 */
const CONSENTS = ["health_data_processing", "ai_processing_cross_border"];
const RATE = 16000;

/** 6 s of voiced bursts: something for a mouth to follow (and enough frames on a slow machine). */
function voicedWav(seconds = 6): Buffer {
  const n = Math.round(seconds * RATE);
  const b = Buffer.alloc(44 + n * 2);
  b.write("RIFF", 0);
  b.writeUInt32LE(36 + n * 2, 4);
  b.write("WAVEfmt ", 8);
  b.writeUInt32LE(16, 16);
  b.writeUInt16LE(1, 20);
  b.writeUInt16LE(1, 22);
  b.writeUInt32LE(RATE, 24);
  b.writeUInt32LE(RATE * 2, 28);
  b.writeUInt16LE(2, 32);
  b.writeUInt16LE(16, 34);
  b.write("data", 36);
  b.writeUInt32LE(n * 2, 40);
  for (let i = 0; i < n; i++) {
    const on = i > 0.2 * RATE && i < n - 0.3 * RATE && Math.floor(i / 2400) % 3 !== 2;
    b.writeInt16LE(on ? Math.round(12000 * Math.sin((2 * Math.PI * 170 * i) / RATE)) : 0, 44 + i * 2);
  }
  return b;
}

interface Frame {
  src: string;
  playing: boolean;
  col: boolean;
  colMouth: number | null;
  vivaMouth: number | null;
  card: string | null;
}

async function probe(page: Page): Promise<void> {
  await page.addInitScript(() => {
    const players: HTMLAudioElement[] = [];
    const Native = window.Audio;
    window.Audio = function (src?: string) {
      const a = new Native(src);
      players.push(a);
      return a;
    } as unknown as typeof Audio;
    window.Audio.prototype = Native.prototype;
    const frames: unknown[] = [];
    (window as unknown as { __cast: unknown[] }).__cast = frames;
    const mouth = (sel: string) => {
      const m = document.querySelector<HTMLElement>(`${sel} .sg-mouth`);
      return m ? Number(m.dataset.v) : null;
    };
    const tick = () => {
      const a = players.at(-1);
      frames.push({
        src: a?.currentSrc ?? "",
        playing: !!a && !a.paused && !a.ended && a.currentTime > 0,
        col: document.querySelector(".stg[data-col]") !== null,
        colMouth: mouth(".sg-col"),
        vivaMouth: mouth(".sg-viva"),
        card: document.querySelector<HTMLElement>(".sg-say .sg-cast")?.dataset.speaker ?? null,
      });
      requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  });
}

const frames = (page: Page) => page.evaluate(() => (window as unknown as { __cast: Frame[] }).__cast);

async function visit(page: Page, vidaClip: boolean) {
  const asked: { text_tr: string; speaker?: string }[] = [];
  const api = new FixtureApi({
    resumeAt: "question_2",
    presentation: { ...STAGE_PRESENTATION, host: { intro_lines: [] }, colleague: { ...(STAGE_PRESENTATION.colleague as object), mode: "video" } },
    followupAt: "question_2",
    followupClip: vidaClip,
    clips: true,
  });
  await api.install(page);
  await probe(page);
  await page.route("**/api/v1/tts", (r) => {
    const body = r.request().postDataJSON() as { text_tr: string; speaker?: string };
    asked.push(body);
    const vela = body.speaker === "vela";
    return r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ clip_url: vela ? "/api/v1/clips/vela-live.mp3" : "/api/v1/clips/viva-live.mp3", speaker: vela ? "vela" : "viva" }) });
  });
  await page.route("**/api/v1/clips/*.mp3*", (r) => r.fulfill({ status: 200, contentType: "audio/wav", body: voicedWav() }));
  await page.route("**/media/mascot/mouth/*.json", (r) => r.fulfill({ status: 404, body: "" }));
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), CONSENTS);
  await page.goto("/");
  await expect(page.locator(".stg")).toBeVisible({ timeout: 30_000 });
  return asked;
}

test.use({ viewport: { width: 1280, height: 800 } });

test("Vida asks his question in his own clip, on stage, his mouth with it, Viva's closed; he leaves after", async ({ page }) => {
  test.setTimeout(150_000);
  await visit(page, true);
  // His line played to its end.
  await expect.poll(async () => (await frames(page)).some((f) => f.src.endsWith("/vida-followup.mp3") && f.playing), { timeout: 60_000 }).toBe(true);
  await expect.poll(async () => {
    const all = await frames(page);
    let k = -1;
    all.forEach((f, i) => {
      if (f.src.endsWith("/vida-followup.mp3") && f.playing) k = i;
    });
    return k >= 0 && all.slice(k + 1).some((f) => !f.playing);
  }, { timeout: 60_000 }).toBe(true);
  const all = await frames(page);
  const his = all.filter((f) => f.src.endsWith("/vida-followup.mp3") && f.playing);
  expect(his.length).toBeGreaterThanOrEqual(3);
  // On stage while he speaks, his mouth moves with his voice, hers does not.
  expect(his.every((f) => f.col)).toBe(true);
  expect(his.some((f) => (f.colMouth ?? -1) >= 0)).toBe(true);
  expect(his.every((f) => (f.vivaMouth ?? -1) < 0)).toBe(true);
  // Viva's own line (the hand-over): his mouth never moves.
  const hers = all.filter((f) => f.playing && !f.src.endsWith("/vida-followup.mp3"));
  expect(hers.length).toBeGreaterThan(0);
  expect(hers.every((f) => (f.colMouth ?? -1) < 0)).toBe(true);
  // His mouth is closed once his voice is over, and he leaves the stage while the patient answers.
  const after = all.slice(all.findIndex((f) => f.src.endsWith("/vida-followup.mp3") && f.playing)).filter((f) => !f.playing);
  expect(after.length).toBeGreaterThan(0);
  expect(after.every((f) => (f.colMouth ?? -1) < 0)).toBe(true);
  await expect(page.locator(".stg[data-col]")).toHaveCount(0, { timeout: 30_000 });
});

test("Vela's line: voice only, no figure of her, Vida off the stage, no mouth moves", async ({ page }) => {
  test.setTimeout(150_000);
  const asked = await visit(page, false);
  await expect.poll(() => asked.some((b) => b.speaker === "vela"), { timeout: 60_000 }).toBe(true);
  await expect.poll(async () => (await frames(page)).filter((f) => f.src.endsWith("/vela-live.mp3") && f.playing).length, { timeout: 60_000 }).toBeGreaterThanOrEqual(3);
  const hers = (await frames(page)).filter((f) => f.src.endsWith("/vela-live.mp3") && f.playing);
  expect(hers.every((f) => f.card === "vela")).toBe(true);
  expect(hers.every((f) => !f.col && f.colMouth === null)).toBe(true);
  expect(hers.every((f) => (f.vivaMouth ?? -1) < 0)).toBe(true);
  await expect(page.locator(".sg-cast[data-speaker='vela'] img, .sg-cast[data-speaker='vela'] video")).toHaveCount(0);
});
