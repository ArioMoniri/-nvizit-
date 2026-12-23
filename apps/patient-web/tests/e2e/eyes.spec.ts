import { mkdirSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { expect, test, type Page } from "@playwright/test";
import { FixtureApi } from "./fixtureApi";
import { expectNoAxeViolations } from "./helpers";

/**
 * On the T.C. number screen Viva looks away and covers her eyes while the number is typed (stage/eyes.ts).
 * Whatever she does, the keypad and the number field stay wholly on screen and clickable (she takes no
 * pointer events, every key still types), and the gesture adds no overlap between her figure and them
 * (where the layout itself already puts her over a key, that is recorded as an annotation: the layout is
 * claude/booth-fluid's). Axe-clean facing and while the number is typed. With
 * EYES_SHOTS_DIR set, a screenshot of each state is saved there (deviceScaleFactor 2).
 */
const manifest = JSON.parse(readFileSync(fileURLToPath(new URL("../../public/stage/clips/manifest.json", import.meta.url)), "utf8")) as {
  characters: { host: { head: number; chin: number; half: number; body: number } };
};
const SIZES = [
  { name: "phone", width: 360, height: 640 },
  { name: "tablet", width: 768, height: 1024 },
  { name: "landscape", width: 1280, height: 800 },
] as const;
const DIR = process.env.EYES_SHOTS_DIR;

/**
 * `reach`: a key or the number field that is not wholly on screen, or a key whose centre something else
 * would take the tap from (her figure takes no pointer events). `figure`: a key or the field that her
 * visible figure (head and torso, from the clip manifest's proportions) lies over.
 */
async function measure(page: Page): Promise<{ reach: string[]; figure: string[] }> {
  return page.evaluate((a) => {
    type B = { l: number; t: number; r: number; b: number };
    const rect = (el: Element): B => {
      const r = el.getBoundingClientRect();
      return { l: r.left, t: r.top, r: r.right, b: r.bottom };
    };
    const hit = (x: B, y: B) => x.l < y.r - 1 && x.r > y.l + 1 && x.t < y.b - 1 && x.b > y.t + 1;
    const viva = document.querySelector(".sg-viva:not(.sg-rest)");
    const parts: B[] = [];
    if (viva) {
      const r = rect(viva);
      const s = r.r - r.l;
      const cx = (r.l + r.r) / 2;
      parts.push({ l: cx - a.half * s, r: cx + a.half * s, t: r.t + a.head * s, b: r.t + a.chin * s });
      parts.push({ l: cx - a.body * s, r: cx + a.body * s, t: r.t + a.chin * s, b: r.t + 0.94 * s });
    }
    const reach: string[] = [];
    const figure: string[] = [];
    const keys = [...document.querySelectorAll('.sg-dock[data-d="keypad"] .sg-key')];
    const field = document.querySelector(".sg-tc");
    if (keys.length !== 12 || !field) reach.push(`${keys.length} keys${field ? "" : ", no number field"}`);
    for (const el of [...keys, ...(field ? [field] : [])]) {
      const b = rect(el);
      const name = el === field ? "the number field" : `key ${el.getAttribute("aria-label") ?? el.textContent?.trim()}`;
      if (b.r - b.l < 1 || b.b - b.t < 1 || b.l < 0 || b.t < 0 || b.r > innerWidth + 0.5 || b.b > innerHeight + 0.5) reach.push(`${name} is not wholly on screen`);
      if (parts.some((f) => hit(b, f))) figure.push(`${name} under her figure`);
      if (el === field) continue;
      const top = document.elementFromPoint((b.l + b.r) / 2, (b.t + b.b) / 2);
      if (!top || !(el === top || el.contains(top))) reach.push(`${name} taken at its centre by ${top?.className || "nothing"}`);
    }
    return { reach, figure };
  }, manifest.characters.host);
}

for (const size of SIZES) {
  test(`Viva covers her eyes while the T.C. number is typed; the keypad stays clear, ${size.name} ${size.width}x${size.height}`, async ({ browser }) => {
    test.setTimeout(120_000);
    const ctx = await browser.newContext({ viewport: { width: size.width, height: size.height }, deviceScaleFactor: 2, hasTouch: true, locale: "tr-TR", serviceWorkers: "block" });
    const page = await ctx.newPage();
    await new FixtureApi({ presentation: {} }).install(page);
    const clips: string[] = [];
    page.on("request", (r) => {
      if (/\/api\/v1\/clips\/[0-9a-f]{64}\.mp3/.test(r.url())) clips.push(r.url());
    });
    await page.goto("/");
    const keypad = page.locator('.sg-dock[data-d="keypad"]');
    await expect(keypad).toBeVisible({ timeout: 60_000 });
    const viva = page.locator(".sg-viva");
    // Her intro waits for the first touch (no autoplay); it is said once, and the keys cover nothing until it is over.
    await expect(viva).toHaveAttribute("data-eyes", "open");
    await page.waitForTimeout(800);
    expect(clips, "no voice before the first touch").toEqual([]);
    // A touch on an empty part of the page (no control under it).
    await page.mouse.click(4, 4);
    await expect.poll(() => clips.length, { message: "her intro clip is asked for after the first touch" }).toBe(1);
    await expect(viva).toHaveAttribute("data-eyes", "open", { timeout: 15_000 });
    await page.waitForTimeout(1300);
    if (DIR) {
      mkdirSync(DIR, { recursive: true });
      await page.screenshot({ path: `${DIR}/${size.name}-${size.width}x${size.height}-1-open.png` });
    }
    const open = await measure(page);
    expect(open.reach, "facing").toEqual([]);
    // The figure's place is the layout's (claude/booth-fluid reworks it); recorded here, never made worse below.
    if (open.figure.length) test.info().annotations.push({ type: "layout (before the gesture)", description: open.figure.join("; ") });
    await expectNoAxeViolations(page, `T.C. number, Viva facing, ${size.name}`);

    // The first key: she turns away and covers her eyes; the key typed.
    await keypad.getByRole("button", { name: "1", exact: true }).click();
    await expect(viva).toHaveAttribute("data-eyes", /^(covering|covered)$/);
    // Keys keep coming (erase, then the digit again) while her hand comes up: she holds the gesture until a pause.
    const held = () => page.evaluate(() => {
      const v = document.querySelector<HTMLVideoElement>('.sg-viva video[data-src$="cover-eyes.mp4"]');
      return document.querySelector(".sg-viva")?.getAttribute("data-eyes") === "covered" && (!v || v.currentTime >= 1.1);
    });
    for (let i = 0; i < 12 && !(await held()); i++) {
      await page.waitForTimeout(250);
      await keypad.locator(".sg-key--quiet").click();
      await keypad.getByRole("button", { name: "1", exact: true }).click();
    }
    expect(await held(), "her hand over her eyes, held").toBe(true);
    // Another key holds the gesture (the look back waits for a pause in typing).
    await keypad.getByRole("button", { name: "0", exact: true }).click();
    await expect(viva).toHaveAttribute("data-eyes", /^(covering|covered)$/);
    const away = await measure(page);
    if (DIR) await page.screenshot({ path: `${DIR}/${size.name}-${size.width}x${size.height}-2-covered.png` });
    expect(away.reach, "covering her eyes").toEqual([]);
    expect(away.figure.filter((f) => !open.figure.includes(f)), "the gesture adds no overlap").toEqual([]);
    await expect(page.locator(".sg-tc i.is-f")).toHaveCount(2);
    // Typing goes on under the gesture; erase too.
    for (const d of "0000") await keypad.getByRole("button", { name: d, exact: true }).click();
    await keypad.locator(".sg-key--quiet").click();
    await expect(page.locator(".sg-tc i.is-f")).toHaveCount(5);
    await expectNoAxeViolations(page, `T.C. number, Viva covering her eyes, ${size.name}`);

    // A pause: she looks back.
    await expect(viva).toHaveAttribute("data-eyes", "open", { timeout: 5_000 });

    // The number complete: she looks back at once, and the go key is enabled.
    for (const d of "000146") await keypad.getByRole("button", { name: d, exact: true }).click();
    await expect(page.locator(".sg-tc i.is-f")).toHaveCount(11);
    await expect(viva).not.toHaveAttribute("data-eyes", /^(covering|covered)$/);
    await expect(keypad.locator(".sg-key--pri")).toBeEnabled();
    await ctx.close();
  });
}
