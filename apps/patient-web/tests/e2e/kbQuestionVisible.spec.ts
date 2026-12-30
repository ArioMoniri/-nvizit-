import { mkdirSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { expect, test, type Page } from "@playwright/test";
import { FixtureApi, type Lang, type Scenario } from "./fixtureApi";

/**
 * Owner 2026-12-26 (HF2-grid update, C-MED H2): on a landscape screen with the on-screen keyboard up, the question
 * is ALWAYS whole above the keyboard sheet: the speaker's chip unclipped, every line of the question, the field, no
 * scroll; the words shrink or wrap, never cut; the sheet and the words centred. Asked with the longest signed
 * number question (onset_months_count) in Turkish, Arabic and Russian, with her voice failed (so the «Dinle» under
 * the words takes its room too: the worst case), at the kiosk and laptop landscape sizes. Portrait and the phone
 * are shot to show them unchanged.
 */
// her visible figure inside her clip square (as mascotClear.spec.ts): head (hair to chin) and torso (chin to the fade)
const HOST = (JSON.parse(readFileSync(fileURLToPath(new URL("../../public/stage/clips/manifest.json", import.meta.url)), "utf8")) as {
  characters: Record<"host", { head: number; chin: number; half: number; body: number }>;
}).characters.host;
const CONSENTS = ["health_data_processing", "ai_processing_cross_border"];
const TEXT: Record<"tr" | "ar" | "ru", { text: string; unit: string }> = {
  tr: { text: "Yaklaşık kaç ay önce başladı? Bir yıldan uzunsa, yılı aya çevirmeden de söyleyebilirsiniz.", unit: "ay" },
  ar: { text: "قبل كم شهرًا تقريبًا بدأت الشكوى؟ إن كانت أكثر من سنة، يمكنكم ذكرها بالسنوات.", unit: "شهر" },
  ru: { text: "Примерно сколько месяцев назад это началось? Если больше года, можно назвать срок в годах.", unit: "месяцев" },
};
const LANDSCAPE = [
  { name: "landscape kiosk 1280x800", width: 1280, height: 800 },
  { name: "landscape kiosk 1280x900", width: 1280, height: 900 },
  { name: "laptop 1440x900", width: 1440, height: 900 },
  { name: "landscape kiosk 1920x1080", width: 1920, height: 1080 },
];
const OTHER = [
  { name: "portrait kiosk 1080x1920", width: 1080, height: 1920 },
  { name: "phone 390x844", width: 390, height: 844 },
];
const SHOTS = "kbq-shots";

async function open(page: Page, lang: "tr" | "ar" | "ru") {
  // her voice fails (a refused clip, not a touch-wait): the line keeps its «Dinle»
  await page.addInitScript(() => {
    HTMLMediaElement.prototype.play = function () {
      return Promise.reject(new DOMException("forced failure (e2e)", "NotSupportedError"));
    };
  });
  const q = { item_id: "onset_months_count", kind: "number", text_tr: TEXT[lang].text, options: [], unit: { code: "month", text_tr: TEXT[lang].unit }, allow_skip: true, allow_unknown: true, tier: "T2", clip_url: null, group_id: null };
  const api = new FixtureApi({ resumeAt: "question_1", firstQuestion: q, presentation: { host: { intro_lines: [] } }, collected: true, language: lang as Lang } as Scenario);
  await api.install(page);
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), CONSENTS);
  await page.goto("/");
  await expect(page.locator(".sg-line")).toContainText(TEXT[lang].text.slice(0, 12), { timeout: 60_000 });
}

for (const size of LANDSCAPE) {
  for (const lang of ["tr", "ar", "ru"] as const) {
    test(`keyboard up: the whole question above the sheet, centred: ${size.name}, ${lang}`, async ({ browser }) => {
      test.setTimeout(120_000);
      const ctx = await browser.newContext({ viewport: { width: size.width, height: size.height }, deviceScaleFactor: 1, hasTouch: true, locale: "tr-TR", serviceWorkers: "block" });
      const page = await ctx.newPage();
      // diagnostics (C-UI): each font face as it loads, with its time from navigation
      await page.addInitScript(() => {
        const log: string[] = [];
        (window as unknown as { __fl: string[] }).__fl = log;
        document.fonts.addEventListener("loadingdone", (e) => {
          for (const f of (e as FontFaceSetLoadEvent).fontfaces) log.push(`${Math.round(performance.now())} ${f.family} ${f.weight}`);
        });
        new MutationObserver((ms) => {
          for (const m of ms) {
            const e = m.target as HTMLElement;
            if (e.classList?.contains("stg")) log.push(`${Math.round(performance.now())} ${m.attributeName}=${e.hasAttribute(m.attributeName!) ? "on" : "off"}`);
          }
        }).observe(document, { subtree: true, attributes: true, attributeFilter: ["data-island", "data-tip", "data-isl-row", "data-kb"] });
        let lastF = "";
        const fr = () => {
          const st = document.querySelector<HTMLElement>(".stg");
          const say = document.querySelector<HTMLElement>(".sg-say");
          const turn = document.querySelector<HTMLElement>(".sg-say .sg-say__turn");
          const sh = document.querySelector<HTMLElement>(".sg-dock.is-kb");
          if (st && say && turn && st.hasAttribute("data-kb")) {
            const f = `data-F top${Math.round(say.getBoundingClientRect().top)} hid${turn.scrollHeight - turn.clientHeight} cap${parseInt(st.style.getPropertyValue("--cap")) || 0} fit${st.style.getPropertyValue("--say-fit")} sheet${sh ? Math.round(sh.getBoundingClientRect().top) : -1} lend${st.style.getPropertyValue("--kb-lend")} echo${say.querySelector<HTMLElement>(".sg-echo")?.offsetHeight ?? -1} in${document.querySelector<HTMLElement>(".sg-dock:not(.is-gone) > .sg-in")?.offsetHeight ?? -1} db${Math.round(document.querySelector<HTMLElement>(".sg-dock:not(.is-gone)")?.getBoundingClientRect().bottom ?? -1)} sy${Math.round(scrollY)} stg${Math.round(st.getBoundingClientRect().top)} ot${say.offsetTop} hd${document.querySelector(".sg-heard:not(.is-gone)") ? 1 : 0} kbf${st.style.getPropertyValue("--kbf")} n${turn.scrollHeight} mx${Math.round(parseFloat(getComputedStyle(turn).maxHeight) || -1)} L${(() => { const l = say.querySelector<HTMLElement>(".sg-listen"); return l ? l.offsetHeight + (parseFloat(getComputedStyle(l).marginTop) || 0) : 0; })()} alt${say.querySelector(".sg-alt--inline:not(.sg-listen)") ? 1 : 0} V${(() => { const v = document.querySelector<HTMLElement>(".sg-viva:not(.sg-rest)"); if (!v) return "-"; const b = v.getBoundingClientRect(); const c = getComputedStyle(v); return `${Math.round(b.left)},${Math.round(b.top)},${Math.round(b.width)},o${Number(c.opacity).toFixed(2)},${c.visibility[0]}`; })()} Q${(() => { const q = document.querySelector<HTMLElement>(".sg-say .sg-line"); if (!q) return "-"; const b = q.getBoundingClientRect(); return `${Math.round(b.left)},${Math.round(b.right)},${Math.round(b.top)},${Math.round(b.bottom)}`; })()}`;
            if (f !== lastF) { log.push(`${Math.round(performance.now())} ${f}`); lastF = f; }
          }
          requestAnimationFrame(fr);
        };
        requestAnimationFrame(fr);
      });
      page.on("console", (m) => { if (m.text().startsWith("FL ")) console.log(m.text()); });
      await open(page, lang);
      const field = page.locator(".sg-field");
      await expect(field).toBeVisible({ timeout: 30_000 });
      const fb = await field.boundingBox();
      // From the tap on, every frame for 2.5 s: her words' size (--say-fit) and their scroll. No dip below where it
      // settles (a jump the patient sees: C-VIVA run 52023237563, 0.6 for a second, then back) and, once the sheet
      // is up (0.8 s), never a scroll.
      // And (C-MED, since her words' room is now read without her): her figure never over the question, settled or
      // on her way, from the tap on: her figure box (manifest, as below) never meets the question's box while she shows.
      const trace = page.evaluate(
        (a) =>
          new Promise<{ n: number; minFit: number; endFit: number; lateScroll: number; firstFits: string; overlap: number; overlapAt: number; waitHidden: number; waitGap: number; wait: string; maxLend: number; endLend: number; listenBad: number }>((done) => {
            const t0 = performance.now();
            (window as unknown as { __t0: number }).__t0 = Math.round(t0);
            // C-MED (fc7218577, the fit waits for the room to stand still): every frame of the first 0.8 s, how much of
            // her words is out of sight (scrollHeight over clientHeight: a cut line) and how far the column's foot (her
            // words, the «Dinle») stands above the keyboard sheet (negative: under it). Logged, side by side with before.
            // and (C-MED, 892c28fed) the px lent to her words' box past the room (--kb-lend), and frames where the «Dinle»
            // is not wholly on screen or not what a tap at its centre reaches
            let maxLend = 0;
            let listenBad = 0;
            let waitHidden = 0;
            let waitGap = 1e9;
            const wait: string[] = [];
            let minFit = 1;
            let lateScroll = 0;
            let overlap = 0;
            let overlapAt = -1;
            const seen: string[] = [];
            const f = () => {
              const root = document.querySelector<HTMLElement>(".stg");
              const turn = document.querySelector<HTMLElement>(".sg-say .sg-say__turn");
              const fit = parseFloat(root?.style.getPropertyValue("--say-fit") || "1");
              const t = performance.now() - t0;
              minFit = Math.min(minFit, fit);
              const viva = document.querySelector<HTMLElement>(".sg-viva:not(.sg-rest)");
              const line = document.querySelector<HTMLElement>(".sg-say .sg-line");
              if (viva && line) {
                const cs = getComputedStyle(viva);
                const r = viva.getBoundingClientRect();
                if (cs.visibility !== "hidden" && parseFloat(cs.opacity) > 0.05 && r.width > 0) {
                  const z = r.width;
                  const cx = r.left + z / 2;
                  const w = Math.max(a.half, a.body) * z;
                  const fl = cx - w, fr = cx + w, ft = r.top + a.head * z, fb = r.top + 0.94 * z;
                  const q = line.getBoundingClientRect();
                  const ox = Math.min(fr, q.right) - Math.max(fl, q.left);
                  const oy = Math.min(fb, q.bottom) - Math.max(ft, q.top);
                  if (ox > 1 && oy > 1 && ox * oy > overlap) {
                    overlap = ox * oy;
                    overlapAt = Math.round(t);
                  }
                }
              }
              if (t > 800 && turn) lateScroll = Math.max(lateScroll, turn.scrollHeight - turn.clientHeight);
              const sheet = document.querySelector<HTMLElement>(".sg-dock.is-kb");
              if (t <= 800 && turn) {
                const hidden = turn.scrollHeight - turn.clientHeight;
                const listen = document.querySelector<HTMLElement>(".sg-say .sg-listen");
                const foot = Math.max(turn.getBoundingClientRect().bottom, listen ? listen.getBoundingClientRect().bottom : 0);
                const gap = sheet && sheet.getBoundingClientRect().height > 0 ? sheet.getBoundingClientRect().top - foot : 999;
                waitHidden = Math.max(waitHidden, hidden);
                waitGap = Math.min(waitGap, gap);
                const lend = parseFloat(root?.style.getPropertyValue("--kb-lend") || "0");
                maxLend = Math.max(maxLend, lend);
                // (its own fade-in, stage.css sg-listen-in, keeps it hidden for its first 0.4 s: counted once it shows)
                if (listen && getComputedStyle(listen).visibility !== "hidden") {
                  const lr = listen.getBoundingClientRect();
                  const at = document.elementFromPoint((lr.left + lr.right) / 2, (lr.top + lr.bottom) / 2);
                  if (lr.top < 0 || lr.bottom > innerHeight || lr.height <= 0 || !(at && listen.contains(at)) || (sheet && lr.bottom > sheet.getBoundingClientRect().top)) listenBad++;
                }
                wait.push(`${Math.round(t)}:${fit}:${hidden}:${Math.round(gap)}:${lend}`);
              }
              const tag = `${Math.round(t)}:${fit}`;
              if (seen.length < 12 && !seen.some((x) => x.endsWith(`:${fit}`))) seen.push(tag);
              if (t < 2500) requestAnimationFrame(f);
              else done({ n: seen.length, minFit, endFit: fit, lateScroll, firstFits: seen.join(" "), overlap: Math.round(overlap), overlapAt, waitHidden, waitGap: Math.round(waitGap), wait: wait.join(" "), maxLend, endLend: parseFloat(root?.style.getPropertyValue("--kb-lend") || "0"), listenBad });
            };
            requestAnimationFrame(f);
          }),
        HOST,
      );
      await page.touchscreen.tap(fb!.x + fb!.width / 2, fb!.y + fb!.height / 2);
      await expect(page.locator(".sg-dock.is-kb .sg-osk")).toBeVisible({ timeout: 15_000 });
      if (lang === "tr") for (const k of ["1", "0", "0"]) await page.locator(`.sg-osk .sg-key[data-k="${k}"]`).click();
      const tr = await trace; // the sheet's slide, her step aside, the layout's passes
      const { wait, ...rest } = tr;
      console.log(`KBQ-TURN ${JSON.stringify(await page.evaluate(() => {
        const t = document.querySelector<HTMLElement>(".sg-say .sg-say__turn");
        if (!t) return null;
        const kids = [...t.querySelectorAll<HTMLElement>("*")].filter((e) => e.parentElement === t || e.parentElement?.parentElement === t).map((e) => ({ c: e.className.toString().slice(0, 60), h: Math.round(e.getBoundingClientRect().height), d: getComputedStyle(e).display, o: getComputedStyle(e).opacity, pos: getComputedStyle(e).position, tx: (e.textContent ?? "").slice(0, 40) }));
        const st = document.querySelector<HTMLElement>(".stg"); const R = (e: Element | null) => (e ? [Math.round(e.getBoundingClientRect().left), Math.round(e.getBoundingClientRect().top), Math.round(e.getBoundingClientRect().right), Math.round(e.getBoundingClientRect().bottom)] : null);
        const W = window as unknown as { __fl?: string[]; __t0?: number }; return { t0: W.__t0 ?? null, muts: (W.__fl ?? []).filter((x) => x.includes("data-")).map((x) => { const [t, ...r] = x.split(" "); return `${Number(t) - (W.__t0 ?? 0)} ${r.join(" ")}`; }), island: st?.hasAttribute("data-island") ?? null, tip: st?.hasAttribute("data-tip") ?? null, islRow: st?.hasAttribute("data-isl-row") ?? null, tipText: document.querySelector("[data-testid=mic-reason]")?.textContent ?? null, notch: (document.querySelector(".sg-chip.sg-notch")?.textContent ?? "").slice(0, 40), peek: st?.dataset.peek ?? null, kb: st?.dataset.kb ?? null, say: R(document.querySelector(".sg-say")), turnR: R(t), viva: R(document.querySelector(".sg-viva:not(.sg-rest)")), vivaVis: getComputedStyle(document.querySelector(".sg-viva:not(.sg-rest)") ?? document.body).visibility, sheet: R(document.querySelector(".sg-dock.is-kb")), lend: st?.style.getPropertyValue("--kb-lend"), maxH: getComputedStyle(t).maxHeight, sh: t.scrollHeight, ch: t.clientHeight, cap: document.querySelector<HTMLElement>(".stg")?.style.getPropertyValue("--cap"), fit: document.querySelector<HTMLElement>(".stg")?.style.getPropertyValue("--say-fit"), kids };
      }))}`);
      console.log(`KBQ-TRACE ${size.name} ${lang} ${JSON.stringify(rest)}`);
      console.log(`KBQ-WAIT ${size.name} ${lang} t:fit:hidden:gap:lend ${wait}`);
      expect(tr.minFit, "her words dipped smaller than where they settle (a jump)").toBeGreaterThanOrEqual(tr.endFit - 0.02);
      expect(tr.lateScroll, "her words scrolled after the sheet was up").toBeLessThanOrEqual(1);
      expect(tr.overlap, `her figure over the question (${tr.overlap} px² at ${tr.overlapAt} ms after the tap)`).toBe(0);
      // Settled and holding: over 1.5 s (a sample each frame) the fit (--kbf, --say-fit) never moves and her words
      // never scroll, so no moment of a swing shows a cut line (C-VIVA run 52022244744: Arabic, a size that moved).
      const hold = await page.evaluate(
        () =>
          new Promise<{ n: number; moves: number; maxScroll: number; kbf: string; fit: string; cap: string; client: number; scroll: number; font: string }>((done) => {
            const root = document.querySelector<HTMLElement>(".stg")!;
            const turn = document.querySelector<HTMLElement>(".sg-say .sg-say__turn");
            const read = () => `${root.style.getPropertyValue("--kbf")}|${root.style.getPropertyValue("--say-fit")}`;
            let last = read();
            let n = 0;
            let moves = 0;
            let maxScroll = 0;
            const end = performance.now() + 1500;
            const f = () => {
              n++;
              const now = read();
              if (now !== last) moves++;
              last = now;
              if (turn) maxScroll = Math.max(maxScroll, turn.scrollHeight - turn.clientHeight);
              if (performance.now() < end) requestAnimationFrame(f);
              else {
                const [kbf, fit] = now.split("|");
                done({ n, moves, maxScroll, kbf: kbf ?? "", fit: fit ?? "", cap: root.style.getPropertyValue("--cap"), client: turn?.clientHeight ?? -1, scroll: turn?.scrollHeight ?? -1, font: getComputedStyle(document.querySelector(".sg-say .sg-line") ?? root).fontSize });
              }
            };
            requestAnimationFrame(f);
          }),
      );
      console.log(`KBQ ${size.name} ${lang} ${JSON.stringify(hold)}`);
      expect(hold.moves, "the fit still moving after 2.5 s (a swing)").toBe(0);
      expect(hold.maxScroll, "her words scrolled at some frame (a line cut off)").toBeLessThanOrEqual(1);
      const m = await page.evaluate((a) => {
        const box = (el: Element | null) => {
          if (!el) return null;
          const r = el.getBoundingClientRect();
          return { l: r.left, t: r.top, r: r.right, b: r.bottom };
        };
        const turn = document.querySelector<HTMLElement>(".sg-say .sg-say__turn");
        const sheet = document.querySelector<HTMLElement>(".sg-dock.is-kb > .sg-in") ?? document.querySelector<HTMLElement>(".sg-dock.is-kb");
        const root = document.querySelector<HTMLElement>(".stg");
        const viva = document.querySelector<HTMLElement>(".sg-viva:not(.sg-rest)");
        return {
          vw: innerWidth,
          vh: innerHeight,
          line: box(document.querySelector(".sg-say .sg-line")),
          chip: box(document.querySelector(".sg-say .sg-say__turn .sg-who, .sg-say .sg-say__turn [class*='speaker'], .sg-say .sg-say__turn > :first-child")),
          turn: box(turn),
          turnScroll: turn ? turn.scrollHeight - turn.clientHeight : -1,
          listen: box(document.querySelector(".sg-say .sg-listen")),
          sheet: box(sheet),
          field: box(document.querySelector(".sg-field")),
          say: box(document.querySelector(".sg-say")),
          viva: viva
            ? (() => {
                const r = viva.getBoundingClientRect();
                const s = r.width;
                const cx = r.left + s / 2;
                const w = Math.max(a.half, a.body) * s;
                return { l: cx - w, r: cx + w, t: r.top + a.head * s, b: r.top + 0.94 * s, hidden: getComputedStyle(viva).visibility === "hidden" };
              })()
            : null,
          kbf: root?.style.getPropertyValue("--kbf") ?? "",
          fit: root?.style.getPropertyValue("--say-fit") ?? "",
        };
      }, HOST);
      test.info().annotations.push({ type: `${size.name} ${lang}`, description: JSON.stringify(m) });
      mkdirSync(SHOTS, { recursive: true });
      await page.screenshot({ path: `${SHOTS}/kbq-${lang}-${size.width}x${size.height}.png` });
      // the question: every line on screen, inside its region (no scroll), above the sheet
      expect(m.line && m.sheet && m.turn).toBeTruthy();
      expect(m.turnScroll, "her words scroll (a line cut off)").toBeLessThanOrEqual(1);
      expect(m.line!.t, "the question starts above the screen").toBeGreaterThanOrEqual(0);
      expect(m.line!.b, "the question runs under the keyboard sheet").toBeLessThanOrEqual(m.sheet!.t + 0.5);
      expect(m.line!.b, "the question cut by its region").toBeLessThanOrEqual(m.turn!.b + 2); // (the Arabic line box overhangs its region by 0.7 to 1.2 px at 1920 x 1080 with every word whole; a cut line shows in the scroll check above)
      // the speaker's chip whole, at the top of the region
      expect(m.chip!.t, "the speaker's chip clipped").toBeGreaterThanOrEqual(m.turn!.t - 0.5);
      expect(m.chip!.t).toBeGreaterThanOrEqual(0);
      // «Dinle» on screen and above the sheet
      if (m.listen) expect(m.listen.b, "«Dinle» under the sheet").toBeLessThanOrEqual(m.sheet!.t + 0.5);
      // the field on screen
      expect(m.field!.t >= 0 && m.field!.b <= m.vh, "the field off screen").toBe(true);
      // centred: the sheet and the words' column about the screen's middle
      const mid = m.vw / 2;
      expect(Math.abs((m.sheet!.l + m.sheet!.r) / 2 - mid), "the sheet off centre").toBeLessThanOrEqual(2);
      expect(Math.abs((m.say!.l + m.say!.r) / 2 - mid), "the words off centre").toBeLessThanOrEqual(2);
      // she is shown and clear of the sheet
      expect(m.viva && !m.viva.hidden, "Viva hidden").toBe(true);
      const v = m.viva as { l: number; t: number; r: number; b: number };
      expect(v.r <= m.sheet!.l + 1 || v.l >= m.sheet!.r - 1 || v.b <= m.sheet!.t + 1, "Viva behind the sheet").toBe(true);
      console.log(`KBQ-FONTS ${JSON.stringify(await page.evaluate(() => [Math.round(performance.now()), (window as unknown as { __t0?: number }).__t0 ?? -1, ...((window as unknown as { __fl?: string[] }).__fl ?? [])]))}`);
      await ctx.close();
    });
  }
}

// C-MED: a room that never stands still (her words shrink only once the layout does, or after 500 ms at most): her
// words' region is moved by a pixel or two every frame, and the layout read again, for 2 s from the tap; past the
// bound (0.7 s) at every frame the question is whole (no scroll), above the sheet, the field on screen and above it,
// and her figure never over the question.
for (const size of LANDSCAPE) {
  for (const lang of ["ar", "tr"] as const) {
    if (lang === "tr" && size.width !== 1280) continue;
    test(`keyboard up, a room that never settles: the question still whole: ${size.name}, ${lang}`, async ({ browser }) => {
      test.setTimeout(120_000);
      const ctx = await browser.newContext({ viewport: { width: size.width, height: size.height }, deviceScaleFactor: 1, hasTouch: true, locale: "tr-TR", serviceWorkers: "block" });
      const page = await ctx.newPage();
      // diagnostics (C-UI): each font face as it loads, with its time from navigation
      await page.addInitScript(() => {
        const log: string[] = [];
        (window as unknown as { __fl: string[] }).__fl = log;
        document.fonts.addEventListener("loadingdone", (e) => {
          for (const f of (e as FontFaceSetLoadEvent).fontfaces) log.push(`${Math.round(performance.now())} ${f.family} ${f.weight}`);
        });
        new MutationObserver((ms) => {
          for (const m of ms) {
            const e = m.target as HTMLElement;
            if (e.classList?.contains("stg")) log.push(`${Math.round(performance.now())} ${m.attributeName}=${e.hasAttribute(m.attributeName!) ? "on" : "off"}`);
          }
        }).observe(document, { subtree: true, attributes: true, attributeFilter: ["data-island", "data-tip", "data-isl-row", "data-kb"] });
        let lastF = "";
        const fr = () => {
          const st = document.querySelector<HTMLElement>(".stg");
          const say = document.querySelector<HTMLElement>(".sg-say");
          const turn = document.querySelector<HTMLElement>(".sg-say .sg-say__turn");
          const sh = document.querySelector<HTMLElement>(".sg-dock.is-kb");
          if (st && say && turn && st.hasAttribute("data-kb")) {
            const f = `data-F top${Math.round(say.getBoundingClientRect().top)} hid${turn.scrollHeight - turn.clientHeight} cap${parseInt(st.style.getPropertyValue("--cap")) || 0} fit${st.style.getPropertyValue("--say-fit")} sheet${sh ? Math.round(sh.getBoundingClientRect().top) : -1} lend${st.style.getPropertyValue("--kb-lend")} echo${say.querySelector<HTMLElement>(".sg-echo")?.offsetHeight ?? -1} in${document.querySelector<HTMLElement>(".sg-dock:not(.is-gone) > .sg-in")?.offsetHeight ?? -1} db${Math.round(document.querySelector<HTMLElement>(".sg-dock:not(.is-gone)")?.getBoundingClientRect().bottom ?? -1)} sy${Math.round(scrollY)} stg${Math.round(st.getBoundingClientRect().top)} ot${say.offsetTop} hd${document.querySelector(".sg-heard:not(.is-gone)") ? 1 : 0} kbf${st.style.getPropertyValue("--kbf")} n${turn.scrollHeight} mx${Math.round(parseFloat(getComputedStyle(turn).maxHeight) || -1)} L${(() => { const l = say.querySelector<HTMLElement>(".sg-listen"); return l ? l.offsetHeight + (parseFloat(getComputedStyle(l).marginTop) || 0) : 0; })()} alt${say.querySelector(".sg-alt--inline:not(.sg-listen)") ? 1 : 0} V${(() => { const v = document.querySelector<HTMLElement>(".sg-viva:not(.sg-rest)"); if (!v) return "-"; const b = v.getBoundingClientRect(); const c = getComputedStyle(v); return `${Math.round(b.left)},${Math.round(b.top)},${Math.round(b.width)},o${Number(c.opacity).toFixed(2)},${c.visibility[0]}`; })()} Q${(() => { const q = document.querySelector<HTMLElement>(".sg-say .sg-line"); if (!q) return "-"; const b = q.getBoundingClientRect(); return `${Math.round(b.left)},${Math.round(b.right)},${Math.round(b.top)},${Math.round(b.bottom)}`; })()}`;
            if (f !== lastF) { log.push(`${Math.round(performance.now())} ${f}`); lastF = f; }
          }
          requestAnimationFrame(fr);
        };
        requestAnimationFrame(fr);
      });
      page.on("console", (m) => { if (m.text().startsWith("FL ")) console.log(m.text()); });
      await open(page, lang);
      const field = page.locator(".sg-field");
      await expect(field).toBeVisible({ timeout: 30_000 });
      const fb = await field.boundingBox();
      const run = page.evaluate(
        (a) =>
          new Promise<{ frames: number; scroll: number; under: number; fieldOff: number; overlap: number; firstBadAt: number; fit: string }>((done) => {
            const t0 = performance.now();
            (window as unknown as { __t0: number }).__t0 = Math.round(t0);
            let frames = 0, scroll = 0, under = 0, fieldOff = 0, overlap = 0, firstBadAt = -1, k = 0;
            const f = () => {
              const t = performance.now() - t0;
              const say = document.querySelector<HTMLElement>(".sg-say");
              // the room moves every frame (her words' region shifted by 0 / 2 px, read again)
              if (say) say.style.transform = `translateY(${k++ % 2 ? 2 : 0}px)`;
              window.dispatchEvent(new Event("resize"));
              if (t > 700) {
                frames++;
                const turn = document.querySelector<HTMLElement>(".sg-say .sg-say__turn");
                const line = document.querySelector<HTMLElement>(".sg-say .sg-line")?.getBoundingClientRect();
                const sheetEl = document.querySelector<HTMLElement>(".sg-dock.is-kb > .sg-in") ?? document.querySelector<HTMLElement>(".sg-dock.is-kb");
                const sheet = sheetEl?.getBoundingClientRect();
                const fe = document.querySelector<HTMLElement>(".sg-field")?.getBoundingClientRect();
                const sc = turn ? turn.scrollHeight - turn.clientHeight : 0;
                const un = line && sheet ? line.bottom - sheet.top : 0;
                const fo = fe ? Math.max(0 - fe.top, fe.bottom - window.innerHeight, 0) : 99;
                let ov = 0;
                const viva = document.querySelector<HTMLElement>(".sg-viva:not(.sg-rest)");
                if (viva && line) {
                  const cs = getComputedStyle(viva);
                  const r = viva.getBoundingClientRect();
                  if (cs.visibility !== "hidden" && parseFloat(cs.opacity) > 0.05 && r.width > 0) {
                    const z = r.width, cx = r.left + z / 2, w = Math.max(a.half, a.body) * z;
                    const ox = Math.min(cx + w, line.right) - Math.max(cx - w, line.left);
                    const oy = Math.min(r.top + 0.94 * z, line.bottom) - Math.max(r.top + a.head * z, line.top);
                    if (ox > 1 && oy > 1) ov = ox * oy;
                  }
                }
                scroll = Math.max(scroll, sc);
                under = Math.max(under, un);
                fieldOff = Math.max(fieldOff, fo);
                overlap = Math.max(overlap, ov);
                if (firstBadAt < 0 && (sc > 1 || un > 0.5 || fo > 0 || ov > 0)) firstBadAt = Math.round(t);
              }
              if (t < 2700) requestAnimationFrame(f);
              else done({ frames, scroll, under: Math.round(under * 10) / 10, fieldOff, overlap: Math.round(overlap), firstBadAt, fit: document.querySelector<HTMLElement>(".stg")?.style.getPropertyValue("--say-fit") || "1" });
            };
            requestAnimationFrame(f);
          }),
        HOST,
      );
      await page.touchscreen.tap(fb!.x + fb!.width / 2, fb!.y + fb!.height / 2);
      await expect(page.locator(".sg-dock.is-kb .sg-osk")).toBeVisible({ timeout: 15_000 });
      const r = await run;
      console.log(`KBQ-TURN ${JSON.stringify(await page.evaluate(() => {
        const t = document.querySelector<HTMLElement>(".sg-say .sg-say__turn");
        if (!t) return null;
        const kids = [...t.querySelectorAll<HTMLElement>("*")].filter((e) => e.parentElement === t || e.parentElement?.parentElement === t).map((e) => ({ c: e.className.toString().slice(0, 60), h: Math.round(e.getBoundingClientRect().height), d: getComputedStyle(e).display, o: getComputedStyle(e).opacity, pos: getComputedStyle(e).position, tx: (e.textContent ?? "").slice(0, 40) }));
        const st = document.querySelector<HTMLElement>(".stg"); const R = (e: Element | null) => (e ? [Math.round(e.getBoundingClientRect().left), Math.round(e.getBoundingClientRect().top), Math.round(e.getBoundingClientRect().right), Math.round(e.getBoundingClientRect().bottom)] : null);
        const W = window as unknown as { __fl?: string[]; __t0?: number }; return { t0: W.__t0 ?? null, muts: (W.__fl ?? []).filter((x) => x.includes("data-")).map((x) => { const [t, ...r] = x.split(" "); return `${Number(t) - (W.__t0 ?? 0)} ${r.join(" ")}`; }), island: st?.hasAttribute("data-island") ?? null, tip: st?.hasAttribute("data-tip") ?? null, islRow: st?.hasAttribute("data-isl-row") ?? null, tipText: document.querySelector("[data-testid=mic-reason]")?.textContent ?? null, notch: (document.querySelector(".sg-chip.sg-notch")?.textContent ?? "").slice(0, 40), peek: st?.dataset.peek ?? null, kb: st?.dataset.kb ?? null, say: R(document.querySelector(".sg-say")), turnR: R(t), viva: R(document.querySelector(".sg-viva:not(.sg-rest)")), vivaVis: getComputedStyle(document.querySelector(".sg-viva:not(.sg-rest)") ?? document.body).visibility, sheet: R(document.querySelector(".sg-dock.is-kb")), lend: st?.style.getPropertyValue("--kb-lend"), maxH: getComputedStyle(t).maxHeight, sh: t.scrollHeight, ch: t.clientHeight, cap: document.querySelector<HTMLElement>(".stg")?.style.getPropertyValue("--cap"), fit: document.querySelector<HTMLElement>(".stg")?.style.getPropertyValue("--say-fit"), kids };
      }))}`);
      console.log(`KBQ-UNSETTLED ${size.name} ${lang} ${JSON.stringify(r)}`);
      expect(r.frames, "too few frames read").toBeGreaterThan(30);
      expect(r.scroll, `her words scrolled (first bad frame ${r.firstBadAt} ms)`).toBeLessThanOrEqual(1);
      expect(r.under, `the question under the sheet (first bad frame ${r.firstBadAt} ms)`).toBeLessThanOrEqual(0.5);
      expect(r.fieldOff, "the field off screen").toBe(0);
      expect(r.overlap, "her figure over the question").toBe(0);
      console.log(`KBQ-FONTS ${JSON.stringify(await page.evaluate(() => [Math.round(performance.now()), (window as unknown as { __t0?: number }).__t0 ?? -1, ...((window as unknown as { __fl?: string[] }).__fl ?? [])]))}`);
      await ctx.close();
    });
  }
}

for (const size of OTHER) {
  test(`keyboard question, unchanged: ${size.name}`, async ({ browser }) => {
    test.setTimeout(120_000);
    const ctx = await browser.newContext({ viewport: { width: size.width, height: size.height }, deviceScaleFactor: 1, hasTouch: true, locale: "tr-TR", serviceWorkers: "block" });
    const page = await ctx.newPage();
    await open(page, "tr");
    const field = page.locator(".sg-field");
    await expect(field).toBeVisible({ timeout: 30_000 });
    const fb = await field.boundingBox();
    await page.touchscreen.tap(fb!.x + fb!.width / 2, fb!.y + fb!.height / 2);
    await page.waitForTimeout(2500);
    mkdirSync(SHOTS, { recursive: true });
    await page.screenshot({ path: `${SHOTS}/kbq-tr-${size.width}x${size.height}.png` });
    const scroll = await page.evaluate(() => {
      const t = document.querySelector<HTMLElement>(".sg-say .sg-say__turn");
      return t ? t.scrollHeight - t.clientHeight : 0;
    });
    test.info().annotations.push({ type: `${size.name} words scroll`, description: String(scroll) });
    await ctx.close();
  });
}
