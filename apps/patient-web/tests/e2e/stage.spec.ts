import { expect, test, type Page } from "@playwright/test";
import { FixtureApi } from "./fixtureApi";
import { expectNoAxeViolations } from "./helpers";

/**
 * The stage view (`ui.mode: stage`): the same scripted session as the chat view, shown as a call with the
 * host. Every answer must reach the api exactly as the chat view posts it.
 */
test.use({ launchOptions: { args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"] } });

const CONSENTS = ["health_data_processing", "ai_processing_cross_border"];
const line = (page: Page) => page.locator(".sg-line");
const dock = (page: Page) => page.locator(".sg-dock");

async function open(page: Page, api: FixtureApi, consents: string[] = CONSENTS): Promise<void> {
  await api.install(page);
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), consents);
  await page.goto("/");
  await expect(page.locator(".stg")).toBeVisible();
}

/** Every control of the floating layer is at least 44 px in both directions. */
async function expectTargets(page: Page): Promise<void> {
  const small = await page.evaluate(() =>
    [...document.querySelectorAll<HTMLElement>(".stg button")]
      .filter((b) => b.offsetParent !== null && !b.closest("[inert]") && !b.closest(".sg-card"))
      .map((b) => ({ name: b.getAttribute("aria-label") ?? b.textContent ?? "", w: Math.round(b.getBoundingClientRect().width), h: Math.round(b.getBoundingClientRect().height) }))
      .filter((b) => b.w < 44 || b.h < 44),
  );
  expect(small, "targets under 44 px").toEqual([]);
}

test("cloud product: no presentation endpoint, the chat view is unchanged", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "question_1" });
  await api.install(page);
  await page.goto("/");
  await expect(page.locator(".pw-bubble__text").filter({ hasText: "Ağrı kolunuza" })).toBeVisible();
  await expect(page.locator(".stg")).toHaveCount(0);
});

test("stage happy path: intro, department, story, check, yes/no, a number, options, to the summary", async ({ page }) => {
  test.setTimeout(180_000);
  const api = new FixtureApi({ resumeAt: "department", presentation: {}, collected: true });
  await open(page, api);

  // She introduces herself and her colleague from the settings; the patient may begin at any moment.
  await expect(line(page)).toContainText("Merhaba, hoş geldiniz! Ben Viva.");
  await expect(page.locator(".sg-viva")).toBeVisible();
  await expectNoAxeViolations(page, "stage intro");
  await page.getByRole("button", { name: "Hazırım" }).click();

  await expect(line(page)).toContainText("Kardiyoloji");
  await page.getByRole("button", { name: "Evet, buraya geldim" }).click();
  expect(api.posts("/department")).toEqual([{ code: "kardiyoloji" }]);

  // The open question first; without the microphone the field is there at once.
  await expect(line(page)).toContainText("Bugün sizi buraya ne getirdi", { timeout: 30_000 });
  await page.getByRole("textbox", { name: "Yanıtınız" }).fill("İki gündür göğsümde baskı var");
  await page.getByRole("button", { name: "Gönder" }).click();
  await expect.poll(() => api.posts("/narrative")).toEqual([{ text: "İki gündür göğsümde baskı var", source: "typed", stt_run_id: null }]);

  await page.getByRole("button", { name: "Evet, hepsi doğru" }).click({ timeout: 30_000 });
  await expect.poll(() => api.posts("/confirmations").length).toBe(1);

  // Evet / Hayır: two different shapes, both with a word and an icon.
  await expect(line(page)).toContainText("Ağrı kolunuza", { timeout: 30_000 });
  const yes = dock(page).getByRole("button", { name: "Evet" });
  const no = dock(page).getByRole("button", { name: "Hayır" });
  await expect(yes).toBeVisible();
  const [ry, rn] = await Promise.all([yes.evaluate((b) => getComputedStyle(b).borderRadius), no.evaluate((b) => getComputedStyle(b).borderRadius)]);
  expect(ry).not.toBe(rn);
  await expectTargets(page);
  await expectNoAxeViolations(page, "stage yes/no");
  await no.click();
  await expect.poll(() => api.posts("/answers")[0]).toMatchObject({ item_id: "cp_radiation_arm", value: "no", mode: "typed", skipped: false });

  // The section is complete: the moment in the conversation, the station's mark in the journey.
  await expect(page.locator(".sg-won")).toContainText("Şikâyetiniz tamam");
  await expect(page.locator('.sg-bar [data-station="done"]').first()).toBeVisible();

  await expect(line(page)).toContainText("miligram", { timeout: 30_000 });
  await page.getByRole("textbox", { name: "Yanıtınız" }).fill("100");
  await page.keyboard.press("Enter");
  await expect.poll(() => api.posts("/answers")[1]).toMatchObject({ item_id: "med_aspirin_dose", value: 100 });

  await expect(line(page)).toContainText("hangileri", { timeout: 30_000 });
  await expect(page.locator(".sg-opt svg.sg-gl").first()).toBeVisible();
  await page.getByRole("button", { name: "Terleme" }).click();
  await expectTargets(page);
  await expectNoAxeViolations(page, "stage options");

  // The summary sheet: told, missing, and the way to correct.
  await page.getByRole("button", { name: /Görüşme özetini aç/ }).click();
  await expect(page.getByRole("heading", { name: "Görüşme özeti" })).toBeVisible();
  await expect(page.locator(".sg-sheet")).toContainText("Sırada:");
  await expectNoAxeViolations(page, "stage summary sheet");
  await page.getByRole("button", { name: "Kapat" }).click();

  await page.getByRole("button", { name: "Devam" }).click();
  await expect.poll(() => api.posts("/answers")[2]).toMatchObject({ item_id: "assoc_symptoms", value: ["sweat"] });
  await expect(page.getByRole("heading", { name: "Ön görüşme özetiniz" })).toBeVisible({ timeout: 30_000 });
});

test("stage typing path on the kiosk: the on-screen keyboard writes the answer; she steps aside, whole", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "question_1", presentation: { host: { intro_lines: [] } } });
  await open(page, api);
  await expect(line(page)).toContainText("Ağrı kolunuza", { timeout: 30_000 });
  await page.getByRole("button", { name: "Yazarak yanıtla" }).click();
  const osk = page.getByRole("group", { name: "Ekran klavyesi" });
  await expect(osk).toBeVisible();
  for (const ch of ["y", "o", "k"]) await osk.getByRole("button", { name: ch, exact: true }).click();
  await expect(page.getByRole("textbox", { name: "Yanıtınız" })).toHaveValue("Yok");
  await page.waitForTimeout(900);
  // The keyboard sheet covers neither her face nor her body: she stands beside it.
  const [viva, sheet] = await Promise.all([page.locator(".sg-viva").boundingBox(), dock(page).boundingBox()]);
  const centre = viva!.x + viva!.width / 2;
  expect(centre + viva!.width * 0.22).toBeLessThanOrEqual(sheet!.x + 1);
  expect(viva!.y).toBeGreaterThanOrEqual(0);
  await expectTargets(page);
  await expectNoAxeViolations(page, "stage keyboard");
  await page.getByRole("button", { name: "Gönder" }).click();
  await expect.poll(() => api.posts("/answers")[0]).toMatchObject({ item_id: "cp_radiation_arm", value: "no", mode: "typed", text: "Yok" });
});

test("stage correction path: history, the same question again, PUT, old value struck beside the new", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "question_1", presentation: { host: { intro_lines: [] } }, collected: true });
  await open(page, api);
  await expect(line(page)).toContainText("Ağrı kolunuza", { timeout: 30_000 });
  await dock(page).getByRole("button", { name: "Hayır" }).click();
  await expect(line(page)).toContainText("miligram", { timeout: 30_000 });

  await page.getByRole("button", { name: "Görüşme geçmişini aç" }).click();
  await expect(page.getByRole("heading", { name: "Görüşme geçmişi" })).toBeVisible();
  await expectNoAxeViolations(page, "stage history sheet");
  await page.getByRole("button", { name: /Ağrı kolunuza.*düzelt/ }).click();

  await expect(line(page)).toContainText("Ağrı kolunuza");
  await expect(dock(page).getByRole("button", { name: "Hayır" })).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByRole("button", { name: "Vazgeç" })).toBeVisible();
  await dock(page).getByRole("button", { name: "Evet" }).click();
  await expect.poll(() => api.puts("/answers/cp_radiation_arm")).toEqual([expect.objectContaining({ value: "yes", mode: "typed" })]);

  // The sheet comes back: old → new, marked once; the question in progress is the one left.
  const sheet = page.locator(".sg-sheet");
  await expect(sheet.locator("s")).toHaveText(/Hayır/);
  await expect(sheet).toContainText("değiştirildi");
  await page.getByRole("button", { name: "Kapat" }).click();
  await expect(line(page)).toContainText("miligram", { timeout: 30_000 });
});

test("stage RED path: a red-flag answer brings the core banner and nothing celebrates, to the end", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "question_1", presentation: { host: { intro_lines: [] } }, collected: true, redOnFirstYes: true });
  await open(page, api);
  await expect(line(page)).toContainText("Ağrı kolunuza", { timeout: 30_000 });
  await dock(page).getByRole("button", { name: "Evet" }).click();
  await expect(page.getByTestId("red-core-banner")).toBeVisible();
  await expect(line(page)).toContainText("alerjiniz var mı", { timeout: 30_000 });
  // No tick disc, no stamp: the visit is marked quiet for the rest of it.
  await expect(page.locator(".sg-won svg")).toHaveCount(0);
  expect(await page.evaluate(() => Object.keys(window.sessionStorage).some((k) => k.startsWith("onvizit.stage.quiet.")))).toBe(true);
  await dock(page).getByRole("button", { name: "Hayır" }).click();
  // The RED screen itself is the existing one.
  await expect(page.locator(".stg")).toHaveCount(0, { timeout: 30_000 });
});

test.describe("voice", () => {
  test.use({ permissions: ["microphone"] });

  test("always listening: a spoken answer is sent after a pause, with no button pressed; the mic can be muted", async ({ page }) => {
    const api = new FixtureApi({ resumeAt: "question_1", presentation: { host: { intro_lines: [] } } });
    // The fixture STT socket "recognises" the scripted words a moment after it opens, then finalises them.
    await page.routeWebSocket(/\/api\/v1\/sessions\/[^/]+\/stt$/, (ws) => {
      let frames = 0;
      ws.onMessage((m) => {
        if (typeof m === "string") return;
        frames += 1;
        if (frames === 12) ws.send(JSON.stringify({ type: "final", text: "hayır", words: [], stt_run_id: "0193a1b2-0004-7000-8000-000000000001" }));
      });
    });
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
});
