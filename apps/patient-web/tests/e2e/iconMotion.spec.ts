import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { expect, test } from "@playwright/test";
import { MOTIONS } from "../../src/stage/iconMotion";
import { tr } from "../../src/i18n/tr";
import { FixtureApi } from "./fixtureApi";

/**
 * Tap movements (`stage.icon_animations` on), on the portrait kiosk: a movement runs on the compositor (no
 * layout per frame), it plays only while the setting is on, and the answer follows it. Headless Chrome
 * rasters the whole stage in software (a few fps here, with or without a movement), so the frame rate is
 * checked on its own: every movement on the bundled renders at kiosk size holds 60 fps. With
 * ICON_MOTION_TRACE=/path a Chrome performance trace of the tap on the stage is written there.
 */
const TRACE = process.env.ICON_MOTION_TRACE;
const base = { kind: "multi_choice", tier: "T1", allow_skip: false, allow_unknown: false, unit: null, group_id: null, clip_url: null, help_tr: null };
// the signed `alcohol_use` options (common.yaml); many-choice here only so the tiles stay after each tap
const options = [
  ["ara_sira", "Ara sıra"],
  ["haftada_birkac", "Haftada birkaç kez"],
  ["her_gun", "Her gün ya da hemen her gün"],
].map(([code, text_tr]) => ({ code, text_tr }));
const question = { ...base, item_id: "alcohol_use", label_tr: "Alkol kullanımı", text_tr: "Alkol kullanıyor musunuz?", options };

for (const on of [true, false]) {
  test(`tap movements ${on ? "on: compositor only, the answer follows" : "off: nothing moves"}, portrait kiosk`, async ({ browser }) => {
    test.setTimeout(120_000);
    const api = new FixtureApi({ resumeAt: "question_1", language: "tr", firstQuestion: question, presentation: { stage: { icon_animations: on } } });
    const ctx = await browser.newContext({ viewport: { width: 1080, height: 1920 }, hasTouch: true, locale: "tr-TR", serviceWorkers: "block" });
    const page = await ctx.newPage();
    await api.install(page);
    await page.addInitScript(() => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(["health_data_processing", "ai_processing_cross_border"])));
    await page.goto("/");
    await page.getByRole("button", { name: tr.stage.ready }).click({ timeout: 60_000 });
    // a whole-picture movement (Web Animations API); the layered prototype of Ara sıra (itemMotion.tsx) redraws
    // SVG parts each frame and is measured on its own
    const tile = page.getByRole("button", { name: "Haftada birkaç kez" });
    await expect(tile).toBeVisible({ timeout: 60_000 });
    await page.waitForTimeout(1500);
    const cdp = await ctx.newCDPSession(page);
    await cdp.send("Performance.enable");
    const metric = async () => Object.fromEntries(((await cdp.send("Performance.getMetrics")).metrics as { name: string; value: number }[]).map((m) => [m.name, m.value]));
    if (TRACE && on) await browser.startTracing(page, { path: `${TRACE}/icon-motion-trace.json`, screenshots: false });
    // frame times from requestAnimationFrame: the idle page first, then over the movement
    const rate = (ms: number) =>
      page.evaluate(
        (ms) =>
          new Promise<number[]>((done) => {
            const frames: number[] = [];
            const tick = (t: number) => {
              frames.push(t);
              if (t - frames[0]! < ms) requestAnimationFrame(tick);
              else done(frames.slice(1).map((x, n) => x - frames[n]!));
            };
            requestAnimationFrame(tick);
          }),
        ms,
      );
    const fpsOf = (gaps: number[]) => 1000 / (gaps.reduce((a, b) => a + b, 0) / Math.max(1, gaps.length));
    const idle = fpsOf(await rate(400));
    // which movements the pictures play (data-anim is set while one runs)
    await page.evaluate(() => {
      const w = window as unknown as { __anims: string[] };
      w.__anims = [];
      new MutationObserver((ms) => ms.forEach((m) => (m.target as HTMLElement).dataset.anim && w.__anims.push((m.target as HTMLElement).dataset.anim!))).observe(document.body, { subtree: true, attributeFilter: ["data-anim"] });
    });
    const before = await metric();
    const during = rate(380);
    await tile.click();
    const gaps = await during;
    await page.waitForTimeout(150);
    expect(await page.evaluate(() => (window as unknown as { __anims: string[] }).__anims)).toEqual(on ? ["clink"] : []);
    const after = await metric();
    if (TRACE && on) await browser.stopTracing();
    await expect(tile).toHaveAttribute("aria-pressed", "true");
    await expect(tile.locator("img[data-anim]")).toHaveCount(0);
    const fps = fpsOf(gaps);
    test.info().annotations.push({ type: "fps", description: `idle ${idle.toFixed(1)} fps, during ${fps.toFixed(1)} fps, worst frame ${Math.max(...gaps).toFixed(1)} ms, layouts ${after.LayoutCount! - before.LayoutCount!}, style recalcs ${after.RecalcStyleCount! - before.RecalcStyleCount!}` });
    console.log(`[icon motion ${on ? "on" : "off"}] ${test.info().annotations.at(-1)!.description}`);
    // a movement is transform-only on the compositor: at most the tap's own state change lays out (the ring
    // and the check), never once per frame
    expect(after.LayoutCount! - before.LayoutCount!).toBeLessThanOrEqual(4);
    await ctx.close();
  });
}

test("on its own, every movement holds 60 fps at kiosk size (transform only, on the compositor)", async ({ page }) => {
  test.setTimeout(120_000);
  await page.setViewportSize({ width: 1080, height: 1920 });
  const src = (n: string) => `data:image/webp;base64,${readFileSync(fileURLToPath(new URL(`../../public/stage/icons/${n}.webp`, import.meta.url))).toString("base64")}`;
  const names = ["tablets", "capsules", "sick-bag", "toilet-roll", "toilet-roll-lock", "gloves", "glass-1", "glass-3"];
  await page.setContent(
    `<div style="display:grid;grid-template-columns:1fr 1fr;gap:20px;padding:40px;width:1000px">${names
      .map((n, i) => `<div style="background:#f2f1ee;border-radius:24px;height:220px;display:grid;place-items:center"><img id="i${i}" src="${src(n)}" style="width:165px;height:165px;will-change:transform"></div>`)
      .join("")}</div>`,
  );
  const motions = Object.fromEntries(Object.entries(MOTIONS).map(([k, m]) => [k, { ms: m.ms, origin: m.origin, frames: m.frames(1) }]));
  const result = await page.evaluate(async (motions) => {
    const out: Record<string, { fps: number; worst: number }> = {};
    for (const [name, m] of Object.entries(motions)) {
      const el = document.getElementById("i6")!;
      el.style.transformOrigin = m.origin;
      const a = el.animate(m.frames, { duration: m.ms, iterations: 3 });
      const frames: number[] = [];
      await new Promise<void>((done) => {
        const tick = (t: number) => {
          frames.push(t);
          if (a.playState === "running") requestAnimationFrame(tick);
          else done();
        };
        requestAnimationFrame(tick);
      });
      const gaps = frames.slice(2).map((t, n) => t - frames[n + 1]!);
      out[name] = { fps: 1000 / (gaps.reduce((x, y) => x + y, 0) / gaps.length), worst: Math.max(...gaps) };
    }
    return out;
  }, motions);
  console.log(`[icon motion alone] ${Object.entries(result).map(([k, r]) => `${k} ${r.fps.toFixed(0)}`).join(", ")}`);
  for (const [name, r] of Object.entries(result)) expect(r.fps, name).toBeGreaterThanOrEqual(55);
});
