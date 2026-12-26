import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { expect, test, type Browser, type Page } from "@playwright/test";
import { FixtureApi, type Lang, type Scenario } from "./fixtureApi";

/**
 * Nothing overlaps on the stage, in any state, in the three layouts, left-to-right and right-to-left:
 * her words, the section headline and its tick, the header controls, the sheet, the tray, the patient's
 * tile, the small figure of the video hand-over and the logo each keep their own region; and whatever
 * covers the character, her eyes stay clear above it (she peeks over its edge), under the header and on
 * the screen. Placement is computed from what is measured, so the checks include an answer control far
 * taller than any signed one and the colleague's differently proportioned figure.
 */
const manifest = JSON.parse(readFileSync(fileURLToPath(new URL("../../public/stage/clips/manifest.json", import.meta.url)), "utf8")) as {
  characters: Record<"host" | "colleague", { head: number; eyes: number; chin: number; half: number }>;
};
const LAYOUTS = [
  { name: "landscape kiosk", width: 1366, height: 900 },
  { name: "portrait kiosk", width: 1080, height: 1920 },
  { name: "phone", width: 390, height: 844 },
] as const;
const LANGS: Lang[] = ["tr", "ar"];
const INTRO = { host: { intro_lines: ["Merhaba, hoş geldiniz! Ben Viva."] } };

async function open(browser: Browser, layout: (typeof LAYOUTS)[number], scenario: Scenario): Promise<Page> {
  const ctx = await browser.newContext({ viewport: { width: layout.width, height: layout.height }, hasTouch: true, locale: "tr-TR", serviceWorkers: "block" });
  const page = await ctx.newPage();
  // A pod with her clips (#425: a line whose voice cannot be heard keeps a "Dinle", a state of its own).
  await new FixtureApi({ clips: true, ...scenario }).install(page);
  await page.addInitScript(() => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(["health_data_processing"])));
  await page.goto("/");
  await expect(page.locator(".stg")).toBeVisible();
  return page;
}

/** Overlaps and hidden faces on the screen as it stands now (after motion has settled); empty when all is well. */
async function faults(page: Page): Promise<string[]> {
  await page.waitForTimeout(1100);
  return page.evaluate((characters) => {
    type B = { name: string; l: number; t: number; r: number; b: number };
    const root = document.querySelector<HTMLElement>(".stg")!;
    const shown = (el: Element) => {
      const cs = getComputedStyle(el);
      if (cs.visibility === "hidden" || cs.display === "none" || Number(cs.opacity) === 0 || el.closest("[inert]")) return false;
      const r = el.getBoundingClientRect();
      return r.width > 0 && r.height > 0;
    };
    const boxes = (name: string, sel: string, clip?: Element | null): B[] =>
      [...root.querySelectorAll(sel)].filter(shown).flatMap((el, i) => {
        const r = el.getBoundingClientRect();
        const c = clip?.getBoundingClientRect();
        const b = { name: `${name}${i || ""}`, l: Math.max(r.left, c?.left ?? -1e9), t: Math.max(r.top, c?.top ?? -1e9), r: Math.min(r.right, c?.right ?? 1e9), b: Math.min(r.bottom, c?.bottom ?? 1e9) };
        return b.r > b.l && b.b > b.t ? [b] : [];
      });
    const hit = (a: B, b: B) => a.l < b.r - 1 && a.r > b.l + 1 && a.t < b.b - 1 && a.b > b.t + 1;
    const region = root.querySelector(".sg-say__turn");
    // Text in the line is as wide as its words, not as its block.
    const words = (sel: string, name: string): B[] =>
      [...root.querySelectorAll<HTMLElement>(sel)].filter(shown).flatMap((el) => {
        // As wide as its words (a range), as tall as its lines (the element: a range's glyph box is taller).
        const range = document.createRange();
        range.selectNodeContents(el);
        const r = range.getBoundingClientRect();
        const e = el.getBoundingClientRect();
        // What scrolls inside its region is seen only inside it.
        const c = (el.closest(".sg-say__turn") ?? el.closest(".stg[data-stage='done'] .sg-say") ?? el).getBoundingClientRect();
        const b = { name, l: Math.max(r.left, e.left, c.left), t: Math.max(e.top, c.top), r: Math.min(r.right, e.right, c.right), b: Math.min(e.bottom, c.bottom) };
        return b.r > b.l && b.b > b.t ? [b] : [];
      });
    const text = [...words(".sg-say .sg-line", "caption"), ...words(".sg-say .sg-pre", "lead"), ...words(".sg-won span", "headline"), ...boxes("tick", ".sg-won svg", region), ...boxes("colleague name", ".sg-who", region), ...boxes("way out", ".sg-alt"), ...boxes("thinking line", ".sg-think"), ...words(".sg-fin .sg-xl", "finish title"), ...words(".sg-fin .sg-next", "finish row"), ...boxes("finish ring", ".sg-fin svg")];
    const sheet = root.dataset.sheet ? boxes("sheet", ".sg-sheet") : [];
    const controls = [...boxes("journey", ".sg-bar"), ...boxes("round control", ".sg-hist"), ...boxes("tray", ".sg-dock:not(.is-gone)"), ...boxes("patient tile", ".sg-heard:not(.is-gone)"), ...sheet, ...boxes("logo", ".vx-corner")];
    const hv = root.dataset.stage === "hv";
    const actor = root.querySelector<HTMLElement>(hv ? ".sg-col" : ".sg-viva");
    const figure = (el: HTMLElement, a: { head: number; eyes: number; half: number }, name: string, to: number): B => {
      const r = el.getBoundingClientRect();
      const cx = r.left + r.width / 2;
      return { name, l: cx - a.half * r.width, r: cx + a.half * r.width, t: r.top + a.head * r.height, b: r.top + to * r.height };
    };
    const all = [...text, ...controls];
    // In the video hand-over the host waits small in a corner: her whole head is a region too.
    const mini = hv ? root.querySelector<HTMLElement>(".sg-viva") : null;
    if (mini && shown(mini)) all.push(figure(mini, characters.host, "small host", characters.host.chin));
    const out: string[] = [];
    for (let i = 0; i < all.length; i += 1) for (let j = i + 1; j < all.length; j += 1) if (hit(all[i]!, all[j]!)) out.push(`${all[i]!.name} overlaps ${all[j]!.name}`);
    if (actor && shown(actor)) {
      const a = characters[hv ? "colleague" : "host"];
      const eyes = figure(actor, a, "her eyes", a.eyes + 0.04);
      for (const b of all) if (!b.name.startsWith("small host") && hit(eyes, b)) out.push(`${b.name} lies over her eyes`);
      if (eyes.t < 0 || eyes.l < 0 || eyes.r > window.innerWidth || eyes.b > window.innerHeight) out.push("her eyes are off the screen");
      if (actor.getBoundingClientRect().width < 90) out.push("she is too small to see");
      // A kiosk always has room above or beside a cover: she is never pushed into a corner there.
      if (root.dataset.peek === "corner" && window.innerWidth >= 1000) out.push("she is squeezed into a corner on a kiosk");
    }
    if (out.length) {
      const r = (sel: string) => {
        const b = root.querySelector(sel)?.getBoundingClientRect();
        return b ? [b.left, b.top, b.right, b.bottom].map(Math.round).join(",") : "-";
      };
      out.push(`(peek ${root.dataset.peek}; she ${r(hv ? ".sg-col" : ".sg-viva")}; words ${r(".sg-say")}; tray ${r(".sg-dock")}; sheet ${r(".sg-sheet")}; ${root.getAttribute("style")})`);
    }
    return out;
  }, manifest.characters);
}

/** Clean once motion has settled (a line may change, or a tray morph, while we look: then look again). */
async function expectClean(page: Page, state: string): Promise<void> {
  await expect.poll(() => faults(page), { message: state, timeout: 8000, intervals: [0, 600, 1200] }).toEqual([]);
}

const dock = (page: Page) => page.locator(".sg-dock");
const kbKey = (page: Page) => dock(page).locator(".sg-key--quiet.sg-key--sq").last();

for (const layout of LAYOUTS) {
  for (const lang of LANGS) {
    test(`no overlap, eyes clear: every state, ${layout.name}, ${lang}`, async ({ browser }) => {
      test.setTimeout(240_000);
      const page = await open(browser, layout, { resumeAt: "question_1", presentation: INTRO, collected: true, language: lang });
      await expect(page.locator(".stg")).toHaveAttribute("dir", lang === "ar" ? "rtl" : "ltr");
      await expect(page.locator(".sg-line")).toBeVisible();
      await expectClean(page, "intro");
      await dock(page).locator(".sg-key--pri").click();

      await expect(dock(page).locator(".sg-yes")).toBeVisible({ timeout: 30_000 });
      await expectClean(page, "yes / no");

      // #442: with the answer list (`collected`) the journey is the one way to the answers; the round slot
      // beside it holds the question page's tools (#440).
      await expect(page.getByRole("button", { name: "Görüşme geçmişini aç" })).toHaveCount(0);
      await page.locator(".sg-pace button").click();
      await expect(page.locator(".sg-sheet h2")).toBeVisible();
      await expectClean(page, "tools sheet");
      await page.locator(".sg-sheet .sg-x").click();
      // RB-62: with her on the stage the summary is on her notepad, a close-up of the page she holds (her
      // eyes leave the frame by design, the rest of the stage steps back): the page lies on the screen, whole.
      await page.locator(".sg-bar button").click();
      const pad = page.locator(".sg-note");
      await expect(pad).toHaveAttribute("data-arrived", "", { timeout: 8000 });
      await expect(pad.locator("h2")).toBeVisible();
      const box = (await pad.boundingBox())!;
      expect(box.x).toBeGreaterThanOrEqual(0);
      expect(box.y).toBeGreaterThanOrEqual(0);
      expect(box.x + box.width).toBeLessThanOrEqual(layout.width + 0.5);
      expect(box.y + box.height).toBeLessThanOrEqual(layout.height + 0.5);
      await page.locator(".sg-note-x").click();
      await expect(pad).toHaveCount(0, { timeout: 6000 });

      await kbKey(page).click();
      await expect(page.locator(".sg-field")).toBeVisible();
      await expectClean(page, "typing");
      await page.locator(".sg-field").fill(lang === "ar" ? "لا" : "hayır");
      await page.keyboard.press("Enter");

      // Section complete, then the number question (typed: the field stays), then the option tiles.
      await expect(page.locator(".sg-won")).toBeVisible({ timeout: 30_000 });
      await expectClean(page, "section complete");
      await expect(page.locator(".sg-field")).toBeVisible({ timeout: 30_000 });
      await expectClean(page, "typed answer");
      await page.locator(".sg-field").fill("100");
      await page.keyboard.press("Enter");
      await expect(dock(page).locator(".sg-opt").first()).toBeVisible({ timeout: 30_000 });
      await dock(page).locator(".sg-opt").first().click();
      await expectClean(page, "option tiles");

      // A corrected answer: the same question with its control and the way out; then a typed one (the
      // keyboard and the way out under her words).
      // #442: from her notepad (the one way to the answers).
      await page.locator(".sg-bar button").click();
      await expect(page.locator(".sg-note[data-full]")).toBeVisible({ timeout: 8000 });
      await page.locator(".sg-note .sg-it:not([disabled])").first().click();
      await expect(page.locator(".sg-alt:not(.sg-listen)")).toBeVisible({ timeout: 30_000 });
      await expectClean(page, "correction");
      // Cancelled: the notepad it came from is back.
      await page.locator(".sg-alt:not(.sg-listen)").click();
      await expect(page.locator(".sg-note[data-full]")).toBeVisible({ timeout: 30_000 });
      await page.locator(".sg-note .sg-it:not([disabled])").nth(1).click();
      await expect(page.locator(".sg-field")).toHaveValue("100", { timeout: 30_000 });
      await expectClean(page, "typed correction");
      await page.context().close();
    });

    test(`no overlap at the finish, ${layout.name}, ${lang}`, async ({ browser }) => {
      const page = await open(browser, layout, { resumeAt: "done", presentation: { celebrations: { level: "full" } }, language: lang });
      await expect(page.locator(".sg-fin h1")).toBeVisible();
      // Every row in, the time and the room from the server and the countdown included, and their rise over.
      await expect(page.locator(".sg-fin .sg-next")).toHaveCount(5);
      await expect(page.locator(".sg-fin .sg-next").last()).toHaveCSS("opacity", "1", { timeout: 5000 });
      await expectClean(page, "finish");
      await page.context().close();
    });
  }

  test(`she peeks over a generated control of any height and over the facts card, ${layout.name}`, async ({ browser }) => {
    test.setTimeout(120_000);
    // Far more options than any signed question has: the tray grows as tall as it may.
    const options = Array.from({ length: 16 }, (_, i) => ({ code: `gen_${i}`, text_tr: `Üretilmiş seçenek ${i + 1}` }));
    const tall = await open(browser, layout, { resumeAt: "question_1", presentation: { host: { intro_lines: [] } }, collected: true, firstQuestion: { kind: "single_choice", options } });
    await expect(dock(tall).locator(".sg-opt")).toHaveCount(17, { timeout: 30_000 });
    await expectClean(tall, "sixteen generated options");
    const box = (await tall.locator(".sg-viva").boundingBox())!;
    const tray = (await dock(tall).boundingBox())!;
    const a = manifest.characters.host;
    const crosses = tray.x < box.x + box.width * 0.74 && tray.x + tray.width > box.x + box.width * 0.26;
    // Where the tray lies over her, her eyes are above its top edge: she looks over it.
    if (crosses) expect(box.y + (a.eyes + 0.04) * box.height).toBeLessThanOrEqual(tray.y);
    // The tray then shrinks (a sheet is opened and closed): she follows its edge back.
    await tall.setViewportSize({ width: layout.width, height: Math.round(layout.height * 0.8) });
    await expectClean(tall, "after the screen changed size");
    await tall.context().close();

    const facts = await open(browser, layout, { resumeAt: "confirm", presentation: { host: { intro_lines: [] } }, collected: true });
    await expect(dock(facts).locator(".sg-card")).toBeVisible({ timeout: 30_000 });
    await expectClean(facts, "facts card");
    await facts.context().close();
  });

  test(`the colleague's own proportions: video hand-over, ${layout.name}`, async ({ browser }) => {
    const page = await open(browser, layout, {
      resumeAt: "question_1",
      followupAt: "question_1",
      presentation: { host: { intro_lines: [] }, colleague: { mode: "video", name: "Vida", handover_line: "Meslektaşımın size bir sorusu var.", return_line: "Teşekkürler, not aldım. Devam edelim." } },
    });
    await expect(page.locator('.stg[data-stage="hv"][data-col]')).toBeVisible({ timeout: 30_000 });
    await expect(dock(page).locator(".sg-yes")).toBeVisible({ timeout: 30_000 });
    await expectClean(page, "colleague on video");
    await page.context().close();
  });
}
