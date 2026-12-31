import { mkdirSync } from "node:fs";
import { expect, test, type Browser, type Page } from "@playwright/test";
import { FixtureApi, type Scenario } from "./fixtureApi";
import { expectNoAxeViolations } from "./helpers";

/**
 * Owner decision 156, the orb in the booth: the welcome orb resolves into Viva; the orb wipe is the
 * onboarding's page transition; the onboarding pages have the halo; once the pre-visit starts Viva floats
 * in the page with no orb and no halo. Reduced motion and the frame guard give the still version.
 *
 * With ORB_SHOTS_DIR set, frames are saved there at deviceScaleFactor 2 (the review sheet).
 */
const DIR = process.env.ORB_SHOTS_DIR;
const CONSENTS = ["health_data_processing", "ai_processing_cross_border"];
const TWO = {
  lookup_id: "0193d2c4-7a10-7c3e-9b1a-5f2e8c4d6a0c",
  appointments: [
    { choice_id: "c1", display_name: "Deneme Hasta", sex: "F", age_years: 47, department: "Kardiyoloji", doctor: "Dr. Deneme Hekim", date: "2026-12-19", time: "10:30", existing: null },
    { choice_id: "c2", display_name: "Deneme Hasta", sex: "F", age_years: 47, department: "Göz Hastalıkları", doctor: "Dr. Örnek Hekim", date: "2026-12-19", time: "14:00", existing: null },
  ],
};

test.use({ launchOptions: { args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"] } });

type Opts = { dsf?: number; motion?: "full" | "still" | "guard"; reduced?: boolean; scenario?: Scenario; slowFrames?: boolean; width?: number; height?: number };

async function open(browser: Browser, o: Opts = {}): Promise<Page> {
  const ctx = await browser.newContext({ viewport: { width: o.width ?? 1280, height: o.height ?? 900 }, deviceScaleFactor: o.dsf ?? 1, hasTouch: true, locale: "tr-TR", serviceWorkers: "block", reducedMotion: o.reduced ? "reduce" : "no-preference" });
  const page = await ctx.newPage();
  await new FixtureApi(o.scenario ?? { presentation: {} }).install(page);
  await page.route("**/api/v1/booth/lookup", (route) => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(TWO) }));
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), CONSENTS);
  // This container draws without a GPU, so the real guard would always choose still: force the mode
  // under test, except where the guard itself is tested.
  if (o.motion !== "guard") await page.addInitScript((m) => (window.__ONVIZIT_ORB__ = m), o.motion ?? "full");
  if (o.slowFrames) {
    // A screen that cannot keep up: every frame takes at least 40 ms.
    await page.addInitScript(() => {
      const raf = window.requestAnimationFrame.bind(window);
      window.requestAnimationFrame = (cb) => window.setTimeout(() => raf(cb), 40) as unknown as number;
    });
  }
  return page;
}

async function save(page: Page, name: string): Promise<void> {
  if (!DIR) return;
  mkdirSync(DIR, { recursive: true });
  await page.screenshot({ path: `${DIR}/${name}.png` });
}

/** Pauses the intro's animations where they are (it waits for them to end). */
async function hold(page: Page): Promise<void> {
  await page.evaluate(() => {
    for (const a of document.getAnimations()) if (((a.effect as KeyframeEffect | null)?.target as Element | null)?.closest(".ob-intro, .sg-viva")) a.pause();
  });
}

/** Pauses every animation at `t` ms of its own timeline (deterministic frames). */
async function seek(page: Page, t: number, filter: string): Promise<void> {
  await page.evaluate(
    ({ t, filter }) => {
      for (const a of document.getAnimations()) {
        const el = (a.effect as KeyframeEffect | null)?.target as Element | null;
        if (!el || !el.closest(filter)) continue;
        a.pause();
        a.currentTime = t;
      }
    },
    { t, filter },
  );
  await page.waitForTimeout(60);
}

test("welcome: the orb logo arrives, travels to Viva and she resolves out of it", async ({ browser }) => {
  test.setTimeout(120_000);
  const page = await open(browser);
  await page.goto("/");
  const intro = page.getByTestId("orb-intro");
  await expect(intro).toBeAttached({ timeout: 60_000 });
  // The intro ends when its animations have played: held while its frames are taken.
  await hold(page);
  await expect(intro).toHaveAttribute("data-mode", "full");
  // The logo: the orb is the body of the Ö and turns (Manrope 700 "nvizit" beside it).
  await expect(intro.locator('.ob-wm[aria-label="Önvizit"] .ob-o .ob-orb')).toHaveCount(3);
  await expect(intro.locator(".ob-wm__rest")).toHaveText("nvizit");
  await expect(intro.locator(".ob-intro__hello")).toHaveText("Merhaba, hoş geldiniz! Ben Viva.");
  const timing = await page.evaluate(() =>
    document
      .getAnimations()
      .map((a) => ({ el: ((a.effect as KeyframeEffect).target as Element).className.toString(), end: a.effect!.getComputedTiming().endTime as number }))
      .filter((a) => /ob-intro|sg-viva/.test(a.el)),
  );
  // 2.5 s in all, transform and opacity only.
  expect(Math.max(...timing.map((a) => a.end))).toBeLessThanOrEqual(2500);
  expect(timing.some((a) => a.el.includes("sg-viva"))).toBe(true);
  const props = await page.evaluate(() =>
    document
      .getAnimations()
      .filter((a) => /ob-intro|sg-viva/.test(((a.effect as KeyframeEffect).target as Element).className.toString()))
      .flatMap((a) => (a.effect as KeyframeEffect).getKeyframes().flatMap((k) => Object.keys(k).filter((p) => !["offset", "easing", "composite", "computedOffset"].includes(p)))),
  );
  expect([...new Set(props)].sort()).toEqual(["opacity", "transform"]);
  await seek(page, 2400, ".ob-intro, .stg");
  // Viva has resolved: at 2.4 s she is whole and the orb is gone.
  const viva = await page.locator(".sg-viva").evaluate((el) => Number(getComputedStyle(el).opacity));
  expect(viva).toBeGreaterThan(0.95);
  await page.evaluate(() => document.getAnimations().forEach((a) => a.play()));
  await expect(intro).toHaveCount(0, { timeout: 15_000 });
  await expect(page.locator('.sg-dock[data-d="keypad"]')).toBeVisible();
  await expect(page.locator(".sg-viva")).toHaveCSS("opacity", "1");
  // Once per page: it does not come back while the patient types the number.
  await page.locator('.sg-dock[data-d="keypad"]').getByRole("button", { name: "1", exact: true }).click();
  await expect(page.getByTestId("orb-intro")).toHaveCount(0);
  await page.context().close();
});

test("welcome: a tap skips it (one 120 ms cross-fade)", async ({ browser }) => {
  const page = await open(browser);
  await page.goto("/");
  const intro = page.getByTestId("orb-intro");
  await expect(intro).toHaveAttribute("data-mode", "full", { timeout: 60_000 });
  await intro.dispatchEvent("pointerdown");
  await expect(intro).toHaveCount(0, { timeout: 15_000 });
  await expect(page.locator(".sg-viva")).toHaveCSS("opacity", "1");
  await page.context().close();
});

test("onboarding: the orb wipe between the T.C., appointment and verification pages, with the halo", async ({ browser }) => {
  test.setTimeout(120_000);
  const page = await open(browser);
  await page.goto("/");
  const keypad = page.locator('.sg-dock[data-d="keypad"]');
  await expect(keypad).toBeVisible({ timeout: 60_000 });
  await expect(page.getByTestId("orb-intro")).toHaveCount(0, { timeout: 60_000 });
  // The panel behind the keypad (owner feedback on the T.C. screen): a clean squircle with one radius and
  // one subtle edge light (no morphing outline, no doubled border), its tint turning slowly.
  const halo = page.locator(".stg > .ob-halo--dock");
  await expect(halo).toHaveCount(1);
  await expect(halo).toHaveAttribute("data-shape", "panel");
  await expect(halo.locator("svg, path, animate")).toHaveCount(0);
  const radii = await halo.evaluate((el) => {
    const cs = getComputedStyle(el);
    return [cs.borderTopLeftRadius, cs.borderTopRightRadius, cs.borderBottomRightRadius, cs.borderBottomLeftRadius];
  });
  expect(new Set(radii).size).toBe(1);
  expect(parseFloat(radii[0]!)).toBeGreaterThan(10);
  await expect(halo.locator(".ob-halo__tint")).toHaveCSS("animation-name", "ob-turn");
  const box = (await halo.boundingBox())!;
  const pad = (await keypad.boundingBox())!;
  expect(box.width).toBeGreaterThan(pad.width);
  expect(box.x).toBeLessThan(pad.x);
  await expectNoAxeViolations(page, "T.C. page with the halo");

  for (const d of "10000000146") await keypad.getByRole("button", { name: d, exact: true }).click();
  await keypad.locator(".sg-key--pri").click();
  await expect(page.locator(".sg-pick [role='radio']").first()).toBeVisible({ timeout: 30_000 });
  const wipe = await page.evaluate(() =>
    document
      .getAnimations()
      .filter((a) => ((a.effect as KeyframeEffect).target as Element).classList.contains("ob-wipe"))
      .map((a) => a.effect!.getComputedTiming().duration),
  );
  expect(wipe).toEqual([420]);
  await page.evaluate(() => document.getAnimations().forEach((a) => { if (Number.isFinite(a.effect?.getComputedTiming().endTime ?? Infinity)) a.finish?.(); }));
  await page.locator(".sg-pick [role='radio']").nth(1).click();
  await page.locator(".sg-dock .sg-key--pri").click();
  await expect(page.locator(".sg-alt")).toBeVisible({ timeout: 30_000 });
  await expect.poll(() => page.evaluate(() => document.getAnimations().filter((a) => ((a.effect as KeyframeEffect).target as Element).classList.contains("ob-wipe")).length)).toBeGreaterThan(0);
  await expectNoAxeViolations(page, "verification page");
  await page.context().close();
});

// Owner, v1.0.1 (952c76540, confirmed "Yes, remove it"): the consent card has no halo band around it.
test("consent: an onboarding page, so it arrives with the wipe; its card has no halo", async ({ browser }) => {
  test.setTimeout(120_000);
  const page = await open(browser, { scenario: { resumeAt: "consent", presentation: {} } });
  await page.goto("/");
  await expect(page.locator('.pw-screen[data-screen="consent"]')).toBeVisible({ timeout: 60_000 });
  await expect(page.locator(".pw-panel .ob-halo--panel")).toHaveCount(0);
  await expect(page.getByTestId("orb-wipe")).toHaveCount(1);
  await expectNoAxeViolations(page, "consent");
  await page.context().close();
});

test("the pre-visit: Viva floats blended into the page, with no orb and no halo", async ({ browser }) => {
  test.setTimeout(120_000);
  const page = await open(browser, { scenario: { resumeAt: "department", presentation: {}, collected: true } });
  await page.goto("/");
  await expect(page.locator(".sg-line")).toContainText("Merhaba, hoş geldiniz! Ben Viva.", { timeout: 60_000 });
  const viva = page.locator(".sg-viva");
  await expect(viva).toBeVisible();
  await expect(page.locator(".ob-orb, .ob-halo, .ob-wipe, .ob-intro, .ob-wm")).toHaveCount(0);
  const look = await viva.evaluate((el) => {
    const cs = getComputedStyle(el);
    const before = getComputedStyle(el, "::before");
    const after = getComputedStyle(el, "::after");
    return { blend: cs.mixBlendMode, filter: cs.filter, shadow: cs.boxShadow, outline: cs.outlineStyle, border: cs.borderStyle, before: before.content, after: after.content, bg: cs.backgroundImage };
  });
  // In the page with no box (Kit 3f.1, ce88dffa6): the clip's white is brought to the page's tone by a filter, not by
  // blending (Safari may not blend a video layer, which left a white box), as boothBlend.spec requires; no ring, glow
  // or frame around her.
  const { filter, ...rest } = look;
  expect(filter).toContain("brightness(");
  expect(rest).toEqual({ blend: "normal", shadow: "none", outline: "none", border: "none", before: "none", after: "none", bg: "none" });
  await expectNoAxeViolations(page, "pre-visit");
  // Through the first question: still no orb and no halo.
  await page.getByRole("button", { name: "Hazırım" }).click();
  await expect(page.locator(".sg-line")).toContainText("Kardiyoloji");
  await expect(page.locator(".ob-orb, .ob-halo, .ob-wipe")).toHaveCount(0);
  await page.context().close();
});

test("reduced motion: a still orb, the lockup holds, then one 120 ms cross-fade; still halo; cross-fade between pages", async ({ browser }) => {
  test.setTimeout(120_000);
  const page = await open(browser, { reduced: true });
  await page.goto("/");
  const intro = page.getByTestId("orb-intro");
  await expect(intro).toHaveAttribute("data-mode", "still", { timeout: 60_000 });
  await hold(page);
  await expect(intro.locator(".ob-intro__flyer")).toBeHidden();
  const turning = await intro.evaluate((el) => [...el.querySelectorAll(".ob-orb > i")].filter((i) => getComputedStyle(i).getPropertyValue("animation-name") !== "none").length);
  expect(turning).toBe(0);
  const fades = await page.evaluate(() => document.getAnimations().map((a) => ({ cls: ((a.effect as KeyframeEffect).target as Element).className.toString(), d: a.effect!.getComputedTiming().duration })));
  expect(fades.filter((f) => f.cls.includes("ob-intro"))).toEqual([{ cls: "ob-intro", d: 120 }]);
  await page.evaluate(() => document.getAnimations().forEach((a) => a.play()));
  await expect(intro).toHaveCount(0, { timeout: 15_000 });
  const halo = page.locator(".stg > .ob-halo--dock");
  await expect(halo).toHaveAttribute("data-still", "");
  await expect(halo.locator(".ob-halo__tint")).toHaveCSS("animation-name", "none");
  const keypad = page.locator('.sg-dock[data-d="keypad"]');
  for (const d of "10000000146") await keypad.getByRole("button", { name: d, exact: true }).click();
  await keypad.locator(".sg-key--pri").click();
  await expect(page.locator(".sg-pick [role='radio']").first()).toBeVisible({ timeout: 30_000 });
  const page2 = await page.evaluate(() => document.getAnimations().map((a) => ({ cls: ((a.effect as KeyframeEffect).target as Element).className.toString(), d: a.effect!.getComputedTiming().duration })));
  expect(page2.some((f) => f.cls.includes("ob-wipe"))).toBe(false);
  await page.context().close();
});

test("frame guard: a screen that cannot keep up gets the still version", async ({ browser }) => {
  test.setTimeout(120_000);
  const page = await open(browser, { motion: "guard", slowFrames: true });
  await page.goto("/");
  await expect(page.locator('.sg-dock[data-d="keypad"]')).toBeVisible({ timeout: 60_000 });
  await expect(page.locator("html")).toHaveAttribute("data-orb-motion", "still", { timeout: 15_000 });
  await expect(page.getByTestId("orb-intro")).toHaveCount(0, { timeout: 5000 });
  await expect(page.locator(".stg > .ob-halo--dock")).toHaveAttribute("data-still", "");
  await page.context().close();
});

test("reduced transparency: no translucent glow, membrane or haze; the keypad's panel is opaque", async ({ browser }) => {
  test.setTimeout(120_000);
  const page = await open(browser);
  const cdp = await page.context().newCDPSession(page);
  await cdp.send("Emulation.setEmulatedMedia", { features: [{ name: "prefers-reduced-transparency", value: "reduce" }] });
  await page.goto("/");
  await expect(page.locator('.sg-dock[data-d="keypad"]')).toBeVisible({ timeout: 60_000 });
  await expect(page.getByTestId("orb-intro")).toHaveCount(0, { timeout: 60_000 });
  const halo = page.locator(".stg > .ob-halo--dock");
  await expect(halo.locator(".ob-halo__tint")).toHaveCSS("opacity", "1");
  await expect(halo).toHaveCSS("background-color", "rgb(241, 239, 250)");
  await page.context().close();
  // Owner decision 2026-12-26: the consent card has no halo band around it (with reduced transparency too).
  const consent = await open(browser, { scenario: { resumeAt: "consent", presentation: {} } });
  const cdp2 = await consent.context().newCDPSession(consent);
  await cdp2.send("Emulation.setEmulatedMedia", { features: [{ name: "prefers-reduced-transparency", value: "reduce" }] });
  await consent.goto("/");
  await expect(consent.locator("#consent-title")).toBeVisible({ timeout: 60_000 });
  await expect(consent.locator(".pw-panel .ob-halo--panel")).toHaveCount(0);
  await consent.context().close();
});

test("the logo in the booth header, the favicon and the app icon are the Ö-orb mark", async ({ browser }) => {
  const page = await open(browser, { scenario: { resumeAt: "summary" } });
  await page.goto("/");
  const brand = page.locator(".pw-brand .ob-wm");
  await expect(brand).toBeVisible({ timeout: 60_000 });
  await expect(brand).toHaveAttribute("aria-label", "Önvizit");
  await expect(page.locator(".pw-brand svg.ob-glyph")).toHaveCount(1);
  await expect(page.locator('link[rel="icon"][href^="/favicon.svg"]')).toHaveCount(1);
  await expect(page.locator('link[rel="apple-touch-icon"][href^="/apple-touch-icon.png"]')).toHaveCount(1);
  for (const path of ["/favicon.svg", "/favicon.ico", "/apple-touch-icon.png", "/brand/orb-loop.webm"]) {
    const r = await page.request.get(path);
    expect(r.status(), path).toBe(200);
  }
  await page.context().close();
});

/* ---- The review sheet: frames at deviceScaleFactor 2 (only with ORB_SHOTS_DIR) ---- */

test.describe("review shots", () => {
  test.skip(!DIR, "set ORB_SHOTS_DIR to save the review frames");

  test("shots: the welcome, five frames", async ({ browser }) => {
    test.setTimeout(120_000);
    const page = await open(browser, { dsf: 2 });
    await page.goto("/");
    await expect(page.getByTestId("orb-intro")).toBeAttached({ timeout: 60_000 });
    await hold(page);
    await page.evaluate(() => document.fonts.ready);
    for (const t of [300, 900, 1400, 1900, 2400]) {
      await seek(page, t, ".ob-intro, .stg");
      await save(page, `booth-intro-${String(t).padStart(4, "0")}ms`);
    }
    await page.context().close();
  });

  test("shots: the T.C. page with the halo, the wipe to the appointments (five frames), the verification", async ({ browser }) => {
    test.setTimeout(120_000);
    const page = await open(browser, { dsf: 2 });
    await page.goto("/");
    await expect(page.locator('.sg-dock[data-d="keypad"]')).toBeVisible({ timeout: 60_000 });
    await expect(page.getByTestId("orb-intro")).toHaveCount(0, { timeout: 60_000 });
    await page.waitForTimeout(600);
    await save(page, "booth-tc-halo");
    const keypad = page.locator('.sg-dock[data-d="keypad"]');
    for (const d of "10000000146") await keypad.getByRole("button", { name: d, exact: true }).click();
    await keypad.locator(".sg-key--pri").click();
    await expect(page.locator(".sg-pick [role='radio']").first()).toBeVisible({ timeout: 30_000 });
    for (const t of [0, 105, 210, 315, 420]) {
      await seek(page, t, ".ob-wipe, .sg-say");
      await save(page, `booth-wipe-tc-to-appointments-${String(t).padStart(3, "0")}ms`);
    }
    await page.evaluate(() => document.getAnimations().forEach((a) => { if (Number.isFinite(a.effect?.getComputedTiming().endTime ?? Infinity)) a.finish?.(); }));
    await page.locator(".sg-pick [role='radio']").nth(1).click();
    await page.locator(".sg-dock .sg-key--pri").click();
    await expect(page.locator(".sg-alt")).toBeVisible({ timeout: 30_000 });
    await page.waitForTimeout(900);
    await save(page, "booth-verify-halo");
    await page.context().close();
  });

  test("shots: consent, the pre-visit, the header logo, reduced motion", async ({ browser }) => {
    test.setTimeout(180_000);
    let page = await open(browser, { dsf: 2, scenario: { resumeAt: "consent", presentation: {} } });
    await page.goto("/");
    await expect(page.locator('.pw-screen[data-screen="consent"]')).toBeVisible({ timeout: 60_000 });
    await page.waitForTimeout(900);
    await save(page, "booth-consent-halo");
    await page.context().close();

    page = await open(browser, { dsf: 2, scenario: { resumeAt: "department", presentation: {}, collected: true } });
    await page.goto("/");
    await expect(page.locator(".sg-line")).toContainText("Merhaba", { timeout: 60_000 });
    await page.waitForTimeout(1200);
    await save(page, "booth-previsit-no-orb");
    await page.context().close();

    page = await open(browser, { dsf: 2, scenario: { resumeAt: "summary" } });
    await page.goto("/");
    await expect(page.locator(".pw-brand .ob-wm")).toBeVisible({ timeout: 60_000 });
    await page.waitForTimeout(600);
    await save(page, "booth-header-logo");
    await page.locator(".pw-brand").screenshot({ path: `${DIR}/booth-header-logo-closeup.png` });
    await page.context().close();

    page = await open(browser, { dsf: 2, reduced: true });
    await page.goto("/");
    await expect(page.getByTestId("orb-intro")).toHaveAttribute("data-mode", "still", { timeout: 60_000 });
    await hold(page);
    await save(page, "booth-intro-reduced-motion");
    await page.context().close();
  });
});
