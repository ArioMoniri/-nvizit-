import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { mkdirSync } from "node:fs";
import { join } from "node:path";
import { APPOINTMENTS_ERROR_AT, catalogueRoutes, monitoringRoutes } from "./monitoringStubs";
import { startPanelServer, totp, type PanelServer } from "./panelServer";
import { CSP_PROBE } from "./staticServer";

/**
 * The admin redesign (owner decision 150) on the three pages moved so far, as plain files behind the pod's
 * gateway rules: İzleme (the stat strip with its comparisons, one main chart beside the endpoints and the
 * events, ranked lists), Bağlantılar (the mono table with a 24-hour strip per endpoint, a glass drawer on a row)
 * and Sorular (the selection bar and the "Toplu işlem" menu). Each page in light and dark at 768×1024, 1280×800
 * and 1920×1080: axe, nothing scrolls sideways, no two controls drawn over each other, no control under 24 px
 * without a 44 px hit area. With ONVIZIT_REDESIGN_SHOTS set, 2x screenshots are kept there. Data is made up.
 */
const OUT = process.env.ONVIZIT_STATIC_OUT ?? join(process.cwd(), "out");
const SETTINGS = join(process.cwd(), "tests/fixtures/onprem/settings.json");
const PREVISIT = join(process.cwd(), "tests/fixtures/onprem/previsit.json");
const PASSWORD = "deneme parolasi bir iki";
const SHOTS = process.env.ONVIZIT_REDESIGN_SHOTS;
const ROLES = ["platform_operator", "content_author", "clinical_approver", "records_viewer", "auditor"];
const VIEWPORTS = [
  { width: 768, height: 1024 },
  { width: 1280, height: 800 },
  { width: 1920, height: 1080 },
] as const;

let server: PanelServer;
test.beforeAll(async () => {
  server = await startPanelServer({ out: OUT, settingsFixture: SETTINGS, previsitFixture: PREVISIT });
  if (SHOTS) mkdirSync(SHOTS, { recursive: true });
});
test.afterAll(() => server.close());
test.use({ deviceScaleFactor: SHOTS ? 2 : 1, viewport: { width: 1280, height: 800 } });
test.describe.configure({ timeout: 300_000 });

async function axe(page: Page) {
  const result = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]).analyze();
  expect(result.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`)).toEqual([]);
}
const violations = (page: Page) => page.evaluate(() => (window as unknown as { __cspViolations: string[] }).__cspViolations);

type Layout = { hscroll: number; overlaps: string[]; small: string[] };
/** The page as drawn: sideways scroll, controls drawn over each other, controls under 24 px with no 44 px hit area. */
async function layout(page: Page): Promise<Layout> {
  return page.evaluate(() => {
    const doc = document.documentElement;
    const name = (el: Element) => `${el.tagName.toLowerCase()}.${(el.getAttribute("class") ?? "").split(/\s+/)[0]} "${(el.getAttribute("aria-label") ?? el.textContent ?? "").trim().slice(0, 30)}"`;
    const boxes: Array<{ el: HTMLElement; l: number; t: number; r: number; b: number }> = [];
    for (const el of document.querySelectorAll<HTMLElement>("a[href], button, input:not([type=hidden]), select, textarea, [role=tab], [role=radio], [role=menuitem]")) {
      if (el.closest("[hidden], [inert], [aria-hidden='true']")) continue;
      const s = getComputedStyle(el);
      if (s.visibility === "hidden" || s.display === "none" || Number(s.opacity) === 0) continue;
      const r = el.getBoundingClientRect();
      if (r.width < 2 || r.height < 2) continue;
      const box = { el, l: r.left, t: r.top, r: r.right, b: r.bottom };
      for (let a = el.parentElement; a && a !== document.body; a = a.parentElement) {
        const as = getComputedStyle(a);
        const ar = a.getBoundingClientRect();
        if (as.overflowX !== "visible") {
          box.l = Math.max(box.l, ar.left);
          box.r = Math.min(box.r, ar.right);
        }
        if (as.overflowY !== "visible") {
          box.t = Math.max(box.t, ar.top);
          box.b = Math.min(box.b, ar.bottom);
        }
      }
      if (box.r - box.l >= 2 && box.b - box.t >= 2) boxes.push(box);
    }
    const overlaps: string[] = [];
    for (let i = 0; i < boxes.length; i++) {
      for (let j = i + 1; j < boxes.length; j++) {
        const a = boxes[i]!;
        const b = boxes[j]!;
        if (a.el.contains(b.el) || b.el.contains(a.el)) continue;
        const w = Math.min(a.r, b.r) - Math.max(a.l, b.l);
        const h = Math.min(a.b, b.b) - Math.max(a.t, b.t);
        if (w > 1 && h > 1) {
          // A floating layer (menu, drawer, tooltip) is meant to sit over the page.
          if (a.el.closest(".ops-glass--float") || b.el.closest(".ops-glass--float")) continue;
          overlaps.push(`${name(a.el)} × ${name(b.el)}`);
        }
      }
    }
    const small = boxes
      .filter(({ el, r, l, b, t }) => {
        if (r - l >= 24 && b - t >= 24) return false;
        // A checkbox inside its label: the label is the target.
        const label = el.tagName === "INPUT" ? el.closest("label") : null;
        if (label) {
          const lr = label.getBoundingClientRect();
          if (lr.width >= 24 && lr.height >= 24) return false;
        }
        const after = getComputedStyle(el, "::after");
        const hit = after.content !== "none" && after.position === "absolute";
        return !hit && el.tagName !== "A";
      })
      .map(({ el }) => name(el));
    return { hscroll: Math.max(0, doc.scrollWidth - doc.clientWidth), overlaps, small };
  });
}
async function checkLayout(page: Page, where: string) {
  const l = await layout(page);
  expect(l.hscroll, `${where}: sideways scroll`).toBeLessThanOrEqual(0);
  expect(l.overlaps, `${where}: overlapping controls`).toEqual([]);
  expect(l.small, `${where}: small targets`).toEqual([]);
}

async function signIn(page: Page, username = "yonetici-a") {
  server.reset();
  const secret = server.addAccount(username, ROLES, { password: PASSWORD }).secret!;
  await page.addInitScript(CSP_PROBE);
  const seen = await monitoringRoutes(page);
  const catalogue = await catalogueRoutes(page);
  await page.goto(`${server.origin}/giris/`);
  await page.getByLabel("Kullanıcı adı").fill(username);
  await page.getByLabel("Şifre", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Devam" }).click();
  await page.getByLabel("6 haneli kod").fill(totp(secret));
  await page.getByRole("button", { name: "Giriş yap" }).click();
  await expect(page).toHaveURL(`${server.origin}/izleme/`);
  return { seen, catalogue };
}
const settle = async (page: Page) => {
  await page.evaluate(() => document.fonts.ready);
  await page.waitForTimeout(400);
};
const shot = async (page: Page, name: string) => {
  if (!SHOTS) return;
  await settle(page);
  await page.screenshot({ path: join(SHOTS, `${name}.png`) });
};

test("the shell: the Ö-orb logo (owner decision 156), a glass top bar, the account in the sidebar's footer with its menu", async ({ page }) => {
  await signIn(page);
  const nav = page.getByRole("navigation", { name: "Yönetim paneli bölümleri" });
  await expect(nav.getByRole("link", { name: "Önvizit yönetim paneli, ana sayfa" }).locator(".ops-brand__name .ob-wm")).toBeVisible();
  // No colour wash and no uppercase labels anywhere in the shell.
  const shell = await page.evaluate(() => {
    // (the Ö-orb logo of owner decision 156 is a mark, drawn in its own weight: not the shell's text)
    const els = [...document.querySelectorAll<HTMLElement>(".ops-sidebar *, .ops-topbar *, .ops-header *")].filter((e) => !e.closest(".ob-mark, .ob-wm"));
    return {
      upper: els.filter((e) => getComputedStyle(e).textTransform === "uppercase").length,
      wash: getComputedStyle(document.querySelector(".onp-app")!).backgroundImage,
      topbar: getComputedStyle(document.querySelector(".ops-topbar")!).backdropFilter,
      weights: [...new Set(els.map((e) => getComputedStyle(e).fontWeight))].sort(),
    };
  });
  expect(shell.upper).toBe(0);
  expect(shell.wash).toBe("none");
  expect(shell.topbar).toContain("blur(24px)");
  expect(shell.weights.every((w) => ["400", "500", "600"].includes(w))).toBe(true);
  // The account menu: opens, Escape closes and gives focus back; "Çıkış" signs out.
  const account = page.getByRole("button", { name: /yonetici-a/ });
  await expect(account).toContainText("5 rol");
  await account.click();
  const menu = page.getByRole("region", { name: "Hesap: yonetici-a" });
  await expect(menu).toContainText("Platform operatörü");
  await expect(menu.getByRole("button", { name: "Çıkış" })).toBeFocused();
  await axe(page);
  await page.keyboard.press("Escape");
  await expect(menu).toHaveCount(0);
  await expect(account).toBeFocused();
  // The language as text in the top bar.
  await expect(page.getByRole("group", { name: "Dil" }).getByRole("button", { name: /EN/ })).toBeVisible();
  await account.click();
  await page.getByRole("button", { name: "Çıkış" }).click();
  await expect(page).toHaveURL(`${server.origin}/giris/?neden=cikis`);
  expect(await violations(page)).toEqual([]);
});

test("İzleme: comparisons from the previous period, one main chart, endpoints, events and ranked lists", async ({ page }) => {
  const { seen } = await signIn(page);
  await expect(page.getByRole("heading", { level: 1, name: "Gösterge paneli" })).toBeVisible();
  const stats = page.getByRole("list", { name: "Özet" });
  await expect(stats.getByRole("listitem")).toHaveCount(4);
  // Every change names what it is compared to; the previous period is read from the same series.
  await expect(stats.getByRole("listitem").nth(0)).toContainText(/dünden \d+ (fazla|az)|dünle aynı/);
  await expect(stats.getByRole("listitem").nth(1)).toContainText(/dün %/);
  await expect(stats.getByRole("listitem").nth(2)).toContainText(/son \d\d:\d\d|bu aralıkta yok/);
  const ranges = seen.filter((s) => s === "series:visits").length;
  expect(ranges).toBeGreaterThanOrEqual(2);
  for (const title of ["Ziyaretler", "Uç noktalar", "Son olaylar", "Model gecikmesi", "Hata oranları", "Tamamlama"]) {
    await expect(page.getByRole("heading", { level: 2, name: title, exact: true })).toBeVisible();
  }
  // The main chart: keyboard moves the tooltip; "Tablo" shows the same numbers.
  const chart = page.getByRole("group", { name: /Başlatılan önvizit sayısı/ });
  await chart.focus();
  await page.keyboard.press("End");
  await expect(page.locator(".ops-trend__tip")).toBeVisible();
  await expect(page.locator(".ops-trend__tip")).toContainText("Bugün");
  await expect(page.locator(".ops-trend__tip")).toContainText("Dün");
  await page.keyboard.press("Escape");
  await expect(page.locator(".ops-trend__tip")).toHaveCount(0);
  const endpoints = page.getByRole("list", { name: "Uç noktalar, p95" });
  await expect(endpoints.getByRole("listitem")).toHaveCount(6);
  await expect(endpoints.getByRole("listitem").filter({ hasText: "Randevu hizmeti" })).toContainText("Hata");
  await expect(page.getByRole("list", { name: "Son olaylar" })).toContainText("Randevu hizmeti 503");
  await axe(page);
  await page.getByRole("button", { name: "Tablo", exact: true }).first().click();
  await expect(page.getByRole("table", { name: /Başlatılan önvizit sayısı/ })).toBeVisible();
  await page.getByRole("button", { name: "Grafik", exact: true }).first().click();
  expect(await violations(page)).toEqual([]);
});

test("Bağlantılar: a mono table with a 24-hour strip per endpoint; a row opens a glass drawer, by mouse or keyboard", async ({ page }) => {
  const { seen } = await signIn(page);
  await page.goto(`${server.origin}/baglantilar/`);
  const table = page.getByRole("table", { name: "Uç noktalar" });
  const row = table.getByRole("row", { name: /Randevu hizmeti/ });
  // The error's time as the panel writes it (Istanbul's clock); the fixture's times are relative to now.
  const at = new Intl.DateTimeFormat("tr-TR", { timeZone: "Europe/Istanbul", hour: "2-digit", minute: "2-digit", hour12: false }).format(new Date(APPOINTMENTS_ERROR_AT));
  await expect(row).toContainText(`503 · ${at}`);
  await expect(row.getByRole("img", { name: /Randevu hizmeti, son 24 saat/ })).toBeVisible();
  await expect.poll(() => seen.filter((s) => s.startsWith("calls:") && s.includes("endpoint=appointments")).length).toBeGreaterThan(0);
  await expect(page.getByText(/6 uç nokta/)).toBeVisible();
  await row.getByRole("button", { name: "Ayrıntılar: Randevu hizmeti" }).click();
  const drawer = page.getByRole("dialog", { name: "Randevu hizmeti" });
  await expect(drawer).toBeVisible();
  await expect(drawer).toContainText("POST /api/appointments/lookup");
  await expect(drawer.getByRole("button", { name: "Kapat" })).toBeFocused();
  // The table stays usable beside the drawer at a wide screen.
  await axe(page);
  await page.keyboard.press("Escape");
  await expect(drawer).toHaveCount(0);
  await expect(row.getByRole("button", { name: "Ayrıntılar: Randevu hizmeti" })).toBeFocused();
  // Keyboard: Enter on the row's button opens it; "Tüm çağrılar" opens the calls tab filtered to it.
  await page.keyboard.press("Enter");
  await drawer.getByRole("button", { name: "Tüm çağrılar" }).click();
  await expect(page).toHaveURL(/sekme=cagrilar&uc=appointments/);
  expect(await violations(page)).toEqual([]);
});

test("Sorular: a selection bar, and a 'Toplu işlem' menu with its counts, by keyboard", async ({ page }) => {
  const { catalogue } = await signIn(page);
  await page.goto(`${server.origin}/sorular/?department=dahiliye`);
  const table = page.getByRole("table", { name: "Sorular" });
  await expect(table.getByRole("row")).toHaveCount(26); // a header and 25 rows a page
  await expect(page.getByRole("radiogroup", { name: "Süzgeç" }).getByRole("radio", { name: "Sesi eski 25" })).toBeVisible();
  await expect(page.getByText("1–25 / 146")).toBeVisible();
  await expect(page.getByRole("status", { name: "Seçim" })).toHaveCount(0);
  await table.getByRole("checkbox", { name: "Seç: Soru 2", exact: true }).check();
  await table.getByRole("checkbox", { name: "Seç: Soru 3", exact: true }).check();
  const bar = page.getByRole("region", { name: "Seçim" });
  await expect(bar).toContainText("2 seçili");
  const bulk = page.getByRole("button", { name: "Toplu işlem" });
  await bulk.focus();
  await page.keyboard.press("Enter");
  const menu = page.getByRole("menu", { name: "Toplu işlem" });
  await expect(menu.getByRole("menuitem").first()).toBeFocused();
  await expect(menu.getByRole("menuitem", { name: /Eski sesleri yenile/ })).toContainText("25");
  await page.keyboard.press("ArrowDown");
  await expect(menu.getByRole("menuitem").nth(1)).toBeFocused();
  await axe(page);
  await page.keyboard.press("Escape");
  await expect(menu).toHaveCount(0);
  await expect(bulk).toBeFocused();
  await bar.getByRole("button", { name: "Sesi yenile" }).click();
  await expect(page.getByRole("alertdialog", { name: "Yenileme onayı" })).toBeVisible();
  expect(catalogue.some((c) => c.startsWith("POST media/quote"))).toBe(true);
  await page.getByRole("button", { name: "Vazgeç" }).click();
  await bar.getByRole("button", { name: "Seçimi kaldır" }).click();
  await expect(bar).toHaveCount(0);
  // The next page of the table.
  await page.getByRole("button", { name: "Sonraki sayfa" }).click();
  await expect(page.getByText("26–50 / 146")).toBeVisible();
  expect(await violations(page)).toEqual([]);
});

for (const scheme of ["light", "dark"] as const) {
  test(`the three pages in ${scheme}: axe, no sideways scroll, no overlapping or small controls at 768, 1280 and 1920 px`, async ({ page }) => {
    await page.emulateMedia({ colorScheme: scheme });
    await signIn(page);
    for (const vp of VIEWPORTS) {
      await page.setViewportSize(vp);
      for (const path of ["izleme", "baglantilar", "sorular"]) {
        await page.goto(`${server.origin}/${path}/`);
        await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
        await expect(page.locator("[aria-busy='true']")).toHaveCount(0);
        await page.waitForTimeout(300);
        await checkLayout(page, `${path} ${vp.width} ${scheme}`);
        await axe(page);
      }
    }
    expect(await violations(page)).toEqual([]);
  });
}

test("reduced transparency: every glass layer is a solid surface", async ({ page }) => {
  await signIn(page);
  await page.emulateMedia({ forcedColors: "none" });
  await page.evaluate(() => document.documentElement.setAttribute("data-transparency", "reduce"));
  await page.getByRole("button", { name: /yonetici-a/ }).click();
  const filters = await page.evaluate(() => [...document.querySelectorAll(".ops-glass")].map((e) => getComputedStyle(e).backdropFilter));
  expect(filters.length).toBeGreaterThan(1);
  expect(filters.every((f) => f === "none")).toBe(true);
});

test("screenshots of the three pages at 1280×800 and 1920×1080, light and dark", async ({ page }) => {
  test.skip(!SHOTS, "ONVIZIT_REDESIGN_SHOTS is not set");
  await signIn(page);
  for (const scheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: scheme, reducedMotion: "reduce" });
    for (const vp of [{ width: 1280, height: 800 }, { width: 1920, height: 1080 }]) {
      await page.setViewportSize(vp);
      const tag = `${vp.width}${scheme === "dark" ? "-dark" : ""}`;
      await page.goto(`${server.origin}/izleme/`);
      const chart = page.locator(".ops-trend--fill");
      await expect(chart).toBeVisible();
      const box = (await chart.boundingBox())!;
      await page.mouse.move(box.x + box.width * 0.45, box.y + box.height / 2);
      await shot(page, `izleme-after-${tag}`);
      await page.mouse.move(2, 2);
      await page.goto(`${server.origin}/baglantilar/`);
      await page.getByRole("button", { name: "Ayrıntılar: Randevu hizmeti" }).click();
      await expect(page.getByRole("dialog", { name: "Randevu hizmeti" })).toContainText("POST");
      await shot(page, `baglantilar-after-${tag}`);
      await page.keyboard.press("Escape");
      await page.goto(`${server.origin}/sorular/?department=dahiliye`);
      const table = page.getByRole("table", { name: "Sorular" });
      await table.getByRole("checkbox", { name: "Seç: Soru 2", exact: true }).check();
      await table.getByRole("checkbox", { name: "Seç: Soru 3", exact: true }).check();
      await page.getByRole("button", { name: "Toplu işlem" }).click();
      await shot(page, `sorular-after-${tag}`);
      await page.keyboard.press("Escape");
    }
  }
});
