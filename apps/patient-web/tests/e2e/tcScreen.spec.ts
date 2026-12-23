import { mkdirSync } from "node:fs";
import { expect, test, type Browser, type Page } from "@playwright/test";
import { FixtureApi } from "./fixtureApi";

/**
 * The T.C. screen's layout (owner feedback on the portrait screenshot): her greeting, the 11 digit slots and
 * the keypad are one centred column of one width; the slots read 3-3-3-2 with the digits in them and the
 * next one lit; the lookup's answer stands directly under the slots; the Önvizit and Vivax marks share a
 * baseline (at the column's edges on a wide portrait screen); the keys are large enough to touch; no dead
 * bands between the parts; nothing scrolls sideways. At the six sizes of the fluid layout.
 *
 * With TC_SHOTS_DIR set, the screen (empty, typed, refused) is saved there per size (deviceScaleFactor 2).
 */
const SIZES = [
  { name: "360x640", width: 360, height: 640, key: 48 },
  { name: "768x1024", width: 768, height: 1024, key: 64 },
  { name: "960x960", width: 960, height: 960, key: 64 },
  { name: "1280x800", width: 1280, height: 800, key: 64 },
  { name: "1920x1080", width: 1920, height: 1080, key: 64 },
  { name: "1080x1920", width: 1080, height: 1920, key: 64 },
] as const;
type Size = (typeof SIZES)[number];
const SHOTS = process.env.TC_SHOTS_DIR;

async function open(browser: Browser, size: Size): Promise<Page> {
  const ctx = await browser.newContext({ viewport: { width: size.width, height: size.height }, deviceScaleFactor: SHOTS ? 2 : 1, hasTouch: true, locale: "tr-TR", serviceWorkers: "block" });
  const page = await ctx.newPage();
  await new FixtureApi({ presentation: {} }).install(page);
  await page.route("**/api/v1/booth/lookup", (r) => r.fulfill({ status: 422, contentType: "application/json", body: JSON.stringify({ error: { code: "tc_invalid", message_tr: "x", retryable: false } }) }));
  // The logo holds still here (its fill has its own spec), so every look sees the same page.
  await page.addInitScript(() => (window.__ONVIZIT_ORB__ = "still"));
  await page.goto("/");
  await expect(page.locator('.sg-dock[data-d="keypad"]')).toBeVisible({ timeout: 60_000 });
  await expect(page.getByTestId("orb-intro")).toHaveCount(0, { timeout: 30_000 });
  return page;
}

type B = { l: number; t: number; r: number; b: number };
async function measure(page: Page) {
  return page.evaluate(() => {
    const box = (s: string): B | null => {
      const e = document.querySelector(s);
      if (!e) return null;
      const r = e.getBoundingClientRect();
      return { l: r.left, t: r.top, r: r.right, b: r.bottom };
    };
    const baseline = (s: string) => {
      const el = document.querySelector(s);
      if (!el) return null;
      const z = document.createElement("i");
      z.style.cssText = "display:inline-block;width:0;height:0;vertical-align:baseline";
      el.appendChild(z);
      const y = z.getBoundingClientRect().top;
      z.remove();
      return y;
    };
    const words = (s: string): B | null => {
      const el = document.querySelector(s);
      if (!el) return null;
      const range = document.createRange();
      range.selectNodeContents(el);
      const r = range.getBoundingClientRect();
      return { l: r.left, t: r.top, r: r.right, b: r.bottom };
    };
    const cells = [...document.querySelectorAll(".sg-tc i")].map((c) => {
      const r = c.getBoundingClientRect();
      return { l: r.left, r: r.right, t: r.top, b: r.bottom, text: c.textContent ?? "", cls: c.className };
    });
    const keys = [...document.querySelectorAll<HTMLElement>('.sg-dock[data-d="keypad"] .sg-key')].map((k) => {
      const r = k.getBoundingClientRect();
      return Math.min(r.width, r.height);
    });
    const page = document.scrollingElement ?? document.documentElement;
    return {
      W: window.innerWidth,
      H: window.innerHeight,
      say: box(".sg-say"),
      line: words(".sg-say .sg-line"),
      lineAlign: getComputedStyle(document.querySelector(".sg-say .sg-line")!).textAlign,
      slots: box(".sg-tc"),
      pad: box('.sg-dock[data-d="keypad"] > .sg-in'),
      langs: box('[role="radiogroup"]'),
      note: box(".sg-tcnote"),
      card: box(".sg-tcerr"),
      viva: box(".sg-viva:not(.sg-rest)"),
      brand: box(".ob-tcbrand .ob-wm"),
      vivax: box(".sg-foot"),
      onvizitBase: baseline(".ob-tcbrand .ob-wm__rest"),
      vivaxBase: baseline(".sg-foot span"),
      cells,
      keys,
      sideways: page.scrollWidth > window.innerWidth + 1,
    };
  });
}

for (const size of SIZES) {
  test(`${size.name}: one centred column, the slots, the answer under them, the marks on one line`, async ({ browser }) => {
    test.setTimeout(120_000);
    const page = await open(browser, size);
    const shot = async (n: string) => {
      if (!SHOTS) return;
      mkdirSync(SHOTS, { recursive: true });
      await page.screenshot({ path: `${SHOTS}/${size.name}-${n}.png` });
    };
    await page.waitForTimeout(900);
    await shot("tc");
    const keypad = page.locator('.sg-dock[data-d="keypad"]');
    for (const d of "1234567") await keypad.getByRole("button", { name: d, exact: true }).click();
    await page.waitForTimeout(400);
    await shot("tc-typed");
    const m = await measure(page);

    // One column: the words' block, the slots and the keypad have one width and one centre.
    const w = (b: B) => b.r - b.l;
    const cx = (b: B) => (b.l + b.r) / 2;
    for (const [name, b] of [["the slots", m.slots!], ["the keypad", m.pad!]] as const) {
      expect(Math.abs(w(b) - w(m.say!)), `${size.name}: ${name} as wide as her words`).toBeLessThanOrEqual(1.5);
      expect(Math.abs(cx(b) - cx(m.say!)), `${size.name}: ${name} on the column's centre`).toBeLessThanOrEqual(1.5);
    }
    // The greeting is centred in it, and inside it.
    expect(m.lineAlign).toBe("center");
    expect(Math.abs(cx(m.line!) - cx(m.say!))).toBeLessThanOrEqual(2);
    expect(m.line!.l).toBeGreaterThanOrEqual(m.say!.l - 1);
    expect(m.line!.r).toBeLessThanOrEqual(m.say!.r + 1);

    // 11 slots, 3-3-3-2: a wider gap before the 4th, 7th and 10th; the digits in theirs; the next one lit.
    expect(m.cells).toHaveLength(11);
    expect(m.cells.map((c) => c.text).join("")).toBe("1234567");
    expect(m.cells.map((c) => c.cls)).toEqual(["is-f", "is-f", "is-f", "is-f", "is-f", "is-f", "is-f", "is-c", "", "", ""]);
    const gaps = m.cells.slice(1).map((c, i) => c.l - m.cells[i]!.r);
    const plain = gaps.filter((_, i) => ![2, 5, 8].includes(i));
    for (const g of [2, 5, 8]) expect(gaps[g]!, `${size.name}: the group gap after digit ${g + 1}`).toBeGreaterThan(Math.max(...plain) + 1);
    expect(Math.max(...plain) - Math.min(...plain)).toBeLessThanOrEqual(1);
    // Cells clearly larger than their digits' text, and never squashed.
    for (const c of m.cells) expect(c.b - c.t).toBeGreaterThanOrEqual(c.r - c.l);

    // Keys large enough to touch.
    expect(Math.min(...m.keys), `${size.name}: the smallest key`).toBeGreaterThanOrEqual(size.key - 0.5);

    // The marks on one line: one baseline (±1.5 px); on a wide portrait screen, at the column's edges.
    expect(Math.abs(m.onvizitBase! - m.vivaxBase!), `${size.name}: the two marks' baselines`).toBeLessThanOrEqual(1.5);
    if (size.width >= 700 && size.height >= size.width) {
      expect(Math.abs(m.brand!.l - m.say!.l), `${size.name}: Önvizit at the column's start`).toBeLessThanOrEqual(2);
      expect(Math.abs(m.vivax!.r - m.say!.r), `${size.name}: Vivax at the column's end`).toBeLessThanOrEqual(2);
    }

    // No dead bands: between the greeting, the slots and the keypad, at most a tenth of the screen.
    const band = Math.max(0.1 * m.H, 90);
    expect(m.slots!.t - m.line!.b, `${size.name}: greeting to slots`).toBeLessThanOrEqual(band);
    // #314 (all languages, the Medical Directorate's ruling): the language row stands between the slots and
    // the keypad on a pod with more than one language; it is content, not a dead band.
    const below = m.langs ?? m.pad!;
    expect(below.t - m.slots!.b, `${size.name}: slots to ${m.langs ? "the language row" : "keypad"}`).toBeLessThanOrEqual(band);
    if (m.langs) expect(m.pad!.t - m.langs.b, `${size.name}: the language row to the keypad`).toBeLessThanOrEqual(band);
    // In portrait, her figure stands right above her words.
    if (size.height >= size.width) expect(m.say!.t - m.viva!.b, `${size.name}: Viva to her words`).toBeLessThanOrEqual(band);
    expect(m.sideways).toBe(false);

    // A refused number (owner decision 162, TcNotice.tsx): the signed state card takes the keypad's place in the
    // tray, under the slots and in the column; the slots stay where they were and the row shook.
    for (const d of "8901") await keypad.getByRole("button", { name: d, exact: true }).click();
    await keypad.locator(".sg-key--pri").click();
    await expect(page.locator(".sg-tcerr")).toBeVisible({ timeout: 15_000 });
    await expect(page.locator(".sg-tc")).toHaveAttribute("data-shake", "1");
    await page.waitForTimeout(600); // the tray's morph to the card
    const e = await measure(page);
    expect(e.card!.t - e.slots!.b, `${size.name}: the card under the slots`).toBeGreaterThanOrEqual(0);
    expect(Math.abs(cx(e.card!) - cx(e.say!)), `${size.name}: the card on the column's centre`).toBeLessThanOrEqual(2);
    expect(e.card!.l).toBeGreaterThanOrEqual(0);
    expect(e.card!.r).toBeLessThanOrEqual(e.W);
    expect(e.card!.b, `${size.name}: the card on the screen`).toBeLessThanOrEqual(e.H);
    expect(Math.abs(e.slots!.t - m.slots!.t), `${size.name}: the slots stay put`).toBeLessThanOrEqual(2);
    await page.waitForTimeout(500);
    await shot("tc-refused");
    await page.context().close();
  });
}
