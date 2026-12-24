import { mkdirSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { expect, test, type Browser, type Page, type Route } from "@playwright/test";
import { tr } from "../../src/i18n/tr";
import { FixtureApi } from "./fixtureApi";

/**
 * Kit hotfix 3b (the hospital's report: at 960 × 960 the keypad ran off the right edge, lay over the host and
 * under her greeting): the first screens fit every screen the booth may be shown on. On the T.C. number (empty,
 * typed and every refusal of the lookup and the session start), the appointments, the verification (and its
 * "already filled" and refused states) and the consent, at the portrait kiosk, the landscape kiosk, a laptop,
 * a square window, a portrait tablet and a phone:
 *  - every key and button can be brought wholly onto the screen (the page scrolls rather than clipping it);
 *  - no key or button lies over the prompt (her words, the T.C. dashes, the lookup's answer, the
 *    appointment, a screen's title and lead) or over the host's figure (head and torso, from the clip manifest);
 *  - no text runs off the screen and nothing needs a sideways scroll;
 *  - the 12 keys of the keypad are touch targets of 64 px or more (48 px on a 360 × 640 phone).
 *
 * With ONB_SHOTS_DIR set, the T.C. screen is saved there per size (deviceScaleFactor 1).
 */
const manifest = JSON.parse(readFileSync(fileURLToPath(new URL("../../public/stage/clips/manifest.json", import.meta.url)), "utf8")) as {
  characters: Record<"host", { head: number; chin: number; half: number; body: number }>;
};
const SIZES = [
  { name: "1080x1920", width: 1080, height: 1920, key: 64 },
  { name: "1920x1080", width: 1920, height: 1080, key: 64 },
  { name: "1280x800", width: 1280, height: 800, key: 64 },
  { name: "960x960", width: 960, height: 960, key: 64 },
  { name: "768x1024", width: 768, height: 1024, key: 64 },
  { name: "360x640", width: 360, height: 640, key: 48 },
] as const;
type Size = (typeof SIZES)[number];
const SHOTS = process.env.ONB_SHOTS_DIR;

const appt = (choice_id: string, department: string, time: string) => ({ choice_id, display_name: "Deneme Hasta", sex: "F", age_years: 47, department, doctor: "Dr. Deneme Hekim", date: "2026-12-19", time, existing: null });
const ONE = { lookup_id: "0193d2c4-7a10-7c3e-9b1a-5f2e8c4d6a0c", expires_at: "2026-12-19T09:40:00+03:00", appointments: [appt("c1", "Kardiyoloji", "10:30")] };
const TWO = { ...ONE, appointments: [appt("c1", "Kardiyoloji", "10:30"), appt("c2", "Göz Hastalıkları", "14:00")] };
const err = (status: number, code: string) => (r: Route) => r.fulfill({ status, contentType: "application/json", body: JSON.stringify({ error: { code, message_tr: "x", retryable: false } }) });
const found = (body: unknown) => (r: Route) => r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(body) });
const LOOKUP_REFUSALS: [string, (r: Route) => unknown][] = [
  ["tc_invalid", err(422, "tc_invalid")],
  ["lookup_no_result", err(404, "lookup_no_result")],
  ["lookup_rate_limited", err(429, "lookup_rate_limited")],
  ["network", (r) => r.abort("connectionrefused")],
];
/** Owner decision 168: these show the calm screen. */
// Kit 3f.2: previsit_busy (open on another booth) offers to go on here, never the calm screen.
const HALTS = new Set(["lookup_rate_limited", "network", "department_unavailable", "internal_error"]);
const START_REFUSALS: [string, number][] = [
  ["lookup_expired", 410],
  ["choice_unknown", 422],
  ["department_unavailable", 422],
  ["previsit_busy", 409],
  ["internal_error", 500],
  ["previsit_exists", 409],
  ["previsit_done", 409],
];

/** What is wrong with the screen as it stands; empty when it fits. */
async function faults(page: Page, minKey: number): Promise<string[]> {
  return page.evaluate(
    ({ host, minKey }) => {
      type B = { l: number; t: number; r: number; b: number };
      const W = window.innerWidth;
      const H = window.innerHeight;
      const out: string[] = [];
      const shown = (el: Element) => {
        if (el.closest("[inert], .is-gone")) return false;
        for (let n: Element | null = el; n; n = n.parentElement) {
          const cs = getComputedStyle(n);
          if (cs.display === "none" || cs.visibility === "hidden" || Number(cs.opacity) < 0.05) return false;
        }
        const r = el.getBoundingClientRect();
        return r.width > 1 && r.height > 1;
      };
      const box = (r: DOMRect | B): B => ("left" in r ? { l: r.left, t: r.top, r: r.right, b: r.bottom } : r);
      const hit = (a: B, b: B) => a.l < b.r - 1 && a.r > b.l + 1 && a.t < b.b - 1 && a.b > b.t + 1;
      const fmt = (b: B) => [b.l, b.t, b.r, b.b].map(Math.round).join(",");
      const name = (el: Element) => {
        const n = (el.getAttribute("aria-label") ?? el.textContent ?? "").trim().replace(/\s+/g, " ").slice(0, 24);
        return `${el.tagName.toLowerCase()}${el.classList.length ? `.${[...el.classList].slice(0, 2).join(".")}` : ""}${n ? ` "${n}"` : ""}`;
      };
      // Text is as wide as its words (a range) and as tall as its lines.
      const words = (el: Element): B => {
        const range = document.createRange();
        range.selectNodeContents(el);
        const r = range.getBoundingClientRect();
        const e = el.getBoundingClientRect();
        return { l: Math.max(r.left, e.left), t: e.top, r: Math.min(r.right, e.right), b: e.bottom };
      };
      const prompts = () =>
        [...document.querySelectorAll(".sg-say .sg-line, .sg-tc, .sg-tcnote, .sg-appt > p, .pw-title, .pw-head .pw-lead, .pw-terms__title")]
          .filter(shown)
          .map((el) => ({ name: name(el), box: el.matches(".sg-tc") ? box(el.getBoundingClientRect()) : words(el) }));
      const figure = (): { part: string; box: B }[] => {
        const el = document.querySelector(".sg-viva:not(.sg-rest)");
        if (!el || !shown(el)) return [];
        const r = el.getBoundingClientRect();
        const s = r.width;
        const cx = r.left + s / 2;
        return [
          { part: "head", box: { l: cx - host.half * s, r: cx + host.half * s, t: r.top + host.head * s, b: r.top + host.chin * s } },
          { part: "torso", box: { l: cx - host.body * s, r: cx + host.body * s, t: r.top + host.chin * s, b: r.top + 0.94 * s } },
        ];
      };
      const sticky = (el: Element) => !!el.closest(".pw-actionbar");
      const controls = [...document.querySelectorAll<HTMLElement>("button, [role='button'], [role='radio'], input:not([type='hidden']), select, a[href]")].filter(shown);
      for (const el of controls) {
        // Brought onto the screen as the patient would (by scrolling); a clipped page cannot.
        el.scrollIntoView({ block: "center", inline: "nearest" });
        const c = box(el.getBoundingClientRect());
        if (c.l < -1 || c.t < -1 || c.r > W + 1 || c.b > H + 1) out.push(`${name(el)} [${fmt(c)}] is off the screen (${W}x${H})`);
        for (const p of prompts()) if (!sticky(el) && hit(c, p.box)) out.push(`${name(el)} [${fmt(c)}] over the prompt ${p.name} [${fmt(p.box)}]`);
        for (const f of figure()) if (hit(c, f.box)) out.push(`${name(el)} [${fmt(c)}] over the host's ${f.part} [${fmt(f.box)}]`);
        if (el.closest('.sg-dock[data-d="keypad"]') && Math.min(c.r - c.l, c.b - c.t) < minKey - 0.5) out.push(`${name(el)} is ${Math.round(c.r - c.l)}x${Math.round(c.b - c.t)} (under ${minKey} px)`);
      }
      // Nothing is cut at a side: no text runs off the screen, nothing needs a sideways scroll.
      for (const p of prompts()) if (p.box.l < -1 || p.box.r > W + 1) out.push(`the prompt ${p.name} [${fmt(p.box)}] runs off the screen sideways`);
      for (const el of document.querySelectorAll("html, body, .stg, .stg *")) {
        const ox = getComputedStyle(el).overflowX;
        if ((ox === "auto" || ox === "scroll" || el === document.documentElement) && el.scrollWidth > el.clientWidth + 1) out.push(`${name(el)} scrolls sideways (${el.scrollWidth} > ${el.clientWidth})`);
      }
      // The keypad's keys: all 12.
      const keys = document.querySelectorAll('.sg-dock[data-d="keypad"] .sg-key').length;
      if (document.querySelector('.sg-dock[data-d="keypad"]') && keys !== 12) out.push(`the keypad has ${keys} keys`);
      window.scrollTo(0, 0);
      for (const el of document.querySelectorAll(".stg, .stg *")) {
        if (el.scrollTop) el.scrollTop = 0;
        if (el.scrollLeft) el.scrollLeft = 0;
      }
      return [...new Set(out)];
    },
    { host: manifest.characters.host, minKey },
  );
}

async function check(page: Page, size: Size, screen: string): Promise<void> {
  // The entrances, the tray's morph and her glide settle; a line may change while we look: look again.
  await page.waitForTimeout(900);
  let found = await faults(page, size.key);
  for (let i = 0; i < 2 && found.length; i += 1) {
    await page.waitForTimeout(700);
    found = await faults(page, size.key);
  }
  expect.soft(found, `${size.name} ${screen}`).toEqual([]);
}

async function context(browser: Browser, size: Size) {
  return browser.newContext({ viewport: { width: size.width, height: size.height }, deviceScaleFactor: 1, hasTouch: true, locale: "tr-TR", timezoneId: "Europe/Istanbul", serviceWorkers: "block" });
}

async function openTc(page: Page, lookup: (r: Route) => unknown, start?: (r: Route) => unknown) {
  await new FixtureApi({ presentation: {} }).install(page);
  await page.route("**/api/v1/booth/lookup", (r) => lookup(r));
  if (start) await page.route("**/api/v1/booth/sessions", (r) => start(r));
  await page.goto("/");
  await expect(page.locator('.sg-dock[data-d="keypad"]')).toBeVisible({ timeout: 60_000 });
}

async function type(page: Page, digits: string) {
  const pad = page.locator('.sg-dock[data-d="keypad"]');
  for (const d of digits) await pad.getByRole("button", { name: d, exact: true }).click();
}

for (const size of SIZES) {
  test.describe(`onboarding fits ${size.name}`, () => {
    test.describe.configure({ timeout: 300_000 });

    test("T.C. number: empty, typed and the lookup's refusals", async ({ browser }) => {
      const page = await (await context(browser, size)).newPage();
      await openTc(page, found(TWO));
      await check(page, size, "tc");
      if (SHOTS) {
        mkdirSync(SHOTS, { recursive: true });
        await page.waitForTimeout(400);
        await page.screenshot({ path: `${SHOTS}/tc-${size.name}.png`, animations: "disabled" });
      }
      await type(page, "1000000014");
      await check(page, size, "tc-typed");
      for (const [code, route] of LOOKUP_REFUSALS) {
        await page.unroute("**/api/v1/booth/lookup");
        await page.route("**/api/v1/booth/lookup", (r) => route(r));
        await page.reload();
        await expect(page.locator('.sg-dock[data-d="keypad"]')).toBeVisible({ timeout: 60_000 });
        await type(page, "10000000146");
        await page.locator('.sg-dock[data-d="keypad"] .sg-key--pri').click();
        // Owner decision 168: a failure the patient cannot fix is the calm screen, the rest a signed line.
        if (HALTS.has(code)) await expect(page.locator(".sg-halt")).toBeVisible({ timeout: 30_000 });
        else await expect(page.locator(".sg-tcnote[role='alert']")).toBeVisible({ timeout: 30_000 });
        await check(page, size, `tc-${code}`);
      }
      await page.context().close();
    });

    test("appointments and verification", async ({ browser }) => {
      const page = await (await context(browser, size)).newPage();
      await openTc(page, found(TWO));
      await type(page, "10000000146");
      await page.locator('.sg-dock[data-d="keypad"] .sg-key--pri').click();
      await expect(page.locator(".sg-pick [role='radio']").first()).toBeVisible({ timeout: 30_000 });
      await page.locator(".sg-pick [role='radio']").nth(1).click();
      await check(page, size, "appointments");
      await page.locator(".sg-dock .sg-key--pri").click();
      await expect(page.locator(".sg-alt")).toBeVisible({ timeout: 30_000 });
      await check(page, size, "verify");
      await page.context().close();
    });

    test("the session start's refusals", async ({ browser }) => {
      const page = await (await context(browser, size)).newPage();
      for (const [code, status] of START_REFUSALS) {
        await page.unrouteAll({ behavior: "ignoreErrors" });
        await openTc(page, found(ONE), err(status, code));
        await type(page, "10000000146");
        await page.locator('.sg-dock[data-d="keypad"] .sg-key--pri').click();
        await expect(page.locator(".sg-alt")).toBeVisible({ timeout: 30_000 });
        await page.locator(".sg-dock .sg-key--pri").click();
        // One pre-visit per appointment: a completed one says so (decision 168); a reopened one asks first.
        if (code === "previsit_done") await expect(page.locator(".sg-say .sg-line")).toHaveText(tr.boothErrors.completed, { timeout: 30_000 });
        else if (code === "previsit_exists") await expect(page.locator(".sg-say .sg-line")).toHaveText(tr.stage.onboarding.exists, { timeout: 30_000 });
        else if (code === "previsit_busy") await expect(page.getByTestId("sg-resume-here")).toBeVisible({ timeout: 30_000 });
        else if (HALTS.has(code)) await expect(page.locator(".sg-halt")).toBeVisible({ timeout: 30_000 });
        else await expect(page.locator(".sg-tcnote[role='alert']")).toBeVisible({ timeout: 30_000 });
        await check(page, size, `start-${code}`);
      }
      await page.context().close();
    });

    test("consent", async ({ browser }) => {
      const page = await (await context(browser, size)).newPage();
      await new FixtureApi({ resumeAt: "consent", presentation: {} }).install(page);
      await page.goto("/");
      await expect(page.getByRole("heading", { name: "Bilgilendirme ve onay" })).toBeVisible({ timeout: 60_000 });
      await check(page, size, "consent");
      await page.context().close();
    });
  });
}
