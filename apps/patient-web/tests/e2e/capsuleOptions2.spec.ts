import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test, type Page } from "@playwright/test";
import { FixtureApi } from "./fixtureApi";
import { relay, verdict, voiceWav } from "./hearingKit";

// PROOF ONLY (C-UI): the capsule-name options for the owner's re-pick (orchestrator's asks of 2026-12-30). Each option
// is a stylesheet laid over the gate head before the page loads (a fresh page per option, so no state carries from one
// to the next); nothing in the app changes. Every still is in one language throughout (the session's language, the
// longest section name of that language, a filler heard in that language). Logs CAPOPT2 lines: letters seen, rows,
// overlap with the Vivax mark's box, her words' top, Viva's box and whether she shows, any Latin text in a Russian or
// Arabic still, the fonts drawn. Asserts nothing.
test.use({
  launchOptions: { args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", `--use-file-for-fake-audio-capture=${voiceWav("capopt2", 0.004)}`] },
  permissions: ["microphone"],
  bypassCSP: true,
});
const OUT = process.env.CAPOPT_OUT ?? "capopt-out";
const PACKS = fileURLToPath(new URL("../../../../content/packs", import.meta.url));
const REPORT_CSS = readFileSync(fileURLToPath(new URL("../../src/app/report.css", import.meta.url)), "utf8");
const CONSENTS = ["health_data_processing", "ai_processing_cross_border", "voice_recording"];
type Lang = "tr" | "ru" | "ar";
const FILLER: Record<Lang, string> = { tr: "hıı", ru: "эээ", ar: "اممم" };
// the longest signed number question (kbQuestionVisible.spec.ts), for the keyboard stills
const KBQ: Record<Lang, { text: string; unit: string }> = {
  tr: { text: "Yaklaşık kaç ay önce başladı? Bir yıldan uzunsa, yılı aya çevirmeden de söyleyebilirsiniz.", unit: "ay" },
  ar: { text: "قبل كم شهرًا تقريبًا بدأت الشكوى؟ إن كانت أكثر من سنة، يمكنكم ذكرها بالسنوات.", unit: "شهر" },
  ru: { text: "Примерно сколько месяцев назад это началось? Если больше года, можно назвать срок в годах.", unit: "месяцев" },
};

function pickC(): string {
  const head = "@media (max-aspect-ratio: 999/1000) and (min-width: 700px) {";
  const at = REPORT_CSS.indexOf(head);
  if (at < 0) throw new Error("pick C block not found");
  let depth = 0;
  for (let i = at; i < REPORT_CSS.length; i++) {
    if (REPORT_CSS[i] === "{") depth++;
    else if (REPORT_CSS[i] === "}") {
      depth--;
      if (depth === 0) return REPORT_CSS.slice(at + head.length, i);
    }
  }
  throw new Error("pick C block unterminated");
}
const C = pickC();
const PHONE = "@media (max-aspect-ratio: 999/1000) and (max-width: 699px)";
const LANE = "calc(0.75rem + 3.25rem + 0.5rem + 3.25rem + 0.5rem)";
const CC = `${PHONE} {
  /* the row spans the page (the second row stands below the mark, so it may). The first row: the capsule alone, at
     its own size, at the row's start, never under 7.5 rem and never into the mark's box (held off it at either end:
     in a right-to-left language the start is the right). The second row: the round keys and the pill, centred on
     the page. Her words, the island's lane and the hint move down by the second row (3.25 + 0.5 rem). */
  .stg .sg-top:has(> .rp-slot) { right: 0.75rem; flex-wrap: wrap; row-gap: 0; justify-content: center; }
  .stg .sg-top:has(> .rp-slot)::after { content: ""; flex: 0 0 100%; order: -1; height: 0; }
  .stg .sg-top:has(> .rp-slot) > .sg-bar { order: -2; flex: 0 1 auto; margin-inline-end: auto; }
  .stg .sg-top:has(> .rp-slot) > .sg-bar:dir(rtl) { margin-inline-start: calc(var(--vx-w) - 0.75rem); }
  .stg .sg-top:has(> .rp-slot) > .sg-bar .sg-in,
  .stg .sg-top:has(> .rp-slot):has(.sg-hist ~ .sg-hist) > .sg-bar .sg-in { min-width: 7.5rem; max-width: calc(100cqi - var(--vx-w) + 0.75rem); }
  .stg .sg-top:has(> .rp-slot) > :not(.sg-bar) { margin-top: 0.5rem; }
  .stg .sg-top:has(> .rp-slot) > .rp-slot { margin-inline-start: 0; }
  .stg:not([data-stage="pip"], [data-stage="done"]):has(.sg-top > .rp-slot) .sg-say { margin-top: calc(3.25rem + 0.5rem); }
  .stg:not([data-stage="pip"], [data-stage="done"]):has(.sg-top > .rp-slot) .sg-chip.sg-notch { --isl-top: ${LANE}; }
  .stg:not([data-stage="pip"], [data-stage="done"]):has(.sg-top > .rp-slot) .sg-qmark-tip--lane { inset-block-start: ${LANE}; }
}
@media (min-width: 700px) { .stg .sg-top:has(> .rp-slot) > .sg-bar .sg-in { min-width: 7.5rem; } }`;
const D = `@media (min-aspect-ratio: 1/1) and (max-aspect-ratio: 1/1) and (min-width: 700px) {${C}}`;
const VARIANTS: Record<string, string> = {
  now: "",
  // v1.0.0's row on a phone: the corner rule (1edd6fa56) off, the row to 0.75 rem from the edge, the label on one line
  v100row: `@media (max-width: 699px) { .stg .sg-top:has(> .rp-slot) { right: 0.75rem; } .rp-entry { max-inline-size: none; } .rp-entry .rp-entry__label { white-space: nowrap; } }`,
  b: `${PHONE} {${C.replace(/\n\s*left: calc\(0\.75rem \+ var\(--vx-w\)\);\n\s*margin-left: 0;/, "")}}`,
  c: CC,
  d: D,
  cd: `${CC}\n${D}`,
};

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
const longest = (lang: Lang) => {
  const files = ["common.yaml", "common_cocuk.yaml"].map((f) => (lang === "tr" ? join(PACKS, f) : join(PACKS, "i18n", lang, f)));
  return files.flatMap((f) => { try { return block(readFileSync(f, "utf8")); } catch { return []; } }).sort((a, b) => b.length - a.length)[0] ?? "";
};

async function openWith(page: Page, lang: Lang, css: string, kb: boolean) {
  await page.addInitScript((css) => {
    const put = () => {
      if (document.getElementById("capopt")) return;
      const st = document.createElement("style");
      st.id = "capopt";
      st.textContent = css;
      (document.head ?? document.documentElement).appendChild(st);
    };
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", put);
    else put();
  }, css);
  // the keyboard stills: her voice fails (as kbQuestionVisible.spec.ts, its worst case), so the number field shows
  if (kb)
    await page.addInitScript(() => {
      HTMLMediaElement.prototype.play = function () {
        return Promise.reject(new DOMException("forced failure (e2e)", "NotSupportedError"));
      };
    });
  if (!kb) await relay(page, FILLER[lang], verdict("poor", "far", "quiet", -48, 9));
  // the keyboard stills: a listening relay that never answers (no "speech is not working" alert)
  else await page.routeWebSocket(/\/api\/v1\/sessions\/[^/]+\/stt$/, () => {});
  const q = kb ? { item_id: "onset_months_count", kind: "number", text_tr: KBQ[lang].text, options: [], unit: { code: "month", text_tr: KBQ[lang].unit }, allow_skip: true, allow_unknown: true, tier: "T2", clip_url: null, group_id: null } : undefined;
  const api = new FixtureApi({ resumeAt: "question_1", presentation: { host: { intro_lines: [] } }, language: lang, ...(q ? { firstQuestion: q, collected: true } : {}) } as never);
  await api.install(page);
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), CONSENTS);
  await page.goto("/");
  if (kb) return; // (as kbQuestionVisible.spec.ts: the caller waits for the question's text)
  await expect(page.locator(".stg")).toBeVisible({ timeout: 30_000 });
  await expect(page.locator(".sg-line")).toBeVisible({ timeout: 30_000 });
  await page.locator(".sg-top .sg-mic").waitFor({ timeout: 8_000 }).catch(() => {});
}

async function measure(page: Page, name: string, lang: Lang) {
  await page.evaluate(({ name, lang }) => {
    const nm = document.querySelector<HTMLElement>(".sg-top .nm")!;
    nm.textContent = name;
    nm.setAttribute("lang", lang);
  }, { name, lang });
  return page.evaluate(async ({ name, lang }) => {
    const top = document.querySelector<HTMLElement>(".sg-top")!;
    const sig = () => [...document.querySelectorAll(".sg-top > *, .sg-say, .sg-viva:not(.sg-rest)")].map((n) => { const r = n.getBoundingClientRect(); return `${Math.round(r.left)},${Math.round(r.top)},${Math.round(r.width)},${Math.round(r.height)}`; }).join("|");
    let last = "";
    let same = 0;
    const t0 = performance.now();
    while (same < 10 && performance.now() - t0 < 5000) {
      await new Promise((r) => requestAnimationFrame(r));
      const now = sig();
      same = now === last ? same + 1 : 0;
      last = now;
    }
    await new Promise((r) => setTimeout(r, 800));
    const nm = document.querySelector<HTMLElement>(".sg-top .nm")!;
    const box = nm.getBoundingClientRect();
    const tn = nm.firstChild as Text;
    let seen = name.length;
    if (nm.scrollWidth > nm.clientWidth + 0.5 && tn) {
      seen = 0;
      const rg = document.createRange();
      for (let i = 0; i < name.length; i++) {
        rg.setStart(tn, i);
        rg.setEnd(tn, i + 1);
        const b = rg.getBoundingClientRect();
        if (b.width === 0) { seen = i + 1; continue; }
        if (b.left >= box.left - 0.5 && b.right <= box.right + 0.5) seen = i + 1;
        else break;
      }
    }
    const vx = document.querySelector(".vx-corner")!.getBoundingClientRect();
    const area = (a: DOMRect, b: DOMRect) => Math.max(0, Math.min(a.right, b.right) - Math.max(a.left, b.left)) * Math.max(0, Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top));
    const parts = [...top.children].map((n) => ({ cls: (n.className as unknown as string).toString().split(" ").slice(0, 2).join("."), r: n.getBoundingClientRect() }));
    const others = [".sg-say", ".sg-chip", ".sg-qmark-tip", ".sg-heard", ".sg-dock", ".sg-field"].flatMap((s) => [...document.querySelectorAll<HTMLElement>(s)].filter((n) => n.getBoundingClientRect().height > 0 && getComputedStyle(n).visibility !== "hidden").map((n) => ({ cls: s, r: n.getBoundingClientRect() })));
    const overMark = [...parts, ...others].filter((p) => area(p.r, vx) > 0.5).map((p) => `${p.cls}:${Math.round(area(p.r, vx))}px2`);
    const rowTops = [...new Set(parts.map((p) => Math.round(p.r.top)))].sort((a, b) => a - b);
    const row2 = parts.filter((p) => Math.round(p.r.top) === rowTops[1]);
    const r2 = row2.length ? { l: Math.min(...row2.map((p) => p.r.left)), r: Math.max(...row2.map((p) => p.r.right)) } : null;
    const say = document.querySelector<HTMLElement>(".sg-say")!;
    const sr = say.getBoundingClientRect();
    const line = document.querySelector<HTMLElement>(".sg-line")!.getBoundingClientRect();
    const fig = document.querySelector<HTMLElement>(".sg-viva:not(.sg-rest)");
    const stg = document.querySelector<HTMLElement>(".stg")!;
    const fr = fig?.getBoundingClientRect();
    const vivaShows = !!fig && getComputedStyle(fig).visibility !== "hidden" && Number(getComputedStyle(fig).opacity) > 0.05 && stg.dataset.peek !== "gone" && !!fr && fr.height > 0 && fr.bottom > 0 && fr.top < innerHeight;
    const sheet = document.querySelector<HTMLElement>(".sg-dock.is-kb") ?? document.querySelector<HTMLElement>(".sg-osk");
    const sh = sheet && sheet.getBoundingClientRect().height > 0 ? sheet.getBoundingClientRect() : null;
    const field = document.querySelector<HTMLElement>(".sg-field")?.getBoundingClientRect();
    // every visible text the patient reads on the stage, but the section name and the mark: any Latin letter in a
    // Russian or Arabic still is a line left in Turkish (or English)
    const texts = [".sg-line", ".sg-chip", ".sg-qmark-tip", ".sg-heard", ".sg-dock", ".rp-entry__label", ".sg-listen"].flatMap((s) => [...document.querySelectorAll<HTMLElement>(s)].filter((n) => n.getBoundingClientRect().height > 0).map((n) => n.innerText.trim())).filter(Boolean);
    const latin = lang === "tr" ? [] : texts.filter((t) => /[A-Za-zÇĞİÖŞÜçğıöşü]{2,}/.test(t));
    return {
      bar: (() => { const r = document.querySelector('.sg-top .sg-bar')!.getBoundingClientRect(); return [Math.round(r.left), Math.round(r.right)]; })(),
      capsule: Math.round(document.querySelector(".sg-top .sg-bar .sg-in")?.getBoundingClientRect().width ?? 0),
      letters: `${seen}/${name.length}`,
      seenText: name.slice(0, seen),
      rows: rowTops.length,
      row2: r2 ? { left: Math.round(r2.l), right: Math.round(r2.r), offCentre: Math.round((r2.l + r2.r) / 2 - innerWidth / 2) } : null,
      rowBottom: Math.round(Math.max(...parts.map((p) => p.r.bottom))),
      sayTop: Math.round(sr.top),
      questionBox: [Math.round(line.top), Math.round(line.bottom)],
      sayCut: say.scrollHeight > say.clientHeight + 1,
      viva: { shows: vivaShows, peek: stg.dataset.peek ?? "", box: fr ? [Math.round(fr.left), Math.round(fr.top), Math.round(fr.width), Math.round(fr.height)] : null },
      kbState: sh ? { sheetTop: Math.round(sh.top), questionAbove: line.bottom <= sh.top + 0.5 && line.top >= 0, fieldAbove: field ? field.bottom <= sh.top + 0.5 : null } : null,
      markBox: [Math.round(vx.left), Math.round(vx.top), Math.round(vx.width), Math.round(vx.height)],
      overMark,
      offScreen: parts.filter((p) => p.r.left < -0.5 || p.r.right > innerWidth + 0.5).map((p) => p.cls),
      latin,
      texts: texts.map((t) => t.slice(0, 60)),
    };
  }, { name, lang });
}

async function fonts(page: Page) {
  const cdp = await page.context().newCDPSession(page);
  await cdp.send("DOM.enable");
  await cdp.send("CSS.enable");
  const out: Record<string, string> = {};
  const { root } = await cdp.send("DOM.getDocument", { depth: -1 });
  for (const [k, sel] of [["name", ".sg-top .nm"], ["pill", ".rp-entry__label"], ["question", ".sg-line"], ["chip", ".sg-chip, .sg-spk"], ["dock", ".sg-dock"]] as const) {
    const { nodeId } = await cdp.send("DOM.querySelector", { nodeId: root.nodeId, selector: sel }).catch(() => ({ nodeId: 0 }));
    if (!nodeId) continue;
    const f = await cdp.send("CSS.getPlatformFontsForNode", { nodeId }).catch(() => null);
    out[k] = f ? f.fonts.map((x) => `${x.familyName}x${x.glyphCount}`).join(",") : "?";
  }
  return out;
}

const PLAN: [number, number, Lang[], string[]][] = [
  [360, 640, ["tr", "ru", "ar"], ["now", "v100row", "b", "c", "cd"]],
  [390, 844, ["tr", "ru", "ar"], ["now", "v100row", "c"]],
  [960, 960, ["tr", "ru", "ar"], ["now", "c", "d", "cd"]],
];
for (const [w, h, langs, opts] of PLAN) {
  for (const lang of langs) {
    for (const opt of opts) {
      test(`capsule ${opt} ${w}x${h} ${lang}`, async ({ page }) => {
        test.setTimeout(180_000);
        await page.setViewportSize({ width: w, height: h });
        await openWith(page, lang, VARIANTS[opt]!, false);
        const name = longest(lang);
        const m = await measure(page, name, lang);
        const f = await fonts(page);
        await page.screenshot({ path: `${OUT}/${w}x${h}-${lang}-${opt}.png` });
        console.log("CAPOPT2 " + JSON.stringify({ size: `${w}x${h}`, lang, option: opt, kb: false, name, ...m, fonts: f }));
      });
    }
  }
}
for (const lang of ["ar", "ru"] as const) {
  for (const opt of ["now", "c"]) {
    test(`capsule ${opt} 360x640 ${lang} keyboard`, async ({ browser }) => {
      test.setTimeout(180_000);
      // a touch screen (as kbQuestionVisible.spec.ts): the number field shows only there
      const ctx = await browser.newContext({ viewport: { width: 360, height: 640 }, deviceScaleFactor: 1, hasTouch: true, locale: "tr-TR", serviceWorkers: "block", bypassCSP: true, baseURL: test.info().project.use.baseURL });
      const page = await ctx.newPage();
      await openWith(page, lang, VARIANTS[opt]!, true);
      await expect(page.locator(".sg-line")).toContainText(KBQ[lang].text.slice(0, 12), { timeout: 60_000 });
      // a phone is voice first: the dock's typing key opens the number field
      const TYPE = { ar: "أجيبوا بالكتابة", ru: "Ответить текстом" }[lang];
      const field = page.locator(".sg-field");
      if (!(await field.isVisible())) {
        const key = page.getByRole("button", { name: TYPE, exact: true }).first();
        await expect(key).toBeVisible({ timeout: 30_000 });
        const kb0 = (await key.boundingBox())!;
        await page.touchscreen.tap(kb0.x + kb0.width / 2, kb0.y + kb0.height / 2);
      }
      await expect(field).toBeVisible({ timeout: 30_000 });
      const fb = (await field.boundingBox())!;
      await page.touchscreen.tap(fb.x + fb.width / 2, fb.y + fb.height / 2);
      await page.locator(".sg-dock.is-kb, .sg-osk").first().waitFor({ timeout: 10_000 }).catch(() => {});
      await page.waitForTimeout(1500);
      const name = longest(lang);
      const m = await measure(page, name, lang);
      const f = await fonts(page);
      await page.screenshot({ path: `${OUT}/360x640-${lang}-${opt}-keyboard.png` });
      console.log("CAPOPT2 " + JSON.stringify({ size: "360x640", lang, option: opt, kb: true, name, ...m, fonts: f }));
      // the phone's own keyboard (not drawn headless): the page as it stands with 260 px of a 640 px screen taken
      await page.setViewportSize({ width: 360, height: 380 });
      await page.waitForTimeout(1500);
      const k = await page.evaluate(() => {
        const r = (q: string) => { const e = document.querySelector<HTMLElement>(q); if (!e) return null; const b = e.getBoundingClientRect(); return b.height > 0 ? [Math.round(b.left), Math.round(b.top), Math.round(b.right), Math.round(b.bottom)] : null; };
        const turn = document.querySelector<HTMLElement>(".sg-say .sg-say__turn");
        const viva = document.querySelector<HTMLElement>(".sg-viva:not(.sg-rest)");
        return { vh: innerHeight, line: r(".sg-line"), chip: r(".sg-say .sg-spk, .sg-say .sg-chip"), field: r(".sg-field"), top: r(".sg-top"), mark: r(".vx-corner"), turnScroll: turn ? turn.scrollHeight - turn.clientHeight : null, peek: document.querySelector<HTMLElement>(".stg")?.dataset.peek ?? null, viva: viva ? r(".sg-viva:not(.sg-rest)") : null };
      });
      await page.screenshot({ path: `${OUT}/360x640-${lang}-${opt}-keyboard-os.png` });
      console.log("CAPOPT2KB " + JSON.stringify({ lang, option: opt, ...k }));
      await ctx.close();
    });
  }
}
