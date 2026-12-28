import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { mkdirSync, readFileSync } from "node:fs";
import { FixtureApi, type Scenario } from "./fixtureApi";

/**
 * Owner 2026-12-26 (HF2-grid update): on the body-map question, when her voice cannot play, #425's replay key
 * («Dinle») stood under the map's chips row («Diğer» lay over it). It now stands first in the map's own controls row.
 * The voice is forced to fail (every play() is refused, not as a touch-wait), so the key always shows; asserted at the
 * three kiosk sizes: the key on screen inside the map's row, overlapping no chip, key or switch; «Dinle» plays the line
 * again; «Diğer» is picked by touch.
 */
type Item = { item_id: string; kind: string; label_tr: string; options: { code: string; text_tr: string }[] };
const ITEMS: Item[] = JSON.parse(readFileSync(new URL("./fixtures/choiceQuestions.json", import.meta.url), "utf8")).items;
const PAIN = ITEMS.find((x) => x.item_id === "pain_sites")!;
const CONSENTS = ["health_data_processing", "ai_processing_cross_border"];
const SIZES = [
  { name: "landscape kiosk 1280x800", width: 1280, height: 800 },
  { name: "landscape kiosk 1280x900", width: 1280, height: 900 },
  { name: "portrait kiosk 1080x1920", width: 1080, height: 1920 },
];
const MAP_UI = { picked: "{region} seçildi", unpicked: "{region} kaldırıldı", none_yet: "Henüz bir yer seçmediniz.", front: "Ön", back: "Arka", whole_figure: "Bütün vücut resmi", view_head: "Baş ve yüz", view_abdomen: "Karın", view_arm: "Kol", view_leg: "Bacak", view_hand: "El", view_foot: "Ayak", your_right: "Sağınız", your_left: "Solunuz", map_label: "Vücut resmi" };
const SHOTS = "replay-shots";

type Box = { l: number; t: number; r: number; b: number };
const meets = (a: Box, b: Box) => a.l < b.r - 0.5 && b.l < a.r - 0.5 && a.t < b.b - 0.5 && b.t < a.b - 0.5;

async function boxes(page: Page) {
  return page.evaluate(() => {
    const box = (el: Element) => {
      const r = el.getBoundingClientRect();
      return { l: r.left, t: r.top, r: r.right, b: r.bottom, w: r.width };
    };
    const all = (s: string) => Array.from(document.querySelectorAll(s)).map((el) => ({ ...box(el), name: (el.textContent ?? "").trim().slice(0, 30) })).filter((x) => x.w > 0);
    return { listen: all(".sg-listen"), others: all(".sg-dock .bm-chip, .sg-dock .bm-key, .sg-dock .bm-seg, .sg-dock .bm-back, .sg-dock .bm-none"), vw: innerWidth, vh: innerHeight };
  });
}

for (const size of SIZES) {
  test(`body map, her voice failed: «Dinle» in the map's controls row, clear of «Diğer» and the rest; both work: ${size.name}`, async ({ browser }) => {
    test.setTimeout(150_000);
    const ctx = await browser.newContext({ viewport: { width: size.width, height: size.height }, deviceScaleFactor: 1, hasTouch: true, locale: "tr-TR", serviceWorkers: "block" });
    const page = await ctx.newPage();
    // every play() refused (a failed clip, not a "touch first" refusal): the line is silent and keeps its «Dinle»
    await page.addInitScript(() => {
      const w = window as unknown as { __plays: number };
      w.__plays = 0;
      HTMLMediaElement.prototype.play = function () {
        w.__plays += 1;
        return Promise.reject(new DOMException("forced failure (e2e)", "NotSupportedError"));
      };
    });
    const q = { item_id: PAIN.item_id, kind: PAIN.kind, label_tr: PAIN.label_tr, tier: "T1", red_flag: false, allow_unknown: true, options: PAIN.options, body_map: { ui: MAP_UI } };
    const api = new FixtureApi({ resumeAt: "question_1", firstQuestion: q, presentation: { host: { intro_lines: [] } }, collected: true } as Scenario);
    await api.install(page);
    await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), CONSENTS);
    await page.goto("/");
    await expect(page.locator(".sg-dock .bm-map")).toBeVisible({ timeout: 60_000 });
    const listen = page.locator(".sg-listen");
    await expect(listen).toHaveCount(1, { timeout: 30_000 });
    await page.waitForTimeout(1500); // the dock and the key settle
    // it stands in the map's controls row (and not in her words' lane)
    await expect(page.locator(".sg-dock .bm-bar .bm-lead .sg-listen")).toBeVisible();
    await expect(page.locator(".sg-say .sg-listen")).toHaveCount(0);
    const B = await boxes(page);
    test.info().annotations.push({ type: `boxes ${size.name}`, description: JSON.stringify(B) });
    const k = B.listen[0]!;
    expect(k.l >= 0 && k.t >= 0 && k.r <= B.vw && k.b <= B.vh, "«Dinle» wholly on screen").toBe(true);
    for (const o of B.others) expect(meets(k, o), `«Dinle» over «${o.name}»`).toBe(false);
    // nothing in the row is crushed by it: the status line keeps a readable width, the chips keep theirs
    const squeezed = await page.evaluate(() =>
      Array.from(document.querySelectorAll<HTMLElement>(".sg-dock .bm-bar .bm-none, .sg-dock .bm-bar .bm-chip"))
        .filter((el) => el.getBoundingClientRect().width > 0 && el.getBoundingClientRect().width < 64)
        .map((el) => `${(el.textContent ?? "").trim()} ${Math.round(el.getBoundingClientRect().width)}px`),
    );
    expect(squeezed, "a squeezed status or chip beside «Dinle»").toEqual([]);
    mkdirSync(SHOTS, { recursive: true });
    await page.screenshot({ path: `${SHOTS}/replay-${size.width}x${size.height}.png` });
    // «Dinle» plays the line again
    const before = await page.evaluate(() => (window as unknown as { __plays: number }).__plays);
    const lb = await listen.boundingBox();
    await page.touchscreen.tap(lb!.x + lb!.width / 2, lb!.y + lb!.height / 2);
    await expect.poll(() => page.evaluate(() => (window as unknown as { __plays: number }).__plays), { timeout: 5_000, message: "«Dinle» tried her voice again" }).toBeGreaterThan(before);
    // «Diğer» (a whole-part key in the same row) is picked by touch
    const other = page.locator(".sg-dock .bm-key", { hasText: /^Diğer$/ });
    await expect(other).toBeVisible();
    await page.waitForTimeout(700);
    const ob = await other.boundingBox();
    await page.touchscreen.tap(ob!.x + ob!.width / 2, ob!.y + ob!.height / 2);
    await expect(page.locator('.sg-dock .bm-chip[data-code="diger"]')).toBeVisible();
    await page.screenshot({ path: `${SHOTS}/replay-diger-${size.width}x${size.height}.png` });
    // C-MED (2b784c508, the map gives up room for its question): the question whole above the tray, the map's
    // drawn height against its 15rem floor, every control of the map passing axe target-size, every region a tap reaches
    const m = await page.evaluate(() => {
      const stg = document.querySelector<HTMLElement>(".stg");
      const turn = document.querySelector<HTMLElement>(".sg-say .sg-say__turn");
      const tray = document.querySelector<HTMLElement>(".sg-dock > .sg-in");
      const map = document.querySelector<HTMLElement>(".sg-dock .bm-map");
      const bm = document.querySelector<HTMLElement>(".sg-dock .sg-bm");
      const rem = parseFloat(getComputedStyle(document.documentElement).fontSize) || 16;
      return {
        bmShort: stg?.style.getPropertyValue("--bm-short") || "0",
        bmIn: stg?.dataset.bm ?? "",
        mapH: map ? Math.round(map.getBoundingClientRect().height) : 0,
        bmH: bm ? Math.round(bm.getBoundingClientRect().height) : 0,
        floor: Math.round(15 * rem),
        hidden: turn ? turn.scrollHeight - turn.clientHeight : -1,
        gap: turn && tray ? Math.round(tray.getBoundingClientRect().top - turn.getBoundingClientRect().bottom) : 999,
      };
    });
    console.log(`MAPQ ${size.name} ${JSON.stringify(m)}`);
    expect(m.hidden, "her words cut in their box").toBeLessThanOrEqual(1);
    expect(m.gap, "the tray over her words").toBeGreaterThanOrEqual(0);
    expect(m.bmH, "the map under its 15rem floor").toBeGreaterThanOrEqual(m.floor - 1);
    const axe = await new AxeBuilder({ page }).include(".sg-dock").withRules(["target-size"]).analyze();
    expect(axe.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`), "target-size on the map").toEqual([]);
    // a tap lands when the map takes it for that region (the map's own record of the last tap, as bodyMapCoverage
    // reads it): picked, asked "which one?", or zoomed in on it first (a hand or a foot on a small figure)
    type BM = { lastTap: { leaf: string; code: string | null; zoom: string | null } | null; regionSizes: () => Record<string, { s: number }> };
    const codes = await page.locator(".sg-dock .sg-bm-r").evaluateAll((els) => els.map((el) => el.getAttribute("data-code") ?? ""));
    const sizes = await page.evaluate(() => (window as unknown as { __bodyMap: BM }).__bodyMap.regionSizes());
    console.log(`MAPQ-SIZES ${size.name} ${JSON.stringify(Object.fromEntries(Object.entries(sizes).map(([k, v]) => [k, Math.round(v.s)])))}`);
    const missed: string[] = [];
    const how: string[] = [];
    const how2: string[] = [];
    const regions = codes;
    for (const code of codes) {
      await expect(page.locator(".sg-dock .sg-bm")).toHaveAttribute("data-view", "whole");
      await page.waitForTimeout(700);
      const r = await page.locator(`.sg-dock .sg-bm-r[data-code="${code}"]`).boundingBox();
      if (!r) { missed.push(code); continue; }
      await page.evaluate(() => { (window as unknown as { __bodyMap: BM }).__bodyMap.lastTap = null; });
      await page.touchscreen.tap(r.x + r.width / 2, r.y + r.height / 2);
      await page.waitForTimeout(300);
      const t = await page.evaluate(() => (window as unknown as { __bodyMap: BM }).__bodyMap.lastTap);
      const picked = await page.locator(`.sg-dock .bm-chip[data-code="${code}"]`).count();
      const asked = await page.locator(".sg-dock .bm-pick").count();
      const ok = !!t && (t.code === code || !!t.zoom);
      how.push(`${code}:${t ? (t.zoom ? `zoom ${t.zoom}` : t.code) : "none"}${picked ? " picked" : ""}${asked ? " asked" : ""}`);
      if (!ok) missed.push(code);
      if (asked) await page.locator(".sg-dock .bm-pick button.is-near").click();
      if (t?.zoom) {
        // C-MED: a zoom counts only if the patient can then pick the part in the zoomed view (a second tap, once the
        // repeat guard after the zoom (1.6 s) has passed): picked, or asked which one; else it is a miss
        await page.waitForTimeout(2200);
        const side = code.endsWith("_sag") || code.startsWith("sag_") ? "sag" : code.endsWith("_sol") || code.startsWith("sol_") ? "sol" : "";
        const zt = await page.locator(".sg-dock .sg-bm-r").evaluateAll((els) => els.map((el) => { const r = el.getBoundingClientRect(); return { c: el.getAttribute("data-code") ?? "", x: r.left + r.width / 2, y: r.top + r.height / 2, w: r.width }; }).filter((r) => r.w > 0));
        const pick = zt.find((z) => z.c === code) ?? zt.find((z) => side && z.c.includes(side)) ?? zt[0];
        let res = "no target";
        let ok2 = false;
        if (pick) {
          await page.evaluate(() => { (window as unknown as { __bodyMap: BM }).__bodyMap.lastTap = null; });
          await page.touchscreen.tap(pick.x, pick.y);
          await page.waitForTimeout(400);
          const t2 = await page.evaluate(() => (window as unknown as { __bodyMap: BM }).__bodyMap.lastTap);
          const picked2 = await page.locator(`.sg-dock .bm-chip[data-code="${pick.c}"]`).count();
          const asked2 = await page.locator(".sg-dock .bm-pick").count();
          ok2 = !!t2 && !t2.zoom && t2.code === pick.c && (picked2 > 0 || asked2 > 0);
          res = `${pick.c}:${t2 ? (t2.zoom ? `zoom ${t2.zoom}` : t2.code) : "none"}${picked2 ? " picked" : ""}${asked2 ? " asked" : ""}`;
          if (asked2) await page.locator(".sg-dock .bm-pick button.is-near").click();
        }
        how2.push(`${code} -> ${res}`);
        if (!ok2) missed.push(`${code} (zoom, not picked)`);
        await page.locator(".sg-dock .bm-back").click();
      }
    }
    console.log(`MAPQ-HOW ${size.name} ${JSON.stringify(how)}`);
    console.log(`MAPQ-HOW-2 ${size.name} ${JSON.stringify(how2)}`);
    console.log(`MAPQ-TAPS ${size.name} regions ${regions.length} missed ${JSON.stringify(missed)}`);
    // C-MED (the map's cap): what it may give up and still have every region hit; logged only, the hook's own
    // value is put back after
    const own = await page.evaluate(() => document.querySelector<HTMLElement>(".stg")?.style.getPropertyValue("--bm-short") ?? "");
    for (const px of [0, 16, 32, 48, 64, 80, 96]) {
      await page.evaluate((v) => document.querySelector<HTMLElement>(".stg")?.style.setProperty("--bm-short", `${v}px`), px);
      await page.waitForTimeout(400);
      const sw = await page.locator(".sg-dock .sg-bm-r").evaluateAll((els) =>
        els.map((el) => { const r = el.getBoundingClientRect(); return { code: el.getAttribute("data-code") ?? "", x: r.left + r.width / 2, y: r.top + r.height / 2, w: Math.round(r.width), h: Math.round(r.height) }; }).filter((r) => r.w > 0),
      );
      const hit = await page.evaluate((rs) => rs.filter((r) => { const t = document.elementFromPoint(r.x, r.y); return !t || !(t as HTMLElement).closest(`.sg-bm-r[data-code="${r.code}"]`); }).map((r) => `${r.code}:${r.w}x${r.h}@${Math.round(r.x)},${Math.round(r.y)}`), sw);
      const bmH = await page.evaluate(() => Math.round(document.querySelector(".sg-dock .sg-bm")?.getBoundingClientRect().height ?? 0));
      const sz = await page.evaluate(() => Object.fromEntries(Object.entries((window as unknown as { __bodyMap: { regionSizes: () => Record<string, { s: number }> } }).__bodyMap.regionSizes()).map(([k, v]) => [k, Math.round(v.s)])));
      console.log(`MAPQ-SWEEP ${size.name} short ${px} bmH ${bmH} regions ${sw.length} notOnTop ${JSON.stringify(hit)} sizes ${JSON.stringify(sz)}`);
    }
    await page.evaluate((v) => { const s = document.querySelector<HTMLElement>(".stg"); if (v) s?.style.setProperty("--bm-short", v); else s?.style.removeProperty("--bm-short"); }, own);
    expect(missed, "a region a tap does not reach").toEqual([]);
    await page.screenshot({ path: `${SHOTS}/replay-end-${size.width}x${size.height}.png` });
    await ctx.close();
  });
}
