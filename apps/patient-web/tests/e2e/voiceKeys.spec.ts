import { expect, test, type Page, type WebSocketRoute } from "@playwright/test";
import { tr } from "../../src/i18n/tr";
import { FixtureApi, STAGE_PRESENTATION } from "./fixtureApi";

/** H1's tap guard (settleGuard.ts) drops a pointer tap on an answer tile that moved within the last 500 ms; a patient's
 *  finger waits for the tiles, so the test does too: the dock's tiles keep the same boxes for 600 ms. */
async function tilesSettled(page: Page): Promise<void> {
  const tiles = page.locator(".sg-dock .sg-opt, .sg-dock .sg-yes, .sg-dock .sg-no");
  const boxes = () => tiles.evaluateAll((els) => els.map((e) => e.getBoundingClientRect()).map((r) => `${Math.round(r.left)},${Math.round(r.top)},${Math.round(r.width)},${Math.round(r.height)}`).join("|"));
  await expect(async () => {
    const a = await boxes();
    await page.waitForTimeout(600);
    expect(await boxes()).toBe(a);
  }).toPass({ timeout: 20_000 });
}

/**
 * #429 (the pod's report, kit 3c: "arayüzde ses ile klavye birbirine giriyor; seçenekleri dolduruyor ama
 * seçenekler yok"): voice and the keyboard never clash on the stage. Chromium's fake microphone feeds the
 * real capture path; a stub STT socket says what the test tells it, when it tells it. At the portrait and
 * landscape kiosk and on a phone:
 *  (a) words spoken while the keyboard is open never land in the field or go as an answer;
 *  (b) typing while listening drops what was being heard;
 *  (c) an option spoken on a choice question: the options stay on screen (inside it), the one heard pressed;
 *  (d) a late reading after the session moved on is dropped;
 * and on the T.C. screen a physical keyboard types, erases and looks up beside the keypad.
 */
test.use({ launchOptions: { args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"] }, permissions: ["microphone"] });

const CONSENTS = ["health_data_processing", "ai_processing_cross_border", "voice_recording"];
const SIZES = [
  { name: "kiosk portrait", width: 1080, height: 1920 },
  { name: "kiosk landscape", width: 1920, height: 1080 },
  { name: "phone", width: 390, height: 844 },
] as const;
const SINGLE = {
  item_id: "pain_kind",
  kind: "single_choice",
  text_tr: "Ağrı nasıl bir ağrı?",
  options: [
    { code: "pressing", text_tr: "Baskı" },
    { code: "burning", text_tr: "Yanma" },
    { code: "stabbing", text_tr: "Batma" },
  ],
  allow_unknown: true,
};
const OFF = { host: { intro_lines: [] }, voice: { ...(STAGE_PRESENTATION.voice as object), confirm_heard: false } };
const ON = { host: { intro_lines: [] } };
const dock = (page: Page) => page.locator(".sg-dock");

/** The stub STT: every socket the booth opens, newest last; `say` sends on the newest (or a given) one. */
async function stubStt(page: Page) {
  const sockets: WebSocketRoute[] = [];
  await page.routeWebSocket(/\/api\/v1\/sessions\/[^/]+\/stt$/, (ws) => {
    sockets.push(ws);
    ws.onMessage(() => undefined);
  });
  const say = (type: "partial" | "final", text: string, ws: WebSocketRoute | undefined = sockets.at(-1)) => {
    try {
      ws?.send(JSON.stringify({ type, text, words: [], stt_run_id: "0193a1b2-0004-7000-8000-000000000001" }));
    } catch {
      // that socket is closed: nothing arrives, as on the pod
    }
  };
  return { sockets, say };
}

async function open(page: Page, api: FixtureApi, size: (typeof SIZES)[number]) {
  await page.setViewportSize({ width: size.width, height: size.height });
  await api.install(page);
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), CONSENTS);
  const stt = await stubStt(page);
  await page.goto("/");
  await expect(page.locator(".stg")).toBeVisible({ timeout: 30_000 });
  // The answer control comes with the question; the microphone listens (a socket is open).
  await expect(page.locator(".sg-dock[data-d='yn'], .sg-dock[data-d='opts']")).toBeVisible({ timeout: 30_000 });
  await expect.poll(() => stt.sockets.length, { timeout: 15_000 }).toBeGreaterThan(0);
  return stt;
}

/** Every one of these is drawn wholly inside the window (scrolled into view where the page scrolls). */
async function expectOnScreen(page: Page, names: RegExp[]) {
  for (const name of names) {
    const b = dock(page).getByRole("button", { name });
    await b.scrollIntoViewIfNeeded();
    const box = (await b.boundingBox())!;
    const view = page.viewportSize()!;
    expect(box.width, `${name}`).toBeGreaterThan(40);
    expect(box.x).toBeGreaterThanOrEqual(0);
    expect(box.y).toBeGreaterThanOrEqual(0);
    expect(box.x + box.width).toBeLessThanOrEqual(view.width + 1);
    expect(box.y + box.height).toBeLessThanOrEqual(view.height + 1);
  }
}

for (const size of SIZES) {
  test.describe(size.name, () => {
    test("(a) speaking while the keyboard is open: nothing lands in the field or goes as an answer", async ({ page }) => {
      const api = new FixtureApi({ resumeAt: "question_1", presentation: ON });
      const stt = await open(page, api, size);
      const listening = stt.sockets.at(-1);
      await dock(page).getByRole("button", { name: tr.stage.typeAnswer }).click();
      const field = dock(page).getByRole("textbox", { name: tr.stage.field });
      await expect(field).toBeVisible();
      // The microphone closed with the keyboard; its socket's late final still comes in.
      stt.say("final", "evet", listening);
      await field.fill("hayır");
      await page.waitForTimeout(2500);
      await expect(field).toHaveValue("hayır");
      expect(api.posts("/answers")).toEqual([]);
      await dock(page).getByRole("button", { name: tr.stage.send }).click();
      await expect.poll(() => api.posts("/answers").length, { timeout: 15_000 }).toBe(1);
      expect(api.posts("/answers")[0]).toMatchObject({ item_id: "cp_radiation_arm", value: "no", mode: "typed" });
      // Back to the microphone: the old words never come back as an answer to the next question.
      stt.say("final", "evet", listening);
      await page.waitForTimeout(3000);
      expect(api.posts("/answers").length).toBe(1);
    });

    test("(b) typing while listening: what was being heard is dropped; only the typed words go", async ({ page }) => {
      const api = new FixtureApi({ resumeAt: "question_1", presentation: OFF });
      const stt = await open(page, api, size);
      // The patient is still speaking (the words keep coming) when they reach for the keyboard.
      const words = ["evet", "evet galiba", "evet galiba biraz", "evet galiba biraz kolumda", "evet galiba biraz kolumda da"];
      let n = 0;
      const speaking = setInterval(() => stt.say("partial", words[Math.min(n++, words.length - 1)]! + " ".repeat(n)), 250);
      await expect(page.locator(".sg-heard:not(.is-gone)")).toContainText("evet", { timeout: 20_000 });
      await dock(page).getByRole("button", { name: tr.stage.typeAnswer }).click();
      const field = dock(page).getByRole("textbox", { name: tr.stage.field });
      await expect(field).toBeVisible();
      clearInterval(speaking);
      await field.fill("hayır");
      // Past the end-of-speech pause: the voice reading is not sent beside the typed one.
      await page.waitForTimeout(2800);
      expect(api.posts("/answers")).toEqual([]);
      await expect(field).toHaveValue("hayır");
      await dock(page).getByRole("button", { name: tr.stage.send }).click();
      await expect.poll(() => api.posts("/answers").length, { timeout: 15_000 }).toBe(1);
      await page.waitForTimeout(2500);
      expect(api.posts("/answers").map((a) => (a as { value: unknown }).value)).toEqual(["no"]);
    });

    test("(c) an option spoken on a choice question: the options are on screen, the one heard pressed", async ({ page }) => {
      const api = new FixtureApi({ resumeAt: "question_1", presentation: ON, firstQuestion: SINGLE });
      const stt = await open(page, api, size);
      stt.say("final", "yanma");
      // "What we heard" (on at install): the words wait in the field under the options, the named one pressed.
      const field = dock(page).getByRole("textbox", { name: tr.stage.field });
      await expect(field).toHaveValue("yanma", { timeout: 15_000 });
      await expect(dock(page).getByRole("button", { name: /Yanma/ })).toHaveAttribute("aria-pressed", "true");
      await expect(dock(page).getByRole("button", { name: /Baskı/ })).toHaveAttribute("aria-pressed", "false");
      await expect(page.locator(".stg[data-kb]")).toHaveCount(0);
      await expectOnScreen(page, [/Baskı/, /Yanma/, /Batma/]);
      await page.waitForTimeout(2000);
      expect(api.posts("/answers")).toEqual([]);
      await dock(page).getByRole("button", { name: /Yanma/ }).click();
      await expect.poll(() => api.posts("/answers")[0], { timeout: 15_000 }).toMatchObject({ item_id: "pain_kind", value: "burning" });
      if (process.env.VOICEKEYS_SHOTS_DIR) await page.screenshot({ path: `${process.env.VOICEKEYS_SHOTS_DIR}/c-${size.width}x${size.height}.png` });
    });

    test("(c') with 'what we heard' off: the option heard shows pressed on the tiles, then goes", async ({ page }) => {
      const api = new FixtureApi({ resumeAt: "question_1", presentation: OFF, firstQuestion: SINGLE });
      const stt = await open(page, api, size);
      // What the tiles show while it waits is recorded in the page (the highlight lasts a second).
      await page.evaluate(() => {
        const w = window as unknown as { seen: string[]; field: boolean };
        w.seen = [];
        w.field = false;
        new MutationObserver(() => {
          for (const b of document.querySelectorAll(".sg-dock .sg-opt[aria-pressed='true']")) w.seen.push(b.textContent ?? "");
          if (document.querySelector(".sg-dock input")) w.field = true;
        }).observe(document.body, { subtree: true, childList: true, attributes: true, attributeFilter: ["aria-pressed"] });
      });
      stt.say("final", "yanma");
      await expect.poll(() => api.posts("/answers")[0], { timeout: 15_000 }).toMatchObject({ item_id: "pain_kind", value: "burning", mode: "voice" });
      const shown = await page.evaluate(() => {
        const w = window as unknown as { seen: string[]; field: boolean };
        return { seen: [...w.seen], field: w.field };
      });
      expect(shown.seen.some((x) => x.includes("Yanma")) && shown.seen.every((x) => x.includes("Yanma"))).toBe(true);
      expect(shown.field).toBe(false);
    });

    test("(d) a late reading after moving on is dropped", async ({ page }) => {
      const api = new FixtureApi({ resumeAt: "question_1", presentation: ON, firstQuestion: SINGLE });
      const stt = await open(page, api, size);
      const first = stt.sockets.at(-1);
      stt.say("final", "yanma");
      await expect(dock(page).getByRole("button", { name: /Yanma/ })).toHaveAttribute("aria-pressed", "true", { timeout: 15_000 });
      // The patient taps another option instead of sending what was heard: that answer goes, the session moves on.
      await tilesSettled(page);
      await dock(page).getByRole("button", { name: /Batma/ }).click();
      await expect.poll(() => api.posts("/answers").length, { timeout: 15_000 }).toBe(1);
      await expect(page.locator(".sg-line")).toContainText("miligram", { timeout: 30_000 });
      // A final for the earlier words arrives late on the earlier socket: not heard, not sent.
      stt.say("final", "yanma", first);
      await page.waitForTimeout(3000);
      expect(api.posts("/answers").map((a) => [(a as { item_id: string }).item_id, (a as { value: unknown }).value])).toEqual([["pain_kind", "stabbing"]]);
      expect(api.posts("/interpret").length).toBe(0);
    });
  });
}

test("the T.C. number from a physical keyboard: digits type, Backspace erases, Enter looks it up", async ({ page }) => {
  await page.setViewportSize({ width: 1080, height: 1920 });
  await new FixtureApi({ presentation: {} }).install(page);
  const looked: string[] = [];
  await page.route("**/api/v1/booth/lookup", async (r) => {
    looked.push(String((r.request().postDataJSON() as { tc?: string } | null)?.tc ?? ""));
    await r.fulfill({ status: 404, contentType: "application/json", body: JSON.stringify({ error: { code: "lookup_no_result", message_tr: "x", retryable: false } }) });
  });
  await page.goto("/");
  await expect(page.locator('.sg-dock[data-d="keypad"]')).toBeVisible({ timeout: 30_000 });
  const filled = () => page.locator(".sg-tc i.is-f, .sg-tc i.is-d").count();
  const keypad = page.locator('.sg-dock[data-d="keypad"]');
  await page.keyboard.type("1234");
  await expect.poll(filled).toBe(4);
  await page.keyboard.press("Backspace");
  await expect.poll(filled).toBe(3);
  // Enter before the number is whole looks nothing up.
  await page.keyboard.press("Enter");
  await page.waitForTimeout(300);
  expect(looked).toEqual([]);
  for (let n = 0; n < 3; n++) await page.keyboard.press("Backspace");
  await expect.poll(filled).toBe(0);
  // The keypad and the keyboard together, the last digit tapped (verifier F2): the physical Enter then looks
  // the number up; it never presses the key tapped last.
  await page.keyboard.type("1000000014");
  await keypad.getByRole("button", { name: "6", exact: true }).click();
  await expect.poll(filled).toBe(11);
  await page.keyboard.press("Enter");
  await expect.poll(() => looked.length).toBe(1);
  expect(looked[0]).toBe("10000000146");
});
