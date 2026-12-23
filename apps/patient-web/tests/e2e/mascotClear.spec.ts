import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { expect, test, type Browser, type Page } from "@playwright/test";
import { ar } from "../../src/i18n/ar";
import { tr } from "../../src/i18n/tr";
import { FixtureApi, type Lang, type Scenario } from "./fixtureApi";

/**
 * RB-49 (owner decision 116): no button, field or answer tray ever lies over a character (the host, or her
 * colleague on video), on any booth screen, at the kiosk sizes (portrait and landscape), a tablet and a
 * phone, left to right and right to left. The character's box is the visible figure inside her clip
 * square, from the clip manifest's proportions: her head (hair to chin) and her torso (chin to where the
 * clip fades out); the clip's white margins multiply into the page and are not seen. Clipped to the screen. A
 * history or summary sheet may still cover her: she peeks over its top edge (decisions 77, 78), so there
 * only the part of her above the sheet counts. Every control is also at least 48 px in both directions.
 *
 * With RB49_SHOTS_DIR set, a screenshot of every screen is saved there, with its findings beside it (.json).
 */
const manifest = JSON.parse(readFileSync(fileURLToPath(new URL("../../public/stage/clips/manifest.json", import.meta.url)), "utf8")) as {
  characters: Record<"host" | "colleague", { head: number; chin: number; half: number; body: number }>;
};
const SIZES = [
  { name: "kiosk-portrait", width: 1080, height: 1920 },
  { name: "kiosk-landscape", width: 1920, height: 1080 },
  { name: "tablet", width: 820, height: 1180 },
  { name: "phone", width: 390, height: 844 },
] as const;
type Size = (typeof SIZES)[number];
const LANGS: Lang[] = ["tr", "ar"];
const DIR = process.env.RB49_SHOTS_DIR;

test.use({ launchOptions: { args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"] } });

const CONSENTS = ["health_data_processing", "ai_processing_cross_border"];

async function open(browser: Browser, size: Size, scenario: Scenario, opts: { voice?: boolean; research?: boolean } = {}): Promise<Page> {
  const ctx = await browser.newContext({ viewport: { width: size.width, height: size.height }, deviceScaleFactor: 1, hasTouch: true, locale: "tr-TR", serviceWorkers: "block", permissions: opts.voice ? ["microphone"] : [] });
  const page = await ctx.newPage();
  await new FixtureApi(scenario).install(page);
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), [...CONSENTS, ...(opts.voice ? ["voice_recording"] : []), ...(opts.research ? ["research"] : [])]);
  await page.goto("/");
  await expect(page.locator(".stg")).toBeVisible();
  return page;
}

/** Controls over a character, and controls smaller than 48 px, on the screen as it stands once motion has settled. */
async function faults(page: Page): Promise<string[]> {
  return page.evaluate((characters) => {
    type B = { l: number; t: number; r: number; b: number };
    const root = document.querySelector<HTMLElement>(".stg");
    if (!root) return ["no stage"];
    const W = window.innerWidth;
    const H = window.innerHeight;
    // The figures are decorative (hidden from assistive technology); a control must also be reachable.
    const seen = (el: Element, figure = false) => {
      if (el.closest(figure ? ".is-gone" : "[inert], [aria-hidden='true'], .is-gone")) return false;
      for (let n: Element | null = el; n; n = n.parentElement) {
        const cs = getComputedStyle(n);
        if (cs.display === "none" || cs.visibility === "hidden" || Number(cs.opacity) === 0) return false;
      }
      const r = el.getBoundingClientRect();
      return r.width > 0 && r.height > 0 && r.right > 0 && r.bottom > 0 && r.left < W && r.top < H;
    };
    const rect = (el: Element): B => {
      const r = el.getBoundingClientRect();
      return { l: r.left, t: r.top, r: r.right, b: r.bottom };
    };
    // What scrolls inside a region is seen only inside it.
    const clipped = (el: Element): B => {
      const b = rect(el);
      for (let n = el.parentElement; n && n !== root; n = n.parentElement) {
        if (getComputedStyle(n).overflow === "visible") continue;
        const c = rect(n);
        b.l = Math.max(b.l, c.l);
        b.t = Math.max(b.t, c.t);
        b.r = Math.min(b.r, c.r);
        b.b = Math.min(b.b, c.b);
      }
      return b;
    };
    const hit = (a: B, b: B) => a.l < b.r - 1 && a.r > b.l + 1 && a.t < b.b - 1 && a.b > b.t + 1;
    const fmt = (b: B) => [b.l, b.t, b.r, b.b].map(Math.round).join(",");
    // RB-62: the summary on her notepad covers her as a sheet does (the camera is on the page she holds).
    const sheetEl = root.dataset.sheet ? root.querySelector(".sg-sheet") : root.dataset.notepad ? root.querySelector(".sg-note") : null;
    const sheet = sheetEl && seen(sheetEl) ? rect(sheetEl) : null;
    const figures: { name: string; box: B }[] = [];
    for (const [cls, who] of [["sg-viva", "host"], ["sg-col", "colleague"]] as const) {
      const el = root.querySelector<HTMLElement>(`.${cls}:not(.sg-rest)`);
      if (!el || !seen(el, true)) continue;
      const r = rect(el);
      const a = characters[who];
      const s = r.r - r.l;
      const cx = (r.l + r.r) / 2;
      // Her head, then her torso down to where the clip has faded out (stage.css masks the last 14 %).
      const parts = [
        { l: cx - a.half * s, r: cx + a.half * s, t: r.t + a.head * s, b: r.t + a.chin * s },
        { l: cx - a.body * s, r: cx + a.body * s, t: r.t + a.chin * s, b: r.t + 0.94 * s },
      ];
      for (const p of parts) {
        const box = { l: Math.max(0, p.l), r: Math.min(W, p.r), t: Math.max(0, p.t), b: Math.min(H, p.b) };
        // Behind a sheet she peeks over its top edge: only what is above it is seen.
        if (sheet && box.l < sheet.r && box.r > sheet.l && sheet.t < box.b) box.b = Math.max(box.t, sheet.t);
        if (box.r > box.l && box.b > box.t) figures.push({ name: who, box });
      }
    }
    const controls = [...root.querySelectorAll<HTMLElement>("button, input, textarea, select, a[href], [role='button'], [role='radio'], [role='checkbox'], [role='slider'], [role='option'], .sg-dock")].filter((el) => seen(el));
    const label = (el: HTMLElement) => {
      const name = (el.getAttribute("aria-label") ?? el.textContent ?? "").trim().replace(/\s+/g, " ").slice(0, 28);
      return `${el.tagName.toLowerCase()}.${[...el.classList].slice(0, 2).join(".")}${name ? ` "${name}"` : ""}`;
    };
    const out: string[] = [];
    for (const el of controls) {
      const b = clipped(el);
      if (b.r - b.l < 2 || b.b - b.t < 2) continue;
      // A control in a sheet that covers her is in front of the sheet, not of her.
      for (const f of figures) if (hit(b, f.box)) out.push(`${label(el)} [${fmt(b)}] over the ${f.name} [${fmt(f.box)}]`);
      if (el.matches(".sg-dock")) continue;
      // Touch targets: at least 48 px both ways (the on-screen keyboard's letter keys and inline links aside).
      const whole = rect(el);
      const small = whole.r - whole.l < 47.5 || whole.b - whole.t < 47.5;
      if (small && !el.closest(".sg-osk, .sg-card, .sg-sheet, .sg-note") && el.tagName !== "A" && el.tagName !== "INPUT" && el.tagName !== "TEXTAREA") out.push(`${label(el)} is ${Math.round(whole.r - whole.l)}x${Math.round(whole.b - whole.t)} px (under 48)`);
    }
    return [...new Set(out)];
  }, manifest.characters);
}

async function check(page: Page, key: string): Promise<void> {
  // Let the entrances, the tray morph and her glide settle.
  await page.waitForTimeout(1300);
  let found = await faults(page);
  if (found.length) {
    // A line may change, or a tray morph, while we look: look again once.
    await page.waitForTimeout(900);
    found = await faults(page);
  }
  if (DIR) {
    mkdirSync(DIR, { recursive: true });
    await page.screenshot({ path: `${DIR}/${key}.png`, animations: "disabled" });
    writeFileSync(`${DIR}/${key}.json`, JSON.stringify(found, null, 1));
  }
  expect.soft(found, key).toEqual([]);
}

const dock = (page: Page) => page.locator(".sg-dock");

const TWO = {
  lookup_id: "0193d2c4-7a10-7c3e-9b1a-5f2e8c4d6a0c",
  appointments: [
    { choice_id: "c1", display_name: "Deneme Hasta", sex: "F", age_years: 47, department: "Kardiyoloji", doctor: "Dr. Deneme Hekim", date: "2026-12-19", time: "10:30", existing: null },
    { choice_id: "c2", display_name: "Deneme Hasta", sex: "F", age_years: 47, department: "Göz Hastalıkları", doctor: "Dr. Örnek Hekim", date: "2026-12-19", time: "14:00", existing: null },
  ],
};

for (const size of SIZES) {
  test(`no control over a character: the first screens (number, appointments, verification), ${size.name}`, async ({ browser }) => {
    test.setTimeout(120_000);
    const ctx = await browser.newContext({ viewport: { width: size.width, height: size.height }, deviceScaleFactor: 1, hasTouch: true, locale: "tr-TR", serviceWorkers: "block" });
    const page = await ctx.newPage();
    await new FixtureApi({ presentation: {} }).install(page);
    await page.route("**/api/v1/booth/lookup", (route) => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(TWO) }));
    await page.goto("/");
    const keypad = page.locator('.sg-dock[data-d="keypad"]');
    await expect(keypad).toBeVisible({ timeout: 60_000 });
    await check(page, `${size.name}-tr-tc-number`);
    for (const d of "10000000146") await keypad.getByRole("button", { name: d, exact: true }).click();
    await keypad.locator(".sg-key--pri").click();
    await expect(page.locator(".sg-pick [role='radio']").first()).toBeVisible({ timeout: 30_000 });
    await page.locator(".sg-pick [role='radio']").nth(1).click();
    await check(page, `${size.name}-tr-appointments`);
    await dock(page).locator(".sg-key--pri").click();
    await expect(page.locator(".sg-alt")).toBeVisible({ timeout: 30_000 });
    await check(page, `${size.name}-tr-verify`);
    await ctx.close();
  });

  for (const lang of LANGS) {
    const k = (screen: string) => `${size.name}-${lang}-${screen}`;

    test(`no control over a character: the visit, ${size.name}, ${lang}`, async ({ browser }) => {
      test.setTimeout(300_000);
      // RB-57: with the "report a problem" control shown, so it is checked on every screen too.
      const page = await open(browser, size, { resumeAt: "department", presentation: { reports: { enabled: true } }, collected: true, language: lang });
      await expect(page.locator(".sg-line")).toBeVisible({ timeout: 60_000 });
      await expect(dock(page).locator(".sg-key--pri")).toBeVisible({ timeout: 60_000 });
      await check(page, k("intro"));
      await dock(page).locator(".sg-key--pri").click();
      // The booked department: "yes, I came here", or another one.
      await expect(dock(page).locator(".sg-key").first()).toBeVisible({ timeout: 30_000 });
      await page.waitForTimeout(600);
      await check(page, k("department"));
      // Two equal answers when other departments exist (neither is the primary key): "yes, I came here".
      await dock(page).getByRole("button", { name: (lang === "ar" ? ar : tr).chat.deptYes, exact: true }).click();
      // The open question: the typing tray.
      await expect(page.locator(".sg-field")).toBeVisible({ timeout: 60_000 });
      await page.locator(".sg-field").fill(lang === "ar" ? "ألم في صدري منذ يومين" : "İki gündür göğsümde baskı var");
      await check(page, k("narrative"));
      await page.locator(".sg-field").press("Enter");
      // The facts to check (one card in the tray).
      await expect(dock(page).locator(".sg-card")).toBeVisible({ timeout: 60_000 });
      await check(page, k("confirm"));
      await dock(page).locator(".sg-card .ov-btn--primary").click();
      // Evet / Hayır.
      await expect(dock(page).locator(".sg-yes")).toBeVisible({ timeout: 60_000 });
      await check(page, k("yes-no"));
      await page.locator(".sg-hist button").first().click();
      await expect(page.locator(".sg-sheet h2")).toBeVisible();
      await check(page, k("history"));
      await page.locator(".sg-x").click();
      await page.locator(".sg-bar button").click();
      await expect(page.locator(".sg-note[data-arrived] h2")).toBeVisible({ timeout: 8000 });
      await check(page, k("summary"));
      await page.locator(".sg-note .sg-x").click();
      await expect(page.locator(".sg-note")).toHaveCount(0, { timeout: 8000 });
      await dock(page).locator(".sg-no").click();
      // The number question (typed), then the option tiles.
      await expect(page.locator(".sg-field")).toBeVisible({ timeout: 60_000 });
      await page.locator(".sg-field").fill("100");
      await check(page, k("number"));
      await page.locator(".sg-field").press("Enter");
      await expect(dock(page).locator(".sg-opt").first()).toBeVisible({ timeout: 60_000 });
      await dock(page).locator(".sg-opt").first().click();
      await check(page, k("options"));
      await page.context().close();
    });

    test(`no control over a character: voice, the colleague, the finish, ${size.name}, ${lang}`, async ({ browser }) => {
      test.setTimeout(240_000);
      // The answer tray while listening (the microphone on).
      const voice = await open(browser, size, { resumeAt: "question_1", presentation: { host: { intro_lines: [] } }, collected: true, language: lang }, { voice: true });
      await expect(dock(voice).locator(".sg-yes")).toBeVisible({ timeout: 60_000 });
      await check(voice, k("voice"));
      await voice.context().close();

      // Far more options than any signed question: the tray as tall as it may grow.
      const options = Array.from({ length: 12 }, (_, i) => ({ code: `gen_${i}`, text_tr: `Üretilmiş seçenek ${i + 1}` }));
      const tall = await open(browser, size, { resumeAt: "question_1", presentation: { host: { intro_lines: [] } }, collected: true, language: lang, firstQuestion: { kind: "single_choice", options } });
      await expect(dock(tall).locator(".sg-opt")).toHaveCount(13, { timeout: 60_000 });
      await check(tall, k("options-tall"));
      await tall.context().close();

      // The colleague on video asks his question.
      const colleague = { mode: "video", name: "Vida", handover_line: "Meslektaşımın size bir sorusu var.", return_line: "Teşekkürler, not aldım. Devam edelim." };
      const hv = await open(browser, size, { resumeAt: "question_1", followupAt: "question_1", presentation: { host: { intro_lines: [] }, colleague }, collected: true, language: lang });
      await expect(hv.locator('.stg[data-stage="hv"][data-col]')).toBeVisible({ timeout: 60_000 });
      await expect(dock(hv).locator(".sg-yes")).toBeVisible({ timeout: 60_000 });
      await check(hv, k("colleague"));
      await hv.context().close();

      const done = await open(browser, size, { resumeAt: "done", presentation: { celebrations: { level: "full" } }, language: lang });
      await expect(done.locator(".sg-fin h1")).toBeVisible();
      await expect(done.locator(".sg-fin .sg-next").last()).toHaveCSS("opacity", "1", { timeout: 8000 });
      await check(done, k("finish"));
      await done.context().close();
    });

    test(`no control over a character: the printed story and the table (RB-61), ${size.name}, ${lang}`, async ({ browser }) => {
      test.setTimeout(120_000);
      const page = await open(browser, size, { resumeAt: "story", research: true, presentation: { research: { enabled: true } }, language: lang }, { research: true });
      await expect(dock(page).locator(".sg-key--pri")).toBeEnabled({ timeout: 60_000 });
      await expect(page.locator(".stg")).not.toHaveAttribute("data-scene", /.*/, { timeout: 15_000 });
      await check(page, k("story"));
      await dock(page).locator(".sg-key--pri").click();
      await expect(page.locator(".stg[data-table]")).toBeVisible({ timeout: 30_000 });
      await expect(page.locator(".stg")).not.toHaveAttribute("data-scene", /.*/, { timeout: 15_000 });
      await check(page, k("table"));
      await page.context().close();
    });

    test(`no control over a character: the department picker, ${size.name}, ${lang}`, async ({ browser }) => {
      test.setTimeout(120_000);
      // No booked department: the list to pick from, in the tray.
      const page = await open(browser, size, { resumeAt: "department", unbooked: true, presentation: { host: { intro_lines: [] } }, collected: true, language: lang });
      await expect(dock(page).locator(".pw-dept [role='option']").first()).toBeVisible({ timeout: 60_000 });
      await check(page, k("picker"));
      await page.context().close();
    });

    test(`no control over a character: the body map (RB-59), ${size.name}, ${lang}`, async ({ browser }) => {
      test.setTimeout(180_000);
      for (const area of ["head", "body"] as const) {
        const page = await open(browser, size, { resumeAt: "question_1", presentation: { host: { intro_lines: [] } }, collected: true, language: lang, localise: area });
        await expect(dock(page).locator(".sg-bm-fig")).toBeVisible({ timeout: 60_000 });
        await dock(page).locator(".sg-bm-r").first().click();
        await check(page, k(`body-map-${area}`));
        await page.context().close();
      }
    });

    test(`no control over a character: child mode, ${size.name}, ${lang}`, async ({ browser }) => {
      test.setTimeout(180_000);
      const page = await open(browser, size, { resumeAt: "question_1", presentation: { host: { intro_lines: [] } }, collected: true, language: lang, child: { age: 8, answerer: "child" } });
      await expect(dock(page).locator(".sg-opt, .sg-yes").first()).toBeVisible({ timeout: 60_000 });
      await check(page, k("child"));
      await page.context().close();
    });
  }
}
