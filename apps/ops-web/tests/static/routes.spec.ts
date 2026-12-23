import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Browser, type Page } from "@playwright/test";
import { mkdirSync } from "node:fs";
import { join } from "node:path";
import { CHECK_VIEWPORTS } from "@/layout/breakpoints";
import { PANEL_PAGES } from "@/onprem/nav";
import { startPanelServer, totp, type PanelServer } from "./panelServer";
import { serveRouteFixtures } from "./routeFixtures";
import { CSP_PROBE } from "./staticServer";

/**
 * The route matrix (owner item 14, point 3; the whole-panel redesign, on-site spec 7983156093): every page of
 * the on-prem admin panel, and the sign-in page, at 360×640, 768×1024, 1280×800, 1920×1080 and 2560×1440. On
 * each: no page-level horizontal scroll, no two controls (links, buttons, fields) drawn over each other, every
 * control at least 24 px where it is a target, and axe (WCAG 2.2 AA) at every width. A screenshot of each page
 * at device scale 1 is kept in `ONVIZIT_ADMIN_MATRIX_SHOTS` (default test-results/route-matrix). The cloud
 * console's addresses answer a real 404 and the old addresses open where their page lives now. Accounts and
 * data are made up.
 */
const OUT = join(process.cwd(), "out");
const SETTINGS = join(process.cwd(), "tests/fixtures/onprem/settings.json");
const PREVISIT = join(process.cwd(), "tests/fixtures/onprem/previsit.json");
const SHOTS = process.env.ONVIZIT_ADMIN_MATRIX_SHOTS ?? join(process.cwd(), "test-results/route-matrix");
const PASSWORD = "deneme parolasi bir iki";
const VIEWPORTS = [...CHECK_VIEWPORTS, { width: 2560, height: 1440 }];
/** Axe runs at every width of the matrix. */
const AXE_AT = new Set(VIEWPORTS.map((v) => v.width));

let server: PanelServer;
test.beforeAll(async () => {
  server = await startPanelServer({ out: OUT, settingsFixture: SETTINGS, previsitFixture: PREVISIT });
  mkdirSync(SHOTS, { recursive: true });
});
test.afterAll(() => server.close());
test.describe.configure({ timeout: 600_000 });

type Overlap = { a: string; b: string; area: number };
type Layout = { hscroll: number; overlaps: Overlap[]; small: string[]; gap: number };

/**
 * Reads the page as drawn: the widest the document is past the window, every pair of visible controls whose
 * boxes overlap (a box is clipped by the scroll boxes around it, so rows scrolled out of a table do not count),
 * and controls drawn smaller than 24 px with no 44 px hit area around them.
 */
async function layout(page: Page): Promise<Layout> {
  return page.evaluate(() => {
    const doc = document.documentElement;
    const hscroll = Math.max(0, doc.scrollWidth - doc.clientWidth);
    const controls = [...document.querySelectorAll<HTMLElement>("a[href], button, input:not([type=hidden]), select, textarea, summary, [role=button], [role=tab], [role=link]")];
    const name = (el: HTMLElement) => {
      const label = el.getAttribute("aria-label") || el.textContent?.trim().slice(0, 40) || (el as HTMLInputElement).name || el.id || "";
      return `${el.tagName.toLowerCase()}${el.className && typeof el.className === "string" ? `.${el.className.split(/\s+/)[0]}` : ""} "${label}"`;
    };
    type Box = { l: number; t: number; r: number; b: number };
    const boxes: Array<{ el: HTMLElement; box: Box }> = [];
    for (const el of controls) {
      if (el.closest("[hidden], [inert], [aria-hidden='true']")) continue;
      // The content of a closed <details> is not drawn (its summary is).
      const closed = el.closest("details:not([open])");
      if (closed && !closed.querySelector(":scope > summary")?.contains(el)) continue;
      if (typeof el.checkVisibility === "function" && !el.checkVisibility({ opacityProperty: true, visibilityProperty: true })) continue;
      const style = getComputedStyle(el);
      if (style.visibility === "hidden" || style.display === "none" || Number(style.opacity) === 0) continue;
      const r = el.getBoundingClientRect();
      if (r.width < 2 || r.height < 2) continue;
      const box: Box = { l: r.left + scrollX, t: r.top + scrollY, r: r.right + scrollX, b: r.bottom + scrollY };
      for (let a = el.parentElement; a && a !== document.body; a = a.parentElement) {
        const s = getComputedStyle(a);
        const ar = a.getBoundingClientRect();
        if (s.overflowX !== "visible") {
          box.l = Math.max(box.l, ar.left + scrollX);
          box.r = Math.min(box.r, ar.right + scrollX);
        }
        if (s.overflowY !== "visible") {
          box.t = Math.max(box.t, ar.top + scrollY);
          box.b = Math.min(box.b, ar.bottom + scrollY);
        }
        if (s.position === "fixed") break;
      }
      if (box.r - box.l < 2 || box.b - box.t < 2) continue;
      boxes.push({ el, box });
    }
    const overlaps: Array<{ a: string; b: string; area: number }> = [];
    for (let i = 0; i < boxes.length; i++) {
      for (let j = i + 1; j < boxes.length; j++) {
        const A = boxes[i]!;
        const B = boxes[j]!;
        if (A.el.contains(B.el) || B.el.contains(A.el)) continue;
        const w = Math.min(A.box.r, B.box.r) - Math.max(A.box.l, B.box.l);
        const h = Math.min(A.box.b, B.box.b) - Math.max(A.box.t, B.box.t);
        if (w > 1 && h > 1) overlaps.push({ a: name(A.el), b: name(B.el), area: Math.round(w * h) });
      }
    }
    // A target is small when it is drawn under 24 px both ways (WCAG 2.5.8); text links inside a sentence are exempt.
    const small = boxes
      .filter(({ el }) => {
        // A check box or radio inside its label: the label is the target.
        const target = el.matches("input[type=checkbox], input[type=radio]") ? (el.closest("label") ?? el) : el;
        const r = target.getBoundingClientRect();
        if (r.width >= 24 || r.height >= 24) return false;
        return !(el.tagName === "A" && getComputedStyle(el).display === "inline");
      })
      .map(({ el }) => name(el));
    // The page column reaches the right edge of the window (no empty column left for a hidden sidebar).
    const main = document.querySelector("main");
    const gap = main ? Math.max(0, Math.round(doc.clientWidth - main.getBoundingClientRect().right)) : 0;
    return { hscroll, overlaps, small, gap };
  });
}

async function axe(page: Page) {
  const result = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]).analyze();
  return result.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`);
}

/** Waits for the page to finish loading its data: the heading is there, the network is quiet, no skeleton is left. */
async function settled(page: Page) {
  await expect(page.locator("h1").first()).toBeVisible({ timeout: 20_000 });
  await page.waitForLoadState("networkidle");
  await expect(page.locator(".ov-skeleton")).toHaveCount(0, { timeout: 15_000 });
  await page.evaluate(() => document.fonts.ready);
}

async function signIn(page: Page, username: string, secret: string) {
  await page.goto(`${server.origin}/giris/`);
  await page.getByLabel("Kullanıcı adı").fill(username);
  await page.getByLabel("Şifre", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Devam" }).click();
  await page.getByLabel("6 haneli kod").fill(totp(secret));
  // Six digits send the form by themselves (on-site spec D1): no press of "Giriş yap".
  await page.waitForURL((u) => !u.pathname.startsWith("/giris"), { timeout: 20_000 });
  await expect(page.locator("h1").first()).toBeVisible({ timeout: 20_000 });
}

const slug = (href: string) => href.replace(/^\/|\/$/g, "").replace(/\//g, "-").replace(/[#?]/g, "-") || "genel-bakis";

async function open(browser: Browser, viewport: { width: number; height: number }) {
  const context = await browser.newContext({ viewport, deviceScaleFactor: 1, locale: "tr-TR", timezoneId: "Europe/Istanbul", serviceWorkers: "block", reducedMotion: "reduce" });
  await context.addInitScript(CSP_PROBE);
  await serveRouteFixtures(context);
  return context;
}

for (const viewport of VIEWPORTS) {
  test(`every admin route at ${viewport.width}×${viewport.height}: reflows, no overlap, no sideways page scroll`, async ({ browser }) => {
    server.reset();
    // Every role, so every page of the panel opens.
    const secret = server.addAccount("yonetici-a", ["platform_operator", "content_author", "clinical_approver", "records_viewer"], { password: PASSWORD }).secret!;
    server.addAccount("denetci-a", ["auditor"]);
    server.addAccount("kayit-a", ["records_viewer"]);
    const dir = join(SHOTS, `${viewport.width}x${viewport.height}`);
    mkdirSync(dir, { recursive: true });
    const context = await open(browser, viewport);
    // One tab per page, closed after it: a long run of 2x full-page captures stays within memory.
    let page = await context.newPage();
    const fresh = async () => {
      await page.close();
      page = await context.newPage();
    };
    const problems: string[] = [];
    const check = async (route: string) => {
      const found = await layout(page);
      if (found.hscroll > 0) problems.push(`${route}: the page scrolls sideways by ${found.hscroll}px`);
      // Past the widest the content grows (1840 px) the column may stop short; below it, it may not.
      if (found.gap > 1 && viewport.width < 1840) problems.push(`${route}: ${found.gap}px left empty right of the page`);
      for (const o of found.overlaps) problems.push(`${route}: ${o.a} overlaps ${o.b} (${o.area}px²)`);
      for (const s of found.small) problems.push(`${route}: target under 24px: ${s}`);
      if (AXE_AT.has(viewport.width)) for (const v of await axe(page)) problems.push(`${route}: axe ${v}`);
      for (const v of await page.evaluate(() => (window as unknown as { __cspViolations: string[] }).__cspViolations)) problems.push(`${route}: CSP ${v}`);
      // The whole page, up to 4000 px tall (a taller capture can exhaust the browser's memory on a big
      // window); if the browser still cannot, the first 2000 px.
      const height = await page.evaluate(() => document.documentElement.scrollHeight);
      const capture = (cap: number) => page.screenshot({ path: join(dir, `${slug(route)}.png`), fullPage: true, ...(height <= cap ? {} : { clip: { x: 0, y: 0, width: viewport.width, height: cap } }) });
      await capture(4000).catch(() => page.waitForTimeout(1000).then(() => capture(2000)));
    };

    await page.goto(`${server.origin}/giris/`);
    await expect(page.getByRole("heading", { level: 1, name: "Giriş" })).toBeVisible();
    await check("/giris/");
    await signIn(page, "yonetici-a", secret);
    for (const p of PANEL_PAGES) {
      await fresh();
      await page.goto(`${server.origin}${p.href}`);
      await settled(page);
      await check(p.href);
    }
    // The long list at its longest: every department form on one page, drawn a window at a time.
    await fresh();
    await page.goto(`${server.origin}/formlar/`);
    await settled(page);
    const table = page.locator('[data-table="formlar-hizmetler"]');
    await table.getByLabel("Sayfa başına").selectOption("0");
    await expect(table.locator(".dt-count")).toHaveText("96 bölümden 1–96");
    const drawn = await table.locator("tbody tr[data-row]").count();
    if (drawn >= 96) problems.push(`/formlar/: all ${drawn} rows drawn; the long page is not windowed`);
    await check("/formlar/#tumu");
    await context.close();
    expect(problems).toEqual([]);
  });
}

test("the cloud console's addresses answer a real 404; an old address opens where its page lives now", async ({ browser }) => {
  server.reset();
  const secret = server.addAccount("yonetici-a", ["platform_operator", "content_author", "clinical_approver", "records_viewer"], { password: PASSWORD }).secret!;
  const context = await open(browser, { width: 1280, height: 800 });
  const page = await context.newPage();
  for (const dead of ["api-ayarlari", "erisim", "guvenlik", "hasta-yuku", "hatalar", "icerik", "kapasite", "medlog", "modeller", "ses"]) {
    const answer = await page.goto(`${server.origin}/${dead}/`);
    expect(answer?.status(), dead).toBe(404);
    await expect(page.getByRole("heading", { level: 1, name: "Bu sayfa yok" })).toBeVisible();
  }
  await signIn(page, "yonetici-a", secret);
  await page.goto(`${server.origin}/soru-yonetimi/?view=clips`);
  await expect(page).toHaveURL(/\/sorular\/\?sekme=medya/);
  await expect(page.getByRole("tab", { name: "Ses ve video" })).toHaveAttribute("aria-selected", "true");
  await page.goto(`${server.origin}/anahtarlar/`);
  await expect(page).toHaveURL(/\/ayarlar\/#bolum-randevu/);
  await expect(page.getByRole("heading", { level: 2, name: "Randevu servisi" })).toBeVisible();
  await context.close();
});
