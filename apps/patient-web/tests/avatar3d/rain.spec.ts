import { mkdirSync, writeFileSync } from "node:fs";
import { expect, test, type Page } from "@playwright/test";

/**
 * Rain-based host demo (side track): the baked Rain figure on the demo page. Lips driven first by the Turkish
 * line's text timeline, then by one Russian line, then by the voice's live sound (as for live speech), and the
 * whole tour again with the frame rate capped at 12 (a slow kiosk). Load time, transfer size, frame rates and the
 * mouth shapes seen are written for the report; stills are checked for overlap and for fallback fonts.
 */
const OUT = "test-results/rain";
mkdirSync(OUT, { recursive: true });
const GLB = "/stage/rain/rain.glb";
test.skip(!process.env.AVATAR_RAIN, "Rain demo runs in its own workflow");

type Stats = { fps: number; frames: number; triangles: number; drawCalls: number; gpu: string; software: boolean; viseme: string; weight: number; asset: string; assetError: string; textures: string; clips: string[] };
const stats = (page: Page) => page.evaluate(() => window.__avatar3d?.() ?? null) as Promise<Stats | null>;

async function open(page: Page, q: string) {
  const offsite: string[] = [];
  const csp: string[] = [];
  page.on("request", (r) => {
    const u = new URL(r.url());
    if (!["localhost", "127.0.0.1"].includes(u.hostname) && !u.protocol.startsWith("blob") && !u.protocol.startsWith("data")) offsite.push(u.host);
  });
  page.on("console", (m) => /Content Security Policy|Refused to/i.test(m.text()) && csp.push(m.text().slice(0, 200)));
  const t0 = Date.now();
  const resp = await page.goto(`/demo/avatar3d?force=1&glb=${encodeURIComponent(GLB)}${q}`);
  const policy = resp?.headers()["content-security-policy"] ?? "";
  const main = page.locator("main[data-demo=avatar3d]");
  await expect(main).not.toHaveAttribute("data-status", "loading", { timeout: 90_000 });
  expect(await main.getAttribute("data-status"), (await main.getAttribute("data-why")) ?? "").toBe("ready");
  const loadMs = Date.now() - t0;
  const glb = await page.evaluate((g) => {
    const e = performance.getEntriesByType("resource").find((r) => r.name.includes(g)) as PerformanceResourceTiming | undefined;
    return e ? { ms: Math.round(e.duration), transfer: e.transferSize, decoded: e.decodedBodySize } : null;
  }, GLB);
  return { main, loadMs, glb, policy: policy.slice(0, 400), offsite, csp };
}

/** Samples the mouth while she speaks: shapes seen (strongest weight each) and frames per second. */
async function sampleSpeaking(page: Page, main: ReturnType<Page["locator"]>, project: string, tag: string, ms: number, until?: () => Promise<boolean>) {
  const seen = new Map<string, number>();
  const a = await stats(page);
  const t0 = Date.now();
  let shots = 0;
  while (Date.now() - t0 < ms && (!until || (await until()))) {
    const s = await stats(page);
    if (s && s.viseme !== "sil") seen.set(s.viseme, Math.max(seen.get(s.viseme) ?? 0, s.weight));
    if (s && s.weight > 0.55 && s.viseme !== "sil" && shots < 3 && Date.now() - t0 > 700 * (shots + 1)) await page.screenshot({ path: `${OUT}/${project}-${tag}-${++shots}-${s.viseme}.png` });
    await page.waitForTimeout(40);
  }
  const b = await stats(page);
  const fps = a && b ? Math.round(((b.frames - a.frames) * 1000) / (Date.now() - t0)) : 0;
  return { seen: Object.fromEntries([...seen.entries()].sort()), fps };
}

/** The still is clean: the canvas inside the window, nothing drawn over her, and no text on a fallback font. */
async function checkStill(page: Page) {
  return page.evaluate(async () => {
    const c = document.querySelector("canvas")!.getBoundingClientRect();
    const inside = c.left >= -1 && c.top >= -1 && c.right <= innerWidth + 1 && c.bottom <= innerHeight + 1;
    const over = [...document.querySelectorAll("body *")].filter((e) => {
      if (e.tagName === "CANVAS" || e.contains(document.querySelector("canvas")) || getComputedStyle(e).visibility === "hidden") return false;
      const r = e.getBoundingClientRect();
      return r.width > 2 && r.height > 2 && r.left < c.right && r.right > c.left && r.top < c.bottom && r.bottom > c.top && Number(getComputedStyle(e).zIndex) > 0;
    }).map((e) => e.tagName + "." + e.className);
    await document.fonts.ready;
    const texts = [...document.querySelectorAll("body *")].filter((e) => [...e.childNodes].some((n) => n.nodeType === 3 && n.textContent!.trim()));
    const families = [...new Set(texts.map((e) => getComputedStyle(e).fontFamily))];
    const fallback = families.filter((f) => !document.fonts.check(`16px ${f}`));
    return { inside, over, families, fallback, texts: texts.length };
  });
}

test("Rain: the Turkish line's text timeline, the whole tour", async ({ page }, info) => {
  const project = info.project.name;
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message.slice(0, 200)));
  const t0 = Date.now();
  const { main, loadMs, glb, policy, offsite, csp } = await open(page, "");
  await page.mouse.click(5, 5);
  await expect(main).toHaveAttribute("data-tour", "idle");
  await page.waitForTimeout(900);
  await page.screenshot({ path: `${OUT}/${project}-1-idle.png` });
  const still = await checkStill(page);
  const a = await stats(page);
  await page.waitForTimeout(2000);
  const b = await stats(page);
  const fpsIdle = a && b ? Math.round(((b.frames - a.frames) * 1000) / 2000) : 0;
  await expect(main).toHaveAttribute("data-tour", "speaking", { timeout: 30_000 });
  writeFileSync(`${OUT}/${project}-tr-offset.txt`, String((Date.now() - t0) / 1000));
  writeFileSync(`${OUT}/${project}-tr-video-dir.txt`, info.outputDir);
  const tr = await sampleSpeaking(page, main, project, "2-tr", 30_000, async () => (await main.getAttribute("data-tour")) === "speaking");
  await expect(main).toHaveAttribute("data-tour", "done", { timeout: 90_000 });
  await page.screenshot({ path: `${OUT}/${project}-3-after.png` });
  const s = (await stats(page))!;
  const m = { project, viewport: page.viewportSize(), loadMs, glb, gpu: s.gpu, software: s.software, asset: s.asset, assetError: s.assetError, textures: s.textures, triangles: s.triangles, drawCalls: s.drawCalls, fpsIdle, fpsSpeaking: tr.fps, visemesTR: tr.seen, still, errors, policy, offsite: [...new Set(offsite)], cspViolations: csp };
  writeFileSync(`${OUT}/${project}-tr.json`, JSON.stringify(m, null, 2));
  console.log(JSON.stringify(m));
  expect(s.asset, s.assetError).toBe("glb");
  expect(s.textures).toMatch(/\d+x\d+/);
  expect(Object.keys(tr.seen).length).toBeGreaterThanOrEqual(s.software ? 2 : 5);
  expect(still.inside).toBe(true);
  expect(still.over).toEqual([]);
  expect(still.fallback).toEqual([]);
  expect(errors).toEqual([]);
  // Under the app's own Content Security Policy, and offline: nothing from another host.
  expect(policy).not.toBe("");
  // Nothing the figure needs is refused (scripts, WebAssembly, fetches, images). Inline <style> refusals are the
  // app's own, page-wide: counted against the home page for the report.
  expect(csp.filter((t) => !/apply a stylesheet/.test(t))).toEqual([]);
  expect([...new Set(offsite)]).toEqual([]);
});

test("baseline: the app's own CSP messages on its home page (for comparison)", async ({ page }) => {
  const msgs: string[] = [];
  page.on("console", (m) => /Content Security Policy|Refused to/i.test(m.text()) && msgs.push(m.text().slice(0, 200)));
  await page.goto("/");
  await page.waitForTimeout(2500);
  writeFileSync(`${OUT}/${test.info().project.name}-csp-baseline.json`, JSON.stringify(msgs, null, 2));
});

test("Rain: one Russian line", async ({ page }, info) => {
  const project = info.project.name;
  const { main } = await open(page, "&line=ru&state=speaking");
  await page.mouse.click(5, 5);
  await page.waitForTimeout(500);
  const ru = await sampleSpeaking(page, main, project, "4-ru", 9_000);
  writeFileSync(`${OUT}/${project}-ru.json`, JSON.stringify(ru, null, 2));
  console.log(project, "ru", JSON.stringify(ru));
  expect(Object.keys(ru.seen).length).toBeGreaterThanOrEqual(2);
});

test("Rain: lips from the voice's live sound", async ({ page }, info) => {
  const project = info.project.name;
  const { main } = await open(page, "&lips=live&state=speaking");
  await page.mouse.click(5, 5);
  await page.waitForTimeout(500);
  const live = await sampleSpeaking(page, main, project, "5-live", 9_000);
  writeFileSync(`${OUT}/${project}-live.json`, JSON.stringify(live, null, 2));
  console.log(project, "live", JSON.stringify(live));
  // Headless WebKit may give the analyser silence (no audio device): reported, not failed.
  if (Object.keys(live.seen).length === 0) info.annotations.push({ type: "note", description: "the analyser heard nothing in this browser" });
});

test("Rain: the tour at 12 frames a second (a slow kiosk)", async ({ page }, info) => {
  const project = info.project.name;
  const t0 = Date.now();
  const { main } = await open(page, "&fps=12");
  await page.mouse.click(5, 5);
  await expect(main).toHaveAttribute("data-tour", "speaking", { timeout: 30_000 });
  writeFileSync(`${OUT}/${project}-fps12-offset.txt`, String((Date.now() - t0) / 1000));
  writeFileSync(`${OUT}/${project}-fps12-video-dir.txt`, info.outputDir);
  const r = await sampleSpeaking(page, main, project, "6-fps12", 30_000, async () => (await main.getAttribute("data-tour")) === "speaking");
  writeFileSync(`${OUT}/${project}-fps12.json`, JSON.stringify(r, null, 2));
  console.log(project, "fps12", JSON.stringify(r));
  expect(r.fps).toBeLessThanOrEqual(13);
  expect(Object.keys(r.seen).length).toBeGreaterThanOrEqual(2);
});
