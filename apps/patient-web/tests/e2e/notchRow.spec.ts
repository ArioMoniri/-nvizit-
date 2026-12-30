import { mkdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test, type Page } from "@playwright/test";
import { FixtureApi, type Lang, type Scenario } from "./fixtureApi";
import { chooseRow } from "../../src/stage/islandRow";

/**
 * v1.0.1 (owner, option A "centre it in the free gap"; C-MED's pin): typing on a landscape screen, the answer's
 * island stands centred in the top row's free gap, 8 px clear of every control and the Vivax mark, and her words
 * never step down for it, so the question above the keyboard sheet never moves and is never cut (C-UI traces
 * 52626474723, 52628942231: the lane under the row cost her words about 115 px and sent the fit to its floor).
 * Two typed number questions in a row: the first answered on the on-screen keyboard, the island opens while the
 * second question's keyboard is up; that question sits in the longest section, so the journey capsule is at its widest. Held still at each moment of its morph, measured, and shot (demo fixture only).
 */
const CONSENTS = ["health_data_processing", "ai_processing_cross_border"];
/** The items' labels in each language (the signed packs: content/packs/i18n), as the api serves them. */
const LABEL = {
  onset: { tr: "Başlangıç zamanı", ar: "وقت البدء", ru: "Когда началось" },
  allergies: { tr: "Alerji", ar: "الحساسية", ru: "Аллергия" },
} as const;
const TEXT: Record<"tr" | "ar" | "ru", { q1: string; q2: string; unit: string }> = {
  tr: { q1: "Yaklaşık kaç ay önce başladı? Bir yıldan uzunsa, yılı aya çevirmeden de söyleyebilirsiniz.", q2: "Günde kaç kez oluyor?", unit: "ay" },
  ar: { q1: "قبل كم شهرًا تقريبًا بدأت الشكوى؟ إن كانت أكثر من سنة، يمكنكم ذكرها بالسنوات.", q2: "كم مرة يحدث ذلك في اليوم؟", unit: "شهر" },
  ru: { q1: "Примерно сколько месяцев назад это началось? Если больше года, можно назвать срок в годах.", q2: "Сколько раз в день это бывает?", unit: "месяцев" },
};
const SIZES = [
  { name: "landscape kiosk 1280x800", width: 1280, height: 800 },
  { name: "landscape kiosk 1280x900", width: 1280, height: 900 },
  { name: "laptop 1440x900", width: 1440, height: 900 },
  { name: "landscape kiosk 1920x1080", width: 1920, height: 1080 },
];
const SHOTS = "notch-row-shots";
/** The dock's "answer by typing" key, as each language names it (src/i18n). */
const TYPE_KEY = { tr: "Yazarak yanıtla", ar: "أجيبوا بالكتابة", ru: "Ответить текстом" } as const;
const CLEAR = 8;

/**
 * Every section name a capsule can show, from the signed packs (C-MED's sweep: none may send the island to the lane):
 * the Turkish packs' `sections` (title_tr) and each translation's `sections` map, adult and child.
 */
const PACKS = fileURLToPath(new URL("../../../../content/packs", import.meta.url));
const block = (text: string) => {
  const out: string[] = [];
  let on = false;
  for (const line of text.split("\n")) {
    if (/^sections:/.test(line)) on = true;
    else if (/^[a-z_]+:/.test(line)) on = false;
    else if (on) {
      const m = line.match(/title_tr:\s*"([^"]+)"/) ?? line.match(/^\s+[a-z_]+:\s*(.+?)\s*$/);
      if (m) out.push(m[1]!.replace(/^"|"$/g, ""));
    }
  }
  return out;
};
// The capsule's name is the current section's title (journeyOf(collected): build_collected walks the compiled pack's
// sections, and only common.yaml and common_cocuk.yaml declare any; department packs add none), or, before the
// sections are known, the booth's own words for the screen (i18n chat.sections: story, questions, summary).
const BOOTH_NAMES = (lang: "tr" | "ar" | "ru") => {
  const m = readFileSync(fileURLToPath(new URL(`../../src/i18n/${lang}.ts`, import.meta.url)), "utf8").match(/sections: \{ story: "([^"]+)", questions: "([^"]+)", summary: "([^"]+)" \}/);
  return m ? [m[1]!, m[2]!, m[3]!] : [];
};
const SECTION_NAMES = (lang: "tr" | "ar" | "ru") =>
  [...new Set([...["common.yaml", "common_cocuk.yaml"].flatMap((f) => block(readFileSync(lang === "tr" ? join(PACKS, f) : join(PACKS, "i18n", lang, f), "utf8"))), ...BOOTH_NAMES(lang)])];

const number = (id: string, text: string, label: string, unit: string) => ({
  item_id: id,
  kind: "number",
  label_tr: label,
  text_tr: text,
  options: [],
  unit: { code: "month", text_tr: unit },
  allow_skip: true,
  allow_unknown: true,
  tier: "T2",
  clip_url: null,
  group_id: null,
});

/** Holds every animation of the island at fraction `f` of its time (null: plays on). */
const hold = (page: Page, f: number | null) =>
  page.evaluate((f) => {
    for (const a of document.querySelector(".sg-notch")?.getAnimations({ subtree: true }) ?? []) {
      if (f === null) {
        a.play();
        continue;
      }
      a.pause();
      a.currentTime = Number(a.effect?.getComputedTiming().endTime ?? 0) * f;
    }
  }, f);

type Read = { tick: number; tight: boolean; inPlace: boolean; line: string; lineW: number; off: number; gap: number; row: boolean; compact: boolean; shows: boolean; notch: number[]; near: { c: string; dx: number }[]; sayTop: number; hidden: number; cut: number; fit: string };
/** The top row as laid out now, and the round check's width (2.375 text units), for chooseRow. */
const rowNow = (page: Page) =>
  page.evaluate(() => {
    const top = document.querySelector<HTMLElement>(".sg-top");
    const boxes = top
      ? [...top.children, ...document.querySelectorAll(".vx-corner")]
          .map((n) => n.getBoundingClientRect())
          .filter((b) => b.width > 0 && b.height > 0)
          .map((b) => ({ l: b.left, r: b.right }))
      : [];
    return { boxes, round: 2.375 * (parseFloat(getComputedStyle(document.querySelector(".stg")!).fontSize) || 16) };
  });
/** C-MED's live pin: the form the island shows equals chooseRow's verdict for the row as laid out and its line. */
const formShown = (r: Read) => (r.tight ? "small" : r.compact ? "check" : "full");

const read = (page: Page) =>
  page.evaluate((clear): Read => {
    const stage = document.querySelector<HTMLElement>(".stg")!;
    const n = document.querySelector<HTMLElement>(".sg-chip.sg-notch")!;
    const r = n.getBoundingClientRect();
    const others = [...(document.querySelector(".sg-top")?.children ?? []), ...document.querySelectorAll(".vx-corner")];
    const near = others
      .map((o) => ({ o, b: o.getBoundingClientRect() }))
      .filter(({ b }) => b.width > 0 && b.bottom > r.top && b.top < r.bottom)
      .map(({ o, b }) => ({ c: (o as HTMLElement).className.toString().split(" ").slice(0, 2).join("."), dx: Math.round(Math.max(b.left - r.right, r.left - b.right)) }))
      .filter((x) => x.dx < clear + 40);
    const turn = document.querySelector<HTMLElement>(".sg-say .sg-say__turn");
    const say = document.querySelector<HTMLElement>(".sg-say");
    // the full line's own width, whatever form shows: a copy of the island, open, unclamped, off screen
    // (the line that shows: the section's line in a moment, else the answer's words; the other taken out of the copy)
    const copy = n.cloneNode(true) as HTMLElement;
    copy.classList.remove("is-compact", "is-on");
    for (const o of copy.querySelectorAll<HTMLElement>(n.dataset.tier ? ".nh" : ".sg-won")) o.style.display = "none";
    for (const o of copy.querySelectorAll<HTMLElement>(".nb")) o.style.maxWidth = "none";
    Object.assign(copy.style, { position: "fixed", left: "-9999px", top: "0", maxWidth: "none", width: "max-content", translate: "none", transform: "none", opacity: "0" });
    n.parentElement!.appendChild(copy);
    const lineW = Math.round(copy.getBoundingClientRect().width);
    copy.remove();
    // the tick's disc as drawn (display and opacity of it and its line): 0 where it does not show
    const nk = n.querySelector<HTMLElement>(".nk");
    const seen = (e: HTMLElement | null) => {
      for (let x = e; x && x !== n; x = x.parentElement) {
        const cs = getComputedStyle(x);
        if (cs.display === "none" || cs.visibility === "hidden" || parseFloat(cs.opacity) < 0.5) return false;
      }
      return !!e;
    };
    const tick = nk && seen(nk) ? Math.round(nk.getBoundingClientRect().width) : 0;
    return {
      tick,
      // the smallest check, 4 px clear (owner's pick (c), C-MED), where not even the round check fits with 8 px
      tight: stage.hasAttribute("data-isl-tight"),
      inPlace: n.classList.contains("is-still"),
      lineW,
      line: document.querySelector(".sg-say .sg-line")?.textContent ?? "",
      row: stage.hasAttribute("data-isl-row"),
      compact: n.classList.contains("is-compact"),
      shows: parseFloat(getComputedStyle(n).opacity) > 0.05 && r.width > 0,
      notch: [r.left, r.top, r.right, r.bottom].map(Math.round),
      near,
      sayTop: say ? say.getBoundingClientRect().top : -1,
      hidden: turn ? turn.scrollHeight - turn.clientHeight : -1,
      // the words of the open island cut by its own box (a label too long for the gap would be)
      // its words cut: in the part that shows (the answer's words or the section's line share one cell; the faded one does not count)
      cut: n.classList.contains("is-compact")
        ? 0
        : Math.max(
            0,
            ...[...n.querySelectorAll<HTMLElement>(".nh, .sg-won")]
              .filter((p) => parseFloat(getComputedStyle(p).opacity) > 0.05 && getComputedStyle(p).display !== "none")
              .flatMap((p) => [p, ...p.querySelectorAll<HTMLElement>("b, small, span")])
              .map((e) => e.scrollWidth - e.clientWidth - 1),
          ),
      fit: stage.style.getPropertyValue("--say-fit") || "1",
      off: Math.round((r.left + r.right) / 2 - parseFloat(stage.style.getPropertyValue("--isl-c") || "0")),
      gap: parseFloat(stage.style.getPropertyValue("--isl-w") || "0"),
    };
  }, CLEAR);

/** Every size and language with the longest section; and one short section (TR 1440x900), where the full line fits. */
const CASES = [
  ...SIZES.flatMap((size) => (["tr", "ar", "ru"] as const).map((lang) => ({ size, lang, short: false }))),
  { size: SIZES[2]!, lang: "tr" as const, short: true },
  // C-MED: a normal-length Russian section at 1280x900 still gets an 8 px form (the smallest check only where none fits)
  { size: SIZES[1]!, lang: "ru" as const, short: true },
];
for (const { size, lang, short } of CASES) {
  {
    test(`island in the top row's free gap while typing: ${size.name}, ${lang}${short ? ", short section" : ""}`, async ({ browser }) => {
      test.setTimeout(120_000);
      const ctx = await browser.newContext({ viewport: { width: size.width, height: size.height }, deviceScaleFactor: 1, hasTouch: true, locale: "tr-TR", serviceWorkers: "block" });
      const page = await ctx.newPage();
      // the keyboard's frost forced on (the ×20 proof: NOTCH_FROST=on), as on a booth that draws it
      if (process.env.NOTCH_FROST === "on") await page.addInitScript(() => ((window as unknown as { __ONVIZIT_KEYFROST__: string }).__ONVIZIT_KEYFROST__ = "on"));
      // every change of the island's place on the stage, with its time (diagnostics: logged when it does not stand in the row)
      await page.addInitScript(() => {
        const log: string[] = [];
        (window as unknown as { __isl: string[] }).__isl = log;
        const t0 = performance.now();
        new MutationObserver((ms) => {
          for (const m of ms) {
            const e = m.target as HTMLElement;
            if (!e.classList?.contains("stg")) continue;
            log.push(`${Math.round(performance.now() - t0)} ${m.attributeName}=${e.hasAttribute(m.attributeName!) ? "on" : "off"} kb=${e.hasAttribute("data-kb")} w=${e.style.getPropertyValue("--isl-w")}`);
          }
        }).observe(document, { subtree: true, attributes: true, attributeFilter: ["data-island", "data-isl-row", "data-isl-tight", "data-kb"] });
      });
      await page.addInitScript(() => {
        HTMLMediaElement.prototype.play = function () {
          return Promise.reject(new DOMException("forced failure (e2e)", "NotSupportedError"));
        };
      });
      const t = TEXT[lang];
      const api = new FixtureApi({
        resumeAt: "question_1",
        firstQuestion: number("onset", t.q1, LABEL.onset[lang], t.unit),
        // the second item sits in the longest section ("İlaçlarınız ve alerjileriniz"): the capsule at its widest, the gap at its narrowest
        // or, for the short case, in "Şikâyetiniz" (the full line where it fits)
        secondQuestion: short ? number("cp_radiation_arm", t.q2, "Kola yayılan ağrı", t.unit) : number("allergies", t.q2, LABEL.allergies[lang], t.unit),
        presentation: { host: { intro_lines: [] } },
        collected: true,
        language: lang as Lang,
      } as Scenario);
      await api.install(page);
      // every answer the booth sends, with its time (diagnostics: logged where the fixture went past the second question)
      const sent: string[] = [];
      const tStart = Date.now();
      page.on("request", (r) => {
        if (r.method() === "POST" && /\/answers(\?|$)/.test(r.url())) sent.push(`${Date.now() - tStart}ms ${(r.postData() ?? "").slice(0, 120)}`);
      });
      await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), CONSENTS);
      await page.goto("/");
      await expect(page.locator(".sg-line")).toContainText(t.q1.slice(0, 12), { timeout: 60_000 });
      const field = page.locator(".sg-field");
      await expect(field).toBeVisible({ timeout: 30_000 });
      // tapped where it stands once still (a tap at a box read mid-move hit the "don't know" key: run 52649179353,
      // Arabic 1920, the first question answered "unknown" and the digits sent to the second)
      await field.tap();
      await expect(page.locator(".sg-dock.is-kb .sg-osk")).toBeVisible({ timeout: 15_000 });
      await expect(page.locator(".sg-line"), "the first question still asked (the tap reached its field)").toContainText(t.q1.slice(0, 12));
      expect(sent, "no answer sent by the tap").toHaveLength(0);
      // two digit keys, in the keyboard's own digits (Arabic-Indic on the Arabic sheet)
      const ks = await page.locator(".sg-osk .sg-key[data-k]").evaluateAll((els) => els.map((e) => e.getAttribute("data-k") ?? ""));
      const digits = ks.map((k, i) => [k, i] as const).filter(([k]) => /^\p{Nd}$/u.test(k)).slice(1, 3);
      // the demo fixture reads only ASCII digits: in Arabic they go in through the field (a real answer, so the island shows)
      if (lang === "ar") await page.locator(".sg-dock.is-kb").getByRole("textbox").first().pressSequentially("12");
      else for (const [, i] of digits) await page.locator(".sg-osk .sg-key[data-k]").nth(i).click();
      const send = page.locator(".sg-dock.is-kb .sg-key--pri");
      if (await send.isVisible()) await send.click();
      else await page.keyboard.press("Enter");
      // the second question with the keyboard up (tapped again if the sheet went down with the first answer)
      // past the first question (the fixture may re-ask the second when it reads the digits differently)
      await expect(page.locator(".sg-line")).not.toContainText(t.q1.slice(0, 12), { timeout: 30_000 });
      if (!(await page.locator(".sg-dock.is-kb .sg-osk").isVisible())) {
        const f2 = page.locator(".sg-field");
        if (await f2.isVisible()) {
          const b2 = await f2.boundingBox();
          await page.touchscreen.tap(b2!.x + b2!.width / 2, b2!.y + b2!.height / 2);
        } else await page.getByRole("button", { name: TYPE_KEY[lang] }).first().dispatchEvent("click", undefined, { timeout: 10_000 });
      }
      // the row's widest free gap, as the island reads it (minus 8 px each side): logged when it does not stand there
      const rowFree = () =>
        page.evaluate((clear) => {
          const bs = [...(document.querySelector(".sg-top")?.children ?? []), ...document.querySelectorAll(".vx-corner")]
            .map((e) => e.getBoundingClientRect())
            .filter((b) => b.width > 0)
            .map((b) => [Math.round(b.left), Math.round(b.right)] as const)
            .sort((a, b) => a[0] - b[0]);
          let best = 0;
          for (let i = 1; i < bs.length; i++) best = Math.max(best, bs[i]![0] - Math.max(...bs.slice(0, i).map((b) => b[1])) - 2 * clear);
          return { gap: best, boxes: bs };
        }, CLEAR);
      const inRow = await page.locator(".stg[data-isl-row]").waitFor({ timeout: 5_000 }).then(() => true, () => false);
      if (!inRow) console.log(`NOTCHROW-NOROW ${size.name} ${lang}${short ? "-short" : ""} ${JSON.stringify({ ...(await rowFree()), island: await page.locator(".stg[data-island]").count(), rem: await page.evaluate(() => getComputedStyle(document.querySelector(".stg")!).fontSize), log: await page.evaluate(() => (window as unknown as { __isl: string[] }).__isl.slice(-30)) })}`);
      expect(inRow, "the island in the row's free gap (else: not even the round mark fits; for the owner)").toBe(true);
      // the new question's own entry settles first (its fit's passes; measured as a separate item, kbEntryCut.spec.ts):
      // the held moments below rewind the island to each point of its time, so they are not lost
      const early = await page.evaluate(() => {
        const turn = document.querySelector<HTMLElement>(".sg-say .sg-say__turn");
        return turn ? turn.scrollHeight - turn.clientHeight : 0;
      });
      await page.waitForTimeout(800);
      const at: Record<string, Read> = {};
      for (const f of [0.1, 0.3, 0.5, 0.7]) {
        await hold(page, f);
        await page.waitForTimeout(60);
        at[f] = await read(page);
      }
      // The still (orchestrator: the owner sees the question unmoved): the island held open at the middle of its
      // time while her words settle on the second question, at full opacity and with nothing of hers still moving.
      await hold(page, 0.5);
      const shot = `${SHOTS}/${size.width}x${size.height}-${lang}${short ? "-short" : ""}.png`;
      mkdirSync(SHOTS, { recursive: true });
      // first the open island as it is now (kept if it has gone before the question settles: a plain answer's time is short)
      const open = await read(page);
      const openRow = await rowNow(page);
      await page.screenshot({ path: shot });
      const t0 = Date.now();
      try {
        await page.waitForFunction(
          ([q, q1]) => {
            const line = document.querySelector<HTMLElement>(".sg-say .sg-line");
            const text = line?.textContent?.trim() ?? "";
            // the second question: its own words, or (the short case: the fixture asks its item in the pack's own words) any question after the first
            if (!line || !(q ? text.includes(q) : /[?؟]$/.test(text) && !text.includes(q1!))) return false;
            let o = 1;
            for (let e: HTMLElement | null = line; e && !e.classList.contains("stg"); e = e.parentElement) o *= parseFloat(getComputedStyle(e).opacity);
            for (const w of line.querySelectorAll<HTMLElement>("*")) if (parseFloat(getComputedStyle(w).opacity) < 0.99) return false;
            const moving = document.querySelector(".sg-say")?.getAnimations({ subtree: true }).some((a) => a.playState === "running") ?? false;
            return o >= 0.99 && !moving;
          },
          [short ? null : t.q2.slice(0, 10), t.q1.slice(0, 12)] as const,
          { timeout: 8_000, polling: 50 },
        );
      } catch (e) {
        console.log(`NOTCHROW-PASTQ2 ${size.name} ${lang} ${JSON.stringify({ sent, line: await page.locator(".sg-say .sg-line").textContent() })}`);
        throw e;
      }
      await page.waitForTimeout(120);
      const settled = await read(page);
      const settledRow = await rowNow(page);
      const stillAt = settled.row && settled.shows ? "settled" : "open";
      if (stillAt === "settled") await page.screenshot({ path: shot });
      const still = stillAt === "settled" ? settled : open;
      const stillMs = Date.now() - t0;
      const stillRow = stillAt === "settled" ? settledRow : openRow;
      const verdict = chooseRow(stillRow.boxes, stillRow.round, still.lineW);
      const live = { shown: formShown(still), verdict: verdict?.form ?? "lane", lineW: still.lineW, gap: verdict ? Math.round(verdict.gap.r - verdict.gap.l) : 0 };
      // The smallest check (owner's pick (c); C-MED's pin): 4 px clear of the report flag's TAP TARGET (as the page
      // hit-tests it, through the check, which takes no taps) and of the Vivax box; and a tap on the flag at its
      // edge nearest the check still opens the report.
      // (read at once, the island still where the still was taken: `n` logs where it stood)
      const flagSide = await page.evaluate(() => {
        const n = document.querySelector<HTMLElement>(".sg-chip.sg-notch")!.getBoundingClientRect();
        const inRow = !!document.querySelector(".stg[data-isl-row]");
        const flag = document.querySelector<HTMLElement>(".sg-top .rp-entry");
        const vx = document.querySelector<HTMLElement>(".vx-corner");
        if (!flag) return null;
        const f = flag.getBoundingClientRect();
        const y = (f.top + f.bottom) / 2;
        const hit = (x: number) => !!document.elementFromPoint(x, y)?.closest(".rp-entry");
        // the hit area's edge on the check's side, scanned outward from the drawn edge
        const right = (n.left + n.right) / 2 >= (f.left + f.right) / 2;
        const drawn = right ? f.right : f.left;
        const dir = right ? 1 : -1;
        let edge = drawn;
        while (Math.abs(edge - drawn) < 60 && hit(edge + dir)) edge += dir;
        const v = vx?.getBoundingClientRect();
        return {
          pe: getComputedStyle(document.querySelector(".sg-chip.sg-notch")!).pointerEvents,
          toFlagHit: Math.round(right ? n.left - edge : edge - n.right),
          toFlagDrawn: Math.round(right ? n.left - f.right : f.left - n.right),
          toVx: v ? Math.round(Math.max(v.left - n.right, n.left - v.right)) : 99,
          tapAt: { x: edge - dir * 2, y },
          hitH: Math.round(f.height),
          inRow,
          n: [Math.round(n.left), Math.round(n.right)],
        };
      }, null);
      let reportOpens: boolean | null = null;
      if (still.tight && flagSide) {
        await page.touchscreen.tap(flagSide.tapAt.x, flagSide.tapAt.y);
        reportOpens = await page.locator("dialog.rp-sheet[open]").waitFor({ timeout: 5_000 }).then(() => true, () => false);
        if (reportOpens) await page.locator("dialog.rp-sheet[open] .rp-btn--secondary").click();
      }
      // C-MED's sweep: every section name in the capsule, the island out; where it stands (never the lane)
      // (each name in the capsule, the row measured as laid out, the booth's own choice applied to it: chooseRow, the
      // function the island uses; no island needs to be out for it)
      const sweep: { name: string; form: "row" | "tight" | "lane"; gap: number }[] = [];
      if (!short) {
        for (const name of SECTION_NAMES(lang)) {
          const m = await page.evaluate(async (name) => {
            const nm = document.querySelector<HTMLElement>(".sg-top .nm");
            const top = document.querySelector<HTMLElement>(".sg-top");
            if (!nm || !top) return null;
            // the capsule eases to its new width (Glass fit: a width transition): wait until the row stands still
            const settle = async () => {
              const sig = () => [...top.children].map((n) => Math.round(n.getBoundingClientRect().right)).join(",");
              let last = "";
              let same = 0;
              const t0 = performance.now();
              while (same < 4 && performance.now() - t0 < 2500) {
                await new Promise((res) => requestAnimationFrame(res));
                const now = sig();
                same = now === last ? same + 1 : 0;
                last = now;
              }
            };
            const was = nm.textContent;
            nm.textContent = name;
            await new Promise((res) => setTimeout(res, 60));
            await settle();
            const boxes = [...top.children, ...document.querySelectorAll(".vx-corner")]
              .map((n) => n.getBoundingClientRect())
              .filter((b) => b.width > 0 && b.height > 0)
              .map((b) => ({ l: b.left, r: b.right }));
            const round = 2.375 * (parseFloat(getComputedStyle(document.querySelector(".stg")!).fontSize) || 16);
            nm.textContent = was;
            await new Promise((res) => setTimeout(res, 60));
            await settle();
            return { boxes, round };
          }, name);
          if (!m) continue;
          const pick = chooseRow(m.boxes, m.round);
          sweep.push({ name, form: pick ? (pick.tight ? "tight" : "row") : "lane", gap: pick ? Math.round(pick.gap.r - pick.gap.l) : 0 });
        }
      }
      await hold(page, null);
      await expect(page.locator(".stg[data-island]")).toHaveCount(0, { timeout: 15_000 });
      await page.waitForTimeout(400);
      const after = await read(page);
      console.log(`NOTCHROW ${size.name} ${lang}${short ? "-short" : ""} ${JSON.stringify({ early, stillAt, stillMs, live, sweep, flagSide, reportOpens, still, settled: { row: settled.row, hidden: settled.hidden, sayTop: settled.sayTop }, at, after: { sayTop: after.sayTop, hidden: after.hidden, fit: after.fit, line: after.line.slice(0, 40) } })}`);
      // where her words stay (after the report was opened and closed beside the smallest check, the keyboard may be down: the held frames are the reference)
      const top = reportOpens ? at["0.1"]!.sayTop : after.sayTop;
      // holds at which the question was already showing at the hold before
      const isQ2 = (line: string) => (short ? /[?؟]\s*$/.test(line) && !line.includes(t.q1.slice(0, 12)) : line.includes(t.q2.slice(0, 10)));
      const seenQ = new Set<string>();
      const fs = Object.keys(at);
      for (let i = 1; i < fs.length; i++) if (isQ2(at[fs[i - 1]!]!.line)) seenQ.add(fs[i]!);
      for (const [f, r] of Object.entries(at)) {
        expect(r.row, `${f}: in the row`).toBe(true);
        expect(Math.abs(r.off), `${f}: centred in its gap`).toBeLessThanOrEqual(1);
        for (const x of r.near) expect(x.dx, `${f}: ${r.tight ? 4 : CLEAR} px clear of ${x.c}`).toBeGreaterThanOrEqual(r.tight ? 4 : CLEAR);
        // its words wholly in (the open hold, 0.3-0.68 of its time): never cut by its own box
        if (f === "0.5") expect(r.cut, `${f}: its words never cut`).toBe(0);
        expect(Math.abs(r.sayTop - top), `${f}: her words never move for it`).toBeLessThanOrEqual(1);
        // the question whole on frames showing the question (her lead line before it, e.g. "Teşekkürler.", is logged only)
        // (the frame where the question first appears is its own entry, measured as a separate item: logged only)
        if (isQ2(r.line) && seenQ.has(f)) expect(r.hidden, `${f}: the question whole`).toBeLessThanOrEqual(1);
      }
      // the still: the island out in the gap, the question settled, whole and where it stays
      expect(still.row && still.shows, "still: the island out in the gap").toBe(true);
      if (stillAt === "settled") expect(still.hidden, "still: the question whole").toBeLessThanOrEqual(1);
      expect(Math.abs(still.sayTop - top), "still: her words where they stay").toBeLessThanOrEqual(1);
      // the settled question, whole, wherever the island is by then
      expect(settled.hidden, "settled question whole").toBeLessThanOrEqual(1);
      expect(Math.abs(still.off), "still: centred in its gap").toBeLessThanOrEqual(1);
      for (const x of still.near) expect(x.dx, `still: ${still.tight ? 4 : CLEAR} px clear of ${x.c}`).toBeGreaterThanOrEqual(still.tight ? 4 : CLEAR);
      // the smallest check: the check alone, clearly drawn (the green disc and its tick), and only where the round one cannot stand
      // the check alone shows its tick (the green disc with its white tick), never an empty pill
      if (still.compact) expect(still.tick, "still: the check shows its tick").toBeGreaterThanOrEqual(14);
      if (still.tight) {
        expect(still.compact && still.notch[2]! - still.notch[0]! >= 25, "still: the smallest check, whole").toBe(true);
        expect(flagSide?.pe, "the smallest check takes no taps").toBe("none");
        expect(flagSide!.toFlagHit, "4 px clear of the flag's tap target").toBeGreaterThanOrEqual(4);
        expect(flagSide!.toVx, "4 px clear of the Vivax box").toBeGreaterThanOrEqual(4);
        expect(reportOpens, "a flag tap at its edge nearest the check opens the report").toBe(true);
      }
      // C-MED's live pin: the island as shown is chooseRow's verdict (the full line where it fits, else the check;
      // the smallest check only where no 8 px form fits). The line within 1 px of the gap is the measuring's own
      // rounding: either form is then the booth's.
      if (Math.abs(live.lineW - live.gap) > 1) expect(live.shown, `live: the island's form is chooseRow's (line ${live.lineW} px, gap ${live.gap} px)`).toBe(live.verdict);
      // the sweep: no section name sends it to the lane
      for (const x of sweep) expect(x.form, `sweep: "${x.name}" never sends the island to the lane`).not.toBe("lane");
      if (!short) expect(sweep.length, "sweep: every section name read (9 pack titles and 3 of the booth's own)").toBeGreaterThanOrEqual(12);
      // a normal-length Russian section at 1280x900: an 8 px form, never the smallest check
      if (short && lang === "ru") expect(still.tight || at["0.5"]!.tight, "normal-length RU section: an 8 px form").toBe(false);
      if (!still.compact) expect(still.cut, "still: its words never cut").toBe(0);
      expect(parseFloat(after.fit), "her words never sent toward the floor").toBeGreaterThanOrEqual(0.9);
      await ctx.close();
    });
  }
}
