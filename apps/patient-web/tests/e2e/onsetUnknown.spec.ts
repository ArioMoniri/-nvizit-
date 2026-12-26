import { expect, test, type Browser, type Page } from "@playwright/test";
import { mkdirSync } from "node:fs";
import { FixtureApi, type Scenario } from "./fixtureApi";

/**
 * Owner approval 2026-12-26 (C-MED gate, ships with 218 reading A): the kiosk onset strip has the item's own
 * «Bilmiyorum» under it, a quiet key like yes/no's, label only, centred in the dock. At each kiosk size it is on
 * screen without scrolling, the five time cells keep the pack's order, and a touch tap posts onset = "unknown";
 * a time cell still posts its own code. Stills go to onset-shots/ for the owner.
 */
const CONSENTS = ["health_data_processing", "ai_processing_cross_border"];
const SIZES = [
  { name: "landscape kiosk 1280x800", width: 1280, height: 800 },
  { name: "landscape kiosk 1280x900", width: 1280, height: 900 },
  { name: "portrait kiosk 1080x1920", width: 1080, height: 1920 },
];
const ONSET = {
  item_id: "onset",
  kind: "single_choice",
  label_tr: "Başlangıç zamanı",
  text_tr: "Şikâyetiniz ne zamandır var?",
  tier: "T0",
  red_flag: false,
  allow_unknown: true,
  options: [
    { code: "today", text_tr: "Bugün" },
    { code: "yesterday", text_tr: "Dün" },
    { code: "few_days", text_tr: "Birkaç gün önce" },
    { code: "weeks", text_tr: "Birkaç hafta önce" },
    { code: "months", text_tr: "Birkaç ay önce ya da daha da önce" },
  ],
};
const posts = (api: FixtureApi) => api.calls.filter((c) => c.method === "POST" && /answers$/.test(c.path)).map((c) => c.body as { item_id: string; value: unknown });

async function open(browser: Browser, size: { width: number; height: number }, settle = true, child = false): Promise<{ page: Page; api: FixtureApi }> {
  const ctx = await browser.newContext({ viewport: { width: size.width, height: size.height }, deviceScaleFactor: 1, hasTouch: true, locale: "tr-TR", serviceWorkers: "block" });
  const page = await ctx.newPage();
  const api = new FixtureApi({
    resumeAt: "question_1",
    // the paediatric pack's onset (common_cocuk: the same five codes, the parent's wording), a parent answering
    firstQuestion: child ? { ...ONSET, text_tr: "Çocuğunuzun bu şikâyeti ne zamandır var?" } : ONSET,
    ...(child ? { child: { age: 8, answerer: "parent" }, childAsksFirstQuestion: true } : {}),
    presentation: { host: { intro_lines: [] } },
    collected: true,
  } as unknown as Scenario);
  await api.install(page);
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), CONSENTS);
  if (!settle) await page.addInitScript(motionRecorder);
  await page.goto("/");
  await expect(page.locator(".sg-dock .chatx-onset__cell").first()).toBeVisible({ timeout: 60_000 });
  if (!settle) return { page, api };
  await page.waitForTimeout(1500); // the dock eases its height for about a second after a question comes
  const look = () => page.evaluate(() => JSON.stringify(Array.from(document.querySelectorAll(".sg-dock button")).map((b) => b.getBoundingClientRect().top | 0)));
  await expect(async () => {
    const a = await look();
    await page.waitForTimeout(400);
    expect(await look()).toBe(a);
  }).toPass({ timeout: 20_000 });
  return { page, api };
}

/** At each press on the strip: whether the pressed cell or key moved in the last 500 ms or has a moving motion, and whether the click got past the guard. */
function motionRecorder() {
  const w = window as unknown as { __rec: { moving: boolean; reached: boolean }[] };
  w.__rec = [];
  const seen = new WeakMap<Element, { b: string; last: number }>();
  const sel = ".sg-dock .chatx-onset__cell, .sg-dock .sg-onset-unknown button";
  const box = (el: Element) => {
    const r = el.getBoundingClientRect();
    return [r.left, r.top, r.width, r.height].map(Math.round).join(",");
  };
  const frame = () => {
    const t = performance.now();
    document.querySelectorAll(sel).forEach((el) => {
      const k = seen.get(el);
      const b = box(el);
      if (!k) seen.set(el, { b, last: t });
      else if (k.b !== b) seen.set(el, { b, last: t });
    });
    requestAnimationFrame(frame);
  };
  requestAnimationFrame(frame);
  document.addEventListener("pointerdown", (e) => {
    const el = (e.target as Element | null)?.closest?.(".chatx-onset__cell, .sg-onset-unknown button");
    if (!el) return;
    const k = seen.get(el);
    let anim = false;
    for (let n: Element | null = el; n; n = n.parentElement) for (const a of n.getAnimations ? n.getAnimations() : []) if (a.playState === "running" && Number.isFinite(Number(a.effect?.getComputedTiming().endTime))) anim = true;
    w.__rec.push({ moving: !k || performance.now() - k.last < 500 || anim, reached: false });
  }, { capture: true });
  window.addEventListener("click", () => {
    const last = w.__rec[w.__rec.length - 1];
    if (last) last.reached = true;
  });
}
const presses = (page: Page) => page.evaluate(() => (window as unknown as { __rec: { moving: boolean; reached: boolean }[] }).__rec);

const unknownKey = (page: Page) => page.locator(".sg-dock button:not(.chatx-onset__cell)", { hasText: /^Bilmiyorum$/ });

async function tap(page: Page, loc: ReturnType<Page["locator"]>) {
  const b = (await loc.boundingBox())!;
  await page.touchscreen.tap(b.x + b.width / 2, b.y + b.height / 2);
}

for (const size of SIZES) {
  test(`onset: «Bilmiyorum» under the strip, on screen, centred, and a touch tap posts unknown: ${size.name}`, async ({ browser }) => {
    test.setTimeout(120_000);
    const { page, api } = await open(browser, size);
    expect(await page.locator(".sg-dock .chatx-onset__cell").evaluateAll((els) => els.map((e) => e.getAttribute("data-code")))).toEqual(["today", "yesterday", "few_days", "weeks", "months"]);
    await expect(unknownKey(page)).toHaveCount(1);
    const geo = await page.evaluate(() => {
      const dock = document.querySelector(".sg-dock")!.getBoundingClientRect();
      const key = Array.from(document.querySelectorAll<HTMLElement>(".sg-dock button")).find((b) => !b.classList.contains("chatx-onset__cell") && (b.textContent ?? "").trim() === "Bilmiyorum")!.getBoundingClientRect();
      const strip = document.querySelector(".sg-dock .chatx-onset")!.getBoundingClientRect();
      const cells = Array.from(document.querySelectorAll(".sg-dock .chatx-onset__cell")).map((c) => c.getBoundingClientRect());
      const on = (r: DOMRect) => r.width > 0 && r.top >= 0 && r.bottom <= innerHeight && r.left >= 0 && r.right <= innerWidth;
      return { keyOn: on(key), cellsOn: cells.every(on), below: key.top >= strip.bottom - 1, dockMid: dock.left + dock.width / 2, keyMid: key.left + key.width / 2, keyH: key.height, insetL: Math.round(key.left - dock.left), insetR: Math.round(dock.right - key.right), insetB: Math.round(dock.bottom - key.bottom) };
    });
    expect(geo.cellsOn, "the five time cells on screen").toBe(true);
    expect(geo.keyOn, "«Bilmiyorum» on screen without scrolling").toBe(true);
    expect(geo.below, "«Bilmiyorum» under the strip").toBe(true);
    expect(Math.abs(geo.keyMid - geo.dockMid), "centred in the dock").toBeLessThanOrEqual(2);
    expect(geo.keyH, "a full touch target").toBeGreaterThanOrEqual(44);
    expect(geo.insetL, "inset from the tray's edge like the cells").toBeGreaterThanOrEqual(12);
    expect(Math.abs(geo.insetL - geo.insetR), "same inset left and right").toBeLessThanOrEqual(2);
    expect(geo.insetB, "inset from the tray's bottom").toBeGreaterThanOrEqual(12);
    mkdirSync("onset-shots", { recursive: true });
    await page.screenshot({ path: `onset-shots/onset-unknown-${size.width}x${size.height}.png` });
    await page.waitForTimeout(700);
    await tap(page, unknownKey(page));
    await expect.poll(() => posts(api).length, { timeout: 8_000, message: "«Bilmiyorum» posted" }).toBeGreaterThanOrEqual(1);
    expect(posts(api)[0]).toMatchObject({ item_id: "onset", value: "unknown" });
    await page.context().close();
  });

  test(`onset: a time cell still posts its own code with «Bilmiyorum» there: ${size.name}`, async ({ browser }) => {
    test.setTimeout(120_000);
    const { page, api } = await open(browser, size);
    await page.waitForTimeout(700);
    await tap(page, page.locator('.sg-dock .chatx-onset__cell[data-code="weeks"]'));
    await expect.poll(() => posts(api).length, { timeout: 8_000, message: "«Birkaç hafta önce» posted" }).toBeGreaterThanOrEqual(1);
    expect(posts(api)[0]).toMatchObject({ item_id: "onset", value: "weeks" });
    await page.context().close();
  });
}

const CELLS = ["today", "yesterday", "few_days", "weeks", "months"];
for (const size of SIZES) {
  test(`onset (guard): each of the 5 cells, tapped settled, posts its own code: ${size.name}`, async ({ browser }) => {
    test.setTimeout(300_000);
    for (const code of CELLS) {
      const { page, api } = await open(browser, size);
      await page.waitForTimeout(700);
      await tap(page, page.locator(`.sg-dock .chatx-onset__cell[data-code="${code}"]`));
      await expect.poll(() => posts(api).length, { timeout: 8_000, message: `${code} posted` }).toBeGreaterThanOrEqual(1);
      expect(posts(api)[0]).toMatchObject({ item_id: "onset", value: code });
      await page.context().close();
    }
  });

  for (const target of ["weeks", "unknown"]) {
    test(`onset (guard): a tap on «${target}» while the strip moves posts nothing; a re-tap within 2.2 s posts it once: ${size.name}`, async ({ browser }) => {
      test.setTimeout(120_000);
      const { page, api } = await open(browser, size, false);
      const loc = target === "unknown" ? unknownKey(page) : page.locator(`.sg-dock .chatx-onset__cell[data-code="${target}"]`);
      await expect(loc).toBeVisible({ timeout: 30_000 });
      await tap(page, loc); // at once: the dock is still easing into place
      const t0 = Date.now();
      await page.waitForTimeout(400);
      const first = (await presses(page))[0];
      expect(first, "the press was recorded").toBeDefined();
      test.info().annotations.push({ type: `moving tap ${target} ${size.name}`, description: JSON.stringify(first) });
      expect(first!.moving, "the first press came while the strip moved").toBe(true);
      expect(first!.reached, "the guard stopped that click").toBe(false);
      expect(posts(api).length, "a moving tap posts nothing").toBe(0);
      // the re-tap, inside 2.2 s of the first: the strip has stood still by then (the guard is bounded)
      await page.waitForTimeout(Math.max(0, 2050 - (Date.now() - t0)));
      await tap(page, loc);
      expect(Date.now() - t0, "re-tap within 2.2 s").toBeLessThanOrEqual(2200);
      await expect.poll(() => posts(api).length, { timeout: 8_000, message: "the re-tap posted" }).toBeGreaterThanOrEqual(1);
      await page.waitForTimeout(1500);
      expect(posts(api).length, "posted once").toBe(1);
      expect(posts(api)[0]).toMatchObject({ item_id: "onset", value: target });
      await page.context().close();
    });
  }
}

for (const size of SIZES) {
  test(`onset (child visit, a parent answering): «Bilmiyorum» on screen and a touch tap posts unknown: ${size.name}`, async ({ browser }) => {
    test.setTimeout(120_000);
    const { page, api } = await open(browser, size, true, true);
    await expect(unknownKey(page)).toHaveCount(1);
    await expect(unknownKey(page)).toBeInViewport({ ratio: 1 });
    mkdirSync("onset-shots", { recursive: true });
    await page.screenshot({ path: `onset-shots/onset-unknown-child-${size.width}x${size.height}.png` });
    await page.waitForTimeout(700);
    await tap(page, unknownKey(page));
    await expect.poll(() => posts(api).length, { timeout: 8_000, message: "«Bilmiyorum» posted" }).toBeGreaterThanOrEqual(1);
    expect(posts(api)[0]).toMatchObject({ item_id: "onset", value: "unknown" });
    await page.context().close();
  });
}

// The owner's tile rule: the strip's rows fill the strip; a short last row stretches (no empty slot), each row's
// cells share it equally, and the rows keep the five codes in order.
for (const size of [...SIZES, { name: "laptop 1440x900", width: 1440, height: 900 }]) {
  test(`onset: every row of the time strip fills its width, a short last row stretches: ${size.name}`, async ({ browser }) => {
    test.setTimeout(120_000);
    const { page } = await open(browser, size);
    const strip = page.locator(".sg-dock .chatx-onset");
    const box = (await strip.boundingBox())!;
    const cells = await page.locator(".sg-dock .chatx-onset__cell").evaluateAll((els) =>
      els.map((e) => ({ code: (e as HTMLElement).dataset.code, ...JSON.parse(JSON.stringify(e.getBoundingClientRect())) })),
    );
    expect(cells.map((c) => c.code)).toEqual(["today", "yesterday", "few_days", "weeks", "months"]);
    const rows = new Map<number, typeof cells>();
    for (const c of cells) {
      const key = [...rows.keys()].find((y) => Math.abs(y - c.y) < 4) ?? c.y;
      rows.set(key, [...(rows.get(key) ?? []), c]);
    }
    const pattern = [...rows.values()].map((r) => r.length).join(" + ");
    test.info().annotations.push({ type: `strip rows ${size.name}`, description: pattern });
    expect(box.width, "the strip keeps its width").toBeGreaterThan(280);
    expect(["5", "3 + 2"], "one row of five, or 3 + 2").toContain(pattern);
    for (const row of rows.values()) {
      const left = Math.min(...row.map((c) => c.x));
      const right = Math.max(...row.map((c) => c.x + c.width));
      expect(left - box.x, "the row starts at the strip's start").toBeLessThan(2);
      expect(box.x + box.width - right, "the row reaches the strip's end").toBeLessThan(2);
      const w = row.map((c) => c.width);
      expect(Math.max(...w) - Math.min(...w), "the row's cells share it equally").toBeLessThan(2);
    }
    mkdirSync("onset-shots", { recursive: true });
    await page.screenshot({ path: `onset-shots/onset-strip-${size.width}x${size.height}.png` });
    await page.context().close();
  });
}
