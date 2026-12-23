import { expect, test, type Browser, type Page } from "@playwright/test";
import { FixtureApi, type Scenario } from "./fixtureApi";

/**
 * Keyboard-first input (on-site spec, keyboard flows D2 and D3; issue #394 part 3): a whole visit with a
 * physical keyboard only, no tap and no mouse, at the landscape kiosk (1280×800) and a large screen
 * (1920×1080). The T.C. number is typed and sent with Enter; the appointment, the verification and the
 * consent are reached with Tab, Space and Enter; in the interview a printable key opens the typed answer
 * with that character already in it, the number keys pick tiles, Enter confirms, Escape returns to the
 * voice, and the focus is always visible and never behind the stage.
 */
const SIZES = [
  { name: "1280x800", width: 1280, height: 800 },
  { name: "1920x1080", width: 1920, height: 1080 },
] as const;
const LOOKUP = {
  lookup_id: "0193d2c4-7a10-7c3e-9b1a-5f2e8c4d6a0c",
  appointments: [
    { choice_id: "c1", display_name: "Deneme Hasta", sex: "F", age_years: 47, department: "Kardiyoloji", doctor: "Dr. Deneme Hekim", date: "2026-12-19", time: "10:30", existing: null },
    { choice_id: "c2", display_name: "Deneme Hasta", sex: "F", age_years: 47, department: "Göz Hastalıkları", doctor: "Dr. Örnek Hekim", date: "2026-12-19", time: "14:00", existing: null },
  ],
};
const CONSENTS = ["health_data_processing", "ai_processing_cross_border"];

test.use({ launchOptions: { args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"] } });
test.describe.configure({ timeout: 240_000 });

async function open(browser: Browser, size: { width: number; height: number }, scenario: Scenario, consents = CONSENTS): Promise<{ page: Page; api: FixtureApi }> {
  // No touch: a keyboard and nothing else (a click anywhere would fail the point of the test).
  const ctx = await browser.newContext({ viewport: size, deviceScaleFactor: 1, hasTouch: false, locale: "tr-TR", timezoneId: "Europe/Istanbul", serviceWorkers: "block" });
  const page = await ctx.newPage();
  const api = new FixtureApi(scenario);
  await api.install(page);
  await page.route("**/api/v1/booth/lookup", (r) => r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(LOOKUP) }));
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), consents);
  await page.addInitScript(() => (window.__ONVIZIT_ORB__ = "still"));
  await page.goto("/");
  return { page, api };
}

/** The focused element is drawn, on the screen, with a visible focus ring, and not behind the stage. */
async function expectVisibleFocus(page: Page): Promise<void> {
  // (read again for a moment: a page change wipes or fades in; what counts is the settled screen)
  for (let i = 0; i < 8; i += 1) {
    const ok = await page.evaluate(() => {
      const el = document.activeElement as HTMLElement | null;
      if (!el || el === document.body) return false;
      const r = el.getBoundingClientRect();
      const top = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
      return !!top && (el === top || el.contains(top) || top.contains(el));
    });
    if (ok) break;
    await page.waitForTimeout(250);
  }
  const f = await page.evaluate(() => {
    const el = document.activeElement as HTMLElement | null;
    if (!el || el === document.body) return null;
    const r = el.getBoundingClientRect();
    const cs = getComputedStyle(el);
    const top = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
    const name = `${el.tagName.toLowerCase()}.${String(el.className).split(" ")[0]} ${(el.getAttribute("aria-label") ?? el.textContent ?? "").trim().slice(0, 30)} over ${top ? `${top.tagName.toLowerCase()}.${String(top.className).split(" ")[0]}` : "nothing"}`;
    return { name, ring: cs.outlineStyle !== "none" && parseFloat(cs.outlineWidth) >= 2, on: r.width > 0 && r.bottom > 0 && r.top < innerHeight && r.right > 0 && r.left < innerWidth, front: !!top && (el === top || el.contains(top) || top.contains(el)) };
  });
  expect(f, "something has the focus").not.toBeNull();
  expect({ ring: f!.ring, on: f!.on, front: f!.front }, f!.name).toEqual({ ring: true, on: true, front: true });
}

/** Tab until the focus is on an element matching `name` (a button's or a field's accessible name). */
async function tabTo(page: Page, name: RegExp): Promise<void> {
  for (let i = 0; i < 40; i += 1) {
    const here = await page.evaluate(() => {
      const el = document.activeElement as HTMLElement | null;
      return el && el !== document.body ? (el.getAttribute("aria-label") ?? el.textContent ?? "").trim() : "";
    });
    if (name.test(here)) return;
    await page.keyboard.press("Tab");
  }
  throw new Error(`Tab never reached ${name}`);
}

const dock = (page: Page) => page.locator(".sg-dock");

for (const size of SIZES) {
  test.describe(`keyboard only ${size.name}`, () => {
    test("the opening: the T.C. number typed and sent with Enter, the appointment and the verification by Tab and Enter", async ({ browser }) => {
      const { page, api } = await open(browser, size, { presentation: {} });
      await expect(page.locator('.sg-dock[data-d="keypad"]')).toBeVisible({ timeout: 60_000 });
      await expect(page.getByTestId("orb-intro")).toHaveCount(0, { timeout: 30_000 });
      // Letters are ignored, digits fill the boxes, Backspace erases, Enter sends.
      await page.keyboard.type("1a00000001x46");
      await page.keyboard.press("Backspace");
      await page.keyboard.type("6");
      await expect(page.locator(".sg-tc")).toHaveAttribute("aria-label", /11\/11/);
      await page.keyboard.press("Enter");
      await expect(page.locator(".sg-pick [role='radio']").first()).toBeVisible({ timeout: 30_000 });
      await tabTo(page, /Göz Hastalıkları/);
      await expectVisibleFocus(page);
      await page.keyboard.press("Space");
      await expect(page.locator(".sg-pick [role='radio']").nth(1)).toHaveAttribute("aria-checked", "true");
      await tabTo(page, /^Devam$/);
      await expectVisibleFocus(page);
      await page.keyboard.press("Enter");
      await expect(page.locator(".sg-alt")).toBeVisible({ timeout: 30_000 });
      await tabTo(page, /Evet, benim randevum/);
      await expectVisibleFocus(page);
      await page.keyboard.press("Enter");
      await expect.poll(() => api.posts("/booth/sessions").length, { timeout: 30_000 }).toBeGreaterThan(0);
      // The T.C. number is never in the address.
      expect(page.url()).not.toContain("10000000146");
      await page.context().close();
    });

    test("the interview: typed answers, tiles by number, Enter to confirm, Escape back to the voice, the summary approved", async ({ browser }) => {
      // With the voice consent: the microphone is open, typing is the other way in.
      const { page, api } = await open(browser, size, { resumeAt: "department", presentation: {}, collected: true, narrativeTurns: 2 }, [...CONSENTS, "voice_recording"]);
      // Her opening: Enter is "Hazırım".
      await expect(dock(page).getByRole("button", { name: "Hazırım" })).toBeVisible({ timeout: 60_000 });
      await page.keyboard.press("Enter");
      // The department: the arrows reach its keys, Enter presses the focused one.
      await expect(dock(page).getByRole("button", { name: "Evet, buraya geldim" })).toBeVisible({ timeout: 60_000 });
      await page.keyboard.press("ArrowRight");
      await expectVisibleFocus(page);
      await expect(dock(page).getByRole("button", { name: "Evet, buraya geldim" })).toBeFocused();
      await page.keyboard.press("Enter");
      // The story: the first key typed opens the answer with that letter in it; the microphone pauses.
      await expect(page.locator(".sg-line")).toContainText("getirdi", { timeout: 60_000 });
      // (Playwright sends a letter that is not on a US layout, like "İ", as text with no key event: start with "D".)
      await page.keyboard.type("Dün akşamdan beri göğsümde baskı var");
      const field = page.locator(".sg-field");
      await expect(field).toBeFocused();
      await expect(field).toHaveValue("Dün akşamdan beri göğsümde baskı var");
      await expectVisibleFocus(page);
      // While typing the microphone and her listening pause (no listening bar).
      await expect(dock(page).locator(".sg-live")).toHaveCount(0);
      // Escape goes back to the voice (the typed words stay until the patient speaks); typing again goes on.
      await page.keyboard.press("Escape");
      await expect(field).toHaveCount(0);
      await page.keyboard.type("!");
      await expect(page.locator(".sg-field")).toHaveValue(/!$/);
      await page.keyboard.press("Backspace");
      await page.keyboard.press("Enter");
      await expect.poll(() => api.posts("/narrative").length, { timeout: 30_000 }).toBeGreaterThan(0);
      // "Anything else?": two equal keys; the arrows move between them, Enter presses "Bu kadar, başka yok".
      const enough = dock(page).getByRole("button", { name: "Bu kadar, başka yok" });
      await expect(enough).toBeVisible({ timeout: 60_000 });
      for (let i = 0; i < 4 && !(await enough.evaluate((el) => el === document.activeElement)); i += 1) await page.keyboard.press("ArrowRight");
      await expect(enough).toBeFocused();
      await page.keyboard.press("Enter");
      // The facts card: Enter confirms.
      await expect(dock(page).locator(".sg-card")).toBeVisible({ timeout: 60_000 });
      await page.keyboard.press("Enter");
      // Yes or no, typed: the word goes through the same reading as speech.
      await expect(dock(page).locator(".sg-yes")).toBeVisible({ timeout: 60_000 });
      await page.keyboard.type("hayır");
      await page.keyboard.press("Enter");
      await expect.poll(() => api.posts("/answers").length, { timeout: 30_000 }).toBe(1);
      // A number, typed.
      await expect(page.locator(".sg-line")).toContainText("miligram", { timeout: 60_000 });
      await page.keyboard.type("100");
      await page.keyboard.press("Enter");
      await expect.poll(() => api.posts("/answers").length, { timeout: 30_000 }).toBe(2);
      // Tiles: 1 and 2 pick the first two, Enter is "Devam".
      const tiles = dock(page).locator(".sg-opt");
      await expect(tiles.first()).toBeVisible({ timeout: 60_000 });
      await page.keyboard.press("1");
      await page.keyboard.press("2");
      await expect(tiles.nth(0)).toHaveAttribute("aria-pressed", "true");
      await expect(tiles.nth(1)).toHaveAttribute("aria-pressed", "true");
      await page.keyboard.press("Enter");
      await expect.poll(() => api.posts("/answers").length, { timeout: 30_000 }).toBe(3);
      // The summary: its rows and its approval are in the tab order; Enter approves, the read-back follows.
      await expect(page.getByRole("heading", { level: 1, name: "Ön görüşme özetiniz" })).toBeVisible({ timeout: 60_000 });
      await tabTo(page, /Hepsi doğru, onaylıyorum/);
      await expectVisibleFocus(page);
      await page.keyboard.press("Enter");
      await expect.poll(() => api.posts("/summary/approve").length, { timeout: 30_000 }).toBe(1);
      await page.context().close();
    });
  });
}
