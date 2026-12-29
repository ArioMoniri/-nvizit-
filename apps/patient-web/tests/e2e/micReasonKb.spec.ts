import { mkdirSync } from "node:fs";
import { expect, test, type Page } from "@playwright/test";
import { FixtureApi, type Lang, type Scenario } from "./fixtureApi";
import { relay, verdict, voiceWav } from "./hearingKit";

/**
 * v1.0.1 (C-MED with the orchestrator): can the microphone's reason (data-tip, the lane under the top row) open
 * while the on-screen keyboard is up on a landscape screen? Measured at the four landscape sizes in TR/AR/RU:
 * the reason first opens on its own (a poor verdict), then the keyboard comes up, the mic key is tapped twice
 * (muted, then live again) and one more verdict arrives, all with the keyboard up. Every frame from the tap on
 * the field: the keyboard up with the reason in view or `data-tip` on the stage counts, and the question must
 * stay whole (hidden 0) with her words never stepped down. Demo fixture only.
 */
test.use({
  launchOptions: { args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", `--use-file-for-fake-audio-capture=${voiceWav("kbtip", 0.004)}`] },
  permissions: ["microphone"],
});
const CONSENTS = ["health_data_processing", "ai_processing_cross_border", "voice_recording"];
const TEXT: Record<"tr" | "ar" | "ru", { q: string; unit: string }> = {
  tr: { q: "Yaklaşık kaç ay önce başladı? Bir yıldan uzunsa, yılı aya çevirmeden de söyleyebilirsiniz.", unit: "ay" },
  ar: { q: "قبل كم شهرًا تقريبًا بدأت الشكوى؟ إن كانت أكثر من سنة، يمكنكم ذكرها بالسنوات.", unit: "شهر" },
  ru: { q: "Примерно сколько месяцев назад это началось? Если больше года, можно назвать срок в годах.", unit: "месяцев" },
};
const SIZES = [
  { name: "landscape kiosk 1280x800", width: 1280, height: 800 },
  { name: "landscape kiosk 1280x900", width: 1280, height: 900 },
  { name: "laptop 1440x900", width: 1440, height: 900 },
  { name: "landscape kiosk 1920x1080", width: 1920, height: 1080 },
];
const SHOTS = "mic-reason-kb-shots";
/** The dock's "answer by typing" key, as each language names it (src/i18n). */
const TYPE_KEY = { tr: "Yazarak yanıtla", ar: "أجيبوا بالكتابة", ru: "Ответить текстом" } as const;

type Watch = { frames: number; kbFrames: number; tipWithKb: number; firstAt: number; hiddenEarly: number; hidden: number; topMoves: number };
/** Every frame for `ms`: the keyboard up with the reason in view (or data-tip set), her words' cut and their top. */
const watch = (page: Page, ms: number) =>
  page.evaluate(
    (ms) =>
      new Promise<Watch>((done) => {
        const t0 = performance.now();
        const w: Watch = { frames: 0, kbFrames: 0, tipWithKb: 0, firstAt: -1, hiddenEarly: 0, hidden: 0, topMoves: 0 };
        let top = -1;
        let kb0 = -1;
        const f = () => {
          const stage = document.querySelector<HTMLElement>(".stg");
          const kb = !!stage && stage.dataset.kb !== undefined;
          const tip = document.querySelector<HTMLElement>('[data-testid="mic-reason"]');
          const tipShown = !!tip && tip.getBoundingClientRect().width > 0 && parseFloat(getComputedStyle(tip).opacity) > 0.05;
          w.frames += 1;
          if (kb) {
            w.kbFrames += 1;
            if (tipShown || stage!.hasAttribute("data-tip")) {
              w.tipWithKb += 1;
              if (w.firstAt < 0) w.firstAt = Math.round(performance.now() - t0);
            }
            if (kb0 < 0) kb0 = performance.now();
            // settled: 1.5 s after the keyboard first shows (the sheet's slide and the fit's passes are over)
            const late = performance.now() - kb0 > 1500;
            const turn = document.querySelector<HTMLElement>(".sg-say .sg-say__turn");
            const cut = turn ? turn.scrollHeight - turn.clientHeight : 0;
            if (late) w.hidden = Math.max(w.hidden, cut);
            else w.hiddenEarly = Math.max(w.hiddenEarly, cut);
            const say = document.querySelector<HTMLElement>(".sg-say");
            const t = say ? Math.round(say.getBoundingClientRect().top) : -1;
            // settled, her words' top never moves (no step-down)
            if (late) {
              if (top >= 0 && Math.abs(t - top) > 1) w.topMoves += 1;
              top = t;
            }
          }
          if (performance.now() - t0 < ms) requestAnimationFrame(f);
          else done(w);
        };
        requestAnimationFrame(f);
      }),
    ms,
  );

for (const size of SIZES) {
  for (const lang of ["tr", "ar", "ru"] as const) {
    test(`mic reason while the keyboard is up: ${size.name}, ${lang}`, async ({ browser, browserName }) => {
      test.skip(browserName !== "chromium", "the fake microphone is Chromium's");
      test.setTimeout(120_000);
      const ctx = await browser.newContext({ viewport: { width: size.width, height: size.height }, deviceScaleFactor: 1, hasTouch: true, locale: "tr-TR", serviceWorkers: "block", permissions: ["microphone"] });
      const page = await ctx.newPage();
      const ctl = await relay(page, "", verdict("poor", "far", "quiet", -48, 9));
      const q = { item_id: "onset_months_count", kind: "number", text_tr: TEXT[lang].q, options: [], unit: { code: "month", text_tr: TEXT[lang].unit }, allow_skip: true, allow_unknown: true, tier: "T2", clip_url: null, group_id: null };
      const api = new FixtureApi({ resumeAt: "question_1", firstQuestion: q, presentation: { host: { intro_lines: [] } }, collected: true, language: lang as Lang } as Scenario);
      await api.install(page);
      await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), CONSENTS);
      await page.goto("/");
      await expect(page.locator(".sg-line")).toContainText(TEXT[lang].q.slice(0, 12), { timeout: 60_000 });
      // the reason opens on its own first (the auto-open path is live on this screen)
      const tip = page.getByTestId("mic-reason");
      const opened = await tip.waitFor({ state: "visible", timeout: 30_000 }).then(
        () => true,
        () => false,
      );
      // with the microphone live the dock is the voice one: the keyboard comes up from its "answer by typing" key
      // (or a tap on the field where one shows)
      const seen = watch(page, 6000);
      const field = page.locator(".sg-field");
      if (await field.isVisible()) {
        const fb = await field.boundingBox();
        await page.touchscreen.tap(fb!.x + fb!.width / 2, fb!.y + fb!.height / 2);
      } else {
        await page.locator(`.sg-dock button[aria-label="${TYPE_KEY[lang]}"]`).first().click({ timeout: 15_000 });
        await page.waitForTimeout(300);
        const osk = page.locator(".sg-dock.is-kb .sg-osk");
        if (!(await osk.isVisible()) && (await field.isVisible())) {
          const fb = await field.boundingBox();
          await page.touchscreen.tap(fb!.x + fb!.width / 2, fb!.y + fb!.height / 2);
        }
      }
      await expect(page.locator(".sg-dock.is-kb .sg-osk")).toBeVisible({ timeout: 15_000 });
      await page.waitForTimeout(1200);
      // with the keyboard up: the mic key twice (off, then on again), and one more poor verdict ("too loud")
      const mic = page.locator(".sg-hist.sg-mic button");
      const micThere = await mic.isVisible();
      if (micThere) {
        await mic.click();
        await page.waitForTimeout(600);
        await mic.click();
      }
      ctl.final("");
      await page.waitForTimeout(400);
      const kbStill = await page.locator(".stg[data-kb]").count();
      mkdirSync(SHOTS, { recursive: true });
      await page.screenshot({ path: `${SHOTS}/${size.width}x${size.height}-${lang}.png` });
      const w = await seen;
      console.log(`MICKB ${size.name} ${lang} ${JSON.stringify({ openedBefore: opened, micKey: micThere, kbAfterMicTaps: kbStill, ...w })}`);
      expect(w.kbFrames, "the keyboard came up").toBeGreaterThan(0);
      expect(w.tipWithKb, `the reason (or data-tip) with the keyboard up, first at ${w.firstAt} ms`).toBe(0);
      expect(w.hidden, "the question whole, settled").toBeLessThanOrEqual(1);
      expect(w.topMoves, "her words never stepped down").toBe(0);
      await ctx.close();
    });
  }
}
