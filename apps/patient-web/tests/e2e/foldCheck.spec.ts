import { expect, test } from "@playwright/test";
import { FixtureApi, type Scenario } from "./fixtureApi";

/** PROOF ONLY (C-UI, never merged): where the in-grid «Bilmiyorum» sits against the viewport on 450dc4af. */
const CONSENTS = ["health_data_processing", "ai_processing_cross_border"];
const OPTS = ["Baskı", "Yanma", "Zonklama", "Batma", "Sıkışma", "Kramp"].map((t, i) => ({ code: `o${i}`, text_tr: t }));
for (const n of [3, 5, 6]) {
  for (const size of [
    { w: 1280, h: 800 },
    { w: 1280, h: 900 },
    { w: 1080, h: 1920 },
  ]) {
    test(`fold: ${n} options + «Bilmiyorum» at ${size.w}x${size.h}`, async ({ browser }) => {
      test.setTimeout(120_000);
      const ctx = await browser.newContext({ viewport: { width: size.w, height: size.h }, deviceScaleFactor: 1, hasTouch: true, locale: "tr-TR", serviceWorkers: "block" });
      const page = await ctx.newPage();
      const q = { item_id: "pain_kind", kind: "single_choice", label_tr: "Ağrı nasıl bir ağrı", tier: "T2", red_flag: false, allow_unknown: true, options: OPTS.slice(0, n) };
      await new FixtureApi({ resumeAt: "question_1", firstQuestion: q, presentation: { host: { intro_lines: [] } }, collected: true } as Scenario).install(page);
      await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), CONSENTS);
      await page.goto("/");
      await expect(page.locator(".sg-dock .sg-opt").first()).toBeVisible({ timeout: 60_000 });
      await page.waitForTimeout(2500);
      const m = await page.evaluate(() => {
        const box = (el: Element | null) => {
          if (!el) return null;
          const r = el.getBoundingClientRect();
          return { top: Math.round(r.top), bottom: Math.round(r.bottom), left: Math.round(r.left), h: Math.round(r.height) };
        };
        const scrollers = Array.from(document.querySelectorAll<HTMLElement>("*"))
          .filter((e) => {
            const cs = getComputedStyle(e);
            return /(auto|scroll)/.test(cs.overflowY) && e.scrollHeight > e.clientHeight + 2;
          })
          .map((e) => ({ el: e.tagName.toLowerCase() + (e.className && typeof e.className === "string" ? "." + e.className.trim().split(/\s+/).slice(0, 3).join(".") : ""), scrollH: e.scrollHeight, clientH: e.clientHeight, contains: !!e.querySelector(".sg-opt--quiet") }));
        const quiet = document.querySelector(".sg-dock .sg-opt--quiet");
        const quietTxt = quiet?.textContent?.trim() ?? null;
        const qr = quiet?.getBoundingClientRect();
        const atCentre = qr ? document.elementFromPoint(qr.left + qr.width / 2, Math.min(qr.top + qr.height / 2, innerHeight - 1)) : null;
        const cue = Array.from(document.querySelectorAll<HTMLElement>(".sg-more, .sg-optfoot, [class*='fade'], [class*='scroll'], [class*='more']")).filter((e) => e.getBoundingClientRect().height > 0).map((e) => ({ cls: e.className, text: (e.textContent ?? "").trim().slice(0, 40), box: (() => { const r = e.getBoundingClientRect(); return { top: Math.round(r.top), h: Math.round(r.height) }; })() }));
        return {
          viewport: { w: innerWidth, h: innerHeight },
          doc: { scrollH: document.documentElement.scrollHeight, clientH: document.documentElement.clientHeight },
          quietTxt,
          quiet: box(quiet),
          quietFullyVisible: !!qr && qr.top >= 0 && qr.bottom <= innerHeight,
          quietPartlyVisible: !!qr && qr.top < innerHeight && qr.bottom > 0,
          hitAtCentreIsQuiet: !!atCentre && !!quiet && quiet.contains(atCentre),
          dock: box(document.querySelector(".sg-dock")),
          tiles: Array.from(document.querySelectorAll(".sg-dock .sg-opt")).map((e) => box(e)),
          scrollers,
          cue,
        };
      });
      console.log(`FOLD n=${n} ${size.w}x${size.h} ${JSON.stringify(m)}`);
      await page.screenshot({ path: `fold-shots/fold-${n}opt-${size.w}x${size.h}.png` });
      await ctx.close();
    });
  }
}
