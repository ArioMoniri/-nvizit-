import { mkdirSync } from "node:fs";
import { expect, test } from "@playwright/test";
import { FixtureApi, type Lang } from "./fixtureApi";

/**
 * Her words beside the summary inspector on a square or narrow landscape screen (v1.0.1; v1.0.0 known issue,
 * designRegression 960x960 "19-collected-sheet": the inspector's 320 px floor reached into her words' column and
 * covered the end of the question). C-MED's pins: at 960x960 and every width up to 1143 px, in Turkish, Arabic,
 * Russian and English, with the inspector open, (1) none of the question is hidden (it wraps instead) and her words
 * end at least 8 px before the inspector; (2) the inspector stays fully usable (every control on screen and the
 * one a tap there reaches); (3) the booth's sizes are unchanged (her words' column is 27vw there, as before).
 */
const NARROW = [
  { width: 960, height: 960 },
  { width: 1024, height: 768 },
  { width: 1080, height: 810 },
  { width: 1143, height: 900 },
];
const BOOTH = [
  { width: 1280, height: 800 },
  { width: 1440, height: 900 },
  { width: 1920, height: 1080 },
];
const LANGS: Lang[] = ["tr", "ar", "ru", "en"];
const SHOTS = "sheet-column-shots";
mkdirSync(SHOTS, { recursive: true });

// the two inspectors over a question: the summary (the journey capsule) and the reading speed with the way to finish
// early (its round key; designRegression's 19-collected-sheet opened this one: the first key of the top row)
const SHEETS = [
  { name: "summary", open: ".sg-top .sg-bar button" },
  { name: "tools", open: ".sg-top .sg-pace button" },
] as const;

for (const size of [...NARROW, ...BOOTH]) {
  for (const lang of LANGS) {
   for (const sh of SHEETS) {
    const booth = BOOTH.includes(size);
    test(`her words beside the ${sh.name} inspector: ${size.width}x${size.height}, ${lang}`, async ({ browser }) => {
      const ctx = await browser.newContext({ viewport: size, deviceScaleFactor: 1, hasTouch: true, locale: "tr-TR", timezoneId: "Europe/Istanbul", serviceWorkers: "block" });
      const page = await ctx.newPage();
      await new FixtureApi({ resumeAt: "question_3", presentation: { host: { intro_lines: [] } }, collected: true, language: lang }).install(page);
      await page.addInitScript(() => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(["health_data_processing", "ai_processing_cross_border"])));
      await page.goto("/");
      await expect(page.locator(".sg-dock .sg-opt").first()).toBeVisible({ timeout: 60_000 });
      // the question itself (her lead line, "Kaldığımız yerden devam edelim", comes first)
      await page.waitForFunction(() => /[?؟]\s*$/.test(document.querySelector(".sg-say .sg-line")?.textContent?.trim() ?? ""), null, { timeout: 30_000 });
      await page.locator(sh.open).first().click();
      // (the summary may open on her notepad instead, where her words step back by design: nothing beside it to check)
      const opened = await page.locator(".stg[data-sheet]").waitFor({ timeout: 10_000 }).then(() => "sheet", async () => ((await page.locator(".stg[data-notepad]").count()) ? "notepad" : "none"));
      if (opened === "notepad") {
        console.log(`SHEETCOL ${size.width}x${size.height} ${lang} ${sh.name} notepad`);
        await ctx.close();
        return;
      }
      expect(opened, "the inspector opens").toBe("sheet");
      // the inspector and her words settled (the inspector slides in, her words step aside)
      await page.waitForTimeout(900);
      await page.screenshot({ path: `${SHOTS}/${size.width}x${size.height}-${lang}-${sh.name}.png` });
      const m = await page.evaluate(() => {
        const say = document.querySelector<HTMLElement>(".sg-say")!.getBoundingClientRect();
        const line = document.querySelector<HTMLElement>(".sg-say .sg-line")!;
        const turn = document.querySelector<HTMLElement>(".sg-say .sg-say__turn");
        const sheet = document.querySelector<HTMLElement>(".sg-sheet")!.getBoundingClientRect();
        const rtl = getComputedStyle(document.querySelector(".stg")!).direction === "rtl";
        // the words' own extent (the line's text, as laid out), not only their column
        const range = document.createRange();
        range.selectNodeContents(line);
        const text = [...range.getClientRects()].filter((r) => r.width > 0);
        const textL = Math.min(...text.map((r) => r.left));
        const textR = Math.max(...text.map((r) => r.right));
        // every control of the inspector: on screen, and the one a tap at its centre reaches
        const controls = [...document.querySelectorAll<HTMLElement>(".sg-sheet button, .sg-sheet [role='button'], .sg-sheet a")]
          .filter((b) => b.getClientRects().length > 0)
          .map((b) => {
            // (the inspector scrolls: each control brought into its view first, as a patient would)
            b.scrollIntoView({ block: "nearest", inline: "nearest" });
            const r = b.getBoundingClientRect();
            const x = (r.left + r.right) / 2;
            const y = (r.top + Math.min(r.bottom, innerHeight - 1)) / 2;
            const onScreen = r.left >= 0 && r.right <= innerWidth + 0.5 && r.top >= 0 && r.bottom <= innerHeight + 0.5;
            const hit = document.elementFromPoint(x, Math.min(y, innerHeight - 1));
            return { label: (b.textContent || b.getAttribute("aria-label") || "").trim().slice(0, 30), onScreen, reached: !!hit && (hit === b || b.contains(hit)) };
          });
        return {
          vw: innerWidth,
          rtl,
          sayW: say.width,
          // her words to the inspector: the column's edge, and the text's own edge
          gapCol: rtl ? say.left - sheet.right : sheet.left - say.right,
          gapText: rtl ? textL - sheet.right : sheet.left - textR,
          // the question cut: clamped lines (height) or an ellipsis (width), and the turn's overflow
          cutH: line.scrollHeight - line.clientHeight,
          cutW: line.scrollWidth - line.clientWidth,
          turnCut: turn ? turn.scrollHeight - turn.clientHeight : 0,
          // diagnostics: what bounds her words' box (useStageLayout's --cap, her place, the box's own limits)
          diag: (() => {
            const st = document.querySelector<HTMLElement>(".stg");
            const cs = turn ? getComputedStyle(turn) : null;
            const sayEl = document.querySelector<HTMLElement>(".sg-say");
            const viva = document.querySelector<HTMLElement>(".sg-viva");
            const r = (e: Element | null | undefined) => (e ? [Math.round(e.getBoundingClientRect().left), Math.round(e.getBoundingClientRect().top), Math.round(e.getBoundingClientRect().right), Math.round(e.getBoundingClientRect().bottom)] : null);
            return { cap: st?.style.getPropertyValue("--cap"), peek: st?.dataset.peek ?? null, maxH: cs?.maxHeight, sh: turn?.scrollHeight, ch: turn?.clientHeight, say: r(sayEl), sayMaxH: sayEl ? getComputedStyle(sayEl).maxHeight : null, turn: r(turn), viva: r(viva), vivaVis: viva ? getComputedStyle(viva).visibility : null, long: turn?.classList.contains("is-long") ?? null };
          })(),
          lines: Math.round(line.getBoundingClientRect().height / parseFloat(getComputedStyle(line).lineHeight || "1")),
          line: (line.textContent ?? "").slice(0, 60),
          controls,
        };
      });
      console.log(`SHEETCOL ${size.width}x${size.height} ${lang} ${sh.name} ${JSON.stringify(m)}`);
      // (1) the question whole, wrapped, 8 px or more before the inspector
      expect(m.cutH, "the question: no line clamped away").toBeLessThanOrEqual(1);
      expect(m.cutW, "the question: no ellipsis").toBeLessThanOrEqual(1);
      expect(m.turnCut, "her words: none hidden").toBeLessThanOrEqual(1);
      expect(m.gapText, "her words end 8 px or more before the inspector").toBeGreaterThanOrEqual(8);
      expect(m.gapCol, "her column ends 8 px or more before the inspector").toBeGreaterThanOrEqual(8);
      // (2) the inspector fully usable
      expect(m.controls.length, "the inspector's controls").toBeGreaterThan(0);
      for (const c of m.controls) expect(c.onScreen && c.reached, `the inspector's control "${c.label}": on screen and reached by a tap`).toBe(true);
      // (3) the booth's sizes unchanged: her column 27vw, as before the fix
      if (booth) expect(Math.abs(m.sayW - 0.27 * m.vw), "the booth: her column 27vw, unchanged").toBeLessThanOrEqual(1);
      await ctx.close();
    });
   }
  }
}
