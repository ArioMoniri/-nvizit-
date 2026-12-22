import { mkdirSync } from "node:fs";
import { expect, test, type Page } from "@playwright/test";
import { ar } from "../../src/i18n/ar";
import { tr } from "../../src/i18n/tr";
import { FixtureApi } from "./fixtureApi";

/**
 * Review shots of the answer cards (RB-68 round 9), deviceScaleFactor 1: questions with 3, 4, 5 and 8 answers
 * and one that mixes pictures with cards that have none ("Diğer", "Hiçbiri", "Bilmiyorum"), in Turkish and
 * Arabic, at the designed and the largest size, on a phone, the portrait kiosk, the landscape kiosk and a tablet.
 * Runs only when CARD_SHOTS_DIR names a folder:  CARD_SHOTS_DIR=/path pnpm e2e optionCardShots
 * Also checks, on every shot, that the cards of a question have one size and no name is cut.
 * The texts are the signed ones (content/packs, content/packs/i18n/ar), but for the mixed set, a test fixture.
 */
const DIR = process.env.CARD_SHOTS_DIR;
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
const TEXTS = (process.env.CARD_SHOT_TEXTS ?? "normal,larger").split(",");
const ITEMS = process.env.CARD_SHOT_ITEMS?.split(",");

for (const q of QUESTIONS.filter((x) => !ITEMS || ITEMS.includes(x.item))) {
  for (const lang of ["tr", "ar"] as const) {
    for (const [width, height] of VIEWS) {
      for (const text of TEXTS) {
        const name = `${q.item}-n${q[lang].options.length + (q.unknown ? 1 : 0)}-${lang}-${width}x${height}-${text}`;
        test(`cards ${name}`, async ({ browser }) => {
          test.setTimeout(120_000);
          const side = q[lang];
          const question = { kind: q.kind, tier: "T1", allow_skip: false, allow_unknown: !!q.unknown, unit: null, group_id: null, clip_url: null, help_tr: null, item_id: q.item, label_tr: q.item, text_tr: side.text, options: side.options.map(([code, text_tr]) => ({ code, text_tr })) };
          const api = new FixtureApi({ resumeAt: "question_1", language: lang, firstQuestion: question, presentation: {} });
          const ctx = await browser.newContext({ viewport: { width, height }, deviceScaleFactor: 1, hasTouch: true, locale: lang === "ar" ? "ar" : "tr-TR", serviceWorkers: "block" });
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
            const more = document.querySelector(".sg-optwrap")!.hasAttribute("data-more");
            const grid = document.querySelector<HTMLElement>(".sg-grid")!;
            const cols = Number(grid.dataset.cols);
            const all = [...grid.querySelectorAll<HTMLElement>(".sg-opt")];
            const cards = all.map((e) => {
              const b = e.getBoundingClientRect();
              const lb = e.querySelector<HTMLElement>(".sg-lb")!;
              const shown = b.top >= sc.top - 1 && b.bottom <= sc.bottom + 1 && b.bottom <= window.innerHeight;
              const mid = document.elementFromPoint(b.left + b.width / 2, b.top + b.height * 0.75);
              return { kb: e.classList.contains("sg-opt--kb"), w: Math.round(b.width), h: Math.round(b.height), cut: lb.scrollHeight > lb.clientHeight + 1 || lb.scrollWidth > lb.clientWidth + 1, shown, free: !shown || e.contains(mid) };
            });
            const avatar = !!document.querySelector(".sg-viva :is(img, video).is-on");
            const unlit = document.querySelectorAll(".sg-say .sg-line .sg-w:not(.is-on)").length;
            // her words whole above the cards: not capped to scroll, and the cards' top under them
            const turn = document.querySelector<HTMLElement>(".sg-say__turn")!;
            const words = turn.getBoundingClientRect();
            const dock = document.querySelector<HTMLElement>(".sg-dock")!.getBoundingClientRect();
            const sayWhole = turn.scrollHeight <= turn.clientHeight + 4 && (words.right <= dock.left || words.left >= dock.right || words.bottom <= sc.top + 1);
            return { cards, cols, more, avatar, unlit, sayWhole, holes: (cols - (all.length % cols)) % cols };
          });
          const answers = r.cards.filter((c) => !c.kb);
          expect(answers.length).toBe(side.options.length + (q.unknown ? 1 : 0));
          for (const c of r.cards) {
            expect({ w: c.w, h: c.h }, "one size").toEqual({ w: r.cards[0]!.w, h: r.cards[0]!.h });
            expect(c.cut, "name cut").toBe(false);
            expect(Math.min(c.w, c.h)).toBeGreaterThanOrEqual(48);
            expect(c.free, "nothing lies over a shown card").toBe(true);
          }
          // every card shows whole, or the grid says there are more (the fade and the chevron)
          expect(r.cards.every((c) => c.shown) || r.more, "hidden cards without a sign").toBe(true);
          expect(r.holes, "a hole in the last row").toBe(0);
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
// together) and the speech rate, each with its value; one step moves the text and the pictures (data-tz, data-iz).
for (const lang of ["tr", "ar"] as const) {
  test(`size control ${lang}`, async ({ browser }) => {
    test.setTimeout(120_000);
    const side = QUESTIONS[2]![lang];
    const question = { kind: "multi_choice", tier: "T1", allow_skip: false, allow_unknown: false, unit: null, group_id: null, clip_url: null, help_tr: null, item_id: "digestive_symptoms", label_tr: "x", text_tr: side.text, options: side.options.map(([code, text_tr]) => ({ code, text_tr })) };
    const api = new FixtureApi({ resumeAt: "question_1", language: lang, firstQuestion: question, presentation: {} });
    const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 1, hasTouch: true, locale: lang === "ar" ? "ar" : "tr-TR", serviceWorkers: "block" });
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
    await group.getByRole("button", { name: t.textSize.both.larger }).click();
    await expect(page.locator(".stg")).toHaveAttribute("data-tz", "1");
    await expect(page.locator(".stg")).toHaveAttribute("data-iz", "1");
    await expect(group.locator(".sg-size__steps i[data-on]")).toHaveCount(2);
    await expect(page.locator(".sg-sheet").getByRole("group", { name: t.speechRate.group }).locator(".sg-size__value")).toHaveText(t.speechRate.names[2]!);
    await page.waitForTimeout(700);
    mkdirSync(DIR!, { recursive: true });
    await page.screenshot({ path: `${DIR}/size-control-${lang}-390x844.png`, animations: "disabled" });
    await page.getByRole("button", { name: t.stage.close }).click();
    await page.waitForTimeout(900);
    await page.screenshot({ path: `${DIR}/size-control-after-${lang}-390x844.png`, animations: "disabled" });
    await ctx.close();
  });
}
