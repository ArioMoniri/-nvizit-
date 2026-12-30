import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { test } from "@playwright/test";
import { open, relay, verdict, voiceWav } from "./hearingKit";

// PROOF ONLY (C-UI): stills of the capsule-name options for the owner (orchestrator's ask), 360x640 and 960x960,
// TR and RU, the microphone's key on. Each option is a stylesheet laid over the gate head; nothing in the app
// changes. Logs CAPOPT lines (capsule width, letters seen, rows, any overlap with the Vivax mark's box, her words'
// top, the fonts actually drawn) and writes one still per option/size/language. Asserts nothing.
test.use({
  launchOptions: { args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", `--use-file-for-fake-audio-capture=${voiceWav("capopt", 0.004)}`] },
  permissions: ["microphone"],
  // the page's policy refuses an added stylesheet; the proof lays the options over it anyway
  bypassCSP: true,
});
const OUT = process.env.CAPOPT_OUT ?? "capopt-out";
const PACKS = fileURLToPath(new URL("../../../../content/packs", import.meta.url));
const REPORT_CSS = readFileSync(fileURLToPath(new URL("../../src/app/report.css", import.meta.url)), "utf8");

// the owner's pick C block (upright screens 700 px or wider), lifted verbatim so the variants reuse it as it is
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
const VARIANTS: Record<string, string> = {
  now: "",
  // (b) the pill gives way first: on a phone it leaves the row for its own centred second row, as pick C does
  // on an upright kiosk (the row keeps its left edge; only the right edge is held off the mark, as now)
  b: `@media (max-aspect-ratio: 999/1000) and (max-width: 699px) {${C.replace(/\n\s*left: calc\(0\.75rem \+ var\(--vx-w\)\);\n\s*margin-left: 0;/, "")}}`,
  // (c) the capsule never under a minimum (its mark and about six letters, 7.5 rem); on a phone that cannot be met
  // in one row with three round keys and the pill, so the capsule takes its own first row and the keys and the
  // pill stand on the second; her words move down by one row (3.25 + 0.5 rem)
  c: `@media (max-aspect-ratio: 999/1000) and (max-width: 699px) {
    .stg .sg-top:has(> .rp-slot) { flex-wrap: wrap; row-gap: 0.5rem; }
    .stg .sg-top:has(> .rp-slot) > .sg-bar { flex: 0 0 100%; max-width: 100%; }
    .stg .sg-top:has(> .rp-slot) > .sg-bar .sg-in, .stg .sg-top:has(> .rp-slot):has(.sg-hist ~ .sg-hist) > .sg-bar .sg-in { min-width: 7.5rem; max-width: calc(100cqi - 1.25rem); }
    .stg:not([data-stage="pip"], [data-stage="done"]):has(.sg-top > .rp-slot) .sg-qmark-tip--lane { inset-block-start: calc(0.75rem + 3.25rem + 0.5rem + 3.25rem + 0.5rem); }
    .stg .sg-top:has(> .rp-slot) > .sg-hist:first-of-type, .stg .sg-top:has(> .rp-slot) > .sg-bar + * { margin-inline-start: 0; }
    .stg:not([data-stage="pip"], [data-stage="done"]):has(.sg-top > .rp-slot) .sg-say { margin-top: calc(3.25rem + 0.5rem); }
    .stg:not([data-stage="pip"], [data-stage="done"]):has(.sg-top > .rp-slot) .sg-chip.sg-notch { --isl-top: calc(0.75rem + 3.25rem + 0.5rem + 3.25rem + 0.5rem); }
  }
  @media (min-width: 700px) { .stg .sg-top:has(> .rp-slot) > .sg-bar .sg-in { min-width: 7.5rem; } }`,
  // (d) pick C on a square screen too (700 px or wider), the block as it is
  d: `@media (min-aspect-ratio: 1/1) and (max-aspect-ratio: 1/1) and (min-width: 700px) {${C}}`,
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
const longest = (lang: string) => {
  const files = ["common.yaml", "common_cocuk.yaml"].map((f) => (lang === "tr" ? join(PACKS, f) : join(PACKS, "i18n", lang, f)));
  const names = files.flatMap((f) => {
    try {
      return block(readFileSync(f, "utf8"));
    } catch {
      return [];
    }
  });
  return names.sort((a, b) => b.length - a.length)[0] ?? "";
};
const SIZES = [[360, 640], [960, 960]] as const;
for (const [w, h] of SIZES) {
  for (const lang of ["tr", "ru"]) {
    test(`capsule options ${w}x${h} ${lang}`, async ({ page }) => {
      test.setTimeout(240_000);
      await page.setViewportSize({ width: w, height: h });
      await relay(page, "hıı", verdict("poor", "far", "quiet", -48, 9));
      await open(page);
      await page.locator(".sg-top .sg-mic").waitFor({ timeout: 8_000 }).catch(() => {});
      await page.waitForTimeout(600);
      const name = longest(lang);
      const cdp = await page.context().newCDPSession(page);
      await cdp.send("DOM.enable");
      await cdp.send("CSS.enable");
      for (const [id, css] of Object.entries(VARIANTS)) {
        const m = await page.evaluate(async ({ css, name, lang }) => {
          document.getElementById("capopt")?.remove();
          const st = document.createElement("style");
          st.id = "capopt";
          st.textContent = css;
          document.head.appendChild(st);
          const nm = document.querySelector<HTMLElement>(".sg-top .nm")!;
          const top = document.querySelector<HTMLElement>(".sg-top")!;
          nm.textContent = name;
          nm.setAttribute("lang", lang);
          const sig = () => [...top.children].map((n) => { const r = n.getBoundingClientRect(); return `${Math.round(r.left)},${Math.round(r.top)},${Math.round(r.width)}`; }).join("|");
          let last = "";
          let same = 0;
          const t0 = performance.now();
          while (same < 6 && performance.now() - t0 < 3000) {
            await new Promise((r) => requestAnimationFrame(r));
            const now = sig();
            same = now === last ? same + 1 : 0;
            last = now;
          }
          await new Promise((r) => setTimeout(r, 400));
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
          const hit = (r: DOMRect) => Math.max(0, Math.min(r.right, vx.right) - Math.max(r.left, vx.left)) * Math.max(0, Math.min(r.bottom, vx.bottom) - Math.max(r.top, vx.top));
          const parts = [...top.children].map((n) => ({ cls: (n.className as unknown as string).toString().split(" ").slice(0, 3).join("."), r: n.getBoundingClientRect() }));
          const over = parts.filter((p) => hit(p.r) > 0.5).map((p) => `${p.cls}:${Math.round(hit(p.r))}px²`);
          const off = parts.filter((p) => p.r.left < -0.5 || p.r.right > innerWidth + 0.5).map((p) => p.cls);
          const say = document.querySelector(".sg-say")?.getBoundingClientRect();
          const rows = new Set(parts.map((p) => Math.round(p.r.top))).size;
          return {
            bar: Math.round(document.querySelector(".sg-top .sg-bar")!.getBoundingClientRect().width),
            seen: name.slice(0, seen),
            letters: `${seen}/${name.length}`,
            rows,
            rowBottom: Math.round(Math.max(...parts.map((p) => p.r.bottom))),
            sayTop: say ? Math.round(say.top) : null,
            markBox: [Math.round(vx.left), Math.round(vx.top), Math.round(vx.width), Math.round(vx.height)],
            overMark: over,
            offScreen: off,
          };
        }, { css, name, lang });
        // the fonts actually drawn for the name and the pill's label (a fallback face shows here)
        const fonts: Record<string, string> = {};
        const { root } = await cdp.send("DOM.getDocument", { depth: 0 });
        for (const [k, sel] of [["name", ".sg-top .nm"], ["pill", ".rp-entry__label"]] as const) {
          const { nodeId } = await cdp.send("DOM.querySelector", { nodeId: root.nodeId, selector: sel });
          if (!nodeId) continue;
          const f = await cdp.send("CSS.getPlatformFontsForNode", { nodeId }).catch(() => null);
          fonts[k] = f ? f.fonts.map((x) => `${x.familyName}×${x.glyphCount}`).join(",") : "?";
        }
        const applied = await page.evaluate(() => (document.getElementById("capopt") as HTMLStyleElement | null)?.sheet?.cssRules.length ?? -1);
        await page.screenshot({ path: `${OUT}/${w}x${h}-${lang}-${id}.png` });
        console.log("CAPOPT " + JSON.stringify({ size: `${w}x${h}`, lang, option: id, applied, name, ...m, fonts }));
      }
    });
  }
}
