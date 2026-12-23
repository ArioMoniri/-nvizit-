import { appendFileSync, mkdirSync } from "node:fs";
import { expect, test, type Page } from "@playwright/test";
import { ar } from "../../src/i18n/ar";
import { tr } from "../../src/i18n/tr";
import { FixtureApi } from "./fixtureApi";

/**
 * Review shots of the answer cards (RB-68 rounds 9 to 12), deviceScaleFactor 1 (CARD_SHOT_DSF=2 for sign-off): questions with 3, 4, 5 and 8
 * answers and one that mixes pictures with cards that have none ("Diğer", "Hiçbiri", "Bilmiyorum"), in Turkish and
 * Arabic, at the designed size and the top step of the size control ("largest", step 3 of 3), on a phone, the
 * portrait kiosk, the landscape kiosk and a tablet.
 * Runs only when CARD_SHOTS_DIR names a folder:  CARD_SHOTS_DIR=/path pnpm e2e optionCardShots
 * Also checks, on every shot, that the cards of a question have one size, no name is cut or takes a third line,
 * every name is ink at full strength, no card is ever shown cut (whole rows only), four answers or fewer always show
 * all, and a hidden row is announced by the labelled bar; the measures go to
 * metrics.jsonl beside the shots, for the checks across shots (the same grid in Turkish and Arabic, pictures
 * no smaller at a larger step, one figure size per screen).
 * The texts are the signed ones (content/packs, content/packs/i18n/ar), but for the mixed set, a test fixture.
 */
const DIR = process.env.CARD_SHOTS_DIR;
const DSF = Number(process.env.CARD_SHOT_DSF ?? 1);
test.skip(!DIR, "set CARD_SHOTS_DIR to take the review shots");

type Side = { text: string; options: [string, string][] };
const QUESTIONS: { item: string; kind: string; unknown?: boolean; tr: Side; ar: Side }[] = [
  {
    item: "smoking",
    kind: "single_choice",
    tr: { text: "Sigara içiyor musunuz?", options: [["current", "Evet, içiyorum"], ["former", "Eskiden içerdim"], ["never", "Hiç içmedim"]] },
    ar: { text: "هل تدخنون؟", options: [["current", "نعم، أدخن"], ["former", "كنت أدخن سابقًا"], ["never", "لم أدخن أبدًا"]] },
  },
  {
    item: "alcohol_use",
    kind: "single_choice",
    tr: { text: "Alkol kullanıyor musunuz?", options: [["hic", "Hiç kullanmıyorum"], ["ara_sira", "Ara sıra"], ["haftada_birkac", "Haftada birkaç kez"], ["her_gun", "Her gün ya da hemen her gün"]] },
    ar: { text: "هل تتناولون الكحول؟", options: [["hic", "لا أتناوله أبدًا"], ["ara_sira", "أحيانًا"], ["haftada_birkac", "بضع مرات في الأسبوع"], ["her_gun", "كل يوم أو كل يوم تقريبًا"]] },
  },
  {
    item: "digestive_symptoms",
    kind: "multi_choice",
    tr: { text: "Bunlardan hangileri sizde var? Birden fazlasını seçebilirsiniz.", options: [["nausea", "Bulantı"], ["vomiting", "Kusma"], ["diarrhoea", "İshal"], ["constipation", "Kabızlık"], ["none", "Hiçbiri"]] },
    ar: { text: "أيٌّ من هذه لديكم؟ يمكنكم اختيار أكثر من واحد.", options: [["nausea", "غثيان"], ["vomiting", "قيء"], ["diarrhoea", "إسهال"], ["constipation", "إمساك"], ["none", "لا شيء مما سبق"]] },
  },
  {
    item: "allergy_kinds",
    kind: "multi_choice",
    tr: {
      text: "Neye alerjiniz var? Aklınıza gelenleri söyleyebilir ya da yazabilirsiniz.",
      options: [["penicillin", "Penisilin"], ["painkillers", "Ağrı kesici"], ["peanuts", "Yer fıstığı"], ["pollen", "Polen"], ["latex", "Lateks eldiven"], ["nickel", "Nikel (takı, kemer tokası)"], ["plaster", "Flaster"], ["detergent", "Çamaşır deterjanı"]],
    },
    ar: {
      text: "ممّ لديكم حساسية؟ يمكنكم قول ما تتذكرونه أو كتابته.",
      options: [["penicillin", "البنسلين"], ["painkillers", "المسكّنات"], ["peanuts", "الفول السوداني"], ["pollen", "حبوب اللقاح"], ["latex", "قفازات اللاتكس"], ["nickel", "النيكل (الحُليّ، إبزيم الحزام)"], ["plaster", "اللاصق الطبي"], ["detergent", "منظّف الغسيل"]],
    },
  },
  {
    item: "medicine_form",
    kind: "single_choice",
    unknown: true,
    tr: { text: "İlacınızı nasıl kullanıyorsunuz?", options: [["hap", "Hap"], ["duzensiz", "Düzensiz"], ["diger", "Diğer"], ["yok", "Hiçbiri"]] },
    ar: { text: "كيف تستخدمون دواءكم؟", options: [["hap", "حبوب"], ["duzensiz", "بشكل غير منتظم"], ["diger", "غير ذلك"], ["yok", "لا شيء مما سبق"]] },
  },
];

/** She shows (her clip or still painted) and the question itself (not the line before it) is read out whole, or 25 s passed. */
async function settle(page: Page, question: string): Promise<void> {
  await page
    .waitForFunction(
      (text) => {
        const line = document.querySelector<HTMLElement>(".sg-say .sg-line");
        return !!document.querySelector(".sg-viva :is(img, video).is-on") && !!line?.querySelector(".sg-sr")?.textContent?.includes(text) && line.querySelectorAll(".sg-w:not(.is-on)").length === 0;
      },
      question,
      { timeout: 25_000 },
    )
    .catch(() => undefined);
  await page.waitForTimeout(900);
}

const VIEWS = (process.env.CARD_SHOT_VIEWS ?? "390x844,1080x1920,1920x1080,820x1180,1366x768").split(",").map((v) => v.split("x").map(Number) as [number, number]);
/** The size steps (textSize.ts): normal = step 1 of 3, large = 2 of 3, larger = 3 of 3 (named "largest" in the shots). */
const TEXTS = (process.env.CARD_SHOT_TEXTS ?? "normal,larger").split(",");
const shotName = (t: string) => (t === "larger" ? "largest" : t);
const ITEMS = process.env.CARD_SHOT_ITEMS?.split(",");

for (const q of QUESTIONS.filter((x) => !ITEMS || ITEMS.includes(x.item))) {
  for (const lang of ["tr", "ar"] as const) {
    for (const [width, height] of VIEWS) {
      for (const text of TEXTS) {
        const name = `${q.item}-n${q[lang].options.length + (q.unknown ? 1 : 0)}-${lang}-${width}x${height}-${shotName(text)}`;
        test(`cards ${name}`, async ({ browser }) => {
          test.setTimeout(120_000);
          const side = q[lang];
          const question = { kind: q.kind, tier: "T1", allow_skip: false, allow_unknown: !!q.unknown, unit: null, group_id: null, clip_url: null, help_tr: null, item_id: q.item, label_tr: q.item, text_tr: side.text, options: side.options.map(([code, text_tr]) => ({ code, text_tr })) };
          const api = new FixtureApi({ resumeAt: "question_1", language: lang, firstQuestion: question, presentation: {} });
          const ctx = await browser.newContext({ viewport: { width, height }, deviceScaleFactor: DSF, hasTouch: true, locale: lang === "ar" ? "ar" : "tr-TR", serviceWorkers: "block" });
          const page = await ctx.newPage();
          await api.install(page);
          await page.addInitScript((size) => {
            window.sessionStorage.setItem("onvizit.consents", JSON.stringify(["health_data_processing", "ai_processing_cross_border"]));
            if (size !== "normal") window.sessionStorage.setItem("onvizit.text_size", size);
          }, text);
          await page.goto("/");
          await page.getByRole("button", { name: (lang === "ar" ? ar : tr).stage.ready }).click({ timeout: 60_000 });
          await expect(page.locator(".sg-opt img.sg-gl--obj").first()).toBeVisible({ timeout: 60_000 });
          await page.waitForFunction(() => [...document.querySelectorAll<HTMLImageElement>(".sg-opt img")].every((i) => i.complete && i.naturalWidth > 0));
          // a sign-off shot is taken once she shows and her question is read out whole (no half-grey title)
          await settle(page, side.text);
          // one card chosen in a many-choice question, so the chosen state is in the shot
          if (q.kind === "multi_choice") await page.getByRole("button", { name: side.options[1]![1], exact: true }).click();
          await page.waitForTimeout(500);
          mkdirSync(DIR!, { recursive: true });
          await page.screenshot({ path: `${DIR}/${name}.png`, animations: "disabled" });
          const r = await page.evaluate(() => {
            const sc = document.querySelector<HTMLElement>(".sg-scroll")!.getBoundingClientRect();
            const bar = document.querySelector<HTMLElement>(".sg-more");
            const grid = document.querySelector<HTMLElement>(".sg-grid")!;
            const cols = Number(grid.dataset.cols);
            const all = [...grid.querySelectorAll<HTMLElement>(".sg-opt")];
            const cards = all.map((e) => {
              const b = e.getBoundingClientRect();
              const lb = e.querySelector<HTMLElement>(".sg-lb")!;
              const well = e.querySelector<HTMLElement>(".sg-well")!.getBoundingClientRect();
              const lh = parseFloat(getComputedStyle(lb).lineHeight);
              // the name's own lines: its text's height (the box keeps two lines' room at the full size)
              const text = document.createRange();
              text.selectNodeContents(lb);
              const shown = b.top >= sc.top - 1 && b.bottom <= sc.bottom + 1 && b.bottom <= window.innerHeight;
              const half = b.bottom > sc.top + 1 && b.top < sc.bottom - 1 && !shown;
              const mid = document.elementFromPoint(b.left + b.width / 2, b.top + b.height * 0.75);
              return {
                w: Math.round(b.width),
                h: Math.round(b.height),
                wellH: Math.round(well.height),
                lines: Math.round(text.getBoundingClientRect().height / lh),
                ink: getComputedStyle(lb).color,
                cut: lb.scrollHeight > lb.clientHeight + 1 || lb.scrollWidth > lb.clientWidth + 1,
                shown,
                half,
                free: !shown || e.contains(mid),
              };
            });
            const avatar = document.querySelector<HTMLElement>(".sg-viva :is(img, video).is-on");
            const unlit = document.querySelectorAll(".sg-say .sg-line .sg-w:not(.is-on)").length;
            // her words whole above the cards: not capped to scroll, and the cards' top under them
            const turn = document.querySelector<HTMLElement>(".sg-say__turn")!;
            const words = turn.getBoundingClientRect();
            const dock = document.querySelector<HTMLElement>(".sg-dock")!.getBoundingClientRect();
            const sayWhole = turn.scrollHeight <= turn.clientHeight + 4 && (words.right <= dock.left || words.left >= dock.right || words.bottom <= sc.top + 1);
            const kb = [...document.querySelectorAll<HTMLElement>(".sg-optfoot .sg-key")].map((k) => ({ text: k.textContent?.trim() ?? "", h: Math.round(k.getBoundingClientRect().height), w: Math.round(k.getBoundingClientRect().width), top: Math.round(k.getBoundingClientRect().top), r: getComputedStyle(k).borderTopLeftRadius }));
            const viva = avatar?.getBoundingClientRect();
            return { cards, cols, bar: !!bar, avatar: !!avatar, figure: viva ? Math.round(viva.height) : 0, unlit, sayWhole, kb, gap: Math.round(sc.top - words.bottom) };
          });
          appendFileSync(`${DIR}/metrics.jsonl`, JSON.stringify({ name, item: q.item, lang, view: `${width}x${height}`, text: shotName(text), cols: r.cols, card: [r.cards[0]!.w, r.cards[0]!.h], well: r.cards[0]!.wellH, lines: Math.max(...r.cards.map((c) => c.lines)), shown: r.cards.filter((c) => c.shown).length, half: r.cards.filter((c) => c.half).length, n: r.cards.length, bar: r.bar, figure: r.figure, keys: r.kb }) + "\n");
          expect(r.cards.length).toBe(side.options.length + (q.unknown ? 1 : 0));
          for (const c of r.cards) {
            expect({ w: c.w, h: c.h, wellH: c.wellH }, "one size").toEqual({ w: r.cards[0]!.w, h: r.cards[0]!.h, wellH: r.cards[0]!.wellH });
            expect(c.cut, "name cut").toBe(false);
            expect(c.lines, "two lines at most").toBeLessThanOrEqual(2);
            expect(c.ink, "every name in the same ink").toBe(r.cards[0]!.ink);
            expect(Math.min(c.w, c.h)).toBeGreaterThanOrEqual(48);
            expect(c.free, "nothing lies over a shown card").toBe(true);
            // never half a card: the box shows whole rows only
            expect(c.half, "a card shown cut").toBe(false);
          }
          // four answers or fewer: every one of them shows, the pictures give way first
          if (r.cards.length <= 4) expect(r.cards.every((c) => c.shown), "a short question hides an answer").toBe(true);
          // every card shows whole, or the labelled bar says there are more
          expect(r.cards.every((c) => c.shown) || r.bar, "hidden cards without a sign").toBe(true);
          // "Yazarak yanıtla": one form, a key with its name under the grid, as tall as Devam
          expect(r.kb.some((k) => k.text === (lang === "ar" ? ar : tr).stage.typeAnswer), "the typing key with its name").toBe(true);
          expect(new Set(r.kb.map((k) => k.r)).size, "the keys share one corner").toBe(1);
          expect(r.avatar, "she shows").toBe(true);
          expect(r.unlit, "the question is read out whole").toBe(0);
          expect(r.sayWhole, "her words whole, above the cards").toBe(true);
          await ctx.close();
        });
      }
    }
  }
}

// The size controls on their own key in the top band ("Yazı ve resim boyutu", signed, decision 129): the one size control (text and pictures
// together) and the speech rate, each with its value; one step moves the text and the pictures (data-tz, data-iz). Shots at all three
// stops on the phone and the portrait kiosk, each stop named under its bars, the sample card growing from stop to stop.
const SIZE_VIEWS = (process.env.SIZE_SHOT_VIEWS ?? "390x844,1080x1920").split(",").map((v) => v.split("x").map(Number) as [number, number]);
for (const lang of ["tr", "ar"] as const) {
  for (const [width, height] of SIZE_VIEWS) {
    test(`size control ${lang} ${width}x${height}`, async ({ browser }) => {
      test.setTimeout(120_000);
      const side = QUESTIONS[2]![lang];
      const question = { kind: "multi_choice", tier: "T1", allow_skip: false, allow_unknown: false, unit: null, group_id: null, clip_url: null, help_tr: null, item_id: "digestive_symptoms", label_tr: "x", text_tr: side.text, options: side.options.map(([code, text_tr]) => ({ code, text_tr })) };
      const api = new FixtureApi({ resumeAt: "question_1", language: lang, firstQuestion: question, presentation: {} });
      const ctx = await browser.newContext({ viewport: { width, height }, deviceScaleFactor: DSF, hasTouch: true, locale: lang === "ar" ? "ar" : "tr-TR", serviceWorkers: "block" });
      const page = await ctx.newPage();
      await api.install(page);
      await page.addInitScript(() => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(["health_data_processing", "ai_processing_cross_border"])));
      await page.goto("/");
      const t = lang === "ar" ? ar : tr;
      await page.getByRole("button", { name: t.stage.ready }).click({ timeout: 60_000 });
      await expect(page.locator(".sg-opt img.sg-gl--obj").first()).toBeVisible({ timeout: 60_000 });
      await page.locator(".sg-sizekey button").click();
      const group = page.locator(".sg-sheet").getByRole("group", { name: t.textSize.both.group });
      await expect(group).toBeVisible({ timeout: 10_000 });
      mkdirSync(DIR!, { recursive: true });
      const sample = () => page.locator(".sg-sheet .sg-size__card img").evaluate((e) => e.getBoundingClientRect().height);
      let before = 0;
      for (const stop of [0, 1, 2]) {
        if (stop > 0) await group.getByRole("button", { name: t.textSize.both.larger }).click();
        if (stop > 0) await expect(page.locator(".stg")).toHaveAttribute("data-iz", String(stop));
        await expect(group.locator(".sg-size__steps i[data-on]")).toHaveCount(stop + 1);
        // the stop by name under its bars
        await expect(group.locator(".sg-size__value")).toHaveText(t.textSize.both.names[stop]!);
        await page.waitForTimeout(600);
        const h = await sample();
        expect(h, "the sample card grows").toBeGreaterThan(before);
        before = h;
        await page.screenshot({ path: `${DIR}/size-control-${lang}-${width}x${height}-step${stop + 1}.png`, animations: "disabled" });
        // the −/+ keys inside the sheet, clear of its edge
        const edge = await page.evaluate(() => {
          const sh = document.querySelector<HTMLElement>(".sg-sheet")!.getBoundingClientRect();
          return [...document.querySelectorAll<HTMLElement>(".sg-sheet .sg-size .sg-key--sq")].map((k) => {
            const b = k.getBoundingClientRect();
            return b.left >= sh.left + 4 && b.right <= sh.right - 4 ? "ok" : `${Math.round(b.left)}-${Math.round(b.right)} in ${Math.round(sh.left)}-${Math.round(sh.right)}`;
          });
        });
        expect(edge.filter((x) => x !== "ok"), "the -/+ keys inside the sheet").toEqual([]);
        // the question stays whole and in sight above the sheet (not cut to one line, not under the sheet)
        const said = await page.evaluate(() => {
          const line = document.querySelector<HTMLElement>(".sg-say .sg-line")!;
          const sh = document.querySelector<HTMLElement>(".sg-sheet")!;
          const l = line.getBoundingClientRect();
          const s = sh.getBoundingClientRect();
          const beside = l.right <= s.left + 1 || l.left >= s.right - 1;
          return { whole: line.scrollWidth <= line.clientWidth + 1, clear: beside || l.bottom <= s.top + 1 };
        });
        expect(said, "the question whole above the sheet").toEqual({ whole: true, clear: true });
      }
      await expect(group.getByRole("button", { name: t.textSize.both.larger })).toBeDisabled();
      await page.getByRole("button", { name: t.stage.close }).click();
      await page.waitForTimeout(900);
      await page.screenshot({ path: `${DIR}/size-control-after-${lang}-${width}x${height}.png`, animations: "disabled" });
      await ctx.close();
    });
  }
}
