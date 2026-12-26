import { mkdirSync, writeFileSync } from "node:fs";
import { expect, test, type Page } from "@playwright/test";

/**
 * 2.5D Viva demo (`/demo/avatar3d?renderer=2.5d`): her own picture in layers idles, blinks, listens and says one of
 * her Turkish lines with lip sync. Screenshots, the scene's numbers, and (on macOS WebKit at kiosk size) a full-size
 * video of the run, under which the report lays her voice from the moment the line starts.
 */
const OUT = "test-results/avatar3d";
mkdirSync(OUT, { recursive: true });

type Stats = { fps: number; frames: number; triangles: number; drawCalls: number; gpu: string; software: boolean; viseme: string; weight: number; pixelRatio: number; asset: string; textures: string; state: string };
const stats = (page: Page) => page.evaluate(() => window.__avatar3d?.() ?? null) as Promise<Stats | null>;

test.describe("2.5D", () => {
  test.use({ video: { mode: "on", size: { width: 1080, height: 1920 } } });

  test("2.5D: idle, blinking, listening, speaking a Turkish line with lip sync", async ({ page }, info) => {
    const project = info.project.name;
    test.skip(!project.endsWith("kiosk"), "kiosk size only");
    const recording = project === "webkit-kiosk" && process.platform === "darwin";
    const consoleLines: string[] = [];
    page.on("console", (m) => (m.type() === "error" || m.type() === "warning") && consoleLines.length < 20 && consoleLines.push(`${m.type()}: ${m.text().slice(0, 240)}`));
    page.on("pageerror", (e) => consoleLines.length < 20 && consoleLines.push(`pageerror: ${e.message.slice(0, 240)}`));
    const t0 = Date.now();
    await page.goto("/demo/avatar3d?force=1&renderer=2.5d");
    const main = page.locator("main[data-demo=avatar3d]");
    await expect(main).not.toHaveAttribute("data-status", "loading", { timeout: 60_000 });
    expect(await main.getAttribute("data-status"), `2.5D did not start: ${await main.getAttribute("data-why")}`).toBe("ready");
    // A touch, as at the booth: the voice may then play with sound.
    await page.mouse.click(5, 5);
    await expect(main).toHaveAttribute("data-tour", "idle");
    await page.waitForTimeout(700);
    await page.screenshot({ path: `${OUT}/25-${project}-1-idle.png` });
    const a = await stats(page);
    await page.waitForTimeout(2000);
    const b = await stats(page);
    const idleFps = a && b ? Math.round(((b.frames - a.frames) * 1000) / 2000) : 0;

    await expect(main).toHaveAttribute("data-tour", /listening|speaking|gestures|done/, { timeout: 15_000 });
    if ((await main.getAttribute("data-tour")) === "listening") {
      await page.waitForTimeout(900);
      await page.screenshot({ path: `${OUT}/25-${project}-2-listening.png` });
    }
    await expect(main).toHaveAttribute("data-tour", /speaking|gestures|done/, { timeout: 15_000 });
    if (recording) {
      writeFileSync(`${OUT}/demo25-line-offset.txt`, String((Date.now() - t0) / 1000));
      writeFileSync(`${OUT}/demo25-line-video-dir.txt`, info.outputDir);
    }
    const seen = new Map<string, number>();
    const s0 = Date.now();
    let shots = 0;
    const f0 = await stats(page);
    while (Date.now() - s0 < 30_000 && (await main.getAttribute("data-tour")) === "speaking") {
      const s = await stats(page);
      if (s && s.viseme !== "sil") seen.set(s.viseme, Math.max(seen.get(s.viseme) ?? 0, s.weight));
      if (s && s.weight > 0.6 && ["aa", "O", "E", "U", "PP", "I"].includes(s.viseme) && shots < 6 && Date.now() - s0 > 400 * (shots + 1)) await page.screenshot({ path: `${OUT}/25-${project}-3-speaking-${++shots}-${s.viseme}.png` });
      await page.waitForTimeout(30);
    }
    const f1 = await stats(page);
    const speakMs = Date.now() - s0;
    await expect(main).toHaveAttribute("data-tour", /gestures|done/, { timeout: 30_000 });
    await page.waitForTimeout(1500);
    const s = (await stats(page))!;
    const metrics = {
      project: `2.5d ${project}`,
      viewport: page.viewportSize(),
      gpu: s.gpu,
      software: s.software,
      asset: s.asset,
      textures: s.textures,
      console: consoleLines,
      triangles: s.triangles,
      drawCalls: s.drawCalls,
      pixelRatio: s.pixelRatio,
      fpsIdle: idleFps,
      fpsSpeaking: f0 && f1 ? Math.round(((f1.frames - f0.frames) * 1000) / speakMs) : 0,
      visemesSeen: Object.fromEntries([...seen.entries()].sort()),
    };
    writeFileSync(`${OUT}/25-${project}.json`, JSON.stringify(metrics, null, 2));
    console.log(JSON.stringify(metrics));
    expect(s.asset).toBe("2.5d");
    expect(s.textures).toMatch(/head:\d+x\d+ body:\d+x\d+/);
    expect(seen.size).toBeGreaterThanOrEqual(s.software ? 2 : 5);
    expect(s.viseme).toBe("sil");
    // Let the run video carry on through her gestures and emotions.
    await expect(main).toHaveAttribute("data-tour", "done", { timeout: 60_000 });
  });
});
