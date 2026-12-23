import { expect, test, type Page } from "@playwright/test";
import { FixtureApi } from "./fixtureApi";

/**
 * Kit 3f.1 (owner): the T.C. number can be pasted, in Safari (WebKit, E2E_WEBKIT=1) as in Chromium: Cmd/Ctrl+V
 * into the number's field (focused at once with a mouse or a trackpad), a paste with nothing focused, the
 * field's own context menu, a tablet keyboard's suggestion bar. Only its digits fill the 11 slots; nothing is
 * looked up until Enter (or "Devam"); the lookup's checks and its signed lines are unchanged.
 */
const SIZES = [
  { name: "kiosk-portrait", width: 1080, height: 1920 },
  { name: "kiosk-landscape", width: 1920, height: 1080 },
  { name: "phone", width: 390, height: 844 },
] as const;

async function open(page: Page) {
  await new FixtureApi({ presentation: {} }).install(page);
  const looked: string[] = [];
  await page.route("**/api/v1/booth/lookup", async (r) => {
    looked.push(String((r.request().postDataJSON() as { tc?: string } | null)?.tc ?? ""));
    await r.fulfill({ status: 404, contentType: "application/json", body: JSON.stringify({ error: { code: "lookup_no_result", message_tr: "x", retryable: false } }) });
  });
  await page.goto("/");
  await expect(page.locator('.sg-dock[data-d="keypad"]')).toBeVisible({ timeout: 30_000 });
  return looked;
}
const filled = (page: Page) => page.locator(".sg-tc i.is-f").count();
/** A paste of `text` on `selector` (the clipboard event a browser sends for Cmd/Ctrl+V or the menu's Paste). */
const paste = (page: Page, selector: string, text: string) =>
  page.evaluate(
    ({ selector, text }) => {
      const dt = new DataTransfer();
      dt.setData("text/plain", text);
      const e = new ClipboardEvent("paste", { clipboardData: dt, bubbles: true, cancelable: true });
      document.querySelector(selector)!.dispatchEvent(e);
      return e.defaultPrevented;
    },
    { selector, text },
  );

for (const size of SIZES) {
  test.describe(size.name, () => {
    test.use({ viewport: { width: size.width, height: size.height } });

    test(`a pasted number fills the slots, digits only, and waits for Enter (${size.name})`, async ({ page }) => {
      const looked = await open(page);
      const field = page.locator(".sg-tc-field");
      await expect(field).toBeAttached();
      expect(await paste(page, ".sg-tc-field", "123 456-789 01")).toBe(true);
      await expect.poll(() => filled(page)).toBe(11);
      await page.waitForTimeout(300);
      expect(looked).toEqual([]);
      await page.keyboard.press("Enter");
      await expect.poll(() => looked.length).toBe(1);
      expect(looked[0]).toBe("12345678901");
      // The lookup's own line comes, as before (the number then clears for the next try).
      await expect.poll(() => filled(page)).toBe(0);
    });

    test(`a paste with nothing focused, a short paste, and the suggestion bar (${size.name})`, async ({ page }) => {
      const looked = await open(page);
      await page.locator(".sg-tc-field").evaluate((el) => (el as HTMLInputElement).blur());
      await paste(page, "body", "T.C. 1000 0000 146");
      await expect.poll(() => filled(page)).toBe(11);
      // A short paste fills what it has, never padded, never looked up.
      await page.locator(".sg-tc-field").fill("");
      await expect.poll(() => filled(page)).toBe(0);
      await paste(page, ".sg-tc-field", "12-34");
      await expect.poll(() => filled(page)).toBe(4);
      await page.keyboard.press("Enter");
      await page.waitForTimeout(300);
      expect(looked).toEqual([]);
      // A tablet keyboard's suggestion bar replaces the field's text (an input event, not a paste).
      await page.locator(".sg-tc-field").fill("100 000 001 46");
      await expect.poll(() => filled(page)).toBe(11);
      expect(looked).toEqual([]);
    });

    test(`the context menu opens on the number's field only (${size.name})`, async ({ page }) => {
      await open(page);
      const menu = (selector: string) =>
        page.evaluate((selector) => {
          const e = new MouseEvent("contextmenu", { bubbles: true, cancelable: true });
          document.querySelector(selector)!.dispatchEvent(e);
          return e.defaultPrevented;
        }, selector);
      expect(await menu(".sg-tc-field")).toBe(false);
      expect(await menu(".sg-line")).toBe(true);
    });
  });
}

test("with a mouse or a trackpad (no touch screen) the number's field has the focus at once, so Cmd/Ctrl+V lands in it", async ({ browser }) => {
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, hasTouch: false, locale: "tr-TR", serviceWorkers: "block" });
  const page = await ctx.newPage();
  const looked = await open(page);
  await expect(page.locator(".sg-tc-field")).toBeFocused();
  await page.keyboard.type("1000000014");
  await page.keyboard.press("6");
  await expect.poll(() => filled(page)).toBe(11);
  await page.keyboard.press("Backspace");
  await expect.poll(() => filled(page)).toBe(10);
  expect(looked).toEqual([]);
  await ctx.close();
});

test("on a touch screen the field never takes the focus by itself (no keyboard over the keypad)", async ({ page }) => {
  await open(page);
  const touch = await page.evaluate(() => !window.matchMedia("(hover: hover) and (pointer: fine)").matches);
  test.skip(!touch, "this browser reports a mouse");
  await expect(page.locator(".sg-tc-field")).not.toBeFocused();
});
