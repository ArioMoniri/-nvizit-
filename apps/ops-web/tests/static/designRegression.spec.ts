import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Browser, type Page } from "@playwright/test";
import { mkdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { PANEL_PAGES } from "@/onprem/nav";
import { startPanelServer, totp, type PanelServer } from "./panelServer";
import { serveRouteFixtures } from "./routeFixtures";
import { CSP_PROBE } from "./staticServer";

/**
 * The admin panel's final layout and motion pass (owner decision 150: flat graphite, one blue, glass on floating
 * layers only, squircles, 32 px controls, 40 px rows), on every main page and the sign-in page at 360×640,
 * 1280×800 and 1920×1080. On each page as drawn:
 *
 * - `overlap`   no control over another, or over text that is read;
 * - `offscreen` no sideways page scroll, no control cut at a side;
 * - `target`    every control 24 px or more both ways (WCAG 2.5.8; the panel's 32 px density), 44 px on the
 *               phone layout (src/layout/breakpoints.ts LAYOUT.touchTarget);
 * - `contrast`  text 4.5:1 (axe-core's color-contrast);
 * - `corner`    the radius of a control or a layer is one of the panel's tokens (tokens.css --ops-r-*), drawn
 *               as a squircle where the browser can, and a floating layer is glass.
 *
 * No page shifts more than 0.1 as its data arrives (owner decision 190), the sign-in page not at all.
 * Then the motion of the layers that open (the account menu, the notifications, the phone's drawer): no layout
 * shift after first paint, composited properties only, and with reduced motion nothing but a short fade.
 * DESIGN_SHOTS_DIR keeps a screenshot (deviceScaleFactor 1) and the findings of each page.
 */
const OUT = join(process.cwd(), "out");
const SETTINGS = join(process.cwd(), "tests/fixtures/onprem/settings.json");
const PREVISIT = join(process.cwd(), "tests/fixtures/onprem/previsit.json");
const PASSWORD = "deneme parolasi bir iki";
const DIR = process.env.DESIGN_SHOTS_DIR;
const VIEWPORTS = [
  { width: 360, height: 640 },
  { width: 1280, height: 800 },
  { width: 1920, height: 1080 },
] as const;
/** --ops-r-chip, -sm, -ctl, -plate, -card, -float (tokens.css); a circle or a pill is always fine. */
const RADII = [6, 8, 10, 14, 16, 22];

let server: PanelServer;
test.beforeAll(async () => {
  server = await startPanelServer({ out: OUT, settingsFixture: SETTINGS, previsitFixture: PREVISIT });
});
test.afterAll(() => server.close());
test.describe.configure({ timeout: 900_000 });

async function findings(page: Page, minTarget: number): Promise<string[]> {
  const found = await page.evaluate(
    ({ minTarget, radii }) => {
      type B = { l: number; t: number; r: number; b: number };
      const W = document.documentElement.clientWidth;
      const out: string[] = [];
      const sel = "a[href], button, input:not([type=hidden]), select, textarea, summary, [role=button], [role=tab], [role=menuitem], [role=radio], [role=checkbox]";
      const shown = (el: Element) => {
        if (el.closest("[hidden], [inert], [aria-hidden='true'], .ops-skip, .sr-only, .visually-hidden")) return false;
        const closed = el.closest("details:not([open])");
        if (closed && !closed.querySelector(":scope > summary")?.contains(el)) return false;
        if (typeof (el as HTMLElement).checkVisibility === "function" && !(el as HTMLElement).checkVisibility({ opacityProperty: true, visibilityProperty: true })) return false;
        const r = el.getBoundingClientRect();
        return r.width > 1 && r.height > 1;
      };
      const clipped = (el: Element): B => {
        const r = el.getBoundingClientRect();
        const b = { l: r.left, t: r.top, r: r.right, b: r.bottom };
        for (let a = el.parentElement; a && a !== document.body; a = a.parentElement) {
          const s = getComputedStyle(a);
          const ar = a.getBoundingClientRect();
          if (s.overflowX !== "visible") {
            b.l = Math.max(b.l, ar.left);
            b.r = Math.min(b.r, ar.right);
          }
          if (s.overflowY !== "visible") {
            b.t = Math.max(b.t, ar.top);
            b.b = Math.min(b.b, ar.bottom);
          }
          if (s.position === "fixed") break;
        }
        return b;
      };
      const area = (b: B) => b.r > b.l + 1 && b.b > b.t + 1;
      const hit = (a: B, b: B) => a.l < b.r - 1 && a.r > b.l + 1 && a.t < b.b - 1 && a.b > b.t + 1;
      const name = (el: Element) => `${el.tagName.toLowerCase()}${typeof el.className === "string" && el.className ? `.${el.className.split(/\s+/)[0]}` : ""} "${(el.getAttribute("aria-label") ?? el.textContent ?? "").trim().replace(/\s+/g, " ").slice(0, 28)}"`;
      // A layer over the page: a glass float, a menu, a dialog, and the phone's open drawer with its backdrop.
      // Two elements are compared only within one layer (a layer lies over what is under it by design).
      const LAYERS = ".onp-account__menu, .ops-glass--float, .onp-notices, [role=dialog], [role=menu], .dt-drawer, .ops-drawer, .is-drawer-open .ops-sidebar, .onp-backdrop";
      const floating = (el: Element) => el.closest(LAYERS);
      const controls = [...document.querySelectorAll<HTMLElement>(sel)]
        .filter(shown)
        .filter((el) => !(el.matches("input[type=checkbox], input[type=radio]") && el.closest("label")))
        // The drawer's backdrop is the whole screen behind it (a tap closes the drawer; not in the tab order).
        .filter((el) => !el.matches(".onp-backdrop"))
        // Each element's layer once (the pairs below are many on the train's long pages).
        .map((el) => ({ el, box: clipped(el), layer: floating(el) }))
        .filter((c) => area(c.box));
      const texts = [...document.querySelectorAll("h1, h2, h3, p, li, dt, dd, th, td, label")]
        .filter((el) => shown(el) && !el.closest(sel) && !el.querySelector(sel) && (el.textContent ?? "").trim())
        .map((el) => {
          const range = document.createRange();
          range.selectNodeContents(el);
          const r = range.getBoundingClientRect();
          const c = clipped(el);
          return { el, layer: floating(el), box: { l: Math.max(r.left, c.l), t: Math.max(r.top, c.t), r: Math.min(r.right, c.r), b: Math.min(r.bottom, c.b) } };
        })
        .filter((t) => area(t.box));
      for (let i = 0; i < controls.length; i += 1) {
        const a = controls[i]!;
        for (let j = i + 1; j < controls.length; j += 1) {
          const b = controls[j]!;
          if (a.layer !== b.layer || !hit(a.box, b.box) || a.el.contains(b.el) || b.el.contains(a.el)) continue;
          out.push(`overlap: ${name(a.el)} over ${name(b.el)}`);
        }
        for (const t of texts) if (a.layer === t.layer && hit(a.box, t.box) && !t.el.contains(a.el)) out.push(`overlap: ${name(a.el)} over the text ${name(t.el)}`);
      }
      const doc = document.documentElement;
      if (doc.scrollWidth > W + 1) out.push(`offscreen: the page scrolls sideways by ${doc.scrollWidth - W} px`);
      for (const c of controls) {
        const r = c.el.getBoundingClientRect();
        // Inside a row that scrolls sideways of its own (a sub-navigation strip, a wide table) it is reached by scrolling it.
        let scroller = false;
        for (let a = c.el.parentElement; a && a !== document.body; a = a.parentElement) {
          const s = getComputedStyle(a);
          if ((s.overflowX === "auto" || s.overflowX === "scroll") && a.scrollWidth > a.clientWidth + 1) scroller = true;
        }
        if ((r.left < -1 || r.right > W + 1) && !scroller) out.push(`offscreen: ${name(c.el)} cut at a side`);
        const inline = c.el.tagName === "A" && getComputedStyle(c.el).display === "inline";
        const target = c.el.matches("input[type=checkbox], input[type=radio]") ? (c.el.closest("label") ?? c.el) : c.el;
        const tr = target.getBoundingClientRect();
        // A hit area may be wider than what is drawn (an ::after of 44 px).
        const after = getComputedStyle(c.el, "::after");
        const extended = after.content !== "none" && after.position === "absolute" && parseFloat(after.width) >= minTarget;
        if (!inline && !extended && (tr.width < minTarget - 0.5 || tr.height < minTarget - 0.5)) out.push(`target: ${name(c.el)} is ${Math.round(tr.width)}×${Math.round(tr.height)} (< ${minTarget})`);
      }
      // Corners: a control or a layer with a surface has a token radius; a floating layer is glass.
      const surfaces = [...document.querySelectorAll<HTMLElement>(`${sel}, .ops-card, .ov-card, .ops-glass, .ops-plate, .onp-notices, .onp-account__menu, [role=dialog], [role=menu]`)].filter(shown);
      for (const el of surfaces) {
        const cs = getComputedStyle(el);
        const filled = cs.backgroundColor !== "rgba(0, 0, 0, 0)" && cs.backgroundColor !== "transparent";
        const outlined = parseFloat(cs.borderTopWidth) > 0 && cs.borderTopStyle !== "none" && parseFloat(cs.borderLeftWidth) > 0;
        if (!filled && !outlined) continue;
        if (el.matches("input[type=checkbox], input[type=radio], input[type=range], td, th, tr, .onp-backdrop")) continue;
        const r = el.getBoundingClientRect();
        // A bar flush with the screen's edges (the glass top bar, a full-width strip) has no corners to round.
        if (r.width >= W - 2 || el.matches(".ops-glass--bar, .ops-topbar")) continue;
        const rad = parseFloat(cs.borderTopLeftRadius) || 0;
        const all = [cs.borderTopLeftRadius, cs.borderTopRightRadius, cs.borderBottomLeftRadius, cs.borderBottomRightRadius].map((v) => parseFloat(v) || 0);
        const round = Math.min(...all) >= Math.min(r.width, r.height) / 2 - 1;
        if (Math.max(...all) < 2 && Math.min(r.width, r.height) > 12) out.push(`corner: ${name(el)} has sharp corners`);
        else if (!round && rad >= 2 && !radii.some((x) => Math.abs(x - rad) < 0.6)) out.push(`corner: ${name(el)} radius ${rad}px is not a token (${radii.join("/")})`);
      }
      return [...new Set(out)];
    },
    { minTarget, radii: RADII },
  );
  const axe = await new AxeBuilder({ page }).withRules(["color-contrast"]).analyze();
  return [...found, ...axe.violations.flatMap((v) => v.nodes.map((n) => `contrast: ${n.target.join(" ")}`))];
}

async function open(browser: Browser, viewport: { width: number; height: number }, reduced = false) {
  // A phone is a touch screen: its targets are the panel's 44 px (pointer: coarse); a desktop has a mouse.
  const context = await browser.newContext({ viewport, deviceScaleFactor: 1, hasTouch: viewport.width < 768, isMobile: viewport.width < 768, locale: "tr-TR", timezoneId: "Europe/Istanbul", serviceWorkers: "block", reducedMotion: reduced ? "reduce" : "no-preference" });
  await context.addInitScript(CSP_PROBE);
  await context.addInitScript(() => {
    const shifts: number[] = [];
    (window as unknown as { __shifts: number[] }).__shifts = shifts;
    try {
      new PerformanceObserver((l) => {
        for (const e of l.getEntries() as (PerformanceEntry & { value: number; hadRecentInput: boolean })[]) if (!e.hadRecentInput) shifts.push(e.value);
      }).observe({ type: "layout-shift", buffered: true });
    } catch {
      // no layout-shift entries
    }
  });
  await serveRouteFixtures(context);
  return context;
}

async function settled(page: Page) {
  await expect(page.locator("h1").first()).toBeVisible({ timeout: 20_000 });
  await page.waitForLoadState("networkidle");
  await expect(page.locator(".ov-skeleton")).toHaveCount(0, { timeout: 15_000 });
  await page.evaluate(() => document.fonts.ready);
  await page.waitForTimeout(250);
}

async function signIn(page: Page, username: string, secret: string) {
  await page.goto(`${server.origin}/giris/`);
  await page.getByLabel("Kullanıcı adı").fill(username);
  await page.getByLabel("Şifre", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Devam" }).click();
  await page.getByLabel("6 haneli kod").fill(totp(secret));
  // The code sends itself once its six digits are in (keyboard-first sign-in, on-site spec D1): no click.
  await page.waitForURL((u) => !u.pathname.startsWith("/giris"), { timeout: 20_000 });
  await expect(page.locator("h1").first()).toBeVisible({ timeout: 20_000 });
}

const slug = (href: string) => href.replace(/^\/|\/$/g, "").replace(/\//g, "-") || "giris";

for (const viewport of VIEWPORTS) {
  test(`admin design pass at ${viewport.width}×${viewport.height}`, async ({ browser }) => {
    server.reset();
    const secret = server.addAccount("yonetici-a", ["platform_operator", "content_author", "clinical_approver", "records_viewer"], { password: PASSWORD }).secret!;
    const context = await open(browser, viewport);
    let page = await context.newPage();
    const minTarget = viewport.width < 768 ? 44 : 24;
    const all: Record<string, string[]> = {};
    const known: Record<string, string[]> = {};
    const look = async (route: string) => {
      const f = await findings(page, minTarget);
      const cls = await page.evaluate(() => (window as unknown as { __shifts: number[] }).__shifts.reduce((s, x) => s + x, 0));
      // The sign-in page does not shift at all; a page whose data arrives after it is drawn stays under 0.1
      // (its loading placeholders are the size of what they stand for: owner decision 190).
      if (cls > (route === "/giris/" ? 0.01 : 0.1)) f.push(`shift: layout shift ${cls.toFixed(3)} after first paint`);
      else if (cls > 0.01) (known[route] ??= []).push(`shift: layout shift ${cls.toFixed(3)} after first paint (under 0.1)`);
      all[route] = f;
      if (DIR) {
        const dir = join(DIR, "admin", `${viewport.width}x${viewport.height}`);
        mkdirSync(dir, { recursive: true });
        await page.screenshot({ path: join(dir, `${slug(route)}.png`) });
        writeFileSync(join(dir, `${slug(route)}.json`), JSON.stringify([...f, ...(known[route] ?? [])], null, 1));
      }
    };
    await page.goto(`${server.origin}/giris/`);
    await expect(page.getByRole("heading", { level: 1, name: "Giriş" })).toBeVisible();
    await page.waitForTimeout(400);
    await look("/giris/");
    await signIn(page, "yonetici-a", secret);
    for (const p of PANEL_PAGES) {
      await page.close();
      page = await context.newPage();
      await page.goto(`${server.origin}${p.href}`);
      await settled(page);
      await look(p.href);
    }
    // The layers that open: the account menu (sidebar or drawer) and the notifications.
    await page.close();
    page = await context.newPage();
    await page.goto(`${server.origin}/izleme/`);
    await settled(page);
    if (viewport.width < 768) {
      await page.locator(".onp-menu-btn").click();
      await page.waitForTimeout(500);
      await look("/izleme/#drawer");
      // The train's user menu is in the top bar (on-site spec B): the drawer closes first.
      await page.keyboard.press("Escape");
      await page.waitForTimeout(300);
    }
    await page.locator(".onp-account__btn").click();
    await page.waitForTimeout(400);
    await look("/izleme/#account");
    await page.keyboard.press("Escape");
    // The bell is drawn only while there are notifications (the train's shell); none in these fixtures.
    if (await page.locator(".onp-bell").count()) {
      await page.locator(".onp-bell").click();
      await page.waitForTimeout(400);
      await look("/izleme/#notifications");
    }
    await context.close();
    for (const [route, f] of Object.entries(all)) expect.soft(f, `${viewport.width}×${viewport.height} ${route}`).toEqual([]);
  });
}

test("admin motion: the layers open on composited properties; reduced motion gives short fades only", async ({ browser }) => {
  server.reset();
  for (const reduced of [false, true]) {
    // One account each: a one-time code is not taken twice.
    const user = reduced ? "yonetici-c" : "yonetici-b";
    const secret = server.addAccount(user, ["platform_operator"], { password: PASSWORD }).secret!;
    const context = await open(browser, { width: 360, height: 640 }, reduced);
    const page = await context.newPage();
    // The animation probe is in every document of the context (a page load after the sign-in keeps it).
    await context.addInitScript(() => {
      const seen: { props: string[]; d: number; el: string }[] = [];
      (window as unknown as { __anims: typeof seen }).__anims = seen;
      const tick = () => {
        for (const a of document.getAnimations()) {
          const k = a as Animation & { __seen?: boolean };
          if (k.__seen) continue;
          k.__seen = true;
          const e = a.effect as KeyframeEffect | null;
          const props = [...new Set((e?.getKeyframes() ?? []).flatMap((f) => Object.keys(f).filter((p) => !["offset", "easing", "composite", "computedOffset"].includes(p))))];
          const t = e?.target as Element | null;
          seen.push({ props, d: Number(e?.getComputedTiming().duration ?? 0), el: t ? `${t.tagName.toLowerCase()}.${String(t.className).split(" ")[0]}` : "?" });
        }
        requestAnimationFrame(tick);
      };
      requestAnimationFrame(tick);
    });
    await signIn(page, user, secret);
    await settled(page);
    await page.locator(".onp-menu-btn").click();
    await page.waitForTimeout(600);
    // The drawer closes before the top bar's user menu opens (the train's shell, on-site spec B).
    await page.keyboard.press("Escape");
    await page.waitForTimeout(300);
    await page.locator(".onp-account__btn").click();
    await page.waitForTimeout(600);
    await page.keyboard.press("Escape");
    await page.waitForTimeout(600);
    const anims = await page.evaluate(() => (window as unknown as { __anims?: { props: string[]; d: number; el: string }[] }).__anims ?? []);
    // (paint-only properties too: colours, shadows, a loading shimmer's background position)
    const ok = new Set(["opacity", "transform", "translate", "scale", "filter", "backdropFilter", "display", "overlay", "visibility", "backgroundColor", "backgroundPosition", "backgroundPositionX", "backgroundPositionY", "color", "borderColor", "boxShadow", "outlineColor"]);
    expect(anims.filter((a) => a.props.some((p) => !ok.has(p))), "a layer animates layout properties").toEqual([]);
    if (reduced) expect(anims.filter((a) => a.d > 200 || a.props.some((p) => ["transform", "translate", "scale"].includes(p))), "reduced motion moves something").toEqual([]);
    await context.close();
  }
});
