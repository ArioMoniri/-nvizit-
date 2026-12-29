import { expect, test, type Page } from "@playwright/test";
import { FixtureApi, type Lang, type Scenario } from "./fixtureApi";
import { relay, verdict, voiceWav } from "./hearingKit";

/**
 * MEASUREMENT (C-MED, separate item): from the voice screen, the "answer by typing" key brings the keyboard sheet up
 * on a landscape screen; for a moment part of the question is cut. Every frame for 3 s from the tap: how much of
 * her words is out of sight (scroll), how far the question runs under the sheet, whether the question's first line
 * stays in view, the words' size (--say-fit) and where the sheet is (its top). Logged only (KBENTRY lines); nothing
 * asserted but that the keyboard came up. Demo fixture only.
 */
test.use({
  launchOptions: { args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", `--use-file-for-fake-audio-capture=${voiceWav("kbentry", 0.2)}`] },
  permissions: ["microphone"],
});
const CONSENTS = ["health_data_processing", "ai_processing_cross_border", "voice_recording"];
const TEXT: Record<"tr" | "ar" | "ru", { q: string; unit: string }> = {
  tr: { q: "Yaklaşık kaç ay önce başladı? Bir yıldan uzunsa, yılı aya çevirmeden de söyleyebilirsiniz.", unit: "ay" },
  ar: { q: "قبل كم شهرًا تقريبًا بدأت الشكوى؟ إن كانت أكثر من سنة، يمكنكم ذكرها بالسنوات.", unit: "شهر" },
  ru: { q: "Примерно сколько месяцев назад это началось? Если больше года, можно назвать срок в годах.", unit: "месяцев" },
};
const TYPE_KEY = { tr: "Yazarak yanıtla", ar: "أجيبوا بالكتابة", ru: "Ответить текстом" } as const;
const SIZES = [
  { name: "landscape kiosk 1280x800", width: 1280, height: 800 },
  { name: "landscape kiosk 1280x900", width: 1280, height: 900 },
  { name: "laptop 1440x900", width: 1440, height: 900 },
  { name: "landscape kiosk 1920x1080", width: 1920, height: 1080 },
];

type Frame = { t: number; hidden: number; under: number; start: boolean; fit: number; sheet: number };
const trace = (page: Page, ms: number) =>
  page.evaluate(
    (ms) =>
      new Promise<Frame[]>((done) => {
        const out: Frame[] = [];
        const t0 = performance.now();
        const f = () => {
          const stage = document.querySelector<HTMLElement>(".stg");
          const turn = document.querySelector<HTMLElement>(".sg-say .sg-say__turn");
          const line = document.querySelector<HTMLElement>(".sg-say .sg-line");
          const dock = document.querySelector<HTMLElement>(".sg-dock");
          const sheet = dock ? dock.getBoundingClientRect().top : innerHeight;
          const hidden = turn ? turn.scrollHeight - turn.clientHeight : 0;
          let under = 0;
          let start = true;
          if (line && turn) {
            const rs = line.getClientRects();
            const first = rs[0];
            const last = rs[rs.length - 1];
            const tr = turn.getBoundingClientRect();
            const floor = Math.min(tr.bottom, sheet);
            if (last) under = Math.max(0, Math.round(last.bottom - sheet));
            // the question's first line wholly in view: inside her words' box, above the sheet, on screen
            if (first) start = first.top >= Math.max(0, tr.top) - 1 && first.bottom <= floor + 1;
          }
          out.push({ t: Math.round(performance.now() - t0), hidden, under, start, fit: parseFloat(stage?.style.getPropertyValue("--say-fit") || "1"), sheet: Math.round(sheet) });
          if (performance.now() - t0 < ms) requestAnimationFrame(f);
          else done(out);
        };
        requestAnimationFrame(f);
      }),
    ms,
  );

for (const size of SIZES) {
  for (const lang of ["tr", "ar", "ru"] as const) {
    test(`keyboard entry from the voice screen: ${size.name}, ${lang}`, async ({ browser, browserName }) => {
      test.skip(browserName !== "chromium", "the fake microphone is Chromium's");
      test.setTimeout(120_000);
      const ctx = await browser.newContext({ viewport: { width: size.width, height: size.height }, deviceScaleFactor: 1, hasTouch: true, locale: "tr-TR", serviceWorkers: "block", permissions: ["microphone"] });
      const page = await ctx.newPage();
      await relay(page, "", verdict("good", "good", "ok", -20, 30));
      const q = { item_id: "onset_months_count", kind: "number", text_tr: TEXT[lang].q, options: [], unit: { code: "month", text_tr: TEXT[lang].unit }, allow_skip: true, allow_unknown: true, tier: "T2", clip_url: null, group_id: null };
      const api = new FixtureApi({ resumeAt: "question_1", firstQuestion: q, presentation: { host: { intro_lines: [] } }, collected: true, language: lang as Lang } as Scenario);
      await api.install(page);
      await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), CONSENTS);
      await page.goto("/");
      await expect(page.locator(".sg-line")).toContainText(TEXT[lang].q.slice(0, 12), { timeout: 60_000 });
      const key = page.locator(`.sg-dock button[aria-label="${TYPE_KEY[lang]}"]`).first();
      await expect(key).toBeVisible({ timeout: 30_000 });
      await page.waitForTimeout(1500); // the voice screen settled
      const frames = trace(page, 3000);
      await key.click();
      const fr = await frames;
      await expect(page.locator(".sg-dock.is-kb .sg-osk")).toBeVisible({ timeout: 5_000 });
      // summary: cut = hidden > 1 px or the question under the sheet > 1 px
      const cut = fr.filter((x) => x.hidden > 1 || x.under > 1);
      let cutMs = 0;
      for (let i = 1; i < fr.length; i++) if (fr[i - 1]!.hidden > 1 || fr[i - 1]!.under > 1) cutMs += fr[i]!.t - fr[i - 1]!.t;
      const end = fr[fr.length - 1]!;
      const sheetStill = (() => {
        for (let i = fr.length - 1; i > 0; i--) if (Math.abs(fr[i]!.sheet - end.sheet) > 1) return fr[i + 1]?.t ?? end.t;
        return 0;
      })();
      const fitStill = (() => {
        for (let i = fr.length - 1; i > 0; i--) if (Math.abs(fr[i]!.fit - end.fit) > 0.001) return fr[i + 1]?.t ?? end.t;
        return 0;
      })();
      const fits = [...new Set(fr.map((x) => x.fit.toFixed(3)))];
      const summary = {
        cutMs,
        firstCut: cut[0]?.t ?? -1,
        lastCut: cut[cut.length - 1]?.t ?? -1,
        worstHidden: Math.max(...fr.map((x) => x.hidden)),
        worstUnder: Math.max(...fr.map((x) => x.under)),
        startLostFrames: fr.filter((x) => !x.start).length,
        startLostMs: fr.reduce((a, x, i) => (i && !fr[i - 1]!.start ? a + x.t - fr[i - 1]!.t : a), 0),
        sheetStillAt: sheetStill,
        fitStillAt: fitStill,
        fitPath: fits.join(">"),
        minFit: Math.min(...fr.map((x) => x.fit)),
        endFit: end.fit,
        endHidden: end.hidden,
        endUnder: end.under,
        frames: fr.length,
      };
      console.log(`KBENTRY ${size.name} ${lang} ${JSON.stringify(summary)}`);
      // the cut frames themselves (t:hidden:under:start:fit:sheet), at most 40
      console.log(`KBENTRY-FRAMES ${size.name} ${lang} ${cut.slice(0, 40).map((x) => `${x.t}:${x.hidden}:${x.under}:${x.start ? 1 : 0}:${x.fit}:${x.sheet}`).join(" ")}`);
      await ctx.close();
    });
  }
}
