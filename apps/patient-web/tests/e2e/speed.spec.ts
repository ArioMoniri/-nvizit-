import { expect, test, type Page } from "@playwright/test";
import { FixtureApi } from "./fixtureApi";
import { expectNoAxeViolations, shot } from "./helpers";

/**
 * RB-31: the booth speaks at 1.2x by default; "Daha yavaş" / "Daha hızlı" in the composer's helpers change
 * the pace of what is playing (pitch kept, no restart) and the pick lasts for the session.
 */

/** A player that "speaks" until stopped and remembers the element, so its live rate can be read. */
async function endlessPlayer(page: Page) {
  await page.addInitScript(() => {
    const w = window as unknown as { __voice: { plays: number; el: HTMLMediaElement | null } };
    w.__voice = { plays: 0, el: null };
    HTMLMediaElement.prototype.play = function play(this: HTMLMediaElement) {
      w.__voice.plays += 1;
      w.__voice.el = this;
      return Promise.resolve();
    };
  });
}
const voice = (page: Page) =>
  page.evaluate(() => {
    const v = (window as unknown as { __voice: { plays: number; el: (HTMLMediaElement & { webkitPreservesPitch?: boolean }) | null } }).__voice;
    return { plays: v.plays, rate: v.el?.playbackRate ?? null, pitch: v.el ? (v.el.preservesPitch ?? v.el.webkitPreservesPitch) : null };
  });

test.use({
  launchOptions: { args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"] },
  permissions: ["microphone"],
});

test("speaking rate: 1.2x by default, slower and faster from the helpers, kept for the session", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "question_2", clips: true });
  await api.install(page);
  await page.addInitScript(() => {
    window.sessionStorage.setItem("onvizit.consents", JSON.stringify(["health_data_processing", "ai_processing_cross_border", "voice_recording"]));
  });
  await endlessPlayer(page);
  await page.goto("/");
  await expect(page.locator(".pw-orbdock")).toHaveAttribute("data-state", "speaking");
  await expect.poll(async () => (await voice(page)).rate).toBeCloseTo(1.2);
  expect((await voice(page)).pitch).toBe(true);

  await page.getByRole("button", { name: "Diğer seçenekler" }).click();
  const speed = page.getByRole("group", { name: "Konuşma hızı" });
  await expect(speed).toContainText("Önerilen");
  await expectNoAxeViolations(page, "Konuşma hızı");
  await shot(page, "chat-speed");

  // The question is read again; the pace changes while it plays, without another play().
  await page.getByRole("button", { name: "Tekrar dinle" }).last().click();
  await expect(page.locator(".pw-orbdock")).toHaveAttribute("data-state", "speaking");
  const before = (await voice(page)).plays;
  await speed.getByRole("button", { name: "Daha yavaş konuş" }).click();
  await expect(speed).toContainText("Sakin");
  expect((await voice(page)).rate).toBeCloseTo(1.0);
  await speed.getByRole("button", { name: "Daha hızlı konuş" }).click();
  await speed.getByRole("button", { name: "Daha hızlı konuş" }).click();
  await expect(speed).toContainText("Hızlı");
  const after = await voice(page);
  expect(after.rate).toBeCloseTo(1.4);
  expect(after.plays).toBe(before);

  // Kept for this patient's session (a reload keeps sessionStorage; the booth reset clears it).
  expect(await page.evaluate(() => window.sessionStorage.getItem("onvizit.speech_rate"))).toBe("1.4");
  await page.reload();
  await expect(page.locator(".pw-orbdock")).toHaveAttribute("data-state", "speaking");
  await expect.poll(async () => (await voice(page)).rate).toBeCloseTo(1.4);
});
