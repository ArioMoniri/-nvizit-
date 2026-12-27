import { mkdirSync } from "node:fs";
import { expect, test, type Browser, type Page } from "@playwright/test";
import { FixtureApi, type Scenario } from "./fixtureApi";

/**
 * C-MED, v1.0.1 (required): in the chat view on a phone, a question whose card (the question and its answers) is
 * taller than the log's view lands at its TOP, so the patient reads the question before the answers; any other turn
 * lands at the end as before, the composer in sight. The test never scrolls: what is measured and shot is where the
 * app itself put the log. Cases: the onset card, the body map, the longest list in the packs (pain_sites, 29 rows),
 * and a short yes/no card (the regression).
 */
const ONSET = {
  item_id: "onset",
  kind: "single_choice",
  label_tr: "Başlangıç zamanı",
  text_tr: "Şikâyetiniz ne zamandır var?",
  tier: "T1",
  allow_skip: false,
  allow_unknown: true,
  options: [
    { code: "today", text_tr: "Bugün" },
    { code: "yesterday", text_tr: "Dün" },
    { code: "few_days", text_tr: "Birkaç gün önce" },
    { code: "weeks", text_tr: "Birkaç hafta önce" },
    { code: "months", text_tr: "Birkaç ay önce ya da daha da önce" },
  ],
};
// content/packs/common.yaml pain_sites (the longest list in the packs), as signed
const SITES = [
  ["bas", "Baş"], ["boyun", "Boyun"], ["bogaz", "Boğaz"], ["sirt", "Sırt"], ["gogus", "Göğüs"], ["bel", "Bel"],
  ["sag_yan", "Sağ yan (böğür)"], ["sol_yan", "Sol yan (böğür)"], ["karin", "Karın"], ["alt_karin", "Alt karın"],
  ["kasik_sag", "Sağ kasık"], ["kasik_sol", "Sol kasık"], ["sag_omuz", "Sağ omuz"], ["sol_omuz", "Sol omuz"],
  ["sag_kol", "Sağ kol"], ["sol_kol", "Sol kol"], ["sag_el", "Sağ el ya da el bileği"], ["sol_el", "Sol el ya da el bileği"],
  ["sag_kalca", "Sağ kalça"], ["sol_kalca", "Sol kalça"], ["sag_diz", "Sağ diz"], ["sol_diz", "Sol diz"],
  ["sag_bacak", "Sağ bacak"], ["sol_bacak", "Sol bacak"], ["sag_ayak", "Sağ ayak"], ["sol_ayak", "Sol ayak"],
  ["tum_vucut", "Tüm vücut"], ["ameliyat_yeri", "Ameliyat yeri"], ["diger", "Diğer"],
];
const PAIN_SITES = {
  item_id: "pain_sites",
  kind: "multi_choice",
  label_tr: "Ağrının yeri",
  text_tr: "Ağrınız nerede? Birden fazlasını seçebilirsiniz.",
  tier: "T1",
  allow_skip: false,
  allow_unknown: true,
  options: SITES.map(([code, text_tr]) => ({ code, text_tr })),
};
const YESNO = {
  item_id: "fever",
  kind: "yes_no",
  label_tr: "Ateş",
  text_tr: "Ateşiniz var mı?",
  tier: "T1",
  allow_skip: false,
  allow_unknown: true,
  options: [],
};
const CASES: { name: string; scenario: Record<string, unknown>; text: string | null; tall: boolean }[] = [
  { name: "onset card", scenario: { resumeAt: "question_1", firstQuestion: ONSET }, text: ONSET.text_tr, tall: true },
  { name: "body map", scenario: { resumeAt: "question_1", collected: true, localise: "body" }, text: "Ağrı vücudunuzun neresinde?", tall: true },
  { name: "longest list (pain_sites)", scenario: { resumeAt: "question_1", firstQuestion: PAIN_SITES }, text: PAIN_SITES.text_tr, tall: true },
  { name: "short yes/no card", scenario: { resumeAt: "question_1", firstQuestion: YESNO }, text: YESNO.text_tr, tall: false },
];
const SIZES = [
  { name: "phone 390x844", width: 390, height: 844 },
  { name: "phone 360x740", width: 360, height: 740 },
];
const SHOTS = "chat-qtop-shots";

async function open(browser: Browser, size: { width: number; height: number }, scenario: Record<string, unknown>): Promise<Page> {
  const context = await browser.newContext({ viewport: { width: size.width, height: size.height }, hasTouch: true, serviceWorkers: "block" });
  const page = await context.newPage();
  const api = new FixtureApi(scenario as unknown as Scenario);
  await api.install(page);
  await page.goto("/");
  await expect(page.locator(".pw-bubble--answers, .pw-chat__item--chips").last()).toBeVisible({ timeout: 60_000 });
  await page.waitForTimeout(2000); // the app's own (smooth) scroll settles; the test never scrolls
  return page;
}

for (const size of SIZES) {
  for (const c of CASES) {
    test(`chat view, no manual scroll: ${c.tall ? "the question above its answers" : "a short card at the end"}: ${c.name}, ${size.name}`, async ({ browser }) => {
      test.setTimeout(120_000);
      const page = await open(browser, size, c.scenario);
      await expect(page.locator(".sg-dock")).toHaveCount(0); // the chat view, not the stage
      const m = await page.evaluate((text) => {
        const r = (e: Element | null | undefined) => {
          if (!e) return null;
          const b = e.getBoundingClientRect();
          return { t: b.top, b: b.bottom, l: b.left, r: b.right };
        };
        const log = document.querySelector<HTMLElement>(".pw-chat__log")!;
        const items = log.querySelectorAll<HTMLElement>(".pw-chat__msgs > .pw-chat__item");
        const last = items[items.length - 1]!;
        const bubble = last.querySelector(".pw-bubble--answers") ?? last.previousElementSibling?.querySelector(".pw-bubble") ?? last;
        // the question's words: the element holding the text (or the bubble's first line of text)
        let q: Element | null = null;
        if (text) {
          const walker = document.createTreeWalker(bubble, NodeFilter.SHOW_TEXT);
          for (let n = walker.nextNode(); n; n = walker.nextNode()) if ((n.textContent ?? "").includes(text.slice(0, 14))) q = n.parentElement;
        } else {
          q = bubble.querySelector(".chatx-turn__text, .ov-bubble__body p, .ov-bubble__body") ?? bubble;
        }
        const first = last.querySelector("button:not(.chatx-who button)");
        const qb = r(q);
        const hit = qb ? document.elementFromPoint(Math.min(qb.r - 4, qb.l + 12), qb.t + Math.min(8, (qb.b - qb.t) / 2)) : null;
        return {
          log: r(log)!,
          q: qb,
          qCovered: !!qb && !(hit && (q === hit || q!.contains(hit) || hit.contains(q!))),
          first: r(first),
          atEnd: log.scrollHeight - log.scrollTop - log.clientHeight,
          composer: r(document.querySelector(".pw-composer")),
          vh: window.innerHeight,
          lastH: last.getBoundingClientRect().height,
          view: log.clientHeight,
        };
      }, c.text);
      test.info().annotations.push({ type: `${c.name} ${size.name}`, description: JSON.stringify({ lastH: Math.round(m.lastH), view: m.view, atEnd: Math.round(m.atEnd) }) });
      mkdirSync(SHOTS, { recursive: true });
      await page.screenshot({ path: `${SHOTS}/chat-qtop-${c.name.replace(/[^a-z]+/gi, "-")}-${size.width}x${size.height}.png` });
      // the composer in sight in every case
      expect(m.composer && m.composer.b <= m.vh + 0.5 && m.composer.t >= 0, "the composer off screen").toBe(true);
      expect(m.q, "the question's words not found").toBeTruthy();
      expect(m.first, "no answer button").toBeTruthy();
      // the question's words and the first row of answers both in the log's view, the words not under the header
      expect(m.q!.t, "the question above the view").toBeGreaterThanOrEqual(m.log.t - 0.5);
      expect(m.q!.b, "the question below the view").toBeLessThanOrEqual(m.log.b + 0.5);
      expect(m.qCovered, "the question covered (header or tabs over it)").toBe(false);
      expect(m.first!.t, "the first answers above the view").toBeGreaterThanOrEqual(m.log.t - 0.5);
      expect(m.first!.b, "the first answers below the view").toBeLessThanOrEqual(m.log.b + 0.5);
      if (c.tall) expect(m.lastH, "the case is not taller than the view (not the case under test)").toBeGreaterThan(m.view);
      else if (m.lastH <= m.view) expect(m.atEnd, "a short card not at the end").toBeLessThanOrEqual(2);
      // (at 360 x 740 even the yes/no card, with its «Bilmiyorum», is taller than the view: it is then shown from its
      // top by the same rule; at 390 x 844 it fits and must land at the end)
      if (!c.tall && size.width === 390) expect(m.lastH, "the short card does not fit at 390 (no end case left)").toBeLessThanOrEqual(m.view);
      await page.context().close();
    });
  }
}
