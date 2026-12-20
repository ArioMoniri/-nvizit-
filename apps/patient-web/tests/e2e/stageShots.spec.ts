import { mkdirSync } from "node:fs";
import { expect, test, type Browser, type Page } from "@playwright/test";
import { FixtureApi } from "./fixtureApi";

/**
 * Design review screenshots of the stage view (deviceScaleFactor 2) in its three layouts: kiosk landscape,
 * kiosk portrait and phone. Runs only when STAGE_SHOTS_DIR names a folder:
 *   STAGE_SHOTS_DIR=/path pnpm e2e stageShots
 */
const DIR = process.env.STAGE_SHOTS_DIR;
const LAYOUTS = [
  { name: "land", width: 1366, height: 900 },
  { name: "port", width: 1080, height: 1920 },
  { name: "phone", width: 390, height: 844 },
] as const;

test.skip(!DIR, "set STAGE_SHOTS_DIR to take the review screenshots");
test.use({ launchOptions: { args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", "--autoplay-policy=no-user-gesture-required"] } });

const CONSENTS = ["health_data_processing", "ai_processing_cross_border", "voice_recording"];

async function open(browser: Browser, layout: (typeof LAYOUTS)[number], api: FixtureApi, opts: { voice?: boolean; hears?: string } = {}): Promise<Page> {
  const ctx = await browser.newContext({ viewport: { width: layout.width, height: layout.height }, deviceScaleFactor: 2, hasTouch: true, locale: "tr-TR", permissions: opts.voice ? ["microphone"] : [], serviceWorkers: "block" });
  const page = await ctx.newPage();
  await api.install(page);
  if (opts.hears) await hear(page, opts.hears);
  const consents = opts.voice ? CONSENTS : CONSENTS.slice(0, 2);
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), consents);
  await page.goto("/");
  await expect(page.locator(".stg")).toBeVisible();
  return page;
}

/** The fixture STT socket: partial words of the scripted utterance, never a final (the tile stays up). */
async function hear(page: Page, text: string): Promise<void> {
  await page.routeWebSocket(/\/api\/v1\/sessions\/[^/]+\/stt$/, (ws) => {
    const words = text.split(" ");
    let frames = 0;
    const from = Date.now() + 9_000;
    ws.onMessage((m) => {
      if (typeof m === "string" || Date.now() < from) return;
      frames += 1;
      const n = Math.min(words.length, Math.ceil(frames / 2));
      ws.send(JSON.stringify({ type: "partial", text: words.slice(0, n).join(" "), words: [], stt_run_id: "0193a1b2-0004-7000-8000-000000000009" }));
    });
  });
}

async function shot(page: Page, layout: string, name: string): Promise<void> {
  mkdirSync(DIR!, { recursive: true });
  // Let the entrances and the dock morph settle; the clip keeps playing.
  await page.waitForTimeout(1400);
  // A clip change cross-fades for 140 ms; the review shot shows the settled frame, not the blend.
  await page.screenshot({ path: `${DIR}/${layout}-${name}.png`, animations: "disabled" });
}

const line = (page: Page) => page.locator(".sg-line");
/** The note shown in place after a red-flag answer (it does not fly). */
const settleNote = (page: Page) => page.waitForTimeout(450);
const dock = (page: Page) => page.locator(".sg-dock");

for (const layout of LAYOUTS) {
  test(`stage screens, ${layout.name}`, async ({ browser }) => {
    test.setTimeout(240_000);
    const api = new FixtureApi({ resumeAt: "department", presentation: {}, collected: true, clips: true });
    const page = await open(browser, layout, api);

    // The intro: her lines from the settings, "Hazırım".
    await expect(line(page)).toContainText("Bu da ekip arkadaşım Vida", { timeout: 60_000 });
    await shot(page, layout.name, "intro");
    await page.getByRole("button", { name: "Hazırım" }).click();

    // The booked department, then the open question.
    await expect(line(page)).toContainText("Kardiyoloji", { timeout: 30_000 });
    await page.getByRole("button", { name: "Evet, buraya geldim" }).click();
    await expect(line(page)).toContainText("Bugün sizi buraya ne getirdi", { timeout: 60_000 });
    await page.getByRole("textbox", { name: "Yanıtınız" }).fill("İki gündür göğsümde baskı var");
    await shot(page, layout.name, "type");
    await page.getByRole("button", { name: "Gönder" }).click();

    // The facts to check (one solid card in the tray).
    await expect(page.getByRole("button", { name: "Evet, hepsi doğru" })).toBeVisible({ timeout: 60_000 });
    await shot(page, layout.name, "facts");
    await page.getByRole("button", { name: "Evet, hepsi doğru" }).click();

    // Evet / Hayır.
    await expect(line(page)).toContainText("Ağrı kolunuza", { timeout: 60_000 });
    await expect(dock(page).getByRole("button", { name: "Evet" })).toBeVisible();
    await shot(page, layout.name, "yn");
    // "Why are you asking?": she says why, then asks again.
    await page.getByRole("button", { name: "Yazarak yanıtla" }).click();
    await page.getByRole("textbox", { name: "Yanıtınız" }).fill("neden soruyorsunuz");
    await page.getByRole("button", { name: "Gönder" }).click();
    await expect(page.locator(".sg-pre")).toBeVisible({ timeout: 30_000 });
    await expect(dock(page).getByRole("button", { name: "Hayır" })).toBeVisible({ timeout: 30_000 });
    await shot(page, layout.name, "why");
    await dock(page).getByRole("button", { name: "Hayır" }).click();

    // Section complete, then the number question (her own words: the listening tray).
    await expect(page.locator(".sg-won")).toBeVisible({ timeout: 30_000 });
    await page.waitForTimeout(700);
    await page.screenshot({ path: `${DIR}/${layout.name}-sect.png` });
    await expect(line(page)).toContainText("miligram", { timeout: 60_000 });
    await page.getByRole("textbox", { name: "Yanıtınız" }).fill("100");
    await page.getByRole("button", { name: "Gönder" }).click();

    // Options with icons.
    await expect(line(page)).toContainText("hangileri", { timeout: 60_000 });
    await page.getByRole("button", { name: "Terleme" }).click();
    await page.getByRole("button", { name: "Çarpıntı" }).click();
    await shot(page, layout.name, "opts");

    // History, an answer reopened (typing), the summary.
    await page.getByRole("button", { name: "Görüşme geçmişini aç" }).click();
    await expect(page.getByRole("heading", { name: "Görüşme geçmişi" })).toBeVisible();
    await shot(page, layout.name, "history");
    await page.locator(".sg-turn .sg-it:not([disabled])").nth(1).click();
    await expect(line(page)).toContainText("miligram", { timeout: 30_000 });
    await page.getByRole("textbox", { name: "Yanıtınız" }).fill("300");
    await shot(page, layout.name, "fix");
    await page.getByRole("button", { name: "Gönder" }).click();
    await expect(page.getByRole("heading", { name: "Görüşme geçmişi" })).toBeVisible({ timeout: 30_000 });
    await shot(page, layout.name, "history-fixed");
    await page.getByRole("button", { name: "Kapat" }).click();
    await page.getByRole("button", { name: /Görüşme özetini aç/ }).click();
    await expect(page.getByRole("heading", { name: "Görüşme özeti" })).toBeVisible();
    await shot(page, layout.name, "panel");
    await page.context().close();
  });

  test(`stage voice and colleague, ${layout.name}`, async ({ browser }) => {
    test.setTimeout(240_000);
    const api = new FixtureApi({ resumeAt: "question_2", presentation: { host: { intro_lines: [] } }, collected: true, clips: true, followupAt: "question_2" });
    const page = await open(browser, layout, api, { voice: true, hears: "Yüz miligram, sabahları bir tane" });
    // The hand-over: her line, the look away, then his question as a caption with his name.
    await expect(page.locator(".sg-who")).toBeVisible({ timeout: 60_000 });
    await page.waitForTimeout(1200);
    await page.screenshot({ path: `${DIR}/${layout.name}-hvo.png`, animations: "disabled" });
    // The patient answers by voice: the tile over her torso, the tray listening.
    await expect(page.locator(".sg-heard:not(.is-gone)")).toBeVisible({ timeout: 60_000 });
    // The scripted words arrive over a few frames; a review shot does not fail if the last ones are late.
    await expect(page.locator(".sg-heard:not(.is-gone) .t")).toContainText("miligram", { timeout: 8000 }).catch(() => undefined);
    await page.waitForTimeout(500);
    await page.screenshot({ path: `${DIR}/${layout.name}-open.png`, animations: "disabled" });
    await page.context().close();
  });

  test(`stage done, ${layout.name}`, async ({ browser }) => {
    // The finish at the `full` level: one frame while the light motes rise, then the still end.
    const api = new FixtureApi({ resumeAt: "done", presentation: { celebrations: { level: "full" } } });
    const page = await open(browser, layout, api);
    await expect(page.getByRole("heading", { name: "Tamamlandı" })).toBeVisible();
    await page.waitForTimeout(1950);
    await page.screenshot({ path: `${DIR}/${layout.name}-done-motes.png` });
    await page.waitForTimeout(2000);
    await page.screenshot({ path: `${DIR}/${layout.name}-done.png`, animations: "disabled" });
    await page.context().close();
  });

  test(`stage right-to-left, colleague on video, the RED path, ${layout.name}`, async ({ browser }) => {
    test.setTimeout(180_000);
    const rtl = await open(browser, layout, new FixtureApi({ resumeAt: "question_1", presentation: { host: { intro_lines: [] } }, collected: true, language: "ar" }));
    await expect(dock(rtl).locator(".sg-yes")).toBeVisible({ timeout: 30_000 });
    await shot(rtl, layout.name, "rtl-yn");
    await rtl.locator(".sg-bar button").click();
    await shot(rtl, layout.name, "rtl-panel");
    await rtl.context().close();

    const colleague = { mode: "video", name: "Vida", handover_line: "Meslektaşımın size bir sorusu var.", return_line: "Teşekkürler, not aldım. Devam edelim." };
    const hv = await open(browser, layout, new FixtureApi({ resumeAt: "question_1", presentation: { host: { intro_lines: [] }, colleague }, collected: true, followupAt: "question_1" }));
    await expect(hv.locator(".sg-who")).toBeVisible({ timeout: 30_000 });
    await expect(hv.locator('.stg[data-stage="hv"][data-col]')).toBeVisible({ timeout: 30_000 });
    // While he asks (his line is short): as soon as he has faded in and she has reached her corner.
    await expect(hv.locator(".sg-col")).toHaveCSS("opacity", "1", { timeout: 10_000 });
    await hv.screenshot({ path: `${DIR}/${layout.name}-hv.png` });
    await hv.context().close();

    // A red-flag answer: the visit turns quiet (no word, colour or icon tells the patient why).
    const red = await open(browser, layout, new FixtureApi({ resumeAt: "question_1", presentation: { host: { intro_lines: [] }, celebrations: { level: "full" } }, collected: true, redOnFirstYes: true, firstQuestion: { red_flag: true } }));
    await expect(line(red)).toContainText("Ağrı kolunuza", { timeout: 30_000 });
    await dock(red).getByRole("button", { name: "Evet" }).click();
    await settleNote(red);
    await red.screenshot({ path: `${DIR}/${layout.name}-red-noted.png` });
    await expect(line(red)).toContainText("alerjiniz var mı", { timeout: 30_000 });
    await shot(red, layout.name, "red-next");
    await red.context().close();
  });

  test(`stage peek over a tall generated list, ${layout.name}`, async ({ browser }) => {
    const options = Array.from({ length: 16 }, (_, i) => ({ code: `gen_${i}`, text_tr: `Üretilmiş seçenek ${i + 1}` }));
    const api = new FixtureApi({ resumeAt: "question_1", presentation: { host: { intro_lines: [] } }, collected: true, firstQuestion: { kind: "single_choice", options } });
    const page = await open(browser, layout, api);
    await expect(page.locator(".sg-dock .sg-opt")).toHaveCount(17, { timeout: 30_000 });
    await expect(line(page)).toContainText("Ağrı kolunuza", { timeout: 30_000 });
    await shot(page, layout.name, "peek-tall");
    await page.context().close();
  });
}
