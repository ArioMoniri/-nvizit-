import { mkdirSync } from "node:fs";
import { expect, test, type Browser } from "@playwright/test";
import { FixtureApi, type Lang } from "./fixtureApi";

/**
 * RB-59: the body map in the booth (settings `localisation.*`, drafts only in the fixture). A tap lights the
 * region and reads its name back, several regions may be chosen, a zoom view opens from the whole figure, and
 * the check key sends the chosen codes. With LOC_SHOTS_DIR set, screenshots (scale 2) are saved there.
 */
const DIR = process.env.LOC_SHOTS_DIR;
test.use({ launchOptions: { args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"] } });

async function open(browser: Browser, lang: Lang, area: "head" | "body" | "abdomen", width = 820, height = 1180) {
  const ctx = await browser.newContext({ viewport: { width, height }, deviceScaleFactor: 2, hasTouch: true, locale: "tr-TR", serviceWorkers: "block" });
  const page = await ctx.newPage();
  const api = new FixtureApi({ resumeAt: "question_1", presentation: { host: { intro_lines: [] } }, collected: true, language: lang, localise: area });
  await api.install(page);
  await page.addInitScript(() => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(["health_data_processing", "ai_processing_cross_border"])));
  await page.goto("/");
  await expect(page.locator(".sg-dock .sg-bm-fig")).toBeVisible({ timeout: 60_000 });
  return { page, api };
}

const shot = async (page: import("@playwright/test").Page, name: string, wait = 900) => {
  if (!DIR) return;
  mkdirSync(DIR, { recursive: true });
  await page.waitForTimeout(wait);
  await page.screenshot({ path: `${DIR}/v3-${name}.png`, animations: "disabled" });
};

test("the head view: tap, read back, choose two, confirm sends the codes (tr)", async ({ browser }) => {
  const { page, api } = await open(browser, "tr", "head");
  const dock = page.locator(".sg-dock");
  const temple = dock.getByRole("checkbox", { name: "Sağ şakak" });
  await temple.click();
  await expect(temple).toHaveAttribute("aria-checked", "true");
  await expect(dock.locator(".sg-bm-said")).toHaveText("Sağ şakak seçildi");
  await dock.getByRole("checkbox", { name: "Alın" }).focus();
  await page.keyboard.press("Enter");
  await expect(dock.getByRole("checkbox", { name: "Alın" })).toHaveAttribute("aria-checked", "true");
  await shot(page, "body-map-head-tr");
  await dock.getByRole("button", { name: /Tamam, burası/ }).click();
  await expect.poll(() => api.posts("/localise")).toEqual([{ area: "head", question_id: null, codes: ["bas_sakak_sag", "bas_alin"] }]);
  await page.context().close();
});

test("the whole figure, front and back, and the abdomen zoom (tr)", async ({ browser }) => {
  const { page } = await open(browser, "tr", "body", 390, 844);
  const dock = page.locator(".sg-dock");
  await dock.getByRole("checkbox", { name: "Göğsün ortası" }).click();
  await shot(page, "body-map-front-tr-phone");
  await dock.getByRole("button", { name: "Arka" }).click();
  await dock.getByRole("checkbox", { name: "Belin ortası" }).click();
  await expect(dock.getByRole("checkbox", { name: "Belin ortası" })).toHaveAttribute("aria-checked", "true");
  await page.context().close();
});

test("the camera zooms from the whole figure into the abdomen and back out (tr)", async ({ browser }) => {
  const { page } = await open(browser, "tr", "body");
  const dock = page.locator(".sg-dock");
  await shot(page, "zoom-1-whole-tr");
  await dock.getByRole("button", { name: "Karın" }).click();
  if (DIR) await page.screenshot({ path: `${DIR}/v3-zoom-2-mid-tr.png` });
  await expect(dock.getByRole("checkbox", { name: "Göbeğin altı, kasığın ortası" })).toBeVisible();
  await expect(dock.locator(".sg-bm-stage")).toHaveAttribute("data-phase", "idle");
  await dock.getByRole("checkbox", { name: "Göbeğin altı, kasığın ortası" }).click();
  await shot(page, "zoom-3-abdomen-tr");
  await dock.getByRole("button", { name: /Bütün vücut resmi/ }).click();
  await expect(dock.getByRole("checkbox", { name: "Göğsün ortası" })).toBeVisible();
  await page.context().close();
});

test("the abdomen: its nine regions on the torso (tr)", async ({ browser }) => {
  const { page, api } = await open(browser, "tr", "abdomen");
  const dock = page.locator(".sg-dock");
  for (const name of ["Göbeğin çevresi", "Sağ alt karın"]) await dock.getByRole("checkbox", { name }).click();
  await expect(dock.locator(".sg-bm-r.is-on")).toHaveCount(2);
  await shot(page, "body-map-abdomen-tr");
  await dock.getByRole("button", { name: /Tamam, burası/ }).click();
  await expect.poll(() => api.posts("/localise")).toEqual([{ area: "abdomen", question_id: null, codes: ["karin_gobek", "karin_alt_sag"] }]);
  await page.context().close();
});

test("right to left: the words follow the page, the figure is not mirrored (ar)", async ({ browser }) => {
  const { page } = await open(browser, "ar", "head");
  const dock = page.locator(".sg-dock");
  await expect(dock.locator(".sg-bm")).toHaveAttribute("dir", "ltr");
  const right = dock.getByRole("checkbox", { name: "الصدغ الأيمن" });
  const left = dock.getByRole("checkbox", { name: "الصدغ الأيسر" });
  expect((await right.boundingBox())!.x).toBeLessThan((await left.boundingBox())!.x);
  await right.click();
  await expect(dock.locator(".sg-bm-said")).toContainText("الصدغ الأيمن");
  await shot(page, "body-map-head-ar");
  await page.context().close();
  const body = await open(browser, "ar", "body", 1080, 1920);
  await body.page.locator(".sg-dock").getByRole("checkbox", { name: "وسط الصدر" }).click();
  await shot(body.page, "body-map-front-ar-kiosk");
  await body.page.context().close();
});
