import { expect, test, type Page } from "@playwright/test";
import { FixtureApi } from "./fixtureApi";
import { designShot, expectNoAxeViolations } from "./helpers";

/** A fresh patient session at consent, so the intro comes first. Time is the hospital clock (+03:00). */
async function openIntro(page: Page, at = "2026-12-10T09:30:00+03:00") {
  const api = new FixtureApi({ resumeAt: "consent" });
  await api.install(page);
  await page.clock.setFixedTime(at);
  await page.goto("/");
  await expect(page.getByText("Adım 1 / 3")).toBeVisible();
  return api;
}

for (const [part, at, greeting] of [
  ["morning", "2026-12-10T06:30:00+03:00", "Günaydın"],
  ["day", "2026-12-10T13:00:00+03:00", "İyi günler"],
  ["evening", "2026-12-10T19:30:00+03:00", "İyi akşamlar"],
  ["night", "2026-12-10T23:15:00+03:00", "Hoş geldiniz"],
] as const) {
  test(`intro (${part}): greeting by the hospital clock, light tint, axe clean on every step`, async ({ page }) => {
    await openIntro(page, at);
    await expect(page.getByRole("heading", { level: 1, name: new RegExp(`^${greeting}\\.`) })).toBeVisible();
    await expect(page.locator(".pw-intro")).toHaveAttribute("data-daypart", part);
    // The sky is light whatever the hour (no dark mode flash before a light consent screen).
    const sky = await page.locator(".pw-intro__sky").evaluate((el) => getComputedStyle(el).backgroundImage);
    expect(sky).toContain("gradient");
    await expectNoAxeViolations(page, `Tanışma 1/3 (${part})`);
    await designShot(page, `intro-${part}`);
    await page.getByRole("button", { name: "İleri" }).click();
    await expectNoAxeViolations(page, `Tanışma 2/3 (${part})`);
    if (part === "day") await designShot(page, "intro-step2");
    await page.getByRole("button", { name: "İleri" }).click();
    await expectNoAxeViolations(page, `Tanışma 3/3 (${part})`);
    if (part === "day") await designShot(page, "intro-step3");
  });
}

test("intro: the big next step stays on screen at 1280×900, also with larger text", async ({ page }) => {
  await openIntro(page);
  for (const large of [false, true]) {
    if (large) await page.getByRole("button", { name: "Yazıyı büyüt" }).click();
    for (const name of ["İleri", "İleri", "Başlayalım"]) {
      const btn = page.getByRole("button", { name });
      await expect(btn).toBeInViewport();
      const box = await btn.boundingBox();
      expect(box && box.y + box.height).toBeLessThanOrEqual(900);
      expect(box && box.height).toBeGreaterThanOrEqual(48);
      if (name !== "Başlayalım") await btn.click();
    }
    if (!large) {
      await page.getByRole("button", { name: "Geri" }).click();
      await page.getByRole("button", { name: "Geri" }).click();
    }
  }
  await expectNoAxeViolations(page, "Tanışma 3/3 (büyük yazı)");
  await page.getByRole("button", { name: "Başlayalım" }).click();
  await expect(page.getByRole("heading", { name: "Bilgilendirme ve onay" })).toBeVisible();
});

test("intro: 'Dinle' reads the step through the booth's own TTS, only on tap", async ({ page }) => {
  const api = await openIntro(page);
  await page.waitForTimeout(300);
  expect(api.posts("/tts")).toHaveLength(0);
  await page.getByRole("button", { name: "Dinle" }).click();
  await expect.poll(() => api.posts("/tts").length).toBe(1);
  expect(api.posts("/tts")[0]).toMatchObject({ language: "tr", text_tr: expect.stringContaining("Birlikte kısa bir ön görüşme yapacağız") });
});

test("intro: reduced motion keeps the sky and the steps still", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await openIntro(page);
  const anim = (sel: string) => page.locator(sel).first().evaluate((el) => getComputedStyle(el).animationName);
  expect(await anim(".pw-intro__sky")).toBe("none");
  expect(await anim(".pw-intro__stage")).toBe("none");
  await page.getByRole("button", { name: "İleri" }).click();
  expect(await anim(".pw-intro__stage")).toBe("none");
  expect(await anim(".pw-intro__icon")).toBe("none");
});

test("intro: more contrast drops the tint for the plain canvas", async ({ page }) => {
  await page.emulateMedia({ contrast: "more" });
  await openIntro(page);
  const sky = await page.locator(".pw-intro__sky").evaluate((el) => getComputedStyle(el).backgroundImage);
  expect(sky).toBe("none");
  await expectNoAxeViolations(page, "Tanışma (yüksek kontrast)");
});

test("intro: once seen, a reload goes straight to consent", async ({ page }) => {
  await openIntro(page);
  await page.getByRole("button", { name: "Hemen başla" }).click();
  await expect(page.getByRole("heading", { name: "Bilgilendirme ve onay" })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("heading", { name: "Bilgilendirme ve onay" })).toBeVisible();
  await expect(page.getByText("Adım 1 / 3")).toHaveCount(0);
});
