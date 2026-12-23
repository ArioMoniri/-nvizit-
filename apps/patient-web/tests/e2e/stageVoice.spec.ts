import { expect, test, type Page } from "@playwright/test";
import { FixtureApi, STAGE_PRESENTATION } from "./fixtureApi";
import { voiceWav } from "./hearingKit";

/**
 * The stage view by voice (moved from stage.spec.ts). The microphone plays a short speech-like voice, then
 * silence (hearingKit `voiceWav`, at a good level), as a patient answering does. Chromium's default fake
 * microphone is a beep twice a second: since the booth's listening follows its voice activity detector
 * (PR 353), that beep reads as someone speaking twice a second, so the end-of-answer pause never came and
 * the scripted answer was never taken. The fixture STT socket still gives the words.
 */
test.use({
  launchOptions: { args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", `--use-file-for-fake-audio-capture=${voiceWav("stage-voice", 0.3)}`] },
});

const CONSENTS = ["health_data_processing", "ai_processing_cross_border"];
const line = (page: Page) => page.locator(".sg-line");
const dock = (page: Page) => page.locator(".sg-dock");

async function open(page: Page, api: FixtureApi, consents: string[] = CONSENTS): Promise<void> {
  await api.install(page);
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), consents);
  await page.goto("/");
  await expect(page.locator(".stg")).toBeVisible();
}

test.describe("voice", () => {
  test.use({ permissions: ["microphone"] });

  // The fixture STT socket "recognises" the scripted words a moment after it opens, then finalises them.
  const sayNo = (page: Page) =>
    page.routeWebSocket(/\/api\/v1\/sessions\/[^/]+\/stt$/, (ws) => {
      let frames = 0;
      ws.onMessage((m) => {
        if (typeof m === "string") return;
        frames += 1;
        if (frames === 12) ws.send(JSON.stringify({ type: "final", text: "hayır", words: [], stt_run_id: "0193a1b2-0004-7000-8000-000000000001" }));
      });
    });

  // `voice.confirm_heard` switched off in the admin panel: the answer goes on the pause, as before RB-67.
  test("always listening: a spoken answer is sent after a pause, with no button pressed; the mic can be muted", async ({ page }) => {
    const api = new FixtureApi({ resumeAt: "question_1", presentation: { host: { intro_lines: [] }, voice: { ...(STAGE_PRESENTATION.voice as object), confirm_heard: false } } });
    await sayNo(page);
    await open(page, api, [...CONSENTS, "voice_recording"]);
    await expect(line(page)).toContainText("Ağrı kolunuza", { timeout: 30_000 });
    // Her words are heard and shown over her torso, then sent on their own.
    await expect(page.locator(".sg-heard:not(.is-gone)")).toContainText("hayır", { timeout: 30_000 });
    await expect.poll(() => api.posts("/answers")[0], { timeout: 30_000 }).toMatchObject({ item_id: "cp_radiation_arm", value: "no", mode: "voice", text: "hayır" });
    expect(api.posts("/mode")).toContainEqual({ mode: "voice" });

    const mute = page.getByRole("button", { name: "Mikrofonu kapat" });
    await expect(mute).toHaveAttribute("aria-pressed", "true");
    await mute.click();
    await expect(page.getByRole("button", { name: "Mikrofonu aç" })).toHaveAttribute("aria-pressed", "false");
  });

  // RB-67, owner decision 127 (on at install): what was heard waits in the field; exactly the confirmed text goes.
  test("what we heard: the transcript waits in the field under the signed line; the corrected text is what is sent; the mic can still be muted", async ({ page }) => {
    const api = new FixtureApi({ resumeAt: "question_1", presentation: { host: { intro_lines: [] } } });
    await sayNo(page);
    await open(page, api, [...CONSENTS, "voice_recording"]);
    await expect(line(page)).toContainText("Ağrı kolunuza", { timeout: 30_000 });
    const field = dock(page).getByRole("textbox", { name: "Yanıtınız" });
    await expect(field).toHaveValue("hayır", { timeout: 30_000 });
    await expect(dock(page).locator(".sg-heardnote")).toHaveText("Söylediklerinizi böyle anladık. Doğruysa gönderin, değilse düzeltin.");
    await expect(dock(page).getByRole("button", { name: "Yeniden söyleyin" })).toBeVisible();
    // Nothing is sent until the patient sends it.
    await page.waitForTimeout(2500);
    expect(api.posts("/answers")).toEqual([]);
    expect(api.posts("/mode")).toContainEqual({ mode: "voice" });
    await field.fill("evet");
    await dock(page).getByRole("button", { name: "Böyle gönderin" }).click();
    await expect.poll(() => api.posts("/answers")[0], { timeout: 30_000 }).toMatchObject({ item_id: "cp_radiation_arm", value: "yes", text: "evet" });
    expect(JSON.stringify(api.posts("/answers"))).not.toContain("hayır");

    const mute = page.getByRole("button", { name: "Mikrofonu kapat" });
    await expect(mute).toHaveAttribute("aria-pressed", "true");
    await mute.click();
    await expect(page.getByRole("button", { name: "Mikrofonu aç" })).toHaveAttribute("aria-pressed", "false");
  });
});
