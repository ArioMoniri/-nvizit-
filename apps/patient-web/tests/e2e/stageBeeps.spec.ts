import { expect, test, type Page } from "@playwright/test";
import { FixtureApi, STAGE_PRESENTATION } from "./fixtureApi";

/**
 * A hospital's beeping monitor never holds an answer open. Chromium's default fake microphone is exactly that:
 * a short beep twice a second. The booth's voice detector does not take it for a voice (lib/vad.ts), and the
 * answer ends at the usual pause after the words (1.8 s), far inside the safety net's cap (stage/turn.ts,
 * `voice.answer_max_s`): within `PAUSE_BOUND_MS` of the words, both with "what we heard" (they wait in the
 * field) and without it (they are sent). Were the beeps taken for a voice, only the cap would end it.
 *
 * Only this fixture raises the cap (to `CAP_S`; the product default stays 20 s), so a loaded CI machine can
 * take its time without the timer ever being the thing that ends the answer: no answer can begin before the
 * question is on screen, so the cap cannot fire before `shown + CAP_MS`. Ending before `shown + CAP_MS -
 * PAUSE_BOUND_MS` proves the pause ended it, not the timer.
 */
test.use({
  launchOptions: { args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"] },
  permissions: ["microphone"],
});

const CONSENTS = ["health_data_processing", "ai_processing_cross_border", "voice_recording"];
/** The answer's cap in this fixture only (`voice.answer_max_s`); the product default is 20 s. */
const CAP_S = 60;
const CAP_MS = CAP_S * 1000;
/** The usual pause (1.8 s), the detector's hangover and the page's own latency, with room for a loaded machine. */
const PAUSE_BOUND_MS = 20_000;
const VOICE = { ...(STAGE_PRESENTATION.voice as object), answer_max_s: CAP_S };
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

/** Opens the question; when it was on screen (no answer, so no cap, can begin before then). */
async function open(page: Page, api: FixtureApi): Promise<number> {
  await api.install(page);
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), CONSENTS);
  await page.goto("/");
  await expect(page.locator(".sg-line")).toContainText("Ağrı kolunuza", { timeout: 30_000 });
  return Date.now();
}

/** Ended by the pause: soon after the words, and well before the cap could have fired. */
function endedAtThePause(said: number, shown: number): void {
  const end = Date.now();
  expect(end - said).toBeLessThan(PAUSE_BOUND_MS);
  expect(end).toBeLessThan(shown + CAP_MS - PAUSE_BOUND_MS);
}

test("beeping monitor, what we heard on: the words wait in the field within the answer's cap", async ({ page }) => {
  const said = await sayNo(page);
  const shown = await open(page, new FixtureApi({ resumeAt: "question_1", presentation: { host: { intro_lines: [] }, voice: VOICE } }));
  await expect.poll(() => said.at, { timeout: 30_000 }).not.toBeNull();
  await expect(dock(page).getByRole("textbox", { name: "Yanıtınız" })).toHaveValue("hayır", { timeout: PAUSE_BOUND_MS });
  endedAtThePause(said.at!, shown);
});

test("beeping monitor, what we heard off: the spoken answer is sent within the answer's cap", async ({ page }) => {
  const said = await sayNo(page);
  const api = new FixtureApi({ resumeAt: "question_1", presentation: { host: { intro_lines: [] }, voice: { ...VOICE, confirm_heard: false } } });
  const shown = await open(page, api);
  await expect.poll(() => said.at, { timeout: 30_000 }).not.toBeNull();
  await expect.poll(() => api.posts("/answers")[0], { timeout: PAUSE_BOUND_MS }).toMatchObject({ item_id: "cp_radiation_arm", value: "no", mode: "voice", text: "hayır" });
  endedAtThePause(said.at!, shown);
});
