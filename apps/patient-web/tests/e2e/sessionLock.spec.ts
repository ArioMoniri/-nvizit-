import { expect, test, type Page } from "@playwright/test";
import { FixtureApi } from "./fixtureApi";

/**
 * RB-66: after each patient the booth ends on the T.C. entry, and no earlier screen comes back: not by
 * Back, not by `history.go(-1)`, not by a reload, not from the back/forward cache.
 */
test.use({ launchOptions: { args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"] } });

const keypad = (page: Page) => page.locator('.sg-dock[data-d="keypad"]');
const tcEntry = (page: Page) => page.getByRole("img", { name: /T\.C\. kimlik numarası/ });

/** The T.C. entry is up and nothing of the patient who just left is on the page. */
async function onTcEntry(page: Page, gone: string[]): Promise<void> {
  await expect(tcEntry(page)).toBeVisible({ timeout: 60_000 });
  await expect(keypad(page)).toBeVisible();
  const text = await page.locator("body").innerText();
  for (const g of gone) expect(text, `"${g}" still on the page`).not.toContain(g);
  expect(new URL(page.url()).pathname).toBe("/");
}

test("pod: the finish counts down to the T.C. entry; Back, history.go(-1), a reload and the bfcache show nothing earlier", async ({ page }) => {
  test.setTimeout(180_000);
  const api = new FixtureApi({ resumeAt: "done", presentation: {} });
  await api.install(page);
  await page.clock.install();
  const first = await page.goto("/");
  // HTML is never kept by the browser (standalone headers).
  expect(first?.headers()["cache-control"]).toContain("no-store");
  await expect(page.getByRole("heading", { name: "Tamamlandı" })).toBeVisible({ timeout: 60_000 });
  const gone = ["Tamamlandı", "Anlattıklarınız doktorunuza iletildi."];

  // The countdown ends the turn on its own (no button: the finish scene's controls may change).
  await page.clock.fastForward(60_000);
  await onTcEntry(page, gone);
  expect(api.calls.some((c) => c.method === "POST" && c.path === "/bff/reset")).toBe(true);
  expect(await page.evaluate(() => window.sessionStorage.length + window.localStorage.length)).toBe(0);

  // Back (button or swipe), twice.
  for (let i = 0; i < 2; i++) {
    await page.goBack().catch(() => null);
    await onTcEntry(page, gone);
  }
  // A script walking history, one and two entries back.
  await page.evaluate(() => window.history.go(-1));
  await page.waitForTimeout(500);
  await onTcEntry(page, gone);
  // As far back as history goes: an entry before the reset loads afresh (no-store) or is reset at once; the
  // only other entry is the test browser's own blank start page. Neither shows the patient who left.
  const depth = await page.evaluate(() => window.history.length);
  await page.evaluate((n) => window.history.go(-(n - 1)), depth).catch(() => undefined);
  await page.waitForLoadState();
  await page.waitForTimeout(1000);
  const text = await page.locator("body").innerText().catch(() => "");
  for (const g of gone) expect(text).not.toContain(g);
  if (new URL(page.url()).pathname === "/" && page.url().startsWith("http")) await onTcEntry(page, gone);
  else await page.goto("/");

  // A reload.
  await page.reload();
  await onTcEntry(page, gone);

  // Away and back: a fresh page (no-store) or a bfcache restore that resets at once, never the old screen.
  await page.goto("about:blank");
  await page.goBack();
  await onTcEntry(page, gone);
});

test("cloud: after 'Kapat' the booth starts over and Back never shows the finished session", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "done" });
  await api.install(page);
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Teşekkür ederiz" })).toBeVisible();
  await page.getByRole("button", { name: "Kapat" }).click();
  await expect(page.getByRole("heading", { name: "Hoş geldiniz" })).toBeVisible();
  for (const go of [() => page.goBack().catch(() => null), () => page.evaluate(() => window.history.go(-1)), () => page.reload()]) {
    await go();
    await page.waitForTimeout(500);
    await expect(page.getByRole("heading", { name: "Hoş geldiniz" })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Teşekkür ederiz" })).toHaveCount(0);
    await expect(page.getByText("Ön görüşme özetiniz")).toHaveCount(0);
  }
  expect(api.calls.filter((c) => c.path === "/bff/reset").length).toBeGreaterThanOrEqual(1);
});

test("a page restored from the back/forward cache is reset at once", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "question_1" });
  await api.install(page);
  await page.goto("/");
  await expect(page.locator(".pw-bubble__text").filter({ hasText: "Ağrı kolunuza" }).first()).toBeVisible();
  const before = api.calls.filter((c) => c.path === "/bff/reset").length;
  // What the browser fires when it shows a page from the bfcache.
  await page.evaluate(() => window.dispatchEvent(new PageTransitionEvent("pageshow", { persisted: true })));
  await expect(page.getByRole("heading", { name: "Hoş geldiniz" })).toBeVisible();
  expect(api.calls.filter((c) => c.path === "/bff/reset").length).toBe(before + 1);
});
