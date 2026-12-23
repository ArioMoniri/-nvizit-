import { expect, test, type Page } from "@playwright/test";
import { FixtureApi, STAGE_PRESENTATION } from "./fixtureApi";

/**
 * The pre-visit's three characters, with their voices and their faces (owner decisions 103, 104, 164, 177, 178):
 * - Vida, on video (`colleague.mode: video`): seen while he is introduced and while he asks the department's
 *   prepared follow-up question in his own clip; his mouth moves with that clip only, Viva's stays closed
 *   meanwhile; he leaves the stage after.
 * - Vela: voice only, the questions the model wrote. While her line plays there is no figure of her, Vida is not
 *   on the stage either, and no mouth moves on screen.
 * - "Dinle": Viva's mouth moves with the read-back while it sounds, and only then.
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

/** A visit at the second question: Vida's prepared follow-up (decision 177), or a question the model wrote. */
async function visit(page: Page, kind: "prepared" | "model", intro = false) {
  const asked: { text_tr: string; speaker?: string }[] = [];
  const api = new FixtureApi({
    resumeAt: "question_2",
    presentation: { ...STAGE_PRESENTATION, ...(intro ? {} : { host: { intro_lines: [] } }), colleague: { ...(STAGE_PRESENTATION.colleague as object), mode: "video" } },
    ...(kind === "prepared" ? { vidaAt: "question_2" as const } : { followupAt: "question_2" as const, followupClip: false }),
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
  await page.route("**/api/v1/clips/*.mp3*", (r) => r.fulfill({ status: 200, contentType: "audio/wav", body: voicedWav(intro ? 2.5 : 6) }));
  await page.route("**/media/mascot/mouth/*.json", (r) => r.fulfill({ status: 404, body: "" }));
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), CONSENTS);
  await page.goto("/");
  await expect(page.locator(".stg")).toBeVisible({ timeout: 30_000 });
  return asked;
}

test.use({ viewport: { width: 1280, height: 800 } });

test("Vida is introduced, then asks a prepared follow-up in his own clip: on stage only then, his mouth with it, Viva's closed", async ({ page }) => {
  test.setTimeout(240_000);
  await visit(page, "prepared", true);
  const his = (f: Frame) => f.src.endsWith("/vida-prepared.mp3") && f.playing;
  // Introduced: his figure beside her while the line that names him is said.
  await expect(page.locator(".sg-line")).toContainText("ekip arkadaşım Vida", { timeout: 90_000 });
  await expect(page.locator(".stg[data-col]")).toHaveCount(1, { timeout: 15_000 });
  // The opening ends with her "ready?": the patient taps it.
  await page.getByRole("button", { name: "Hazırım" }).click({ timeout: 90_000 });
  // His prepared follow-up, played to its end.
  await expect.poll(async () => (await frames(page)).some(his), { timeout: 120_000 }).toBe(true);
  await expect.poll(async () => {
    const all = await frames(page);
    let k = -1;
    all.forEach((f, i) => {
      if (his(f)) k = i;
    });
    return k >= 0 && all.slice(k + 1).some((f) => !f.playing);
  }, { timeout: 60_000 }).toBe(true);
  const all = await frames(page);
  const first = all.findIndex(his);
  const during = all.filter(his);
  expect(during.length).toBeGreaterThanOrEqual(3);
  expect(during.every((f) => f.col)).toBe(true);
  expect(during.some((f) => (f.colMouth ?? -1) >= 0)).toBe(true);
  expect(during.every((f) => (f.vivaMouth ?? -1) < 0)).toBe(true);
  // Viva's own lines between his introduction and his question (the hand-over): his mouth never moves.
  const hers = all.slice(0, first).filter((f) => f.playing);
  expect(hers.length).toBeGreaterThan(0);
  expect(hers.every((f) => (f.colMouth ?? -1) < 0)).toBe(true);
  // After his voice: his mouth closed, and he leaves the stage while the patient answers.
  const after = all.slice(first).filter((f, i, r) => i > 0 && !f.playing && !r[i - 1]!.playing);
  expect(after.length).toBeGreaterThan(0);
  expect(after.every((f) => (f.colMouth ?? -1) < 0)).toBe(true);
  await expect(page.locator(".stg[data-col]")).toHaveCount(0, { timeout: 30_000 });
});

test("a question the model wrote is Vela's: voice only, no figure of her, Vida off the stage, no mouth moves", async ({ page }) => {
  test.setTimeout(150_000);
  const asked = await visit(page, "model");
  await expect.poll(() => asked.some((b) => b.speaker === "vela"), { timeout: 60_000 }).toBe(true);
  await expect.poll(async () => (await frames(page)).filter((f) => f.src.endsWith("/vela-live.mp3") && f.playing).length, { timeout: 60_000 }).toBeGreaterThanOrEqual(3);
  const hers = (await frames(page)).filter((f) => f.src.endsWith("/vela-live.mp3") && f.playing);
  expect(hers.every((f) => f.card === "vela")).toBe(true);
  expect(hers.every((f) => !f.col && f.colMouth === null)).toBe(true);
  expect(hers.every((f) => (f.vivaMouth ?? -1) < 0)).toBe(true);
  await expect(page.locator(".sg-cast[data-speaker='vela'] img, .sg-cast[data-speaker='vela'] video")).toHaveCount(0);
});

for (const who of ["viva", "vela"] as const)
test(`Dinle (decisions 178, 183): read by ${who}: ${who === "viva" ? "her mouth moves with it while it sounds, and only then" : "no mouth moves (Vela's voice)"}`, async ({ page }) => {
  test.setTimeout(150_000);
  const api = new FixtureApi({ resumeAt: "story", presentation: { research: { enabled: false } }, clips: true });
  await api.install(page);
  await probe(page);
  // On the pod the read-back is Viva's when her own female on-prem voice is set (decision 183), else Vela's.
  await page.route("**/api/v1/tts", (r) => r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ clip_url: "/api/v1/clips/readback.mp3", speaker: who }) }));
  await page.route("**/api/v1/clips/*.mp3*", (r) => r.fulfill({ status: 200, contentType: "audio/wav", body: voicedWav(3) }));
  await page.route("**/media/mascot/mouth/*.json", (r) => r.fulfill({ status: 404, body: "" }));
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), CONSENTS);
  await page.goto("/");
  await expect(page.getByTestId("story-sheet")).toBeVisible({ timeout: 60_000 });
  const reading = (f: Frame) => f.src.endsWith("/readback.mp3") && f.playing;
  // The read-back that opens the screen, then "Dinle" again.
  await expect.poll(async () => (await frames(page)).filter(reading).length, { timeout: 60_000 }).toBeGreaterThanOrEqual(3);
  await expect.poll(async () => (await frames(page)).slice(-5).every((f) => !f.playing), { timeout: 90_000 }).toBe(true);
  const before = (await frames(page)).length;
  await page.locator(".sg-paper__head .sg-storyfix").click();
  await expect.poll(async () => (await frames(page)).slice(before).filter(reading).length, { timeout: 60_000 }).toBeGreaterThanOrEqual(3);
  const all = await frames(page);
  if (who === "vela") {
    expect(all.every((f) => (f.vivaMouth ?? -1) < 0)).toBe(true);
    return;
  }
  expect(all.filter(reading).some((f) => (f.vivaMouth ?? -1) >= 0)).toBe(true);
  // Never open while no voice sounds (this frame and the one before: the probe reads the page before the mouth
  // layer's own update of the frame).
  expect(all.filter((f, i) => i > 0 && !f.playing && !all[i - 1]!.playing).every((f) => (f.vivaMouth ?? -1) < 0)).toBe(true);
});
