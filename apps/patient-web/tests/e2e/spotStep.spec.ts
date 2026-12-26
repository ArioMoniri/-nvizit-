import { expect, test, type Browser, type Page } from "@playwright/test";
import { mkdirSync, readFileSync } from "node:fs";
import { FixtureApi, type Scenario } from "./fixtureApi";

/**
 * The spot step (owner decision 2026-12-26, C-MED's conditions): after «Devam» on the body-place cards, the map opens on
 * each picked mappable card in turn (zoomed, lit), "1 / 3"; a tap inside places the point, «Bilmiyorum / Atla» skips
 * that card; a tap on another part asks whether to change the choice («Evet»: back to the cards, the card still picked).
 * The answer's value stays the cards' codes; `spots` carries the points (the flank and the hip on the FRONT face).
 * The step's words here are the fixture's (the server signs the real ones).
 */
type Item = { item_id: string; kind: string; label_tr: string; options: { code: string; text_tr: string }[] };
const ITEMS: Item[] = JSON.parse(readFileSync(new URL("./fixtures/choiceQuestions.json", import.meta.url), "utf8")).items;
const PAIN = ITEMS.find((x) => x.item_id === "pain_sites")!;
const CONSENTS = ["health_data_processing", "ai_processing_cross_border"];
const SIZES = [
  { name: "landscape kiosk 1280x800", width: 1280, height: 800 },
  { name: "landscape kiosk 1280x900", width: 1280, height: 900 },
  { name: "portrait kiosk 1080x1920", width: 1080, height: 1920 },
  { name: "laptop 1440x900", width: 1440, height: 900 },
];
const SPOT_UI = { heading: "{region} · Tam olarak neresi?", skip: "Bilmiyorum / Atla", outside: "Bu nokta seçtiğiniz bölgenin dışında. Seçiminizi değiştirmek ister misiniz?", outside_yes: "Evet", outside_no: "Hayır", counter: "{i} / {n}" };
const SHOTS = "spot-shots";
const label = (code: string) => PAIN.options.find((o) => o.code === code)!.text_tr;
const posts = (api: FixtureApi, from = 0) => api.calls.filter((c) => c.method === "POST" && /answers$/.test(c.path)).map((c) => c.body as { item_id: string; value: unknown; spot?: { code: string; leaf?: string; face?: string; x?: number; y?: number; box?: number[]; skipped?: boolean }[] }).slice(from);

async function open(browser: Browser, size: { width: number; height: number }): Promise<{ page: Page; api: FixtureApi }> {
  const ctx = await browser.newContext({ viewport: { width: size.width, height: size.height }, deviceScaleFactor: 1, hasTouch: true, locale: "tr-TR", serviceWorkers: "block" });
  const page = await ctx.newPage();
  const q = { item_id: PAIN.item_id, kind: PAIN.kind, label_tr: PAIN.label_tr, tier: "T1", red_flag: false, allow_unknown: true, options: PAIN.options, spot_step: { ui: SPOT_UI } };
  const api = new FixtureApi({ resumeAt: "question_1", firstQuestion: q, presentation: { host: { intro_lines: [] } }, collected: true } as Scenario);
  await api.install(page);
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), CONSENTS);
  await page.goto("/");
  await expect(page.locator(".sg-dock .sg-grid > .sg-opt").first()).toBeVisible({ timeout: 60_000 });
  await page.waitForTimeout(1500);
  return { page, api };
}

const tapBox = async (page: Page, sel: ReturnType<Page["locator"]>) => {
  await sel.scrollIntoViewIfNeeded();
  await page.waitForTimeout(700); // the tap guard: a card that just moved takes no tap
  const b = await sel.boundingBox();
  await page.touchscreen.tap(b!.x + b!.width / 2, b!.y + b!.height / 2);
};

/** Picks one card (opening the «Diğer seçenekler» bar while it is hidden). */
async function pick(page: Page, code: string) {
  const card = page.locator(".sg-dock .sg-grid > .sg-opt").filter({ has: page.locator(".sg-lb", { hasText: new RegExp(`^${label(code).replace(/[()]/g, "\\$&")}$`) }) });
  await expect(card).toHaveCount(1);
  // as gridFold: the card's centre inside the grid's scroll box (else the bar opens the next cards)
  const inside = () =>
    card.evaluate((el) => {
      const r = el.getBoundingClientRect();
      const b = document.querySelector(".sg-dock .sg-scroll")?.getBoundingClientRect();
      const mid = r.top + r.height / 2;
      return !b || (mid >= b.top && mid <= b.bottom && mid >= 0 && mid <= innerHeight);
    });
  for (let i = 0; i < 40 && !(await inside()); i++) {
    const bar = await page.locator(".sg-dock .sg-more").boundingBox();
    await page.touchscreen.tap(bar!.x + bar!.width / 2, bar!.y + bar!.height / 2);
    await page.waitForTimeout(500);
  }
  await page.waitForTimeout(700); // the tap guard: the cards moved with the scroll
  const b = await card.boundingBox();
  await page.touchscreen.tap(b!.x + b!.width / 2, b!.y + b!.height / 2);
  await expect(card).toHaveAttribute("aria-pressed", "true");
}

/** A screen point the map's own hit test gives to `code` (the drawing's middle of it), or null. */
async function pointOf(page: Page, code: string): Promise<[number, number] | null> {
  return page.evaluate((code) => {
    const mv = (window as unknown as { __bodyMap: { hitAt: (x: number, y: number) => { code: string | null; snapped: boolean } | null } }).__bodyMap;
    const r = document.querySelector(".sg-spot .bm-map")!.getBoundingClientRect();
    const pts: [number, number][] = [];
    for (let y = Math.max(0, r.top); y < Math.min(innerHeight, r.bottom); y += 3)
      for (let x = Math.max(0, r.left); x < Math.min(innerWidth, r.right); x += 3) {
        const h = mv.hitAt(x, y);
        if (h?.code === code && !h.snapped) pts.push([x, y]);
      }
    if (!pts.length) return null;
    const cx = pts.reduce((s, p) => s + p[0], 0) / pts.length;
    const cy = pts.reduce((s, p) => s + p[1], 0) / pts.length;
    return pts.reduce((a, p) => (Math.hypot(p[0] - cx, p[1] - cy) < Math.hypot(a[0] - cx, a[1] - cy) ? p : a));
  }, code);
}

const shot = async (page: Page, name: string, size: { width: number; height: number }) => {
  mkdirSync(SHOTS, { recursive: true });
  await page.screenshot({ path: `${SHOTS}/spot-${name}-${size.width}x${size.height}.png` });
};

for (const size of SIZES) {
  test(`spot step: «Sağ yan» and «Sağ kalça» on the front, «Bel» on the back skipped; codes unchanged, spots recorded: ${size.name}`, async ({ browser }) => {
    test.setTimeout(180_000);
    const { page, api } = await open(browser, size);
    // «Tüm vücut» is picked too: the step never opens for it
    for (const c of ["sag_yan", "tum_vucut", "sag_kalca", "bel"]) await pick(page, c);
    const from = posts(api).length;
    await tapBox(page, page.locator(".sg-dock .sg-key--pri").first());
    const expectStep = async (code: string, n: string, face: string) => {
      await expect(page.locator(`.sg-spot[data-code="${code}"]`)).toBeVisible();
      await expect(page.locator(".sg-spot-n")).toHaveText(n);
      // one heading: the headline is the step's, centred over the dock; one «Devam»
      await expect(page.locator("h1.sg-line")).toHaveText(`${label(code)} · Tam olarak neresi?`);
      await expect(page.locator(".sg-dock .sg-key--pri")).toHaveCount(1);
      await expect(page.locator(".sg-dock .sg-key--pri")).toBeDisabled();
      await expect(page.locator(".sg-spot .sg-bm")).toHaveAttribute("data-face", face);
      await expect(page.locator(".sg-spot .bm-bar")).toHaveCount(0);
      await page.waitForTimeout(600);
    };
    for (const [i, code] of (["sag_yan", "sag_kalca"] as const).entries()) {
      await expectStep(code, `${i + 1} / 3`, "front");
      const pt = await pointOf(page, code);
      expect(pt, `${code}: a point of it on the front`).not.toBeNull();
      await page.touchscreen.tap(pt![0], pt![1]);
      await expect(page.locator(".sg-spot .bm-spot")).toBeVisible();
      await expect(page.locator(".sg-dock .sg-key--pri")).toBeEnabled();
      await shot(page, code, size);
      await tapBox(page, page.locator(".sg-dock .sg-key--pri"));
    }
    await expectStep("bel", "3 / 3", "back");
    await shot(page, "bel", size);
    await tapBox(page, page.locator(".sg-spot button", { hasText: /^Bilmiyorum \/ Atla$/ }));
    await expect.poll(() => posts(api, from).length, { timeout: 8_000 }).toBe(1);
    const p = posts(api, from)[0]!;
    expect(p.item_id).toBe("pain_sites");
    expect([...(p.value as string[])].sort()).toEqual(["bel", "sag_kalca", "sag_yan", "tum_vucut"]);
    // C-FORM's contract: one entry per card the step opened, in pick order; «Bilmiyorum / Atla» is {code, skipped}
    expect(p.spot?.map((s) => [s.code, s.leaf ?? null, s.face ?? null, s.skipped ?? false])).toEqual([
      ["sag_yan", "yan_sag", "front", false],
      ["sag_kalca", "kalca_sag", "front", false],
      ["bel", null, null, true],
    ]);
    for (const s of p.spot!.slice(0, 2)) {
      for (const v of [s.x!, s.y!, ...s.box!]) {
        expect(v).toBeGreaterThanOrEqual(0);
        expect(v).toBeLessThanOrEqual(1);
        expect(Math.round(v * 1000) / 1000).toBe(v);
      }
      // the point lies in its leaf's box
      expect(s.x!).toBeGreaterThanOrEqual(s.box![0]! - 0.01);
      expect(s.x!).toBeLessThanOrEqual(s.box![2]! + 0.01);
      expect(s.y!).toBeGreaterThanOrEqual(s.box![1]! - 0.01);
      expect(s.y!).toBeLessThanOrEqual(s.box![3]! + 0.01);
    }
    await page.context().close();
  });

  test(`spot step: a tap on another part asks; «Evet» goes back to the cards with the card still picked: ${size.name}`, async ({ browser }) => {
    test.setTimeout(150_000);
    const { page, api } = await open(browser, size);
    await pick(page, "sag_yan");
    const from = posts(api).length;
    await tapBox(page, page.locator(".sg-dock .sg-key--pri").first());
    await expect(page.locator('.sg-spot[data-code="sag_yan"]')).toBeVisible();
    await expect(page.locator(".sg-spot-n")).toHaveCount(0); // one card: no counter
    await page.waitForTimeout(600);
    const pt = await pointOf(page, "karin");
    expect(pt, "a point of the abdomen in the view").not.toBeNull();
    await page.touchscreen.tap(pt![0], pt![1]);
    await expect(page.locator(".sg-spot-ask")).toBeVisible();
    await expect(page.locator(".sg-spot .bm-spot")).toHaveCount(0);
    await shot(page, "outside", size);
    await tapBox(page, page.locator(".sg-spot-ask button", { hasText: /^Evet$/ }));
    await expect(page.locator(".sg-spot")).toHaveCount(0);
    const card = page.locator(".sg-dock .sg-grid > .sg-opt").filter({ has: page.locator(".sg-lb", { hasText: /^Sağ yan \(böğür\)$/ }) });
    await expect(card).toHaveAttribute("aria-pressed", "true");
    expect(posts(api, from)).toEqual([]);
    await page.context().close();
  });
}

/** The whole map (the body-map question, localisation on): the owner's 2026-12-26 look. Ön | Arka labelled, the replay
 *  key («Dinle», shown here because CI has no audio) clear of the map's controls row. */
const MAP_UI = { picked: "{region} seçildi", unpicked: "{region} kaldırıldı", none_yet: "Henüz bir yer seçmediniz.", front: "Ön", back: "Arka", whole_figure: "Bütün vücut resmi", view_head: "Baş ve yüz", view_abdomen: "Karın", view_arm: "Kol", view_leg: "Bacak", view_hand: "El", view_foot: "Ayak", your_right: "Sağınız", your_left: "Solunuz", map_label: "Vücut resmi" };
for (const size of SIZES) {
  test(`whole body map: Ön | Arka labelled, the replay key clear of the controls: ${size.name}`, async ({ browser }) => {
    test.setTimeout(120_000);
    const ctx = await browser.newContext({ viewport: { width: size.width, height: size.height }, deviceScaleFactor: 1, hasTouch: true, locale: "tr-TR", serviceWorkers: "block" });
    const page = await ctx.newPage();
    const q = { item_id: PAIN.item_id, kind: PAIN.kind, label_tr: PAIN.label_tr, tier: "T1", red_flag: false, allow_unknown: true, options: PAIN.options, body_map: { ui: MAP_UI } };
    const api = new FixtureApi({ resumeAt: "question_1", firstQuestion: q, presentation: { host: { intro_lines: [] } }, collected: true } as Scenario);
    await api.install(page);
    await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), CONSENTS);
    await page.goto("/");
    await expect(page.locator(".sg-dock .bm-map")).toBeVisible({ timeout: 60_000 });
    await page.waitForTimeout(2500);
    await expect(page.locator(".sg-dock .bm-seg button", { hasText: /^Ön$/ })).toBeVisible();
    await expect(page.locator(".sg-dock .bm-seg button", { hasText: /^Arka$/ })).toBeVisible();
    const boxes = await page.evaluate(() => {
      const r = (s: string) => {
        const b = document.querySelector(s)?.getBoundingClientRect();
        return b && b.width > 0 ? { l: b.left, t: b.top, r: b.right, b: b.bottom } : null;
      };
      return { listen: r(".sg-listen"), bar: r(".sg-dock .bm-bar"), dock: r(".sg-dock") };
    });
    test.info().annotations.push({ type: `whole map ${size.name}`, description: JSON.stringify(boxes) });
    if (boxes.listen && boxes.bar) {
      const overlap = boxes.listen.l < boxes.bar.r && boxes.bar.l < boxes.listen.r && boxes.listen.t < boxes.bar.b && boxes.bar.t < boxes.listen.b;
      expect(overlap, "«Dinle» over the map's controls row").toBe(false);
    }
    await shot(page, "whole", size);
    await ctx.close();
  });
}
