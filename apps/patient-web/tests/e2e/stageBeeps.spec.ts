import { expect, test, type Page } from "@playwright/test";
import { FixtureApi, STAGE_PRESENTATION } from "./fixtureApi";

/**
 * A hospital's beeping monitor never holds an answer open. Chromium's default fake microphone is exactly that:
 * a short beep twice a second. The booth's voice detector does not take it for a voice (lib/vad.ts), and the
 * answer's safety net (stage/turn.ts, `voice.answer_max_s`, 20 s) ends it anyway: the scripted words are
 * taken well within the cap, both with "what we heard" (they wait in the field) and without it (they are sent).
 */
test.use({
  launchOptions: { args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"] },
  permissions: ["microphone"],
});

const CONSENTS = ["health_data_processing", "ai_processing_cross_border", "voice_recording"];
const MAX_MS = 20_000;
const dock = (page: Page) => page.locator(".sg-dock");

/** The fixture STT socket "recognises" the scripted words a moment after it opens; when it said them. */
async function sayNo(page: Page): Promise<{ at: number | null }> {
  const said = { at: null as number | null };
  await page.routeWebSocket(/\/api\/v1\/sessions\/[^/]+\/stt$/, (ws) => {
    let frames = 0;
    ws.onMessage((m) => {
      if (typeof m === "string") return;
      frames += 1;
      if (frames === 12) {
        said.at = Date.now();
        ws.send(JSON.stringify({ type: "final", text: "hayır", words: [], stt_run_id: "0193a1b2-0004-7000-8000-000000000001" }));
      }
    });
  });
  return said;
}

async function open(page: Page, api: FixtureApi): Promise<void> {
  await api.install(page);
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), CONSENTS);
  await page.goto("/");
  await expect(page.locator(".sg-line")).toContainText("Ağrı kolunuza", { timeout: 30_000 });
}

test("beeping monitor, what we heard on: the words wait in the field within the answer's cap", async ({ page }) => {
  const said = await sayNo(page);
  await open(page, new FixtureApi({ resumeAt: "question_1", presentation: { host: { intro_lines: [] } } }));
  await expect.poll(() => said.at, { timeout: 30_000 }).not.toBeNull();
  await expect(dock(page).getByRole("textbox", { name: "Yanıtınız" })).toHaveValue("hayır", { timeout: MAX_MS });
  expect(Date.now() - said.at!).toBeLessThan(MAX_MS);
});

test("beeping monitor, what we heard off: the spoken answer is sent within the answer's cap", async ({ page }) => {
  const said = await sayNo(page);
  const api = new FixtureApi({ resumeAt: "question_1", presentation: { host: { intro_lines: [] }, voice: { ...(STAGE_PRESENTATION.voice as object), confirm_heard: false } } });
  await open(page, api);
  await expect.poll(() => said.at, { timeout: 30_000 }).not.toBeNull();
  await expect.poll(() => api.posts("/answers")[0], { timeout: MAX_MS }).toMatchObject({ item_id: "cp_radiation_arm", value: "no", mode: "voice", text: "hayır" });
  expect(Date.now() - said.at!).toBeLessThan(MAX_MS);
});
