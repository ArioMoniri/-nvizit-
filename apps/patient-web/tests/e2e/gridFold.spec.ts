import { expect, test, type Browser, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { FixtureApi, type Scenario } from "./fixtureApi";

/**
 * Patient safety, hotfix H2 (owner decision 2026-12-26, C-MED gate): on a choice grid that does not fit, «Bilmiyorum»
 * is always in the first visible row, never behind the «Diğer seçenekler» bar; the bar names how many cards it hides;
 * and the bar reveals the red-flag-relevant places (pain_location «Kalça», abd_location «Yan taraf, bele doğru»,
 * pain_sites «Bel», «Sağ yan», «Sol yan»), which a touch tap then answers.
 * The pod shows pain_sites as the body map (both localisation settings on): there «Bilmiyorum» and the places «Bel»,
 * «Sağ yan», «Sol yan» are on screen at each size and post by touch.
 * Every single/multi choice item of the packs (tests/e2e/fixtures/choiceQuestions.json, generated from content/packs).
 */
type Item = { item_id: string; kind: string; label_tr: string; options: { code: string; text_tr: string }[] };
const ITEMS: Item[] = JSON.parse(readFileSync(resolve(__dirname, "fixtures/choiceQuestions.json"), "utf8")).items;
const CONSENTS = ["health_data_processing", "ai_processing_cross_border"];
const SIZES = [
  { name: "landscape kiosk 1280x800", width: 1280, height: 800 },
  { name: "landscape kiosk 1280x900", width: 1280, height: 900 },
  { name: "portrait kiosk 1080x1920", width: 1080, height: 1920 },
];
const UNKNOWN = "Bilmiyorum";

const question = (it: Item) => ({ item_id: it.item_id, kind: it.kind, label_tr: it.label_tr, tier: "T1", red_flag: false, allow_unknown: true, options: it.options });

async function openOn(browser: Browser, size: { width: number; height: number }, it: Item): Promise<{ page: Page; api: FixtureApi }> {
  const ctx = await browser.newContext({ viewport: { width: size.width, height: size.height }, deviceScaleFactor: 1, hasTouch: true, locale: "tr-TR", serviceWorkers: "block" });
  const page = await ctx.newPage();
  const api = new FixtureApi({ resumeAt: "question_1", firstQuestion: question(it), presentation: { host: { intro_lines: [] } }, collected: true } as Scenario);
  await api.install(page);
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), CONSENTS);
  await page.goto("/");
  await expect(page.locator(".sg-dock .sg-opt").first()).toBeVisible({ timeout: 60_000 });
  // let the grid settle (its fit is measured before paint; fonts can refit it once)
  await expect(async () => {
    const a = await layout(page);
    await page.waitForTimeout(400);
    expect(JSON.stringify(await layout(page))).toBe(JSON.stringify(a));
  }).toPass({ timeout: 20_000 });
  return { page, api };
}

/** The grid as drawn: each card's label, whether its centre is inside the scroll box, the first row's cards, the bar. */
async function layout(page: Page) {
  return page.evaluate(() => {
    const sc = document.querySelector(".sg-dock .sg-scroll");
    const b = sc?.getBoundingClientRect();
    const cards = Array.from(document.querySelectorAll<HTMLElement>(".sg-dock .sg-grid > .sg-opt")).map((el) => {
      const r = el.getBoundingClientRect();
      const mid = r.top + r.height / 2;
      return { label: (el.querySelector(".sg-lb")?.textContent ?? "").trim(), top: Math.round(r.top), inside: !!b && mid >= b.top && mid <= b.bottom && mid >= 0 && mid <= innerHeight };
    });
    const firstTop = cards.length ? Math.min(...cards.map((c) => c.top)) : 0;
    const bar = document.querySelector<HTMLElement>(".sg-dock .sg-more");
    return { cards, firstRow: cards.filter((c) => Math.abs(c.top - firstTop) < 4).map((c) => c.label), bar: bar ? (bar.textContent ?? "").trim() : null };
  });
}

const posts = (api: FixtureApi, from = 0) => api.calls.filter((c) => c.method === "POST" && /answers$/.test(c.path)).map((c) => c.body as { item_id: string; value: unknown }).slice(from);

for (const size of SIZES) {
  test(`(H2) «Bilmiyorum» in the first visible row and the bar's count true, on every choice question: ${size.name}`, async ({ browser }) => {
    test.setTimeout(900_000);
    const report: string[] = [];
    for (const it of ITEMS) {
      const { page } = await openOn(browser, size, it);
      const l = await layout(page);
      const unknown = l.cards.find((c) => c.label === UNKNOWN);
      const hidden = l.cards.filter((c) => !c.inside).length;
      report.push(`${it.item_id}(${it.options.length}): hidden ${hidden}, bar ${l.bar ?? "-"}`);
      expect(unknown, `${it.item_id}: «Bilmiyorum» on the grid`).toBeDefined();
      expect(unknown?.inside, `${it.item_id}: «Bilmiyorum» visible without opening the bar`).toBe(true);
      expect(l.firstRow, `${it.item_id}: «Bilmiyorum» in the first row`).toContain(UNKNOWN);
      if (hidden > 0) expect(l.bar, `${it.item_id}: the bar names the ${hidden} hidden`).toBe(`Diğer seçenekler: ${hidden} tane daha`);
      else expect(l.bar === null || l.bar === "Diğer seçenekler", `${it.item_id}: no count when nothing is hidden`).toBe(true);
      await page.context().close();
    }
    test.info().annotations.push({ type: `grid fold ${size.name}`, description: report.join("; ") });
  });

  for (const c of [
    { item: "pain_location", words: ["Kalça"] },
    { item: "abd_location", words: ["Yan taraf, bele doğru"] },
    { item: "pain_sites", words: ["Bel", "Sağ yan (böğür)", "Sol yan (böğür)"] },
  ]) {
    for (const word of [...c.words, UNKNOWN]) {
      test(`(H2) ${c.item}: «${word}» reached (through the bar if hidden) and a touch tap answers it: ${size.name}`, async ({ browser }) => {
        test.setTimeout(150_000);
        const it = ITEMS.find((x) => x.item_id === c.item)!;
        const { page, api } = await openOn(browser, size, it);
        const target = page.locator(".sg-dock .sg-grid > .sg-opt").filter({ has: page.locator(".sg-lb", { hasText: new RegExp(`^${word.replace(/[()]/g, "\\$&")}$`) }) });
        await expect(target).toHaveCount(1);
        for (let i = 0; i < 40; i++) {
          const l = await layout(page);
          if (l.cards.find((x) => x.label === word)?.inside) break;
          expect(l.bar, `«${word}» hidden, so the bar is there`).not.toBeNull();
          const bar = await page.locator(".sg-dock .sg-more").boundingBox();
          await page.touchscreen.tap(bar!.x + bar!.width / 2, bar!.y + bar!.height / 2);
          await page.waitForTimeout(500);
        }
        expect((await layout(page)).cards.find((x) => x.label === word)?.inside, `«${word}» on screen`).toBe(true);
        await page.waitForTimeout(700); // the tap guard: the cards moved with the scroll
        const from = posts(api).length;
        const box = await target.boundingBox();
        await page.touchscreen.tap(box!.x + box!.width / 2, box!.y + box!.height / 2);
        const code = word === UNKNOWN ? "unknown" : it.options.find((o) => o.text_tr === word)!.code;
        if (it.kind === "multi_choice" && word !== UNKNOWN) {
          await expect(target).toHaveAttribute("aria-pressed", "true");
          await page.waitForTimeout(700);
          const done = page.locator(".sg-dock .sg-key--pri").first();
          const d = await done.boundingBox();
          await page.touchscreen.tap(d!.x + d!.width / 2, d!.y + d!.height / 2);
        }
        await expect.poll(() => posts(api, from).length, { timeout: 15_000, message: `«${word}» posted` }).toBeGreaterThanOrEqual(1);
        const p = posts(api, from)[0]!;
        expect(p.item_id).toBe(it.item_id);
        expect(Array.isArray(p.value) ? (p.value as unknown[]).includes(code) : p.value === code, `posted ${JSON.stringify(p.value)} for «${word}»`).toBe(true);
        await page.context().close();
      });
    }
  }
}

/** The pod's pain_sites: the body map (the question carries `body_map`), «Bilmiyorum» in the row under it. */
const MAP_UI = { picked: "{region} seçildi", unpicked: "{region} kaldırıldı", none_yet: "Henüz bir yer seçmediniz.", front: "Ön", back: "Arka", whole_figure: "Bütün vücut resmi", view_head: "Baş ve yüz", view_abdomen: "Karın", view_arm: "Kol", view_leg: "Bacak", view_hand: "El", view_foot: "Ayak", your_right: "Sağınız", your_left: "Solunuz", map_label: "Vücut resmi" };

async function openMap(browser: Browser, size: { width: number; height: number }): Promise<{ page: Page; api: FixtureApi }> {
  const it = ITEMS.find((x) => x.item_id === "pain_sites")!;
  const ctx = await browser.newContext({ viewport: { width: size.width, height: size.height }, deviceScaleFactor: 1, hasTouch: true, locale: "tr-TR", serviceWorkers: "block" });
  const page = await ctx.newPage();
  const api = new FixtureApi({ resumeAt: "question_1", firstQuestion: { ...question(it), body_map: { ui: MAP_UI } }, presentation: { host: { intro_lines: [] } }, collected: true } as Scenario);
  await api.install(page);
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), CONSENTS);
  await page.goto("/");
  await expect(page.locator(".sg-dock .bm-map")).toBeVisible({ timeout: 60_000 });
  await page.waitForTimeout(1500);
  return { page, api };
}
const onScreen = async (page: Page, sel: string) =>
  page.locator(sel).first().evaluate((el) => {
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.top >= 0 && r.bottom <= innerHeight && r.left >= 0 && r.right <= innerWidth;
  });

for (const size of SIZES) {
  test(`(H2) the body map (pain_sites on the pod): «Bilmiyorum» on screen and a touch tap answers it: ${size.name}`, async ({ browser }) => {
    test.setTimeout(150_000);
    const { page, api } = await openMap(browser, size);
    const unknown = page.locator(".sg-dock button", { hasText: /^Bilmiyorum$/ });
    await expect(unknown).toHaveCount(1);
    expect(await onScreen(page, ".sg-dock button:has-text('Bilmiyorum')"), "«Bilmiyorum» on screen without scrolling").toBe(true);
    await page.waitForTimeout(700);
    const b = (await unknown.boundingBox())!;
    await page.touchscreen.tap(b.x + b.width / 2, b.y + b.height / 2);
    await expect.poll(() => posts(api).length, { timeout: 15_000 }).toBeGreaterThanOrEqual(1);
    expect(posts(api)[0]).toMatchObject({ item_id: "pain_sites", value: "unknown" });
    await page.context().close();
  });

  for (const c of [
    { want: "bel", face: "back", re: "^bel_" },
    { want: "sag_yan", face: "back", re: "^yan_sag$" },
    { want: "sol_yan", face: "back", re: "^yan_sol$" },
  ]) {
    test(`(H2) the body map: the place for «${c.want}» on screen and a touch tap answers it: ${size.name}`, async ({ browser }) => {
      test.setTimeout(150_000);
      const { page, api } = await openMap(browser, size);
      // the whole figure from the back, then a point on screen the map's own hit test resolves to the place
      await page.evaluate((face) => {
        const mv = (window as unknown as { __bodyMap: { go: (s: object, o: object) => void } }).__bodyMap;
        mv.go({ view: "whole", face, side: "sag" }, { instant: true });
      }, c.face);
      await page.waitForTimeout(800);
      const at = await page.evaluate((re) => {
        const mv = (window as unknown as { __bodyMap: { hitAt: (x: number, y: number) => { code: string | null } | null } }).__bodyMap;
        const r = document.querySelector(".sg-dock .bm-map")!.getBoundingClientRect();
        const found: Record<string, [number, number][]> = {};
        for (let y = Math.max(0, r.top); y < Math.min(innerHeight, r.bottom); y += 4)
          for (let x = Math.max(0, r.left); x < Math.min(innerWidth, r.right); x += 4) {
            const h = mv.hitAt(x, y);
            if (h?.code) (found[h.code] ??= []).push([x, y]);
          }
        const key = Object.keys(found).find((k) => new RegExp(re).test(k));
        if (!key) return { key: null, codes: Object.keys(found).slice(0, 40) };
        const pts = found[key]!;
        return { key, pt: pts[Math.floor(pts.length / 2)]!, codes: [] as string[] };
      }, c.re);
      expect(at.key, `a place for «${c.want}» on screen (found: ${at.codes.join(", ")})`).not.toBeNull();
      await page.waitForTimeout(700);
      await page.touchscreen.tap(at.pt![0], at.pt![1]);
      await page.waitForTimeout(700);
      const done = page.locator(".sg-dock .sg-key--pri").last();
      await expect(done).toBeEnabled();
      expect(await onScreen(page, ".sg-dock .sg-key--pri >> nth=-1"), "«Tamam» on screen").toBe(true);
      const d = (await done.boundingBox())!;
      await page.touchscreen.tap(d.x + d.width / 2, d.y + d.height / 2);
      await expect.poll(() => posts(api).length, { timeout: 15_000 }).toBeGreaterThanOrEqual(1);
      const p = posts(api)[0]!;
      expect(p.item_id).toBe("pain_sites");
      expect(p.value as unknown[], `posted ${JSON.stringify(p.value)}`).toContain(c.want);
      await page.context().close();
    });
  }
}

for (const size of SIZES.slice(0, 2)) {
  test(`(H2) a tap while the bar scrolls the cards in posts nothing or the card under the finger, never a neighbour: ${size.name}`, async ({ browser }) => {
    test.setTimeout(150_000);
    const it = ITEMS.find((x) => x.item_id === "pain_location")!;
    const { page, api } = await openOn(browser, size, it);
    await page.evaluate(() => {
      const w = window as unknown as { __down: string | null };
      w.__down = null;
      document.addEventListener("pointerdown", (e) => (w.__down = ((e.target as Element).closest(".sg-opt")?.querySelector(".sg-lb")?.textContent ?? "").trim() || null), { capture: true });
    });
    const bar = (await page.locator(".sg-dock .sg-more").boundingBox())!;
    const first = (await page.locator(".sg-dock .sg-grid > .sg-opt").first().boundingBox())!;
    await page.touchscreen.tap(bar.x + bar.width / 2, bar.y + bar.height / 2);
    await page.waitForTimeout(120); // mid-scroll
    await page.touchscreen.tap(first.x + first.width / 2, first.y + first.height / 2);
    await page.waitForTimeout(1500);
    const down = await page.evaluate(() => (window as unknown as { __down: string | null }).__down);
    const p = posts(api);
    test.info().annotations.push({ type: "mid-scroll tap", description: `under finger «${down}», posted ${JSON.stringify(p.map((x) => x.value))}` });
    expect(p.length).toBeLessThanOrEqual(1);
    if (p.length === 1) expect(p[0]!.value, "only the card under the finger").toBe(it.options.find((o) => o.text_tr === down)?.code ?? (down === UNKNOWN ? "unknown" : "?"));
    await page.context().close();
  });
}
