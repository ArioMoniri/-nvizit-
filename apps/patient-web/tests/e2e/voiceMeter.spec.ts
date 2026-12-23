import { mkdirSync } from "node:fs";
import { expect, test, type Page, type WebSocketRoute } from "@playwright/test";
import { FixtureApi } from "./fixtureApi";
import { voiceWav } from "./hearingKit";

/**
 * #473 (owner report): the listening bar's live level is seven rounded bars in a soft pill, in the accent while
 * a voice is heard, rising with the microphone; how well the last answer was heard is a round mark with a tick
 * or an exclamation (shape as well as colour), named with the signed words. It keeps the old row's size and
 * place. Chromium's fake microphone plays a speech-like voice; the fixture relay listens and, on the second
 * question, sends a "poor" verdict. Frames go to METER_SHOTS when set.
 */
const SHOTS = process.env.METER_SHOTS;
test.use({
  launchOptions: { args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", `--use-file-for-fake-audio-capture=${voiceWav("meter", 0.3)}`] },
  permissions: ["microphone"],
});
const CONSENTS = ["health_data_processing", "ai_processing_cross_border", "voice_recording"];
const RUN = "0193a1b2-0004-7000-8000-000000000001";
const SIZES = [
  ["portrait", { width: 1080, height: 1920 }],
  ["landscape", { width: 1920, height: 1080 }],
  ["phone", { width: 390, height: 844 }],
] as const;

/** A relay that only listens (no final): the open question keeps its listening bar. */
async function listenOnly(page: Page) {
  await page.routeWebSocket(/\/api\/v1\/sessions\/[^/]+\/stt$/, (ws: WebSocketRoute) => {
    ws.onMessage(() => undefined);
  });
}

async function openNarrative(page: Page) {
  await listenOnly(page);
  await new FixtureApi({ resumeAt: "narrative", presentation: { host: { intro_lines: [] } } }).install(page);
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), CONSENTS);
  await page.goto("/");
  await expect(page.locator('.sg-dock[data-d="listen"]')).toBeVisible({ timeout: 30_000 });
}

for (const [name, size] of SIZES) {
  test(`the live level: seven rounded bars in a pill, rising with the voice, ${name}`, async ({ browser }) => {
    const ctx = await browser.newContext({ viewport: size, deviceScaleFactor: 1, hasTouch: true, locale: "tr-TR", serviceWorkers: "block" });
    const page = await ctx.newPage();
    await openNarrative(page);
    const meter = page.getByTestId("voice-meter");
    await expect(meter.locator("i")).toHaveCount(7);
    // In the old row's place: one line with the label, 2.2rem high.
    const box = (await meter.boundingBox())!;
    const rem = await page.evaluate(() => parseFloat(getComputedStyle(document.documentElement).fontSize));
    expect(Math.abs(box.height - 2.2 * rem)).toBeLessThanOrEqual(1.5);
    // Rounded, and each at least 6 px wide (the old bars were hairlines).
    const bar = await meter.locator("i").first().evaluate((el) => ({ w: el.getBoundingClientRect().width, r: getComputedStyle(el).borderRadius }));
    // (a phone's tight row narrows them; on the kiosk they keep their full width)
    expect(bar.w).toBeGreaterThanOrEqual(size.width < 700 ? 3 : 6);
    // Nothing of the row is pushed out of the tray: the done key stays whole inside it.
    const tray = (await page.locator(".sg-dock").boundingBox())!;
    const done = (await page.locator(".sg-dock .sg-key--pri").boundingBox())!;
    expect(done.x + done.width).toBeLessThanOrEqual(tray.x + tray.width + 0.5);
    expect(bar.r).not.toBe("0px");
    // The bars move with the microphone (the fake voice plays for 1.2 s in each 4 s).
    const scales = new Set<string>();
    for (let n = 0; n < 24; n += 1) {
      scales.add(await meter.locator("i").nth(3).evaluate((el) => getComputedStyle(el).transform));
      await page.waitForTimeout(120);
    }
    expect(scales.size).toBeGreaterThan(2);
    if (SHOTS) {
      mkdirSync(SHOTS, { recursive: true });
      // while a voice is heard (the accent), then at rest
      await expect(page.locator(".sg-live[data-speech]")).toBeVisible({ timeout: 8000 });
      await page.locator(".sg-dock").screenshot({ path: `${SHOTS}/meter-${name}-voice.png` });
      await expect(page.locator(".sg-live[data-speech]")).toHaveCount(0, { timeout: 8000 });
      await page.locator(".sg-dock").screenshot({ path: `${SHOTS}/meter-${name}.png` });
      await page.screenshot({ path: `${SHOTS}/meter-${name}-stage.png` });
    }
    await ctx.close();
  });
}

test("the hearing mark: a tick or an exclamation, named, not a colour-only dot", async ({ browser }) => {
  const ctx = await browser.newContext({ viewport: { width: 1080, height: 1920 }, deviceScaleFactor: 1, hasTouch: true, locale: "tr-TR", serviceWorkers: "block" });
  const page = await ctx.newPage();
  // On a yes/no question the hint and the mark stand on the microphone control.
  await page.routeWebSocket(/\/api\/v1\/sessions\/[^/]+\/stt$/, (ws: WebSocketRoute) => {
    let frames = 0;
    ws.onMessage((m) => {
      if (typeof m === "string") return;
      frames += 1;
      if (frames === 8) {
        ws.send(JSON.stringify({ type: "final", text: "hıı", words: [], stt_run_id: RUN }));
        ws.send(JSON.stringify({ type: "hearing", stt_run_id: RUN, utterance: 0, rms_dbfs: -48, noise_dbfs: -57, snr_db: 9, clipping_pct: 0, speech_ratio: 0.9, speech_ms: 1100, confidence: null, quality: "poor", distance: "far", reason: "quiet" }));
      }
    });
  });
  await new FixtureApi({ resumeAt: "question_1", presentation: { host: { intro_lines: [] } } }).install(page);
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), CONSENTS);
  await page.goto("/");
  const mark = page.locator(".sg-mic .sg-qmark");
  await expect(mark).toHaveAttribute("data-q", "poor", { timeout: 30_000 });
  await expect(mark).toHaveAttribute("role", "img");
  await expect(mark).toHaveAttribute("aria-label", "Ses kalitesi düşük");
  // Its shape says it too: the exclamation, not the tick.
  await expect(mark.locator("path")).toHaveAttribute("d", /^M10 5\.6/);
  const b = (await mark.boundingBox())!;
  expect(b.width).toBeGreaterThanOrEqual(16);
  if (SHOTS) await page.locator(".sg-top").screenshot({ path: `${SHOTS}/meter-mark-poor.png` });
  await ctx.close();
});
