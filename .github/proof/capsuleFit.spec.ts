import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { test } from "@playwright/test";
import { open, relay, verdict, voiceWav } from "./hearingKit";

// PROOF ONLY (C-VIVA): every section name the capsule can show, TR/AR/RU/EN, drawn in the capsule with the
// microphone's key on (four round keys), at every micLane/layoutMatrix/booth size: drawn width, full width,
// cut or not, and the part a patient sees. Logs CAPFIT lines; asserts nothing.
test.use({
  launchOptions: { args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", `--use-file-for-fake-audio-capture=${voiceWav("capfit", 0.004)}`] },
  permissions: ["microphone"],
});
const PACKS = fileURLToPath(new URL("../../../../content/packs", import.meta.url));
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
const BOOTH = (lang: string) => {
  try {
    const m = readFileSync(fileURLToPath(new URL(`../../src/i18n/${lang}.ts`, import.meta.url)), "utf8").match(/sections: \{ story: "([^"]+)", questions: "([^"]+)", summary: "([^"]+)" \}/);
    return m ? [m[1]!, m[2]!, m[3]!] : [];
  } catch {
    return [];
  }
};
const NAMES = (lang: string) => {
  const files = ["common.yaml", "common_cocuk.yaml"].map((f) => (lang === "tr" ? join(PACKS, f) : join(PACKS, "i18n", lang, f)));
  const fromPacks = files.flatMap((f) => {
    try {
      return block(readFileSync(f, "utf8"));
    } catch {
      return [];
    }
  });
  return [...new Set([...fromPacks, ...BOOTH(lang)])];
};
const SIZES = [
  [360, 640], [390, 844], [768, 1024], [960, 960], [1080, 1920], [1280, 800], [1280, 900], [1440, 900], [1920, 1080],
] as const;
for (const [w, h] of SIZES) {
  test(`capsule fit ${w}x${h}`, async ({ page }) => {
    test.setTimeout(240_000);
    await page.setViewportSize({ width: w, height: h });
    await relay(page, "hıı", verdict("poor", "far", "quiet", -48, 9));
    await open(page);
    await page.locator(".sg-top .sg-mic").waitFor({ timeout: 8_000 }).catch(() => {});
    await page.waitForTimeout(600);
    for (const lang of ["tr", "ar", "ru", "en"]) {
      for (const name of NAMES(lang)) {
        const m = await page.evaluate(async ({ name, lang }) => {
          const nm = document.querySelector<HTMLElement>(".sg-top .nm");
          const top = document.querySelector<HTMLElement>(".sg-top");
          if (!nm || !top) return null;
          const settle = async () => {
            const sig = () => [...top.children].map((n) => Math.round(n.getBoundingClientRect().right)).join(",");
            let last = "";
            let same = 0;
            const t0 = performance.now();
            while (same < 4 && performance.now() - t0 < 2500) {
              await new Promise((r) => requestAnimationFrame(r));
              const now = sig();
              same = now === last ? same + 1 : 0;
              last = now;
            }
          };
          const was = nm.textContent;
          const wasLang = nm.getAttribute("lang");
          const wasDir = nm.getAttribute("dir");
          nm.textContent = name;
          nm.setAttribute("lang", lang);
          nm.setAttribute("dir", lang === "ar" ? "rtl" : "ltr");
          await new Promise((r) => setTimeout(r, 60));
          await settle();
          const box = nm.getBoundingClientRect();
          const tn = nm.firstChild as Text;
          let seen = name.length;
          if (nm.scrollWidth > nm.clientWidth + 0.5 && tn) {
            // characters whose glyph box lies fully inside the drawn width (before the ellipsis)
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
          const bar = document.querySelector(".sg-top .sg-bar")!.getBoundingClientRect();
          const rows = new Set([...top.children].map((n) => Math.round(n.getBoundingClientRect().top))).size;
          const r = { drawn: Math.round(nm.clientWidth), full: Math.round(nm.scrollWidth), cut: nm.scrollWidth > nm.clientWidth + 0.5, ov: getComputedStyle(nm).textOverflow, seen: name.slice(0, seen), bar: Math.round(bar.width), rows, keys: top.querySelectorAll(".sg-hist").length };
          nm.textContent = was;
          if (wasLang === null) nm.removeAttribute("lang"); else nm.setAttribute("lang", wasLang);
          if (wasDir === null) nm.removeAttribute("dir"); else nm.setAttribute("dir", wasDir);
          await settle();
          return r;
        }, { name, lang });
        if (m) console.log("CAPFIT " + JSON.stringify({ size: `${w}x${h}`, lang, name, ...m }));
      }
    }
  });
}
