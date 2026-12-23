import { mkdirSync } from "node:fs";
import { expect, test, type Browser, type Page } from "@playwright/test";
import { FixtureApi, STAGE_PRESENTATION } from "./fixtureApi";
import { expectNoAxeViolations } from "./helpers";

/**
 * Owner addendum 2026-12-22 (items 6 and 7): the booth's three characters.
 * - The opening names Vida only while she is on screen (by voice: her card with her tablet, on the glass).
 * - Vela has no face on purpose: her own line is signed (owner decision 162), so she introduces herself, voice only, with a
 *   small sound-wave badge; every line with no playable pre-rendered clip (an unscripted question, a missing
 *   clip) is hers, asked of the on-prem voice by name (`speaker: vela`), and her badge is up while it plays.
 * axe at 360x640, 768x1024 and 1280x800; screenshots (deviceScaleFactor 2) to CHARS_SHOTS_DIR when it is set.
 */
const DIR = process.env.CHARS_SHOTS_DIR;
const VIEWPORTS = [
  { name: "360x640", width: 360, height: 640 },
  { name: "768x1024", width: 768, height: 1024 },
  { name: "1280x800", width: 1280, height: 800 },
] as const;
const CONSENTS = ["health_data_processing", "ai_processing_cross_border"];
/** Vela's own line, `vela_intro` as owner decision 162 signed it (2026-12-23): the booth's dictionary says it. */
const VELA_INTRO = "Ben de {name}. Beni ekranda görmezsiniz, yalnızca sesimi duyarsınız: önceden hazırlanmamış bir soru olduğunda onu ben sorarım.";

test.use({ launchOptions: { args: ["--autoplay-policy=no-user-gesture-required"] } });

async function open(browser: Browser, vp: (typeof VIEWPORTS)[number], api: FixtureApi, speaks: boolean): Promise<Page> {
  const ctx = await browser.newContext({ viewport: { width: vp.width, height: vp.height }, deviceScaleFactor: 2, hasTouch: true, locale: "tr-TR", serviceWorkers: "block" });
  const page = await ctx.newPage();
  await api.install(page);
  if (speaks) await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), CONSENTS);
  return page;
}

async function shot(page: Page, name: string): Promise<void> {
  if (!DIR) return;
  mkdirSync(DIR, { recursive: true });
  await page.waitForTimeout(500);
  await page.screenshot({ path: `${DIR}/${name}.png`, animations: "disabled" });
}

/** Live speech as the pod answers it: asked for Vela by name, her clip (a short silent WAV) and her label. */
async function liveSpeech(page: Page): Promise<{ asked: { text_tr: string; speaker?: string }[]; played: string[] }> {
  const asked: { text_tr: string; speaker?: string }[] = [];
  const played: string[] = [];
  await page.route("**/api/v1/tts", (r) => {
    const body = r.request().postDataJSON() as { text_tr: string; speaker?: string };
    asked.push(body);
    const vela = body.speaker === "vela";
    return r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ clip_url: vela ? "/api/v1/clips/vela-live.mp3" : "/api/v1/clips/fixture.mp3", speaker: vela ? "vela" : "viva" }) });
  });
  await page.route("**/api/v1/clips/vela-live.mp3", (r) => {
    played.push("vela-live");
    return r.fulfill({ status: 200, contentType: "audio/wav", body: silentWav(2.5) });
  });
  await page.route("**/api/v1/clips/fixture.mp3", (r) => r.fulfill({ status: 200, contentType: "audio/wav", body: silentWav(0.6) }));
  return { asked, played };
}

const line = (page: Page) => page.locator(".sg-line");
const card = (page: Page, who: "vida" | "vela") => page.locator(`.sg-say .sg-glass.sg-cast[data-speaker="${who}"]`);

for (const vp of VIEWPORTS) {
  test(`the opening shows Vida while she is named, ${vp.name}`, async ({ browser }) => {
    test.setTimeout(120_000);
    // By voice (`colleague.mode: voice_only`, an admin choice): her card. On video, the default, his figure
    // (castAv.spec.ts).
    const page = await open(browser, vp, new FixtureApi({ resumeAt: "question_1", presentation: { colleague: { ...(STAGE_PRESENTATION.colleague as object), mode: "voice_only" } } }), false);
    await page.goto("/");
    await expect(page.locator(".stg")).toBeVisible({ timeout: 30_000 });
    await expect(line(page)).toContainText("Ben Viva", { timeout: 30_000 });
    await expect(card(page, "vida")).toHaveCount(0);
    await expect(line(page)).toContainText("Bu da ekip arkadaşım Vida", { timeout: 60_000 });
    await expect(card(page, "vida")).toBeVisible();
    await expect(card(page, "vida")).toContainText("Vida");
    await expect(card(page, "vida").locator(".tab")).toHaveCount(1);
    // Unsigned, Vela's line is not said and she is not named.
    await expect(card(page, "vela")).toHaveCount(0);
    await shot(page, `intro-vida-${vp.name}`);
    await expectNoAxeViolations(page, `intro, Vida named (${vp.name})`);
    await page.context().close();
  });

  test(`signed (decision 162), Vela introduces herself with her sound-wave badge and her own voice, ${vp.name}`, async ({ browser }) => {
    test.setTimeout(150_000);
    const page = await open(browser, vp, new FixtureApi({ resumeAt: "question_1", presentation: {}, clips: true }), true);
    const speech = await liveSpeech(page);
    // No phrase is stubbed: the booth's own signed line (the api serves the same phrase).
    await page.goto("/");
    await expect(page.locator(".stg")).toBeVisible({ timeout: 30_000 });
    await expect(line(page)).toContainText("Beni ekranda görmezsiniz", { timeout: 90_000 });
    await expect(card(page, "vela")).toBeVisible();
    await expect(card(page, "vela")).toContainText("Vela");
    await expect(card(page, "vela").locator(".av .wv i").first()).toBeVisible();
    await expect(card(page, "vela").locator("img, video, svg")).toHaveCount(0);
    await expect.poll(() => speech.asked.some((b) => b.speaker === "vela" && b.text_tr === VELA_INTRO.replace("{name}", "Vela")), { timeout: 15_000 }).toBe(true);
    await expect.poll(() => speech.played.length, { timeout: 15_000 }).toBeGreaterThan(0);
    await shot(page, `intro-vela-${vp.name}`);
    await expectNoAxeViolations(page, `intro, Vela's own line (${vp.name})`);
    await page.context().close();
  });

  test(`an unscripted question shows the Vela badge and plays live speech in her voice, ${vp.name}`, async ({ browser }) => {
    test.setTimeout(150_000);
    // A follow-up phrased live (no clip of it exists), at the second question; the intro is behind her.
    const api = new FixtureApi({ resumeAt: "question_2", presentation: { ...STAGE_PRESENTATION, host: { intro_lines: [] } }, followupAt: "question_2", followupClip: false, clips: true });
    const page = await open(browser, vp, api, true);
    const speech = await liveSpeech(page);
    await page.goto("/");
    await expect(page.locator(".stg")).toBeVisible({ timeout: 30_000 });
    await expect(card(page, "vela")).toBeVisible({ timeout: 60_000 });
    await expect(card(page, "vela")).toContainText("Vela");
    await expect(card(page, "vela").locator(".av .wv")).toHaveCount(1);
    await expect(card(page, "vela").locator(".tab, img, video, svg")).toHaveCount(0);
    await expect(page.locator(".sg-col")).toHaveCount(0);
    await expect.poll(() => speech.asked.some((b) => b.speaker === "vela"), { timeout: 15_000 }).toBe(true);
    await expect.poll(() => speech.played.length, { timeout: 15_000 }).toBeGreaterThan(0);
    await shot(page, `unscripted-vela-${vp.name}`);
    await expectNoAxeViolations(page, `unscripted question, Vela (${vp.name})`);
    await page.context().close();
  });
}

test("a missing Viva clip is said by Vela, with her badge, never in Viva's voice", async ({ browser }) => {
  test.setTimeout(120_000);
  const KEY = "d".repeat(64);
  const api = new FixtureApi({ resumeAt: "question_1", presentation: { host: { intro_lines: [] } }, firstQuestion: { clip_url: `/api/v1/clips/${KEY}.mp3` } });
  const page = await open(browser, VIEWPORTS[1], api, true);
  const speech = await liveSpeech(page);
  await page.route(`**/api/v1/clips/${KEY}.mp3`, (r) => r.fulfill({ status: 404, body: "" }));
  await page.goto("/");
  await expect(line(page)).toContainText("Ağrı kolunuza", { timeout: 30_000 });
  await expect.poll(() => speech.asked.find((b) => b.text_tr.startsWith("Ağrı kolunuza"))?.speaker, { timeout: 15_000 }).toBe("vela");
  await expect(card(page, "vela")).toBeVisible({ timeout: 15_000 });
  await shot(page, "missing-clip-vela-1280x800");
});

/** A short silent WAV (16-bit mono 8 kHz), so the player has a real clip to play and end. */
function silentWav(seconds: number): Buffer {
  const rate = 8000;
  const samples = Math.round(rate * seconds);
  const b = Buffer.alloc(44 + samples * 2);
  b.write("RIFF", 0);
  b.writeUInt32LE(36 + samples * 2, 4);
  b.write("WAVEfmt ", 8);
  b.writeUInt32LE(16, 16);
  b.writeUInt16LE(1, 20);
  b.writeUInt16LE(1, 22);
  b.writeUInt32LE(rate, 24);
  b.writeUInt32LE(rate * 2, 28);
  b.writeUInt16LE(2, 32);
  b.writeUInt16LE(16, 34);
  b.write("data", 36);
  b.writeUInt32LE(samples * 2, 40);
  return b;
}
