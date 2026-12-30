import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test, type Page } from "@playwright/test";
import { FixtureApi } from "./fixtureApi";
import { relay, verdict, voiceWav } from "./hearingKit";

// PROOF ONLY (C-UI): "Rule on kiosks only". Run on v1.0.0, the gate and the new head (one job each). On phones and
// square screens: the section name's letters seen (the longest name of each language), any overlap with the Vivax
// mark, the fonts drawn, one still each. On kiosk sizes: a layout signature of the stage's top row and what moves
// with it (boxes and the CSS that places them), to show the kiosk screens unchanged. Demo fixture only. Asserts nothing.
test.use({
  launchOptions: { args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", `--use-file-for-fake-audio-capture=${voiceWav("kiosk", 0.004)}`] },
  permissions: ["microphone"],
});
const OUT = process.env.KR_OUT ?? "kr-out";
const REF = process.env.KR_REF ?? "?";
const PACKS = fileURLToPath(new URL("../../../../content/packs", import.meta.url));
const CONSENTS = ["health_data_processing", "ai_processing_cross_border", "voice_recording"];
type Lang = "tr" | "en" | "ru" | "ar";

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
  const names = files.flatMap((f) => {
    try {
      return block(readFileSync(f, "utf8"));
    } catch {
      return [];
    }
  });
  return names.sort((a, b) => b.length - a.length)[0] ?? "";
};

async function openIn(page: Page, lang: Lang) {
  const api = new FixtureApi({ resumeAt: "question_1", presentation: { host: { intro_lines: [] } }, language: lang } as never);
  await api.install(page);
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), CONSENTS);
  await page.goto("/");
  await expect(page.locator(".stg")).toBeVisible({ timeout: 30_000 });
  await expect(page.locator(".sg-line")).toBeVisible({ timeout: 30_000 });
}

async function settle(page: Page) {
  await page.evaluate(async () => {
    const top = document.querySelector<HTMLElement>(".sg-top")!;
    const sig = () => [...top.children].map((n) => { const r = n.getBoundingClientRect(); return `${Math.round(r.left)},${Math.round(r.top)},${Math.round(r.width)}`; }).join("|");
    let last = "";
    let same = 0;
    const t0 = performance.now();
    while (same < 8 && performance.now() - t0 < 4000) {
      await new Promise((r) => requestAnimationFrame(r));
      const now = sig();
      same = now === last ? same + 1 : 0;
      last = now;
    }
    await new Promise((r) => setTimeout(r, 600));
  });
}

const PHONE = [[360, 640], [390, 844], [960, 960]] as const;
const KIOSK = [[1080, 1920], [768, 1024], [1280, 800], [1920, 1080]] as const;

for (const [w, h] of PHONE) {
  for (const lang of ["tr", "en", "ru", "ar"] as const) {
    test(`name ${w}x${h} ${lang}`, async ({ page }) => {
      test.setTimeout(180_000);
      await page.setViewportSize({ width: w, height: h });
      await relay(page, "hıı", verdict("poor", "far", "quiet", -48, 9));
      await openIn(page, lang);
      await page.locator(".sg-top .sg-mic").waitFor({ timeout: 8_000 }).catch(() => {});
      const name = longest(lang);
      await page.evaluate(({ name, lang }) => {
        const nm = document.querySelector<HTMLElement>(".sg-top .nm")!;
        nm.textContent = name;
        nm.setAttribute("lang", lang);
      }, { name, lang });
      await settle(page);
      const m = await page.evaluate((name) => {
        const nm = document.querySelector<HTMLElement>(".sg-top .nm")!;
        const top = document.querySelector<HTMLElement>(".sg-top")!;
        const box = nm.getBoundingClientRect();
        const tn = nm.firstChild as Text;
        let seen = name.length;
        if (nm.scrollWidth > nm.clientWidth + 0.5 && tn) {
          seen = 0;
          const rg = document.createRange();
          const rtl = getComputedStyle(nm).direction === "rtl";
          for (let i = 0; i < name.length; i++) {
            rg.setStart(tn, i);
            rg.setEnd(tn, i + 1);
            const b = rg.getBoundingClientRect();
            if (b.width === 0) { seen = i + 1; continue; }
            const inside = b.left >= box.left - 0.5 && b.right <= box.right + 0.5;
            if (inside) seen = i + 1;
            else break;
            void rtl;
          }
        }
        const vxEl = document.querySelector(".vx-corner");
        const vx = vxEl?.getBoundingClientRect();
        const hit = (r: DOMRect) => (vx ? Math.max(0, Math.min(r.right, vx.right) - Math.max(r.left, vx.left)) * Math.max(0, Math.min(r.bottom, vx.bottom) - Math.max(r.top, vx.top)) : 0);
        const parts = [...top.children].map((n) => ({ cls: (n.className as unknown as string).toString().split(" ").slice(0, 2).join("."), r: n.getBoundingClientRect() }));
        const over = parts.filter((p) => hit(p.r) > 0.5).map((p) => `${p.cls}:${Math.round(hit(p.r))}px2`);
        const off = parts.filter((p) => p.r.left < -0.5 || p.r.right > innerWidth + 0.5).map((p) => p.cls);
        return {
          capsule: Math.round(document.querySelector(".sg-top .sg-bar")!.getBoundingClientRect().width),
          nameBox: Math.round(box.width),
          letters: `${seen}/${name.length}`,
          seenN: seen,
          rows: new Set(parts.map((p) => Math.round(p.r.top))).size,
          row: parts.map((p) => `${p.cls}@${Math.round(p.r.left)}-${Math.round(p.r.right)}`).join(" "),
          mark: vx ? `${Math.round(vx.left)}-${Math.round(vx.right)}x${Math.round(vx.top)}-${Math.round(vx.bottom)}` : "none",
          overMark: over,
          offScreen: off,
          mic: !!document.querySelector(".sg-top .sg-mic"),
        };
      }, name);
      const cdp = await page.context().newCDPSession(page);
      await cdp.send("DOM.enable");
      await cdp.send("CSS.enable");
      const fonts: Record<string, string> = {};
      const { root } = await cdp.send("DOM.getDocument", { depth: 0 });
      for (const [k, sel] of [["name", ".sg-top .nm"], ["pill", ".rp-entry__label"]] as const) {
        const { nodeId } = await cdp.send("DOM.querySelector", { nodeId: root.nodeId, selector: sel });
        if (!nodeId) continue;
        const f = await cdp.send("CSS.getPlatformFontsForNode", { nodeId }).catch(() => null);
        fonts[k] = f ? f.fonts.map((x) => `${x.familyName}x${x.glyphCount}`).join(",") : "?";
      }
      await page.screenshot({ path: `${OUT}/${REF}-${w}x${h}-${lang}.png` });
      console.log("KRNAME " + JSON.stringify({ ref: REF, size: `${w}x${h}`, lang, ...m, fonts }));
    });
  }
}

for (const [w, h] of KIOSK) {
  for (const lang of ["tr", "ru", "ar"] as const) {
    test(`kiosk ${w}x${h} ${lang}`, async ({ page }) => {
      test.setTimeout(180_000);
      await page.setViewportSize({ width: w, height: h });
      await relay(page, "hıı", verdict("poor", "far", "quiet", -48, 9));
      await openIn(page, lang);
      await page.locator(".sg-top .sg-mic").waitFor({ timeout: 8_000 }).catch(() => {});
      await settle(page);
      const sig = await page.evaluate(() => {
        const PROPS = ["left", "right", "margin-left", "margin-right", "max-width", "min-width", "max-inline-size", "white-space", "flex-wrap", "justify-content", "text-wrap", "line-height", "text-align", "margin-top", "inset-block-start"];
        const els = [
          ...document.querySelectorAll(".sg-top, .sg-top *"),
          ...document.querySelectorAll(".sg-say, .sg-chip.sg-notch, .sg-qmark-tip, .vx-corner"),
        ];
        return els.map((e) => {
          const r = e.getBoundingClientRect();
          const cs = getComputedStyle(e);
          return `${e.tagName}.${(e.className as unknown as string).toString().split(" ")[0]}[${r.left.toFixed(1)},${r.top.toFixed(1)},${r.width.toFixed(1)},${r.height.toFixed(1)}]{${PROPS.map((p) => cs.getPropertyValue(p)).join(";")}}`;
        });
      });
      const text = sig.join("\n");
      let hsh = 0;
      for (let i = 0; i < text.length; i++) hsh = (Math.imul(hsh, 31) + text.charCodeAt(i)) | 0;
      await page.screenshot({ path: `${OUT}/${REF}-${w}x${h}-${lang}.png` });
      console.log("KRKIOSK " + JSON.stringify({ ref: REF, size: `${w}x${h}`, lang, n: sig.length, hash: (hsh >>> 0).toString(16) }));
      console.log("KRSIG " + JSON.stringify({ ref: REF, size: `${w}x${h}`, lang, sig }));
    });
  }
}
