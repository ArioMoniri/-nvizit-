import { existsSync, mkdirSync, readFileSync } from "node:fs";
import { expect, test } from "@playwright/test";
import { FixtureApi, STAGE_PRESENTATION } from "../e2e/fixtureApi";

/**
 * The booth itself with `presentation.mascot.renderer: "3d"`: the 3D figure in her stage slot, with the stage,
 * the Dynamic Island and the keys as they are; she says her opening lines with lip sync. The voice is the demo's
 * synthesised line (any clip works: the mouth reads the line's text on the clip's clock).
 */
const OUT = "test-results/avatar3d";
mkdirSync(OUT, { recursive: true });
const WAV = "public/stage/avatar3d/demo-line.wav";
const CONSENTS = ["health_data_processing", "ai_processing_cross_border"];

test("booth stage: the 3D Viva in her slot, speaking her opening", async ({ page }, info) => {
  test.setTimeout(180_000);
  const api = new FixtureApi({
    resumeAt: "question_1",
    presentation: { ...STAGE_PRESENTATION, mascot: { enabled: true, clips_enabled: true, renderer: "3d" } },
    clips: true,
  });
  await api.install(page);
  const voice = existsSync(WAV) ? readFileSync(WAV) : null;
  await page.route("**/api/v1/clips/*", (r) => (voice ? r.fulfill({ status: 200, contentType: "audio/wav", body: voice }) : r.fallback()));
  await page.addInitScript((c) => {
    window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c));
    window.sessionStorage.setItem("onvizit.avatar3d.force", "1");
  }, CONSENTS);
  await page.goto("/");
  await expect(page.locator(".stg")).toBeVisible({ timeout: 60_000 });
  const fig = page.locator(".stg .sg-viva[data-avatar3d]");
  await expect(fig).toHaveAttribute("data-avatar3d", "ready", { timeout: 60_000 });
  // Speaking: the mouth moves while her voice sounds.
  await expect.poll(async () => (await page.evaluate(() => window.__avatar3d?.()))?.state, { timeout: 90_000 }).toBe("speaking");
  const shapes = new Set<string>();
  const t0 = Date.now();
  let shot = false;
  while (Date.now() - t0 < 8000) {
    const s = await page.evaluate(() => window.__avatar3d?.());
    if (s && s.viseme !== "sil") shapes.add(s.viseme);
    if (s && s.weight > 0.6 && !shot && shapes.size >= 2) {
      await page.screenshot({ path: `${OUT}/${info.project.name}-booth-speaking.png` });
      shot = true;
    }
    await page.waitForTimeout(50);
  }
  if (!shot) await page.screenshot({ path: `${OUT}/${info.project.name}-booth-speaking.png` });
  expect(shapes.size).toBeGreaterThanOrEqual(3);
  // The rest of the stage is untouched: no video host on top of her, one figure in the slot.
  await expect(page.locator(".stg .sg-viva")).toHaveCount(1);
});
