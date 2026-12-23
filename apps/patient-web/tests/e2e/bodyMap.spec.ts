import { mkdirSync } from "node:fs";
import { expect, test, type Browser, type Page } from "@playwright/test";
import { FixtureApi, type Lang } from "./fixtureApi";
import { expectNoAxeViolations } from "./helpers";

/**
 * RB-59, owner decision 135: the body map in the booth (the approved prototype r8). A tap on the whole figure zooms
 * into the part; a tap in a detail picks the region under the finger (read back, a chip with its ×); a repeat tap right
 * after a zoom is taken as the first tap again; near a small region's edge, or on the spine, "which one?" offers the
 * choices; a sideways swipe turns the figure; the patient's right is on the viewer's left from the front, on the right
 * from the back, in every view and never mirrored for Arabic; every region is a checkbox for the keyboard; the check key
 * sends the booth's codes. With LOC_SHOTS_DIR set, screenshots (scale 2) are saved there.
 */
const DIR = process.env.LOC_SHOTS_DIR;
test.use({ launchOptions: { args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"] } });
// the drawing is built in the page (a few hundred ms on a kiosk); a loaded test machine can take far longer
test.describe.configure({ timeout: 180_000 });

type Area = NonNullable<NonNullable<ConstructorParameters<typeof FixtureApi>[0]>["localise"]>;
async function open(browser: Browser, lang: Lang, area: Area, width = 820, height = 1180, extra: Record<string, unknown> = {}) {
  const ctx = await browser.newContext({ viewport: { width, height }, deviceScaleFactor: 2, hasTouch: true, locale: "tr-TR", serviceWorkers: "block" });
  const page = await ctx.newPage();
  const api = new FixtureApi({ resumeAt: "question_1", presentation: { host: { intro_lines: [] } }, collected: true, language: lang, localise: area, ...extra });
  await api.install(page);
  await page.addInitScript(() => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(["health_data_processing", "ai_processing_cross_border"])));
  await page.goto("/");
  await expect(page.locator(".sg-dock .bm-map")).toBeVisible({ timeout: 60_000 });
  await expect(page.locator(".sg-dock .bm-t").first()).toBeAttached({ timeout: 90_000 });
  await page.waitForTimeout(1200); // the tray has morphed into place and the camera is fitted to it
  return { page, api };
}
const shot = async (page: Page, name: string, wait = 900) => {
  if (!DIR) return;
  mkdirSync(DIR, { recursive: true });
  await page.waitForTimeout(wait);
  await page.screenshot({ path: `${DIR}/v4-${name}.png`, animations: "disabled" });
};
type Mv = { go: (s: object, o: object) => void; guarded: number; state: { view: string; face: string; side: string }; hitAt: (x: number, y: number) => { code: string | null } | null; candidates: (h: object) => string[] };
const go = (page: Page, view: string, face: string, side = "sag") =>
  page.evaluate(([view, face, side]) => (window as unknown as { __bodyMap: Mv }).__bodyMap.go({ view, face, side }, { instant: true }), [view, face, side] as const);
const centreX = async (page: Page, code: string) => {
  const b = await page.locator(`.sg-dock .bm-t[data-code="${code}"], .sg-dock .bm-t[data-zoom="${code}"]`).boundingBox();
  return b!.x + b!.width / 2;
};
/** A point where "which one?" opens, among the given codes, or null. */
const pickerPoint = (page: Page, want: string[]) =>
  page.evaluate((want) => {
    const m = (window as unknown as { __bodyMap: Mv }).__bodyMap;
    const z = document.querySelector(".sg-dock .bm-zone")!.getBoundingClientRect();
    const hits: [number, number][] = [];
    for (let y = z.top + 8; y < z.bottom - 8; y += 4)
      for (let x = z.left + 8; x < z.right - 8; x += 4) {
        const h = m.hitAt(x, y);
        const el = document.elementFromPoint(x, y);
        if (!h || !el?.closest(".bm-zone") || el.closest(".bm-t")) continue;
        const c = m.candidates(h);
        if (c.length > 1 && want.every((w) => c.includes(w))) hits.push([x, y]);
      }
    return hits.length ? hits[Math.floor(hits.length / 2)]! : null;
  }, want);

test("the head view: tap, read back, choose two, the keyboard, confirm sends the codes (tr)", async ({ browser }) => {
  const { page, api } = await open(browser, "tr", "head");
  const dock = page.locator(".sg-dock");
  const temple = dock.getByRole("checkbox", { name: "Sağ şakak" });
  await temple.click();
  await expect(temple).toHaveAttribute("aria-checked", "true");
  await expect(dock.locator(".bm-live")).toHaveText("Sağ şakak seçildi");
  await expect(dock.locator('.bm-chip[data-code="bas_sakak_sag"]')).toBeVisible();
  // a second tap keeps the pick (only the chip's × removes it)
  await temple.click();
  await expect(temple).toHaveAttribute("aria-checked", "true");
  await dock.getByRole("checkbox", { name: "Alın" }).focus();
  await page.keyboard.press("Enter");
  await expect(dock.getByRole("checkbox", { name: "Alın" })).toHaveAttribute("aria-checked", "true");
  await shot(page, "body-map-head-tr");
  await dock.getByRole("button", { name: /Tamam, burası/ }).click();
  await expect.poll(() => api.posts("/localise")).toEqual([{ area: "head", question_id: null, codes: ["bas_sakak_sag", "bas_alin"] }]);
  await page.context().close();
});

test("the chip's × removes a pick, and the removal is read back (tr)", async ({ browser }) => {
  const { page } = await open(browser, "tr", "head", 390, 844);
  const dock = page.locator(".sg-dock");
  await dock.getByRole("checkbox", { name: "Sağ göz ve çevresi" }).click();
  await dock.getByRole("button", { name: "Sağ göz ve çevresi", pressed: true }).click();
  await expect(dock.getByRole("checkbox", { name: "Sağ göz ve çevresi" })).toHaveAttribute("aria-checked", "false");
  await expect(dock.locator(".bm-live")).toHaveText("Sağ göz ve çevresi kaldırıldı");
  await page.context().close();
});

test("the whole figure zooms into the abdomen; a repeat tap right after the zoom picks nothing; back out shows the pick striped (tr, phone)", async ({ browser }) => {
  const { page, api } = await open(browser, "tr", "body", 390, 844);
  const dock = page.locator(".sg-dock");
  const belly = dock.getByRole("button", { name: "Karın" });
  const b = (await belly.boundingBox())!;
  // the patient taps again to make sure, where the finger was, as soon as the zoom has landed: the guard takes it
  const again = page.evaluate(
    ([x, y]) =>
      new Promise<void>((done) => {
        const m = (window as unknown as { __bodyMap: { rep: { until: number } | null; busy: () => boolean } }).__bodyMap;
        const wait = () => {
          if (!m.rep || m.rep.until > performance.now() + 30_000 || m.busy()) return void requestAnimationFrame(wait);
          // the zoom has landed and its 1.6 s guard runs; a loaded test machine can be slower than that between two
          // frames, so the window is held open for this one tap (the guard's own logic is what is tested)
          m.rep.until = performance.now() + 60_000;
          const el = document.elementFromPoint(x, y)!;
          const o = { clientX: x, clientY: y, bubbles: true, pointerType: "touch", isPrimary: true };
          el.dispatchEvent(new PointerEvent("pointerdown", o));
          el.dispatchEvent(new PointerEvent("pointerup", o));
          done();
        };
        requestAnimationFrame(wait);
      }),
    [b.x + b.width / 2, b.y + b.height / 2] as const,
  );
  await belly.click();
  await again;
  await expect(dock.locator(".sg-bm")).toHaveAttribute("data-view", "abd");
  expect(await page.evaluate(() => (window as unknown as { __bodyMap: Mv }).__bodyMap.guarded)).toBe(1);
  await expect(dock.locator(".bm-chip[data-code]")).toHaveCount(0);
  await page.waitForTimeout(1700);
  const mid = dock.getByRole("checkbox", { name: "Göbeğin altı, kasığın ortası" });
  await mid.click();
  await expect(mid).toHaveAttribute("aria-checked", "true");
  await shot(page, "zoom-abdomen-tr-phone");
  await dock.getByRole("button", { name: /Bütün vücut resmi/ }).click();
  await expect(dock.locator(".sg-bm")).toHaveAttribute("data-view", "whole");
  await expect(dock.locator(".bm-zone.is-gs .bm-rf.is-gsum").first()).toBeAttached({ timeout: 20_000 });
  await shot(page, "whole-summary-tr-phone");
  await dock.getByRole("button", { name: /Tamam, burası/ }).click();
  await expect.poll(() => api.posts("/localise")).toEqual([{ area: "body", question_id: null, codes: ["karin_kasik_ortasi"] }]);
  await page.context().close();
});

test("a sideways swipe turns the figure; Ön | Arka does too (tr, phone)", async ({ browser }) => {
  const { page } = await open(browser, "tr", "body", 390, 844);
  const dock = page.locator(".sg-dock");
  const z = (await dock.locator(".bm-zone").boundingBox())!;
  const y = z.y + z.height * 0.45;
  const x = z.x + z.width * 0.5;
  await page.mouse.move(x - 60, y);
  await page.mouse.down();
  await page.mouse.move(x + 20, y, { steps: 4 });
  await page.mouse.move(x + 70, y, { steps: 4 });
  await page.mouse.up();
  await expect(dock.getByRole("radio", { name: "Arka" })).toHaveAttribute("aria-checked", "true");
  await dock.getByRole("radio", { name: "Ön" }).click();
  await expect(dock.getByRole("radio", { name: "Ön" })).toHaveAttribute("aria-checked", "true");
  await page.context().close();
});

test("the patient's right is on the viewer's left from the front and on the right from the back, in every view (tr, phone)", async ({ browser }) => {
  const { page } = await open(browser, "tr", "all", 390, 844);
  const pairs: [string, string, string, string, "lt" | "gt"][] = [
    ["whole", "front", "zoom:arm_sag", "zoom:arm_sol", "lt"],
    ["whole", "back", "zoom:arm_sag", "zoom:arm_sol", "gt"],
    ["head", "front", "bas_sakak_sag", "bas_sakak_sol", "lt"],
    ["head", "back", "bas_yan_sag", "bas_yan_sol", "gt"],
    ["chest", "front", "gogus_sag", "gogus_sol", "lt"],
    ["chest", "back", "sirt_sag", "sirt_sol", "gt"],
    ["abd", "front", "karin_alt_sag", "karin_alt_sol", "lt"],
    ["abd", "back", "bel_sag", "bel_sol", "gt"],
    // the right palm as the patient sees it (thumb out to the right), its back the mirror
    ["hand", "hpalm", "parmaklar_sag", "basparmak_sag", "lt"],
    ["hand", "hback", "parmaklar_sag", "basparmak_sag", "gt"],
  ];
  for (const [view, face, a, b, rel] of pairs) {
    await go(page, view, face);
    await page.waitForTimeout(150);
    const [xa, xb] = [await centreX(page, a.replace(/^zoom:/, "")), await centreX(page, b.replace(/^zoom:/, ""))];
    if (rel === "lt") expect(xa, `${view} ${face}`).toBeLessThan(xb);
    else expect(xa, `${view} ${face}`).toBeGreaterThan(xb);
  }
  // the words beside the figure say it: "Sağınız" on the viewer's left from the front
  await go(page, "whole", "front");
  await page.waitForTimeout(150);
  const [l, r] = [page.locator(".sg-dock .bm-side").first(), page.locator(".sg-dock .bm-side.is-r")];
  await expect(l).toHaveText("Sağınız");
  await expect(r).toHaveText("Solunuz");
  await page.context().close();
});

test("near a small region's edge \"which one?\" offers the choices; on the spine, the middle of the low back too (tr, phone)", async ({ browser }) => {
  test.setTimeout(180_000);
  let { page } = await open(browser, "tr", "face", 390, 844);
  const pt = await pickerPoint(page, []);
  expect(pt).not.toBeNull();
  await page.mouse.click(pt![0], pt![1]);
  const pick = page.locator(".sg-dock .bm-pick");
  await expect(pick).toBeVisible();
  const options = pick.getByRole("button");
  expect(await options.count()).toBeGreaterThanOrEqual(2);
  const chosen = (await options.first().textContent())!;
  await options.first().click();
  await expect(pick).toHaveCount(0);
  await expect(page.locator(".sg-dock .bm-chip").first()).toContainText(chosen.trim());
  await shot(page, "picker-face-tr-phone");
  await page.context().close();
  ({ page } = await open(browser, "tr", "lower_back", 390, 844));
  await go(page, "abd", "back");
  await page.waitForTimeout(200);
  const spine = await pickerPoint(page, ["bel_sag", "bel_sol"]);
  expect(spine).not.toBeNull();
  await page.mouse.click(spine![0], spine![1]);
  await expect(page.locator(".sg-dock .bm-pick").getByRole("button")).toHaveText(["Belin solu", "Belin ortası", "Belin sağı"]);
  await page.locator(".sg-dock .bm-pick").getByRole("button", { name: "Belin ortası" }).click();
  await expect(page.locator('.sg-dock .bm-chip[data-code="bel_orta"]')).toBeVisible();
  await page.context().close();
});

test("the abdomen: its nine regions and the groin (tr)", async ({ browser }) => {
  const { page, api } = await open(browser, "tr", "abdomen");
  const dock = page.locator(".sg-dock");
  for (const name of ["Göbeğin çevresi", "Sağ alt karın"]) await dock.getByRole("checkbox", { name }).click();
  await expect(dock.locator(".bm-t.is-on")).toHaveCount(2);
  await shot(page, "body-map-abdomen-tr");
  await dock.getByRole("button", { name: /Tamam, burası/ }).click();
  await expect.poll(() => api.posts("/localise")).toEqual([{ area: "abdomen", question_id: null, codes: ["karin_gobek", "karin_alt_sag"] }]);
  await page.context().close();
});

test("the hand: a finger with its signed name and the hand it is on, sent as the booth's region (tr)", async ({ browser }) => {
  const { page, api } = await open(browser, "tr", "handsigned", 390, 844);
  const dock = page.locator(".sg-dock");
  await expect(dock.locator(".bm-side.is-on")).toHaveText(["Serçe parmak tarafı", "Başparmak tarafı"]);
  await dock.getByRole("checkbox", { name: "Orta parmak · Sağ eliniz" }).click();
  await expect(dock.locator('.bm-chip[data-code="el_parmak3_sag"]')).toContainText("Orta parmak");
  await expect(dock.locator('.bm-chip[data-code="el_parmak3_sag"]')).toContainText("Sağ eliniz");
  await dock.getByRole("button", { name: /Tamam, burası/ }).click();
  await expect.poll(() => api.posts("/localise")).toEqual([{ area: "hand", question_id: null, codes: ["parmaklar_sag"] }]);
  await page.context().close();
});

test("the hand without the finer words signed: the fingers are one region with the signed name (tr)", async ({ browser }) => {
  const { page } = await open(browser, "tr", "hand", 390, 844);
  const dock = page.locator(".sg-dock");
  await expect(dock.getByRole("checkbox", { name: "Sağ elin parmakları" })).toHaveCount(1);
  await expect(dock.getByRole("checkbox", { name: /Orta parmak/ })).toHaveCount(0);
  await expect(dock.locator(".bm-side.is-on")).toHaveCount(0); // no edge words until signed
  await expect(dock.locator(".bm-tag")).toContainText("Sağ avuç içi");
  await page.context().close();
});

test("right to left: the words follow the page, the figure is not mirrored (ar)", async ({ browser }) => {
  const { page } = await open(browser, "ar", "head");
  const dock = page.locator(".sg-dock");
  await expect(dock.locator(".sg-bm")).toHaveAttribute("dir", "ltr");
  const right = dock.getByRole("checkbox", { name: "الصدغ الأيمن" });
  const left = dock.getByRole("checkbox", { name: "الصدغ الأيسر" });
  expect((await right.boundingBox())!.x).toBeLessThan((await left.boundingBox())!.x);
  await right.click();
  await expect(dock.locator(".bm-live")).toContainText("الصدغ الأيمن");
  await shot(page, "body-map-head-ar");
  await page.context().close();
});

test("a child's figure, a parent answering: the side words are the signed neutral ones (tr, phone)", async ({ browser }) => {
  const { page } = await open(browser, "tr", "abdomen", 390, 844, { child: { age: 4, answerer: "parent" } });
  const dock = page.locator(".sg-dock");
  await expect(dock.locator(".sg-bm")).toHaveClass(/is-child/);
  await expect(dock.locator(".bm-side").first()).toHaveText("Sağ tarafta");
  await page.context().close();
});

test("keyboard and screen reader: every target reachable, no axe violations, the glass has a solid fallback", async ({ browser }) => {
  const { page } = await open(browser, "tr", "body", 390, 844);
  const dock = page.locator(".sg-dock");
  await expectNoAxeViolations(page, "body map, whole figure");
  const head = dock.getByRole("button", { name: "Baş ve yüz" });
  await head.focus();
  await page.keyboard.press("Enter");
  await expect(dock.locator(".sg-bm")).toHaveAttribute("data-view", "head");
  await expect(dock.locator(".bm-t").first()).toBeFocused();
  await expectNoAxeViolations(page, "body map, head");
  const glass = dock.locator(".bm-seg").first();
  expect(await glass.evaluate((e) => getComputedStyle(e).backdropFilter)).toContain("blur");
  await page.emulateMedia({ contrast: "more" });
  expect(await glass.evaluate((e) => getComputedStyle(e).backdropFilter)).toBe("none");
  await page.context().close();
});
