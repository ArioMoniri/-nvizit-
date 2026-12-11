import { expect, test, type Page } from "@playwright/test";
import { FixtureApi } from "./fixtureApi";
import { designShot, expectNoAxeViolations } from "./helpers";

/** Motion v2 in the browser: readback reading aid, sign button phases, staff sheet, reduced motion. */

async function signPad(page: Page) {
  const pad = page.getByRole("img", { name: "İmzanız" });
  await pad.evaluate((el) => el.scrollIntoView({ block: "center" }));
  const box = (await pad.boundingBox())!;
  await page.mouse.move(box.x + 40, box.y + box.height / 2);
  await page.mouse.down();
  for (let i = 1; i <= 12; i++) await page.mouse.move(box.x + 40 + i * 22, box.y + box.height / 2 + (i % 2 ? -18 : 18));
  await page.mouse.up();
}

test("readback: rows tick as they are read (typed mode); signing never waits for them; '✓ İmzalandı' in place, then the signed view", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "readback" });
  await api.install(page);
  await page.goto("/");
  const list = page.locator(".fin-checklist");
  await expect(list).toHaveAttribute("data-reading", "");
  // Rows on screen for 700 ms become "done"; the next one is "current".
  await expect(list.locator('.fin-checklist__row[data-read="done"]').first()).toBeVisible({ timeout: 4000 });
  await expect(list.locator('.fin-checklist__row[data-read="current"]')).toHaveCount(1);
  await expectNoAxeViolations(page, "Okuma: satırlar");
  await designShot(page, "readback-reading");

  // Sign straight away: nothing waits for the reading aid.
  await page.getByRole("button", { name: "Evet, doğru" }).click();
  await page.getByRole("checkbox", { name: "Yukarıdaki metni okudum ve doğru." }).check();
  await page.getByRole("checkbox", { name: "Özetteki bilgiler doğrudur." }).check();
  await page.getByRole("checkbox", { name: "Aydınlatma metnini okudum ve anladım." }).check();
  await signPad(page);
  const button = page.locator(".pw-signbtn");
  const before = (await button.boundingBox())!.width;
  await page.getByRole("button", { name: "İmzala", exact: true }).click();
  await expect(button).toHaveAttribute("data-phase", "signed");
  await expect(page.getByRole("button", { name: "İmzalandı" })).toBeVisible();
  // The width holds through the label swap.
  expect(Math.abs((await button.boundingBox())!.width - before)).toBeLessThan(2);
  await expect(page.getByRole("status").filter({ hasText: "İmzalandı" })).toHaveCount(1);
  await expect(page.getByRole("heading", { name: "Özetiniz imzalandı" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Özetiniz imzalandı" })).toBeFocused();
  expect(api.posts("/signature")).toHaveLength(1);
});

test("reduced motion: nothing moves, only short fades; the staff sheet opens at once", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  const api = new FixtureApi({ resumeAt: "question_2" });
  await api.install(page);
  await page.goto("/");
  const bubble = page.locator(".pw-chat .ov-bubble").first();
  await expect(bubble).toBeVisible();
  const anim = await bubble.evaluate((el) => {
    const cs = getComputedStyle(el);
    return { name: cs.animationName, dur: parseFloat(cs.animationDuration) * 1000 };
  });
  expect(["none", "ov-fade-in"]).toContain(anim.name);
  expect(anim.dur).toBeLessThanOrEqual(120);
  await page.getByRole("button", { name: "Görevli çağır" }).click();
  const sheet = page.getByRole("dialog", { name: "Bir görevli çağrılsın mı?" });
  await expect(sheet).toBeVisible();
  const sheetAnim = await sheet.evaluate((el) => {
    const cs = getComputedStyle(el);
    return { transform: cs.transform, dur: Math.max(...cs.animationDuration.split(",").map((d) => parseFloat(d) * 1000)) };
  });
  expect(["none", "matrix(1, 0, 0, 1, 0, 0)"]).toContain(sheetAnim.transform);
  expect(sheetAnim.dur).toBeLessThanOrEqual(120);
  await expectNoAxeViolations(page, "Azaltılmış hareket: görevli");
});

test("staff sheet: opens with a backdrop fade and closes with an exit (allow-discrete), the result in the same commit", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "question_2" });
  await api.install(page);
  await page.goto("/");
  await page.getByRole("button", { name: "Görevli çağır" }).click();
  const sheet = page.getByRole("dialog", { name: "Bir görevli çağrılsın mı?" });
  await expect(sheet).toBeVisible();
  expect(await sheet.evaluate((el) => getComputedStyle(el).transitionProperty)).toMatch(/display|overlay|transform/);
  await sheet.getByRole("button", { name: "Evet, çağır" }).click();
  const result = page.getByRole("dialog", { name: "Bir görevliye haber verin" });
  await expect(result.getByRole("status")).toHaveText("Görevliye haber verdik, birazdan yanınızda olacak.");
  await result.getByRole("button", { name: "Tamam, devam edelim" }).click();
  await expect(result).toBeHidden();
});
