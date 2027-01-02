import { mkdirSync, readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test, type Browser, type Page } from "@playwright/test";
import { FixtureApi } from "./fixtureApi";
import { relay, verdict, voiceWav } from "./hearingKit";

// PROOF ONLY (C-UI): pick C on square screens (claude/v101-pickc-square), C-MED's bar. Run on the gate (twice: the
// noise floor) and on the new head:
// - PDPIX: one still per size x language x screen (start, question, notch lane, keyboard open, report sheet), every
//   motion stopped (reduced motion, videos paused at 0, animations disabled), for a pixel count against the gate;
// - PDNAME: at 960x960 every section name in tr/en/ru/ar put in the capsule: whole (scrollWidth <= clientWidth, no
//   ellipsis), the Vivax mark clear of every control; asserted on the new head only;
// - PDKB: at 960x960 in ar and ru, the longest number question with the keyboard sheet up: whole above it, no scroll.
// Demo fixture only. Never merged.
test.use({
  launchOptions: { args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", `--use-file-for-fake-audio-capture=${voiceWav("pickd", 0.004)}`] },
  permissions: ["microphone"],
});
const OUT = process.env.PD_OUT ?? "pd-out";
const REF = process.env.PD_REF ?? "?";
const PACKS = fileURLToPath(new URL("../../../../content/packs", import.meta.url));
const CONSENTS = ["health_data_processing", "ai_processing_cross_border", "voice_recording"];
type Lang = "tr" | "en" | "ru" | "ar";
const LANGS: Lang[] = ["tr", "en", "ru", "ar"];
const SIZES = [[360, 640], [390, 844], [768, 1024], [960, 960], [1080, 1920], [1280, 800], [1440, 900], [1920, 1080]] as const;
const FILLER: Record<Lang, string> = { tr: "hıı", en: "umm", ru: "эээ", ar: "اممم" };
const KBQ: Record<Lang, { text: string; unit: string }> = {
  tr: { text: "Yaklaşık kaç ay önce başladı? Bir yıldan uzunsa, yılı aya çevirmeden de söyleyebilirsiniz.", unit: "ay" },
  en: { text: "About how many months ago did it start? If more than a year, you can give it in years.", unit: "months" },
  ar: { text: "قبل كم شهرًا تقريبًا بدأت الشكوى؟ إن كانت أكثر من سنة، يمكنكم ذكرها بالسنوات.", unit: "شهر" },
  ru: { text: "Примерно сколько месяцев назад это началось? Если больше года, можно назвать срок в годах.", unit: "месяцев" },
};
const TYPE: Record<Lang, string> = { tr: "Yazarak yanıtla", en: "Answer by typing", ru: "Ответить текстом", ar: "أجيبوا بالكتابة" };

// every capsule title the packs can show: sections and modules of every pack, in that language
const names = (lang: Lang) => {
  const out = new Set<string>();
  const dir = lang === "tr" ? PACKS : join(PACKS, "i18n", lang);
  for (const f of readdirSync(dir).filter((x) => x.endsWith(".yaml"))) {
    let on = false;
    for (const line of readFileSync(join(dir, f), "utf8").split("\n")) {
      if (/^(sections|modules):/.test(line)) on = true;
      else if (/^[a-z_]+:/.test(line)) on = false;
      else if (on && !line.trim().startsWith("#")) {
        const m = line.match(/title_tr:\s*"([^"]+)"/) ?? line.match(/^\s+[a-z_0-9]+:\s*"?(.+?)"?\s*$/);
        if (m) out.add(m[1]!);
      }
    }
  }
  return [...out];
};

async function ctxFor(browser: Browser, w: number, h: number) {
  const ctx = await browser.newContext({ viewport: { width: w, height: h }, deviceScaleFactor: 1, hasTouch: true, locale: "tr-TR", serviceWorkers: "block", reducedMotion: "reduce", baseURL: test.info().project.use.baseURL });
  return { ctx, page: await ctx.newPage() };
}
async function freeze(page: Page) {
  await page.evaluate(async () => {
    const vids = [...document.querySelectorAll("video")];
    await Promise.all(vids.map((v) => new Promise<void>((done) => { v.pause(); if (v.currentTime === 0) return done(); v.addEventListener("seeked", () => done(), { once: true }); v.currentTime = 0; setTimeout(done, 1500); })));
    for (const a of document.getAnimations()) { try { a.finish(); } catch { a.cancel(); } }
  });
  await page.waitForTimeout(400);
}
async function openQuestion(page: Page, lang: Lang, mode: "plain" | "notch" | "kb") {
  if (mode === "kb")
    await page.addInitScript(() => {
      HTMLMediaElement.prototype.play = function () {
        return Promise.reject(new DOMException("forced failure (e2e)", "NotSupportedError"));
      };
    });
  if (mode === "notch") await relay(page, FILLER[lang], verdict("poor", "far", "quiet", -48, 9));
  else await page.routeWebSocket(/\/api\/v1\/sessions\/[^/]+\/stt$/, () => {});
  const q = mode === "kb" ? { item_id: "onset_months_count", kind: "number", text_tr: KBQ[lang].text, options: [], unit: { code: "month", text_tr: KBQ[lang].unit }, allow_skip: true, allow_unknown: true, tier: "T2", clip_url: null, group_id: null } : undefined;
  await new FixtureApi({ resumeAt: "question_1", presentation: { host: { intro_lines: [] } }, language: lang, ...(q ? { firstQuestion: q, collected: true } : {}) } as never).install(page);
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), CONSENTS);
  await page.goto("/");
  await expect(page.locator(".sg-line")).toBeVisible({ timeout: 60_000 });
  if (mode === "kb") {
    await expect(page.locator(".sg-line")).toContainText(KBQ[lang].text.slice(0, 12), { timeout: 60_000 });
    const field = page.locator(".sg-field");
    if (!(await field.isVisible().catch(() => false))) {
      const key = page.getByRole("button", { name: TYPE[lang], exact: true }).first();
      if (await key.isVisible({ timeout: 10_000 }).catch(() => false)) {
        const b = (await key.boundingBox())!;
        await page.touchscreen.tap(b.x + b.width / 2, b.y + b.height / 2);
      }
    }
    await expect(field).toBeVisible({ timeout: 30_000 });
    const fb = (await field.boundingBox())!;
    await page.touchscreen.tap(fb.x + fb.width / 2, fb.y + fb.height / 2);
    await page.locator(".sg-dock.is-kb, .sg-osk").first().waitFor({ timeout: 10_000 }).catch(() => {});
  }
  await page.waitForTimeout(3000);
}

// PDPIX
for (const [w, h] of SIZES) {
  for (const lang of LANGS) {
    test(`pix ${w}x${h} ${lang}`, async ({ browser }) => {
      test.setTimeout(300_000);
      const dir = join(OUT, "pix");
      mkdirSync(dir, { recursive: true });
      const shots: string[] = [];
      const shoot = async (page: Page, screen: string) => {
        await freeze(page);
        const f = `${w}x${h}-${lang}-${screen}.png`;
        await page.screenshot({ path: join(dir, f), animations: "disabled", caret: "hide" });
        shots.push(f);
      };
      // start (the T.C. screen; the pod's language is chosen later)
      {
        const { ctx, page } = await ctxFor(browser, w, h);
        await new FixtureApi({ presentation: {} }).install(page);
        await page.goto("/");
        await expect(page.locator('.sg-dock[data-d="keypad"]')).toBeVisible({ timeout: 60_000 });
        await expect(page.locator(".ob-intro")).toHaveCount(0, { timeout: 20_000 }).catch(() => {});
        await page.waitForTimeout(1500);
        await shoot(page, "start");
        await ctx.close();
      }
      for (const mode of ["plain", "notch", "kb"] as const) {
        const { ctx, page } = await ctxFor(browser, w, h);
        await openQuestion(page, lang, mode);
        await shoot(page, mode === "plain" ? "question" : mode === "notch" ? "notch" : "keyboard");
        if (mode === "plain") {
          // the report sheet from the pill
          const pill = page.locator(".sg-top .rp-entry").first();
          if (await pill.isVisible().catch(() => false)) {
            const b = (await pill.boundingBox())!;
            await page.touchscreen.tap(b.x + b.width / 2, b.y + b.height / 2);
            await page.waitForTimeout(1500);
            await shoot(page, "report");
          }
        }
        await ctx.close();
      }
      console.log("PDPIX " + JSON.stringify({ ref: REF, size: `${w}x${h}`, lang, shots }));
    });
  }
}

// PDNAME
for (const [w, h] of SIZES) for (const lang of LANGS) {
  test(`names ${w}x${h} ${lang}`, async ({ browser }) => {
    test.setTimeout(300_000);
    const { ctx, page } = await ctxFor(browser, w, h);
    await openQuestion(page, lang, "notch");
    const list = names(lang);
    const bad: string[] = [];
    let overMark = 0;
    for (const name of list) {
      await page.evaluate((name) => { document.querySelector<HTMLElement>(".sg-top .nm")!.textContent = name; }, name);
      await page.waitForTimeout(250);
      const r = await page.evaluate(() => {
        const nm = document.querySelector<HTMLElement>(".sg-top .nm")!;
        const vx = document.querySelector(".vx-corner")!.getBoundingClientRect();
        const ctl = [...document.querySelectorAll<HTMLElement>(".sg-top > *, .sg-say, .sg-chip, .sg-heard, .sg-dock")].filter((n) => n.getBoundingClientRect().height > 0);
        const hit = ctl.map((n) => { const b = n.getBoundingClientRect(); return Math.max(0, Math.min(b.right, vx.right) - Math.max(b.left, vx.left)) * Math.max(0, Math.min(b.bottom, vx.bottom) - Math.max(b.top, vx.top)); });
        const top = document.querySelector<HTMLElement>(".sg-top")!.getBoundingClientRect();
        return { sw: nm.scrollWidth, cw: nm.clientWidth, over: Math.round(Math.max(0, ...hit)), mid: Math.round((top.left + top.right) / 2 - innerWidth / 2) };
      });
      if (r.sw > r.cw) bad.push(`${name} (${r.sw}>${r.cw})`);
      overMark = Math.max(overMark, r.over);
    }
    await freeze(page);
    mkdirSync(join(OUT, "names"), { recursive: true });
    await page.screenshot({ path: join(OUT, "names", `${w}x${h}-${lang}-last.png`) });
    console.log("PDNAME " + JSON.stringify({ ref: REF, size: `${w}x${h}`, lang, count: list.length, cut: bad.length, bad, overMark }));
    await ctx.close();
  });
}

// PDKB
for (const lang of ["ar", "ru"] as const) {
  test(`keyboard 960x960 ${lang}`, async ({ browser }) => {
    test.setTimeout(180_000);
    const { ctx, page } = await ctxFor(browser, 960, 960);
    await openQuestion(page, lang, "kb");
    const m = await page.evaluate(() => {
      const r = (q: string) => { const e = document.querySelector<HTMLElement>(q); if (!e) return null; const b = e.getBoundingClientRect(); return { t: b.top, b: b.bottom, l: b.left, r: b.right }; };
      const turn = document.querySelector<HTMLElement>(".sg-say .sg-say__turn");
      return { line: r(".sg-line"), sheet: r(".sg-dock.is-kb") ?? r(".sg-osk"), field: r(".sg-field"), scroll: turn ? turn.scrollHeight - turn.clientHeight : 0, vw: innerWidth };
    });
    mkdirSync(join(OUT, "kb"), { recursive: true });
    await page.screenshot({ path: join(OUT, "kb", `960x960-${lang}-keyboard.png`) });
    console.log("PDKB " + JSON.stringify({ ref: REF, lang, ...m }));
    expect(m.line && m.sheet).toBeTruthy();
    expect(m.scroll, "her words scroll").toBeLessThanOrEqual(1);
    expect(m.line!.b, "the question under the keyboard sheet").toBeLessThanOrEqual(m.sheet!.t + 0.5);
    await ctx.close();
  });
}

// CAP (orchestrator, 2027-01-02): the section name in the capsule on the upright kiosk (1080x1920 still: ticks and
// ring, no name) against the other sizes: every box and style on the way from the row to the name, and a still.
for (const [w, h] of [[1080, 1920], [768, 1024], [1280, 800], [1440, 900], [1920, 1080]] as const) {
  test(`cap ${w}x${h}`, async ({ browser }) => {
    test.setTimeout(180_000);
    const { ctx, page } = await ctxFor(browser, w, h);
    await openQuestion(page, "tr", "plain");
    await page.waitForTimeout(2500);
    const m = await page.evaluate(() => {
      const box = (e: Element | null) => { if (!e) return null; const b = e.getBoundingClientRect(); const s = getComputedStyle(e); return { cls: (e as HTMLElement).className?.toString().slice(0, 40), x: Math.round(b.left), w: Math.round(b.width), h: Math.round(b.height), sw: (e as HTMLElement).scrollWidth, cw: (e as HTMLElement).clientWidth, disp: s.display, op: s.opacity, maxW: s.maxWidth, minW: s.minWidth, flex: s.flex, vis: s.visibility, fs: s.fontSize }; };
      const nm = document.querySelector(".sg-top .sg-bar .nm");
      const chain: unknown[] = [];
      for (let e: Element | null = nm; e && !e.classList.contains("stg"); e = e.parentElement) chain.push(box(e));
      const top = document.querySelector(".sg-top");
      const vars = top ? (["--t-hist", "--t-rp", "--bar-max", "--vx-w", "--logo-w"] as const).map((v) => `${v}=${getComputedStyle(top).getPropertyValue(v).trim()}`) : [];
      return { vw: innerWidth, stage: document.querySelector(".stg")?.getAttribute("data-stage"), text: nm?.textContent, chain, row: [...(top?.children ?? [])].map(box), vars };
    });
    mkdirSync(join(OUT, "cap"), { recursive: true });
    await page.screenshot({ path: join(OUT, "cap", `${w}x${h}-top.png`), clip: { x: 0, y: 0, width: w, height: Math.min(h, 320) } });
    console.log("CAP " + JSON.stringify({ ref: REF, size: `${w}x${h}`, ...m }));
    await ctx.close();
  });
}

// MARK (C-MED via the orchestrator, 2027-01-02): the control over the Vivax mark with long names, landscape kiosks.
// (a) v1.0.0 vs the gate: boxes of the mark and every top-row control, overlap px², with the name that overlaps most.
// (b) the gate: the control over the mark whole, a tap at its centre hits it, the mark itself unobstructed.
// Mock (gate only): (d)'s own centred second row for the report pill, put on landscape too, for the owner's stills.
const MOCK = `
.stg .sg-top:has(> .rp-slot){left:calc(0.75rem + var(--vx-w));margin-left:0;--t-rp:0px;flex-wrap:wrap;justify-content:center;row-gap:0}
.stg .sg-top:has(> .rp-slot)::after{content:"";flex:0 0 100%;order:1;height:0}
.stg .sg-top:has(> .rp-slot) > .rp-slot{order:2;margin-inline:auto;margin-top:0.5rem}
.stg .sg-top:has(> .rp-slot) > .sg-bar .sg-in{max-width:max(3.95rem,calc(100cqi - var(--t-hist,3.75rem) - 1.25rem))}
.stg .sg-top:has(> .rp-slot):has(.sg-hist ~ .sg-hist) > .sg-bar .sg-in{max-width:max(3.95rem,calc(100cqi - var(--t-hist,7.5rem) - 1.25rem))}
.stg .sg-top:has(> .rp-slot) .rp-entry{max-inline-size:100cqi}
.stg .sg-top:has(> .rp-slot) .rp-entry .rp-entry__label{white-space:nowrap}
.stg:not([data-stage="pip"],[data-stage="done"]):has(.sg-top > .rp-slot) .sg-say{margin-top:calc(3.25rem + 0.5rem)}
.stg:not([data-stage="pip"],[data-stage="done"]):has(.sg-top > .rp-slot) .sg-chip.sg-notch{--isl-top:calc(0.75rem + 3.25rem + 0.5rem + 3.25rem + 0.5rem)}
`;
const measure = (page: Page) => page.evaluate(() => {
  const R = (e: Element | null) => { if (!e) return null; const b = e.getBoundingClientRect(); return { x: Math.round(b.left), y: Math.round(b.top), w: Math.round(b.width), h: Math.round(b.height), r: Math.round(b.right), b: Math.round(b.bottom) }; };
  const vxE = (document.querySelector(".vx-corner") ?? document.querySelector(".sg-foot"))!;
  const vx = vxE.getBoundingClientRect();
  const ov = (b: DOMRect) => Math.round(Math.max(0, Math.min(b.right, vx.right) - Math.max(b.left, vx.left)) * Math.max(0, Math.min(b.bottom, vx.bottom) - Math.max(b.top, vx.top)));
  // letters shown: characters whose box ends inside the element's own clip box
  const shown = (e: HTMLElement | null) => {
    if (!e) return null;
    const clip = e.getBoundingClientRect();
    const text = e.textContent ?? "";
    const walker = document.createTreeWalker(e, NodeFilter.SHOW_TEXT);
    let n = 0, total = 0;
    for (let t = walker.nextNode() as Text | null; t; t = walker.nextNode() as Text | null) {
      for (let i = 0; i < t.length; i++) {
        if (/\s/.test(t.data[i]!)) continue;
        total++;
        const r = document.createRange(); r.setStart(t, i); r.setEnd(t, i + 1);
        const b = r.getBoundingClientRect();
        if (b.width > 0 && b.left >= clip.left - 0.5 && b.right <= clip.right + 0.5) n++;
      }
    }
    return { shown: n, total, cut: e.scrollWidth > e.clientWidth + 0.5, text: text.slice(0, 60) };
  };
  const top = document.querySelector(".sg-top")!;
  const ctl = [...top.children].filter((n) => n.getBoundingClientRect().height > 0).map((n) => {
    const b = n.getBoundingClientRect();
    const cx = b.left + b.width / 2, cy = b.top + b.height / 2;
    const hitE = document.elementFromPoint(cx, cy);
    const label = n.querySelector<HTMLElement>(".nm, .rp-entry__label");
    // centre and the four corners, 3 px inside: which of them reach the control (not the mark or anything else)
    const pts = [[cx, cy], [b.left + 3, b.top + 3], [b.right - 3, b.top + 3], [b.left + 3, b.bottom - 3], [b.right - 3, b.bottom - 3]];
    const at = pts.map(([x, y]) => { const e = document.elementFromPoint(x!, y!); return !e ? "none" : n.contains(e) ? "ctl" : vxE.contains(e) ? "mark" : ((e as HTMLElement).className?.toString().split(" ")[0] || e.tagName).slice(0, 20); });
    return { cls: (n as HTMLElement).className.toString().split(" ")[0], box: R(n), overMark: ov(b), hits: !!hitE && n.contains(hitE), at, hitCls: hitE ? (hitE as HTMLElement).className?.toString().slice(0, 30) : null, label: shown(label) };
  });
  const vxHit = document.elementFromPoint(vx.left + vx.width / 2, vx.top + vx.height / 2);
  return {
    markSel: vxE.classList.contains("vx-corner") ? ".vx-corner" : ".sg-foot", mark: R(vxE), markHit: !!vxHit && vxE.contains(vxHit), markHitCls: vxHit ? (vxHit as HTMLElement).className?.toString().slice(0, 30) : null,
    overMark: Math.max(0, ...ctl.map((c) => c.overMark)), ctl,
    say: R(document.querySelector(".sg-say")), line: R(document.querySelector(".sg-line")), viva: R(document.querySelector(".sg-viva:not(.sg-rest)")),
    fonts: [...document.fonts].filter((f) => f.status === "loaded").map((f) => f.family).filter((v, i, a) => a.indexOf(v) === i),
  };
});
for (const [w, h] of [[1280, 800], [1440, 900], [1920, 1080]] as const) for (const lang of ["en", "ru"] as const) {
  test(`mark ${w}x${h} ${lang}`, async ({ browser }) => {
    test.setTimeout(300_000);
    const { ctx, page } = await ctxFor(browser, w, h);
    await openQuestion(page, lang, "plain");
    await page.waitForTimeout(1500);
    const setName = async (name: string) => { await page.evaluate((name) => { document.querySelector<HTMLElement>(".sg-top .nm")!.textContent = name; }, name); await page.waitForTimeout(250); };
    const orig = await page.evaluate(() => document.querySelector<HTMLElement>(".sg-top .nm")?.textContent ?? "");
    let worst = { name: orig, over: -1 };
    for (const name of names(lang)) {
      await setName(name);
      const over = await page.evaluate(() => { const vx = (document.querySelector(".vx-corner") ?? document.querySelector(".sg-foot"))!.getBoundingClientRect(); return Math.max(0, ...[...document.querySelector(".sg-top")!.children].map((n) => { const b = n.getBoundingClientRect(); return Math.max(0, Math.min(b.right, vx.right) - Math.max(b.left, vx.left)) * Math.max(0, Math.min(b.bottom, vx.bottom) - Math.max(b.top, vx.top)); })); });
      if (over > worst.over || (over === worst.over && name.length > worst.name.length)) worst = { name, over };
    }
    mkdirSync(join(OUT, "mark"), { recursive: true });
    const out: Record<string, unknown> = {};
    for (const [tag, name] of [["demo", orig], ["worst", worst.name]] as const) {
      await setName(name);
      await page.waitForTimeout(400);
      out[tag] = await measure(page);
      await freeze(page);
      await page.screenshot({ path: join(OUT, "mark", `${REF}-${w}x${h}-${lang}-${tag}.png`) });
      if (REF === "gate" && tag === "worst") {
        // the page's CSP allows no inline <style>: the mock goes in as a constructed sheet (CSSOM)
        await page.evaluate((css) => { const sh = new CSSStyleSheet(); sh.replaceSync(css); document.adoptedStyleSheets = [...document.adoptedStyleSheets, sh]; (window as unknown as { __mock: CSSStyleSheet }).__mock = sh; }, MOCK);
        await page.waitForTimeout(600);
        out.mock = await measure(page);
        await page.screenshot({ path: join(OUT, "mark", `mock-${w}x${h}-${lang}-worst.png`) });
        await page.evaluate(() => { const sh = (window as unknown as { __mock: CSSStyleSheet }).__mock; document.adoptedStyleSheets = document.adoptedStyleSheets.filter((x) => x !== sh); });
        // Mock B (the mark only): the pill stays on the top row; the capsule's cap reserves the pill's real width
        // (today it reserves one round control, 3.75rem, for a pill that is several times wider), so the row ends
        // before the mark. B1: the pill's label as it is. B2: the pill as its icon only (its label kept as the
        // accessible name), when the row is short. Mock only: the real fix would measure the pill the same way.
        // the capsule's inner gets what the row has from its start to the mark (less a gap), less every other
        // control on the line as measured, less the capsule's own padding
        const reserve = () => page.evaluate(() => {
          const top = document.querySelector<HTMLElement>(".sg-top")!;
          const vx = document.querySelector(".vx-corner")!.getBoundingClientRect();
          const gap = parseFloat(getComputedStyle(top).columnGap) || 0;
          const bar = top.querySelector<HTMLElement>(":scope > .sg-bar")!;
          const inner = bar.querySelector<HTMLElement>(".sg-in")!;
          const bt = bar.getBoundingClientRect();
          const others = ([...top.children] as HTMLElement[]).filter((k) => k !== bar && k.getBoundingClientRect().height > 0 && Math.abs(k.getBoundingClientRect().top - bt.top) < 4);
          const otherW = others.reduce((s, k) => s + k.getBoundingClientRect().width + gap, 0);
          const rtl = getComputedStyle(top).direction === "rtl";
          const room = rtl ? bt.right - vx.right - gap : vx.left - gap - bt.left;
          const cap = Math.floor(room - otherW - (bt.width - inner.getBoundingClientRect().width));
          inner.style.maxWidth = `${cap}px`;
          return cap;
        });
        // second pass: what is still free on the line (between the controls, and before the mark) goes back to the
        // capsule, so the section name keeps every letter the row can hold (the first pass cannot see the
        // capsule's padding while its name overflows)
        const settle = async () => {
          for (let i = 0; i < 2; i++) {
            await page.evaluate(() => {
              const top = document.querySelector<HTMLElement>(".sg-top")!;
              const vx = document.querySelector(".vx-corner")!.getBoundingClientRect();
              const gap = parseFloat(getComputedStyle(top).columnGap) || 0;
              const bar = top.querySelector<HTMLElement>(":scope > .sg-bar")!;
              const inner = bar.querySelector<HTMLElement>(".sg-in")!;
              const bt = bar.getBoundingClientRect();
              const line = ([...top.children] as HTMLElement[]).filter((k) => k.getBoundingClientRect().height > 0 && Math.abs(k.getBoundingClientRect().top - bt.top) < 4).map((k) => k.getBoundingClientRect()).sort((a, b) => a.left - b.left);
              const used = line.reduce((s2, b) => s2 + b.width, 0) + gap * (line.length - 1);
              const room = vx.left - gap - line[0]!.left;
              const slack = Math.floor(room - used);
              inner.style.maxWidth = `${Math.max(0, parseFloat(inner.style.maxWidth || "0") + slack)}px`;
            });
            await page.waitForTimeout(500);
          }
        };
        await reserve();
        await page.waitForTimeout(700);
        await settle();
        out.mockB1 = await measure(page);
        await page.screenshot({ path: join(OUT, "mark", `mockB1-${w}x${h}-${lang}-worst.png`) });
        await page.evaluate(() => { const sh = new CSSStyleSheet(); sh.replaceSync(".stg .sg-top .rp-entry .rp-entry__label{display:none}"); document.adoptedStyleSheets = [...document.adoptedStyleSheets, sh]; (window as unknown as { __mockB: CSSStyleSheet }).__mockB = sh; document.querySelector<HTMLElement>(".sg-top .sg-in")!.style.removeProperty("max-width"); });
        await page.waitForTimeout(400);
        await reserve();
        await page.waitForTimeout(700);
        await settle();
        out.mockB2 = await measure(page);
        await page.screenshot({ path: join(OUT, "mark", `mockB2-${w}x${h}-${lang}-worst.png`) });
        await page.evaluate(() => { const sh = (window as unknown as { __mockB: CSSStyleSheet }).__mockB; document.adoptedStyleSheets = document.adoptedStyleSheets.filter((x) => x !== sh); document.querySelector<HTMLElement>(".sg-top .sg-in")!.style.removeProperty("max-width"); });
        await page.waitForTimeout(400);
      }
    }
    // a real tap (mouse down/up at the centre) on the control lying over the mark with the worst name, and on a
    // corner: does the control get the click, and does it answer (a sheet, a dialog or aria-expanded changes)?
    await setName(worst.name);
    await page.waitForTimeout(400);
    const tap: Record<string, unknown>[] = [];
    for (const where of ["centre", "corner"] as const) {
      const t = await page.evaluate((where) => {
        const vx = (document.querySelector(".vx-corner") ?? document.querySelector(".sg-foot"))!.getBoundingClientRect();
        const kids = [...document.querySelector(".sg-top")!.children].filter((n) => n.getBoundingClientRect().height > 0);
        const ovr = (b: DOMRect) => Math.max(0, Math.min(b.right, vx.right) - Math.max(b.left, vx.left)) * Math.max(0, Math.min(b.bottom, vx.bottom) - Math.max(b.top, vx.top));
        const n = kids.sort((a, c) => ovr(c.getBoundingClientRect()) - ovr(a.getBoundingClientRect()))[0]!;
        const b = n.getBoundingClientRect();
        (window as unknown as { __tapN: Element; __tapT: string }).__tapN = n;
        (window as unknown as { __tapT: string }).__tapT = "";
        document.addEventListener("click", (e) => { (window as unknown as { __tapT: string }).__tapT = n.contains(e.target as Node) ? "ctl" : ((e.target as HTMLElement).className?.toString().split(" ")[0] || (e.target as HTMLElement).tagName).slice(0, 20); }, { capture: true, once: true });
        const sig = () => `${document.querySelectorAll("[role=dialog],dialog[open],.sheet,[data-sheet]").length}|${[...document.querySelectorAll("[aria-expanded=true]")].length}|${location.pathname}`;
        (window as unknown as { __tapSig: string }).__tapSig = sig();
        return { cls: (n as HTMLElement).className.toString().split(" ")[0], x: where === "centre" ? b.left + b.width / 2 : b.right - 4, y: where === "centre" ? b.top + b.height / 2 : b.top + 4 };
      }, where);
      await page.mouse.click(t.x, t.y);
      await page.waitForTimeout(700);
      const r = await page.evaluate(() => {
        const sig = `${document.querySelectorAll("[role=dialog],dialog[open],.sheet,[data-sheet]").length}|${[...document.querySelectorAll("[aria-expanded=true]")].length}|${location.pathname}`;
        return { got: (window as unknown as { __tapT: string }).__tapT || "no click", before: (window as unknown as { __tapSig: string }).__tapSig, after: sig };
      });
      tap.push({ where, cls: t.cls, ...r, answered: r.before !== r.after });
      if (where === "centre" && r.before !== r.after) await page.screenshot({ path: join(OUT, "mark", `${REF}-${w}x${h}-${lang}-tapped.png`) });
      await page.keyboard.press("Escape");
      await page.waitForTimeout(500);
      if (r.before !== r.after) { const close = page.getByRole("button", { name: /kapat|close|закрыть/i }).first(); if (await close.isVisible().catch(() => false)) await close.click().catch(() => {}); await page.waitForTimeout(500); }
    }
    console.log("MARK " + JSON.stringify({ ref: REF, size: `${w}x${h}`, lang, worstName: worst.name, ...out, tap }));
    await ctx.close();
  });
}

// CAPM (orchestrator, owner packet): the upright kiosk capsule (its name at width 0 since v1.0.0) with the same
// second-row mock: the report pill on its own centred row and the capsule capped by the row's real width (100cqi)
// instead of rem reservations. Demo name and the longest name, 1080x1920 and 768x1024, four languages.
for (const [w, h] of [[1080, 1920], [768, 1024]] as const) for (const lang of ["tr", "en", "ru", "ar"] as const) {
  test(`capm ${w}x${h} ${lang}`, async ({ browser }) => {
    test.setTimeout(300_000);
    const { ctx, page } = await ctxFor(browser, w, h);
    await openQuestion(page, lang, "plain");
    await page.waitForTimeout(1500);
    const setName = async (name: string) => { await page.evaluate((name) => { document.querySelector<HTMLElement>(".sg-top .nm")!.textContent = name; }, name); await page.waitForTimeout(250); };
    const orig = await page.evaluate(() => document.querySelector<HTMLElement>(".sg-top .nm")?.textContent ?? "");
    const longest = names(lang).sort((a, b) => b.length - a.length)[0] ?? orig;
    mkdirSync(join(OUT, "capm"), { recursive: true });
    const out: Record<string, unknown> = {};
    for (const [tag, name] of [["demo", orig], ["long", longest]] as const) {
      await setName(name);
      await page.waitForTimeout(400);
      out[tag] = await measure(page);
      await freeze(page);
      await page.screenshot({ path: join(OUT, "capm", `${REF}-${w}x${h}-${lang}-${tag}.png`) });
      if (REF === "gate") {
        await page.evaluate((css) => { const sh = new CSSStyleSheet(); sh.replaceSync(css); document.adoptedStyleSheets = [...document.adoptedStyleSheets, sh]; (window as unknown as { __mock: CSSStyleSheet }).__mock = sh; }, MOCK);
        await page.waitForTimeout(600);
        out[`mock-${tag}`] = await measure(page);
        await page.screenshot({ path: join(OUT, "capm", `mock-${w}x${h}-${lang}-${tag}.png`) });
        await page.evaluate(() => { const sh = (window as unknown as { __mock: CSSStyleSheet }).__mock; document.adoptedStyleSheets = document.adoptedStyleSheets.filter((x) => x !== sh); });
        // the upright fix: the capsule's cap is what a centred, symmetric row has before the mark (the same clear
        // band on both sides), less the round controls on its line as measured; not rem reservations
        const fix = await page.evaluate(() => {
          const top = document.querySelector<HTMLElement>(".sg-top")!;
          const vx = document.querySelector(".vx-corner")!.getBoundingClientRect();
          const vw = document.documentElement.clientWidth;
          const gap = parseFloat(getComputedStyle(top).columnGap) || 0;
          const kids = [...top.children].filter((n) => n.getBoundingClientRect().height > 0) as HTMLElement[];
          const bar = top.querySelector<HTMLElement>(":scope > .sg-bar")!;
          const bt = bar.getBoundingClientRect();
          const band = (vx.left > vw / 2 ? vw - vx.left : vx.right) + gap;
          const rowW = vw - 2 * band;
          const others = kids.filter((k) => k !== bar && Math.abs(k.getBoundingClientRect().top - bt.top) < 4);
          const otherW = others.reduce((s, k) => s + k.getBoundingClientRect().width + gap, 0);
          const inner = bar.querySelector<HTMLElement>(".sg-in")!;
          const pad = bt.width - inner.getBoundingClientRect().width;
          const cap = Math.floor(rowW - otherW - pad);
          inner.style.maxWidth = `${cap}px`;
          return { band: Math.round(band), rowW: Math.round(rowW), otherW: Math.round(otherW), cap };
        });
        await page.waitForTimeout(700);
        for (let i = 0; i < 2; i++) {
          await page.evaluate((rowW) => {
            const top = document.querySelector<HTMLElement>(".sg-top")!;
            const gap = parseFloat(getComputedStyle(top).columnGap) || 0;
            const bar = top.querySelector<HTMLElement>(":scope > .sg-bar")!;
            const inner = bar.querySelector<HTMLElement>(".sg-in")!;
            const bt = bar.getBoundingClientRect();
            const line = ([...top.children] as HTMLElement[]).filter((k) => k.getBoundingClientRect().height > 0 && Math.abs(k.getBoundingClientRect().top - bt.top) < 4).map((k) => k.getBoundingClientRect());
            const used = line.reduce((s2, b) => s2 + b.width, 0) + gap * (line.length - 1);
            inner.style.maxWidth = `${Math.max(0, parseFloat(inner.style.maxWidth || "0") + Math.floor(rowW - used))}px`;
          }, fix.rowW);
          await page.waitForTimeout(500);
        }
        out[`fix-${tag}`] = { ...(await measure(page)), fix };
        await page.screenshot({ path: join(OUT, "capm", `fix-${w}x${h}-${lang}-${tag}.png`) });
        await page.evaluate(() => document.querySelector<HTMLElement>(".sg-top .sg-in")!.style.removeProperty("max-width"));
        // U2: the capsule on its own centred line (the round controls and the pill below it), capped by the
        // symmetric row before the mark, less its own padding
        await page.evaluate(() => {
          const sh = new CSSStyleSheet();
          sh.replaceSync(".stg .sg-top{flex-wrap:wrap;justify-content:center;row-gap:0.5rem}.stg .sg-top>.sg-bar{order:-2}.stg .sg-top::before{content:\"\";flex:0 0 100%;order:-1;height:0}");
          document.adoptedStyleSheets = [...document.adoptedStyleSheets, sh];
          (window as unknown as { __u2: CSSStyleSheet }).__u2 = sh;
        });
        await page.waitForTimeout(300);
        const u2 = await page.evaluate(() => {
          const top = document.querySelector<HTMLElement>(".sg-top")!;
          const vx = document.querySelector(".vx-corner")!.getBoundingClientRect();
          const vw = document.documentElement.clientWidth;
          const gap = parseFloat(getComputedStyle(top).columnGap) || 0;
          const bar = top.querySelector<HTMLElement>(":scope > .sg-bar")!;
          const inner = bar.querySelector<HTMLElement>(".sg-in")!;
          const band = (vx.left > vw / 2 ? vw - vx.left : vx.right) + gap;
          const cap = Math.floor(vw - 2 * band - (bar.getBoundingClientRect().width - inner.getBoundingClientRect().width));
          inner.style.maxWidth = `${cap}px`;
          return { band: Math.round(band), cap };
        });
        await page.waitForTimeout(700);
        out[`u2-${tag}`] = { ...(await measure(page)), fix: u2 };
        await page.screenshot({ path: join(OUT, "capm", `u2-${w}x${h}-${lang}-${tag}.png`) });
        await page.evaluate(() => { const sh = (window as unknown as { __u2: CSSStyleSheet }).__u2; document.adoptedStyleSheets = document.adoptedStyleSheets.filter((x) => x !== sh); document.querySelector<HTMLElement>(".sg-top .sg-in")!.style.removeProperty("max-width"); });
      }
    }
    console.log("CAPM " + JSON.stringify({ ref: REF, size: `${w}x${h}`, lang, longest, ...out }));
    await ctx.close();
  });
}
