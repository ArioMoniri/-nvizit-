import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page, type Route } from "@playwright/test";
import { tr } from "../../src/i18n/tr";
import { FixtureApi } from "./fixtureApi";

/**
 * Hotfix: every T.C. lookup and session-start refusal is seen. The line used `.sg-note`, her notepad page's
 * class (scene.css), and was drawn 0 px wide and transparent. Each existing (signed) text must now have a
 * real box, lie on screen, be the topmost thing at its centre (nothing over it) and read at 4.5:1 or more.
 */
const o = tr.stage.onboarding;
const SIZES = [
  { name: "phone", width: 360, height: 640 },
  { name: "tablet", width: 768, height: 1024 },
  { name: "kiosk", width: 1280, height: 800 },
] as const;
const ONE = { lookup_id: "0193d2c4-7a10-7c3e-9b1a-5f2e8c4d6a0c", expires_at: "2026-12-19T09:40:00+03:00", appointments: [{ choice_id: "c1", display_name: "Deneme Hasta", sex: "F", age_years: 47, department: "Kardiyoloji", doctor: "Dr. Deneme Hekim", date: "2026-12-19", time: "10:30", existing: null }] };
const err = (status: number, code: string) => (r: Route) => r.fulfill({ status, contentType: "application/json", body: JSON.stringify({ error: { code, message_tr: "x", retryable: false } }) });
const ok = (r: Route) => r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(ONE) });

const LOOKUP: [string, (r: Route) => unknown, string][] = [
  ["tc_invalid", err(422, "tc_invalid"), o.invalid],
  ["lookup_no_result", err(404, "lookup_no_result"), o.notFound],
];
const START: [string, number, string][] = [
  ["lookup_expired", 410, o.expired],
  ["choice_unknown", 422, o.gone],
];
/** Owner decision 168: what the patient cannot fix is one calm screen with the admin panel's code. */
const withRef = (status: number, code: string) => (r: Route) => r.fulfill({ status, contentType: "application/json", body: JSON.stringify({ error: { code, message_tr: "x", retryable: false, reference: "B-7K3Q" } }) });
const LOOKUP_HALT: [string, (r: Route) => unknown, string][] = [
  ["lookup_rate_limited", withRef(429, "lookup_rate_limited"), "B-7K3Q"],
  ["network", (r) => r.abort("connectionrefused"), "B-AB12"],
];
const START_HALT: [string, number][] = [
  ["department_unavailable", 422],
  ["previsit_busy", 409],
  ["internal_error", 500],
];
const RAW = /tc_invalid|lookup_|rate_limited|previsit|department_unavailable|http_\d|internal_error|\b(401|403|404|409|410|422|429|500)\b/;

async function expectHalt(page: Page, reference: string) {
  const h = tr.boothErrors.halt;
  await expect(page.locator(".sg-say .sg-line")).toHaveText(h.title, { timeout: 30_000 });
  await expect(page.locator(".sg-halt__body")).toHaveText(h.body);
  await expect(page.locator(".sg-halt__code")).toHaveText(h.code(reference), { timeout: 15_000 });
  const home = page.locator('.sg-dock[data-d="halt"] .sg-key--pri');
  await expect(home).toHaveText(h.home);
  expect((await home.boundingBox())!.height).toBeGreaterThanOrEqual(56);
  expect(await page.locator(".sg-dock button").count()).toBe(1);
  const text = await page.locator("body").innerText();
  expect(text).not.toMatch(RAW);
  expect(text).not.toMatch(/deneme|saniye|görevli çağır/i);
  await page.waitForTimeout(700);
  const axe = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]).analyze();
  expect(axe.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`)).toEqual([]);
  await home.click();
  await expect(page.locator('.sg-dock[data-d="keypad"]')).toBeVisible();
}

async function open(page: Page, lookup: (r: Route) => unknown, start?: (r: Route) => unknown) {
  await new FixtureApi({ presentation: {} }).install(page);
  await page.route("**/api/v1/booth/errors", (r) => r.fulfill({ status: 201, contentType: "application/json", body: JSON.stringify({ reference: "B-AB12" }) }));
  await page.route("**/api/v1/booth/lookup", (r) => lookup(r));
  if (start) await page.route("**/api/v1/booth/sessions", (r) => start(r));
  await page.goto("/");
  const pad = page.locator('.sg-dock[data-d="keypad"]');
  await expect(pad).toBeVisible({ timeout: 60_000 });
  for (const d of "10000000146") await pad.getByRole("button", { name: d, exact: true }).click();
  await pad.locator(".sg-key--pri").click();
}

/** On screen, a real box, nothing over its centre, opaque, and 4.5:1 against what is behind it. */
async function expectSeen(page: Page, text: string) {
  const alert = page.getByRole("alert").filter({ hasText: text });
  await expect(alert).toBeVisible({ timeout: 30_000 });
  await page.waitForTimeout(700); // the tray's morph and the entrance settle
  const r = await alert.evaluate((el) => {
    const b = el.getBoundingClientRect();
    const top = document.elementFromPoint(b.left + b.width / 2, b.top + b.height / 2);
    const rgb = (c: string) => (c.match(/[\d.]+/g) ?? []).map(Number);
    const lum = ([r, g, bl]: number[]) => {
      const f = (v: number) => ((v /= 255) <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4);
      return 0.2126 * f(r!) + 0.7152 * f(g!) + 0.0722 * f(bl!);
    };
    let bg = "rgb(245, 245, 243)";
    for (let n: Element | null = el; n; n = n.parentElement) {
      const c = rgb(getComputedStyle(n).backgroundColor);
      if (c.length >= 3 && (c[3] ?? 1) > 0.5) {
        bg = getComputedStyle(n).backgroundColor;
        break;
      }
    }
    let opacity = 1;
    for (let n: Element | null = el; n; n = n.parentElement) opacity *= Number(getComputedStyle(n).opacity);
    const [l1, l2] = [lum(rgb(getComputedStyle(el).color)), lum(rgb(bg))].sort((a, b) => b - a);
    return { w: b.width, h: b.height, l: b.left, t: b.top, r: b.right, bt: b.bottom, vw: innerWidth, vh: innerHeight, onTop: !!top && el.contains(top), opacity, contrast: (l1! + 0.05) / (l2! + 0.05), size: parseFloat(getComputedStyle(el).fontSize) };
  });
  expect(r.w, "width").toBeGreaterThan(120);
  expect(r.h, "height").toBeGreaterThan(16);
  expect(r.l >= 0 && r.t >= 0 && r.r <= r.vw + 0.5 && r.bt <= r.vh + 0.5, `on screen ${JSON.stringify(r)}`).toBe(true);
  expect(r.onTop, "nothing lies over it").toBe(true);
  expect(r.opacity).toBeGreaterThan(0.99);
  expect(r.contrast).toBeGreaterThanOrEqual(4.5);
  expect(r.size).toBeGreaterThanOrEqual(18);
}

for (const size of SIZES) {
  test.describe(`T.C. refusals are seen, ${size.name}`, () => {
    test.use({ viewport: { width: size.width, height: size.height }, deviceScaleFactor: 2, hasTouch: true });
    test.describe.configure({ timeout: 300_000 });

    test("the lookup's refusals", async ({ page }) => {
      for (const [, route, text] of LOOKUP) {
        await open(page, route);
        await expectSeen(page, text);
      }
    });

    test("the session start's refusals", async ({ page }) => {
      for (const [code, status, text] of START) {
        await open(page, ok, err(status, code));
        await page.locator(".sg-dock .sg-key--pri").click();
        await expectSeen(page, text);
      }
    });

    test("the calm screen (decision 168): lookup and start failures the patient cannot fix", async ({ page }) => {
      for (const [, route, ref] of LOOKUP_HALT) {
        await open(page, route);
        await expectHalt(page, ref);
      }
      for (const [code, status] of START_HALT) {
        await open(page, ok, withRef(status, code));
        await page.locator(".sg-dock .sg-key--pri").click();
        await expectHalt(page, "B-7K3Q");
      }
    });
  });
}
