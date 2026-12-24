import { expect, test, type Browser, type Page } from "@playwright/test";
import { FixtureApi, type Scenario } from "./fixtureApi";

/**
 * Kit 3f.2 (owner finding 8): in "Görüşme özeti" the summary list scrolls inside the zoomed board, smoothly and
 * with nothing jumping: a mouse wheel's notches, a trackpad's small steps, a finger dragged on the board, and the
 * ↓ button. The list stays where it was left (it is never pulled back to bring a cut line down), and the board
 * itself never moves: the page under it does not scroll or bounce. A drag does not close the board. Chromium and
 * WebKit (E2E_WEBKIT=1), at three sizes.
 */
const SIZES = [
  { name: "phone", width: 390, height: 844 },
  { name: "kiosk-portrait", width: 1080, height: 1920 },
  { name: "kiosk-landscape", width: 1920, height: 1080 },
] as const;
const CONSENTS = ["health_data_processing", "ai_processing_cross_border"];
const visit: Scenario = { resumeAt: "question_2", language: "tr", presentation: { host: { intro_lines: [] } }, collected: true, collectedSkipped: ["pain_score"] };

async function open(browser: Browser, size: { width: number; height: number }): Promise<Page> {
  // Reduced motion: the page at once (the scrolling is the matter here, not the turn).
  const ctx = await browser.newContext({ viewport: size, deviceScaleFactor: 1, hasTouch: true, locale: "tr-TR", serviceWorkers: "block", reducedMotion: "reduce" });
  const page = await ctx.newPage();
  await new FixtureApi(visit).install(page);
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), CONSENTS);
  await page.goto("/");
  await expect(page.locator(".sg-dock .sg-field, .sg-dock .sg-key").first()).toBeVisible({ timeout: 30_000 });
  await page.waitForTimeout(500);
  await page.locator(".sg-bar button").click();
  await expect(page.locator(".sg-turnpad .sg-note[data-arrived]")).toBeAttached();
  await page.waitForTimeout(400);
  // Where this short visit's notes fit the board (the portrait kiosk), larger type makes them run past it: the
  // scrolling is the same.
  const fits = await list(page).evaluate((el) => el.scrollHeight <= el.clientHeight + 40);
  if (fits)
    await page.evaluate(() => {
      const sheet = [...document.styleSheets].find((s) => {
        try {
          return !!s.cssRules;
        } catch {
          return false;
        }
      })!;
      sheet.insertRule(".sg-turnpad .sg-note .sg-it .v, .sg-turnpad .sg-note .sg-st { font-size: 64px !important; }", sheet.cssRules.length);
    });
  await expect.poll(() => list(page).evaluate((el) => el.scrollHeight - el.clientHeight)).toBeGreaterThan(150);
  return page;
}
const list = (page: Page) => page.locator(".sg-turnpad .sg-note .sg-scroll");
const top = (page: Page) => list(page).evaluate((el) => el.scrollTop);
/** Where the board is on the screen, and how far the page under it has scrolled. */
const board = (page: Page) =>
  page.evaluate(() => {
    const r = (s: string) => {
      const b = document.querySelector(s)!.getBoundingClientRect();
      return [b.x, b.y, b.width, b.height].map((v) => Math.round(v * 10) / 10);
    };
    return { cam: r(".sg-turnpad__cam"), note: r(".sg-turnpad .sg-note"), page: [window.scrollX, window.scrollY, document.scrollingElement?.scrollTop ?? 0] };
  });
/** scrollTop sampled every 40 ms for `ms`. */
const watch = (page: Page, ms: number) =>
  list(page).evaluate(
    (el, ms) =>
      new Promise<number[]>((done) => {
        const out: number[] = [];
        const id = window.setInterval(() => out.push(el.scrollTop), 40);
        window.setTimeout(() => {
          window.clearInterval(id);
          done(out);
        }, ms);
      }),
    ms,
  );
/** Never back: each sample at or past the one before (within half a pixel). */
const forward = (xs: number[]) => xs.every((x, i) => i === 0 || x >= xs[i - 1]! - 0.5);
const centre = async (page: Page, sel: string) => {
  const b = (await page.locator(sel).first().boundingBox())!;
  return { x: b.x + b.width / 2, y: b.y + b.height / 2 };
};

for (const size of SIZES) {
  test.describe(size.name, () => {
    test(`a wheel's notches scroll the list, never back, and the board stays (${size.name})`, async ({ browser }) => {
      const page = await open(browser, size);
      const before = await board(page);
      const at = await centre(page, ".sg-turnpad .sg-note .sg-scroll");
      await page.mouse.move(at.x, at.y);
      const t0 = await top(page);
      for (let i = 0; i < 2; i += 1) {
        await page.mouse.wheel(0, 100);
        await page.waitForTimeout(90);
      }
      // after the notches: where it comes to rest it stays (no pull back to a whole line)
      const after = await watch(page, 900);
      expect(after.at(-1)!, "scrolled").toBeGreaterThan(t0 + 40);
      expect(forward(after), `never back: ${after.join(",")}`).toBe(true);
      expect(Math.max(...after) - after.at(-1)!).toBeLessThanOrEqual(0.5);
      expect(await board(page)).toEqual(before);
      await expect(page.locator(".sg-turnpad")).toHaveAttribute("data-phase", "page");
      await page.context().close();
    });

    test(`a trackpad's small steps follow the fingers, anywhere on the board (${size.name})`, async ({ browser }) => {
      const page = await open(browser, size);
      const before = await board(page);
      // on the board beside the list (the page's heading): the list scrolls, not the page under the board
      const at = await centre(page, ".sg-turnpad .sg-note header");
      await page.mouse.move(at.x, at.y);
      const seen: number[] = [await top(page)];
      for (let i = 0; i < 12; i += 1) {
        await page.mouse.wheel(0, 8);
        await page.waitForTimeout(16);
        seen.push(await top(page));
      }
      const steps = seen.slice(1).map((x, i) => x - seen[i]!);
      expect(seen.at(-1)! - seen[0]!, `steps ${steps.join(",")}`).toBeGreaterThan(60);
      // smooth: no step back, none much larger than the fingers' own
      expect(Math.min(...steps)).toBeGreaterThanOrEqual(-0.5);
      expect(Math.max(...steps)).toBeLessThanOrEqual(24);
      const rest = await watch(page, 600);
      expect(forward(rest)).toBe(true);
      expect(await board(page)).toEqual(before);
      await page.context().close();
    });

    test(`a finger dragged on the board scrolls the list and does not close it (${size.name})`, async ({ browser }) => {
      const page = await open(browser, size);
      const before = await board(page);
      const at = await centre(page, ".sg-turnpad .sg-note header");
      const t0 = await top(page);
      // a drag up by 160 px on the board (touch events, then the pointer's own), outside the list itself
      await page.evaluate(
        ({ x, y }) => {
          const el = document.elementFromPoint(x, y)!;
          // (WebKit on a desktop has no Touch constructor: an event with the same touch list, read the same way)
          const native = typeof Touch === "function" && (() => {
            try {
              return !!new Touch({ identifier: 1, target: el, clientX: 0, clientY: 0 });
            } catch {
              return false;
            }
          })();
          const fire = (type: string, dy: number) => {
            const one = native ? new Touch({ identifier: 1, target: el, clientX: x, clientY: y + dy }) : ({ identifier: 1, target: el, clientX: x, clientY: y + dy } as unknown as Touch);
            const list = type === "touchend" ? [] : [one];
            if (native) return el.dispatchEvent(new TouchEvent(type, { bubbles: true, cancelable: true, touches: list, changedTouches: [one] }));
            const e = new Event(type, { bubbles: true, cancelable: true });
            Object.defineProperty(e, "touches", { value: list });
            Object.defineProperty(e, "changedTouches", { value: [one] });
            return el.dispatchEvent(e);
          };
          const pointer = (type: string, dy: number) => el.dispatchEvent(new PointerEvent(type, { bubbles: true, pointerType: "touch", clientX: x, clientY: y + dy }));
          pointer("pointerdown", 0);
          fire("touchstart", 0);
          for (let dy = -10; dy >= -160; dy -= 10) fire("touchmove", dy);
          fire("touchend", -160);
          pointer("pointerup", -160);
        },
        { x: at.x, y: at.y },
      );
      await page.waitForTimeout(300);
      expect(await top(page)).toBeGreaterThan(t0 + 120);
      await expect(page.locator(".sg-turnpad")).toHaveAttribute("data-phase", "page");
      expect(await board(page)).toEqual(before);
      await page.context().close();
    });

    test(`the ↓ button glides to the next line, and the list stays there (${size.name})`, async ({ browser }) => {
      const page = await open(browser, size);
      const before = await board(page);
      const more = page.locator(".sg-turnpad .sg-note .sg-more[data-on]");
      await expect(more).toBeVisible();
      const t0 = await top(page);
      const run = watch(page, 1200);
      await more.click();
      const seen = await run;
      expect(seen.at(-1)!).toBeGreaterThan(t0 + 20);
      // a glide (several steps on the way), never a jump or a step back
      expect(new Set(seen.map((x) => Math.round(x))).size, `steps ${seen.join(",")}`).toBeGreaterThan(3);
      expect(forward(seen)).toBe(true);
      expect(await board(page)).toEqual(before);
      await page.context().close();
    });
  });
}
