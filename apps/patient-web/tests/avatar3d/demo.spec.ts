import { mkdirSync, writeFileSync } from "node:fs";
import { expect, test, type Page } from "@playwright/test";

/**
 * 3D Viva demo page: she idles, listens, and says one of her Turkish lines with lip sync; screenshots of each
 * state, the scene's numbers (fps, triangles, draw calls, GPU) written for the report, and the fallbacks to her
 * video host (reduced motion; a software renderer when not forced).
 */
const OUT = "test-results/avatar3d";
mkdirSync(OUT, { recursive: true });

type Stats = { fps: number; frames: number; triangles: number; drawCalls: number; gpu: string; software: boolean; viseme: string; weight: number; pixelRatio: number; asset: string; assetError: string; textures: string; state: string; emotion: string; gesture: string; clips: string[] };
const stats = (page: Page) => page.evaluate(() => window.__avatar3d?.() ?? null) as Promise<Stats | null>;
const shot = (page: Page, project: string, name: string) => page.screenshot({ path: `${OUT}/${project}-${name}.png` });

/** Frames per second over `ms`, from the scene's own frame count. */
async function fpsOver(page: Page, ms: number): Promise<number> {
  const a = await stats(page);
  const t0 = Date.now();
  await page.waitForTimeout(ms);
  const b = await stats(page);
  return a && b ? Math.round(((b.frames - a.frames) * 1000) / (Date.now() - t0)) : 0;
}

test("idle, listening, speaking a Turkish line with lip sync, then gestures and emotions", async ({ page }, info) => {
  const project = info.project.name;
  const consoleLines: string[] = [];
  page.on("console", (m) => (m.type() === "error" || m.type() === "warning") && consoleLines.length < 20 && consoleLines.push(`${m.type()}: ${m.text().slice(0, 240)}`));
  page.on("pageerror", (e) => consoleLines.length < 20 && consoleLines.push(`pageerror: ${e.message.slice(0, 240)}`));
  await page.goto("/demo/avatar3d?force=1");
  const main = page.locator("main[data-demo=avatar3d]");
  await expect(main).not.toHaveAttribute("data-status", "loading", { timeout: 60_000 });
  const status = await main.getAttribute("data-status");
  const why = await main.getAttribute("data-why");
  expect(status, `3D did not start here: ${why}`).toBe("ready");

  await expect(main).toHaveAttribute("data-tour", "idle");
  await page.waitForTimeout(800);
  await shot(page, project, "1-idle");
  const idleFps = await fpsOver(page, 1800);

  // On a slow software renderer the tour may be past listening by the time the page answers: shot if still there.
  await expect(main).toHaveAttribute("data-tour", /listening|speaking|done/, { timeout: 12_000 });
  if ((await main.getAttribute("data-tour")) === "listening") {
    await page.waitForTimeout(1000);
    await shot(page, project, "2-listening");
  }

  await expect(main).toHaveAttribute("data-tour", /speaking|done/, { timeout: 12_000 });
  // The mouth, sampled through the line: shapes change with the sounds.
  const seen = new Map<string, number>();
  const t0 = Date.now();
  let shots = 0;
  let speakFrames = { a: 0, b: 0, t: 0 };
  const first = await stats(page);
  while (Date.now() - t0 < 30_000 && (await main.getAttribute("data-tour")) === "speaking") {
    const s = await stats(page);
    if (s && s.viseme !== "sil") seen.set(s.viseme, Math.max(seen.get(s.viseme) ?? 0, s.weight));
    if (s && s.weight > 0.6 && s.viseme !== "sil" && shots < 3 && Date.now() - t0 > 600 * (shots + 1)) await shot(page, project, `3-speaking-${++shots}-${s.viseme}`);
    await page.waitForTimeout(40);
  }
  const last = await stats(page);
  if (first && last) speakFrames = { a: first.frames, b: last.frames, t: Date.now() - t0 };
  // Gestures and emotions after the line: a shot of each, once it is under way.
  await expect(main).toHaveAttribute("data-tour", /gestures|done/, { timeout: 20_000 });
  const steps: string[] = [];
  const gestured = new Set<string>();
  const tg = Date.now();
  while (Date.now() - tg < 45_000 && (await main.getAttribute("data-tour")) === "gestures") {
    const st = await main.getAttribute("data-step");
    if (st && !steps.includes(st)) {
      steps.push(st);
      await page.waitForTimeout(st === "walk" ? 1600 : st.startsWith("point") ? 1100 : 600);
      const g = await stats(page);
      if (g?.gesture) gestured.add(g.gesture);
      await shot(page, project, `5-${String(steps.length).padStart(2, "0")}-${st}`);
    }
    await page.waitForTimeout(80);
  }
  await expect(main).toHaveAttribute("data-tour", "done", { timeout: 30_000 });
  await page.waitForTimeout(600);
  await shot(page, project, "4-idle-after");

  const s = (await stats(page))!;
  const metrics = {
    project,
    viewport: page.viewportSize(),
    gpu: s.gpu,
    software: s.software,
    asset: s.asset,
    assetError: s.assetError,
    textures: s.textures,
    console: consoleLines,
    triangles: s.triangles,
    drawCalls: s.drawCalls,
    pixelRatio: s.pixelRatio,
    fpsIdle: idleFps,
    fpsSpeaking: speakFrames.t > 0 ? Math.round(((speakFrames.b - speakFrames.a) * 1000) / speakFrames.t) : 0,
    visemesSeen: Object.fromEntries([...seen.entries()].sort()),
    clips: s.clips,
    steps,
    gesturesSeen: [...gestured],
  };
  writeFileSync(`${OUT}/${project}.json`, JSON.stringify(metrics, null, 2));
  console.log(JSON.stringify(metrics));
  expect(s.triangles).toBeLessThan(64_000);
  // CI builds the figure first (build_viva.py): the demo must show it, not fall back to the stand-in.
  if (process.env.AVATAR3D_EXPECT_GLB === "1") {
    expect(s.asset, s.assetError).toBe("glb");
    // Her motion clips came with the figure, and the tour reached her gestures.
    for (const c of ["Idle", "Walk", "Wave", "Talk"]) expect(s.clips).toContain(c);
    // (On a software renderer at a few frames a second the check sees only some steps; the booth shows her video there.)
    expect(steps.length).toBeGreaterThanOrEqual(s.software ? 1 : 5);
    // Her colour texture loaded (without it she is drawn white).
    expect(s.textures).toMatch(/\d+x\d+/);
  }
  // Lip sync: at least five different mouth shapes, well formed, during the line.
  // (A software renderer at a few frames a second is sampled less often: fewer shapes are caught there.)
  expect(seen.size).toBeGreaterThanOrEqual(s.software ? 2 : 5);
  expect(Math.max(...seen.values())).toBeGreaterThan(0.6);
  // Closed again after the line.
  expect(s.viseme).toBe("sil");
});

test("reduced motion: her video host, never the 3D figure", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/demo/avatar3d?force=1");
  const main = page.locator("main[data-demo=avatar3d]");
  await expect(main).toHaveAttribute("data-status", "fallback");
  await expect(main).toHaveAttribute("data-why", "reduced motion");
  await expect(page.locator(".sg-viva img.is-on")).toBeVisible();
  await expect(page.locator("canvas")).toHaveCount(0);
});

test("no GPU (software renderer) and not forced: her video host", async ({ page }) => {
  await page.goto("/demo/avatar3d");
  const main = page.locator("main[data-demo=avatar3d]");
  await expect(main).not.toHaveAttribute("data-status", "loading", { timeout: 60_000 });
  const st = await main.getAttribute("data-status");
  const why = await main.getAttribute("data-why");
  // CI renders WebGL in software: the booth would show her video there.
  if (st === "fallback") {
    expect(why).toMatch(/software renderer|no WebGL 2|slow/);
    await expect(page.locator(".sg-viva img.is-on")).toBeVisible();
  } else test.info().annotations.push({ type: "note", description: "a hardware GPU here: 3D ran without forcing" });
});

test("recording of the demo line: the figure and her voice in one file", async ({ page }, info) => {
  // Recorded where there is a GPU (macOS WebKit). Headless WebKit's media encoder may give an empty file: then the
  // report puts the voice under Playwright's own video of this run, at the moment the line started (written here).
  test.skip(info.project.name !== "webkit-laptop" || process.platform !== "darwin", "recorded on macOS WebKit only");
  const t0 = Date.now();
  await page.goto("/demo/avatar3d?force=1&record=1");
  const main = page.locator("main[data-demo=avatar3d]");
  await expect(main).toHaveAttribute("data-status", "ready", { timeout: 60_000 });
  // A touch before the line, as at the booth: the browser then lets the voice play with sound.
  await page.mouse.click(5, 5);
  await expect(main).toHaveAttribute("data-tour", "speaking", { timeout: 60_000 });
  writeFileSync(`${OUT}/demo-line-offset.txt`, String((Date.now() - t0) / 1000));
  writeFileSync(`${OUT}/demo-line-video-dir.txt`, info.outputDir);
  await expect(main).toHaveAttribute("data-tour", "done", { timeout: 60_000 });
  const got = await page.evaluate(() => window.__avatarRecording ?? Promise.resolve("error:no recorder"));
  const [mime, b64 = ""] = got.startsWith("error:") ? ["", ""] : got.split("|");
  if (b64.length > 10_000) writeFileSync(`${OUT}/demo-line.${mime?.includes("mp4") ? "mp4" : "webm"}`, Buffer.from(b64, "base64"));
  else info.annotations.push({ type: "note", description: `in-page recording empty (${got.slice(0, 60)}): the report muxes the run video instead` });
});
