import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { expect, test, type Browser, type Page } from "@playwright/test";
import { FixtureApi, type Scenario } from "./fixtureApi";

/**
 * Walkthrough items 8 and the owner's "anything else?" screenshot: a fluid booth from 360 px up. On every
 * screen (language, consent, T.C. number, department, each question type, the "anything else?" step, the
 * read-back and the end), at a phone, a tall phone, a portrait tablet, the portrait kiosk and a landscape
 * laptop (the first screens also at the landscape kiosk and a square window), nothing interactive lies
 * over the host (her head and torso, from the clip manifest) or over the prompt (her words, the T.C.
 * dashes, a screen's title and lead); no answer card or tray lies over her; no two controls overlap;
 * every control is on the screen (the header never overflows); and a toast or a
 * sheet is either wholly on the screen or not shown at all (never a bar peeking in at an edge).
 *
 * With LAYOUT_SHOTS_DIR set, a screenshot of every screen (deviceScaleFactor 2) is saved there, with its
 * findings beside it (.json).
 */
const manifest = JSON.parse(readFileSync(fileURLToPath(new URL("../../public/stage/clips/manifest.json", import.meta.url)), "utf8")) as {
  characters: Record<"host" | "colleague", { head: number; chin: number; half: number; body: number }>;
};
const SIZES = [
  { name: "360x640", width: 360, height: 640 },
  { name: "390x844", width: 390, height: 844 },
  { name: "768x1024", width: 768, height: 1024 },
  { name: "1080x1920", width: 1080, height: 1920 },
  { name: "1280x800", width: 1280, height: 800 },
] as const;
/** Kit hotfix 3b: the first screens also at the landscape kiosk and a square window (the hospital's 960 × 960 report). */
const FIRST_SCREEN_SIZES = [...SIZES, { name: "960x960", width: 960, height: 960 }, { name: "1920x1080", width: 1920, height: 1080 }] as const;
type Size = (typeof FIRST_SCREEN_SIZES)[number];
const DIR = process.env.LAYOUT_SHOTS_DIR;
const CONSENTS = ["health_data_processing", "ai_processing_cross_border"];

test.use({ launchOptions: { args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"] } });

async function context(browser: Browser, size: Size) {
  return browser.newContext({ viewport: { width: size.width, height: size.height }, deviceScaleFactor: 2, hasTouch: true, locale: "tr-TR", serviceWorkers: "block" });
}

async function open(browser: Browser, size: Size, scenario: Scenario, consents: string[] = CONSENTS): Promise<Page> {
  const page = await (await context(browser, size)).newPage();
  await new FixtureApi(scenario).install(page);
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), consents);
  await page.goto("/");
  return page;
}

/** Everything wrong with the screen as it stands now; empty when the layout is clean. */
async function faults(page: Page): Promise<string[]> {
  return page.evaluate((characters) => {
    type B = { l: number; t: number; r: number; b: number };
    const W = window.innerWidth;
    const H = window.innerHeight;
    const out: string[] = [];
    const visible = (el: Element) => {
      if (el.closest("[inert], [aria-hidden='true'], .is-gone")) return false;
      for (let n: Element | null = el; n; n = n.parentElement) {
        const cs = getComputedStyle(n);
        if (cs.display === "none" || cs.visibility === "hidden" || Number(cs.opacity) < 0.05) return false;
      }
      const r = el.getBoundingClientRect();
      return r.width > 1 && r.height > 1;
    };
    const rect = (el: Element): B => {
      const r = el.getBoundingClientRect();
      return { l: r.left, t: r.top, r: r.right, b: r.bottom };
    };
    // What scrolls inside a region is seen only inside it.
    const clipped = (el: Element): B => {
      const b = rect(el);
      for (let n = el.parentElement; n && n !== document.body; n = n.parentElement) {
        const cs = getComputedStyle(n);
        if (cs.overflow === "visible" && cs.overflowX === "visible" && cs.overflowY === "visible") continue;
        const c = rect(n);
        b.l = Math.max(b.l, c.l);
        b.t = Math.max(b.t, c.t);
        b.r = Math.min(b.r, c.r);
        b.b = Math.min(b.b, c.b);
      }
      return b;
    };
    const area = (b: B) => b.r > b.l + 1 && b.b > b.t + 1;
    const hit = (a: B, b: B) => a.l < b.r - 1 && a.r > b.l + 1 && a.t < b.b - 1 && a.b > b.t + 1;
    const fmt = (b: B) => [b.l, b.t, b.r, b.b].map(Math.round).join(",");
    const label = (el: Element) => {
      const name = (el.getAttribute("aria-label") ?? el.textContent ?? "").trim().replace(/\s+/g, " ").slice(0, 26);
      return `${el.tagName.toLowerCase()}${el.classList.length ? `.${[...el.classList].slice(0, 2).join(".")}` : ""}${name ? ` "${name}"` : ""}`;
    };
    // Text is as wide as its words (a range), not as its block.
    const words = (el: Element): B => {
      const range = document.createRange();
      range.selectNodeContents(el);
      const r = range.getBoundingClientRect();
      const c = clipped(el);
      return { l: Math.max(r.left, c.l), t: Math.max(r.top, c.t), r: Math.min(r.right, c.r), b: Math.min(r.bottom, c.b) };
    };

    // An open dialog is in front of everything: only it is checked then.
    const dialog = [...document.querySelectorAll("dialog[open]")].find(visible) ?? null;
    const scope: ParentNode = dialog ?? document;

    // The host and her colleague: head (hair to chin) and torso (chin to where the clip fades out).
    const figures: { name: string; part: "head" | "torso"; box: B }[] = [];
    if (!dialog) {
      for (const [cls, who] of [["sg-viva", "host"], ["sg-col", "colleague"]] as const) {
        for (const el of document.querySelectorAll<HTMLElement>(`.${cls}:not(.sg-rest)`)) {
          if (!visible(el) && !el.closest("[aria-hidden='true']")) continue;
          const cs = getComputedStyle(el);
          if (cs.display === "none" || cs.visibility === "hidden" || Number(cs.opacity) < 0.05) continue;
          const r = rect(el);
          const a = characters[who];
          const s = r.r - r.l;
          if (s < 2) continue;
          const cx = (r.l + r.r) / 2;
          for (const [part, p] of [
            ["head", { l: cx - a.half * s, r: cx + a.half * s, t: r.t + a.head * s, b: r.t + a.chin * s }],
            ["torso", { l: cx - a.body * s, r: cx + a.body * s, t: r.t + a.chin * s, b: r.t + 0.94 * s }],
          ] as const) {
            const box = { l: Math.max(0, p.l), r: Math.min(W, p.r), t: Math.max(0, p.t), b: Math.min(H, p.b) };
            if (area(box)) figures.push({ name: who, part, box });
          }
        }
      }
    }

    // The prompt: her words, the T.C. dashes, a screen's title and lead.
    const prompts = [...scope.querySelectorAll(".sg-say .sg-line, .sg-say .sg-pre, .sg-tc, .sg-echo, .pw-title, .pw-head .pw-lead, .sg-fin h1")]
      .filter(visible)
      .map((el) => ({ name: label(el), box: el.matches(".sg-tc") ? clipped(el) : words(el) }))
      .filter((p) => area(p.box));

    const controls = [...scope.querySelectorAll<HTMLElement>("button, input:not([type='hidden']), textarea, select, a[href], [role='button'], [role='checkbox'], [role='radio'], [role='option'], [role='slider']")]
      .filter(visible)
      // A native checkbox drawn by its row: the row (the label) is the target.
      .filter((el) => !el.matches(".ov-check__input"))
      .map((el) => ({ el, name: label(el), box: clipped(el) }))
      .filter((c) => area(c.box));

    // The sticky action bar ("Devam et") floats over the page as it scrolls, by design; what matters is that
    // the end of the page clears it (checked on its own), so a control under it is not an overlap here.
    const sticky = (el: Element) => !!el.closest(".pw-actionbar");
    for (const c of controls) {
      for (const f of figures) if (hit(c.box, f.box)) out.push(`${c.name} [${fmt(c.box)}] over the ${f.name} [${fmt(f.box)}]`);
      for (const p of prompts) if (hit(c.box, p.box) && !sticky(c.el)) out.push(`${c.name} [${fmt(c.box)}] over the prompt ${p.name} [${fmt(p.box)}]`);
      // On the screen: never cut at a side (an overflowing header) or below the fold of a page that cannot scroll.
      const whole = rect(c.el);
      if (whole.l < -1 || whole.r > W + 1) out.push(`${c.name} [${fmt(whole)}] is off the screen sideways`);
    }
    for (let i = 0; i < controls.length; i += 1)
      for (let j = i + 1; j < controls.length; j += 1) {
        const [a, b] = [controls[i]!, controls[j]!];
        if (a.el.contains(b.el) || b.el.contains(a.el) || sticky(a.el) !== sticky(b.el)) continue;
        if (hit(a.box, b.box)) out.push(`${a.name} [${fmt(a.box)}] overlaps ${b.name} [${fmt(b.box)}]`);
      }
    // The answer tray, its card and the patient's tile have their own area: never over her.
    for (const el of document.querySelectorAll(".sg-dock, .sg-card, .sg-heard, .sg-echo")) {
      if (!visible(el)) continue;
      const b = clipped(el);
      for (const f of figures) if (hit(b, f.box)) out.push(`${label(el)} [${fmt(b)}] lies over the ${f.name} [${fmt(f.box)}]`);
    }
    // Her words never lie over her face (she is decoration, but her words are read).
    for (const p of prompts) for (const f of figures) if (f.part === "head" && hit(p.box, f.box)) out.push(`the prompt ${p.name} [${fmt(p.box)}] lies over the ${f.name}'s face [${fmt(f.box)}]`);
    // A toast or a sheet is wholly on the screen, or not shown: never a bar peeking in at an edge.
    for (const el of document.querySelectorAll(".pw-toast, .sg-report__thanks, .sg-sheet, dialog[open], [role='alert']")) {
      if (!visible(el)) continue;
      const b = rect(el);
      if (!(el.textContent ?? "").trim() && !el.matches("dialog, .sg-sheet")) continue;
      const on = b.r > 0 && b.l < W && b.b > 0 && b.t < H;
      const inside = b.l >= -1 && b.r <= W + 1 && b.t >= -1 && b.b <= H + 1;
      if (on && !inside) out.push(`${label(el)} [${fmt(b)}] is partly off the screen`);
    }
    // The page never scrolls sideways (kit hotfix 3b: a decoration 4 px wider than a 360 px phone did).
    const page = document.scrollingElement ?? document.documentElement;
    if (page.scrollWidth > W + 1) out.push(`the page scrolls sideways (${page.scrollWidth} > ${W})`);
    // The header never overflows.
    for (const el of document.querySelectorAll<HTMLElement>(".pw-top, .sg-top")) {
      if (!visible(el)) continue;
      if (el.scrollWidth > el.clientWidth + 1) out.push(`${label(el)} overflows (${el.scrollWidth} > ${el.clientWidth})`);
    }
    return [...new Set(out)];
  }, manifest.characters);
}

async function check(page: Page, size: Size, screen: string): Promise<void> {
  // Let the entrances, the tray morph and her glide settle; a line may change while we look: look again.
  await page.waitForTimeout(1300);
  let found = await faults(page);
  for (let i = 0; i < 3 && found.length; i += 1) {
    await page.waitForTimeout(1000);
    found = await faults(page);
  }
  if (DIR) {
    mkdirSync(DIR, { recursive: true });
    await page.screenshot({ path: `${DIR}/${size.name}-${screen}.png`, animations: "disabled" });
    writeFileSync(`${DIR}/${size.name}-${screen}.json`, JSON.stringify(found, null, 1));
  }
  expect.soft(found, `${size.name} ${screen}`).toEqual([]);
}

const dock = (page: Page) => page.locator(".sg-dock");
const LOOKUP = {
  lookup_id: "0193d2c4-7a10-7c3e-9b1a-5f2e8c4d6a0c",
  appointments: [
    { choice_id: "c1", display_name: "Deneme Hasta", sex: "F", age_years: 47, department: "Kardiyoloji", doctor: "Dr. Deneme Hekim", date: "2026-12-19", time: "10:30", existing: null },
    { choice_id: "c2", display_name: "Deneme Hasta", sex: "F", age_years: 47, department: "Göz Hastalıkları", doctor: "Dr. Örnek Hekim", date: "2026-12-19", time: "14:00", existing: null },
  ],
};

for (const size of FIRST_SCREEN_SIZES) {
  test.describe(`fluid layout ${size.name}`, () => {
    test("language (staff) and consent", async ({ browser }) => {
      test.setTimeout(120_000);
      // The language is picked on the staff screen (cloud product); Turkish chrome.
      const staff = await (await context(browser, size)).newPage();
      await new FixtureApi().install(staff);
      await staff.goto("/");
      await staff.getByRole("link", { name: "Görevli girişi" }).click();
      await expect(staff.getByRole("heading", { name: "Hasta bilgileri" })).toBeVisible();
      await check(staff, size, "language");
      await staff.context().close();

      // The pod's consent: the header (text size, language) and the real checkboxes over the sticky bar.
      const page = await open(browser, size, { resumeAt: "consent", presentation: {} }, []);
      await expect(page.getByRole("heading", { name: "Bilgilendirme ve onay" })).toBeVisible({ timeout: 60_000 });
      await check(page, size, "consent");
      // Scrolled to the end: the last consent card stands whole above the "Devam et" bar.
      await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));
      const last = page.locator(".pw-choice").last();
      const bar = page.locator(".pw-actionbar");
      const [c, b] = [(await last.boundingBox())!, (await bar.boundingBox())!];
      expect(c.y + c.height).toBeLessThanOrEqual(b.y + 0.5);
      await check(page, size, "consent-end");
      await page.context().close();
    });

    test("T.C. number, appointments, verification", async ({ browser }) => {
      test.setTimeout(120_000);
      const page = await (await context(browser, size)).newPage();
      await new FixtureApi({ presentation: {} }).install(page);
      await page.route("**/api/v1/booth/lookup", (route) => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(LOOKUP) }));
      await page.goto("/");
      const keypad = page.locator('.sg-dock[data-d="keypad"]');
      await expect(keypad).toBeVisible({ timeout: 60_000 });
      await check(page, size, "tc");
      // Typed: the host's state after a key press (her eyes away from the number) keeps the same safe area.
      for (const d of "1000000014") await keypad.getByRole("button", { name: d, exact: true }).click();
      await check(page, size, "tc-typed");
      await keypad.getByRole("button", { name: "6", exact: true }).click();
      await keypad.locator(".sg-key--pri").click();
      await expect(page.locator(".sg-pick [role='radio']").first()).toBeVisible({ timeout: 30_000 });
      await page.locator(".sg-pick [role='radio']").nth(1).click();
      await check(page, size, "appointments");
      await dock(page).locator(".sg-key--pri").click();
      await expect(page.locator(".sg-alt")).toBeVisible({ timeout: 30_000 });
      await check(page, size, "verify");
      await page.context().close();
    });

  });
}

for (const size of SIZES) {
  test.describe(`fluid layout ${size.name}`, () => {
    test("department, story, anything else, facts, question types", async ({ browser }) => {
      test.setTimeout(300_000);
      const page = await open(browser, size, { resumeAt: "department", presentation: { host: { intro_lines: [] } }, collected: true, narrativeTurns: 2 });
      await expect(dock(page).locator(".sg-key").first()).toBeVisible({ timeout: 60_000 });
      await page.waitForTimeout(600);
      await check(page, size, "department");
      await dock(page).getByRole("button", { name: "Evet, buraya geldim" }).click();
      await expect(page.locator(".sg-field")).toBeVisible({ timeout: 60_000 });
      await page.locator(".sg-field").fill("İki gündür göğsümde baskı var");
      await check(page, size, "narrative");
      await page.locator(".sg-field").press("Enter");
      // "Başka eklemek istediğiniz bir şey var mı?": two equal answers and the keyboard key on one grid.
      await expect(dock(page).getByRole("button", { name: "Evet, anlatayım" })).toBeVisible({ timeout: 60_000 });
      await check(page, size, "anything-else");
      await dock(page).getByRole("button", { name: "Bu kadar, başka yok" }).click();
      await expect(dock(page).locator(".sg-card")).toBeVisible({ timeout: 60_000 });
      await check(page, size, "facts");
      await dock(page).locator(".sg-card .ov-btn--primary").click();
      await expect(dock(page).locator(".sg-yes")).toBeVisible({ timeout: 60_000 });
      await check(page, size, "yes-no");
      await dock(page).locator(".sg-no").click();
      await expect(page.locator(".sg-field")).toBeVisible({ timeout: 60_000 });
      await page.locator(".sg-field").fill("100");
      await check(page, size, "number");
      await page.locator(".sg-field").press("Enter");
      await expect(dock(page).locator(".sg-opt").first()).toBeVisible({ timeout: 60_000 });
      await check(page, size, "options");
      await page.context().close();
    });

    test("read-back, story and the end", async ({ browser }) => {
      test.setTimeout(180_000);
      const readback = await open(browser, size, { resumeAt: "readback", presentation: {} });
      await expect(readback.getByRole("heading", { level: 1 })).toBeVisible({ timeout: 60_000 });
      await check(readback, size, "read-back");
      await readback.context().close();

      const story = await open(browser, size, { resumeAt: "story", presentation: {} });
      await expect(dock(story).locator(".sg-key--pri")).toBeEnabled({ timeout: 60_000 });
      await expect(story.locator(".stg")).not.toHaveAttribute("data-scene", /.*/, { timeout: 15_000 });
      await check(story, size, "story");
      await story.context().close();

      const done = await open(browser, size, { resumeAt: "done", presentation: { celebrations: { level: "full" } } });
      await expect(done.locator(".sg-fin h1")).toBeVisible({ timeout: 60_000 });
      await expect(done.locator(".sg-fin .sg-next").last()).toHaveCSS("opacity", "1", { timeout: 8000 });
      await check(done, size, "end");
      await done.context().close();
    });
  });
}
