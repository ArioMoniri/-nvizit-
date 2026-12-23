import { expect, test } from "@playwright/test";
import { expectNoAxeViolations } from "./helpers";
import { dock, open, relay, verdict, voiceWav } from "./hearingKit";

/**
 * Hearing (stage view, `hearing.prompts` at its signed default, on), a low voice: Chromium's fake microphone plays a speech-like
 * voice far under a normal level; the fixture STT socket answers with a transcript and the hearing
 * service's verdict (far). The listening bar says "Biraz yaklaşın", Viva says her line over the open
 * question, and the poorly heard words are dropped unsent.
 */
test.use({
  launchOptions: { args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", `--use-file-for-fake-audio-capture=${voiceWav("low", 0.004)}`] },
  permissions: ["microphone"],
});

const SIZES = [
  { name: "360x640", width: 360, height: 640 },
  { name: "768x1024", width: 768, height: 1024 },
  { name: "1280x800", width: 1280, height: 800 },
] as const;

for (const size of SIZES) {
  test.describe(size.name, () => {
    test.use({ viewport: { width: size.width, height: size.height } });
    test(`the hint, her line over the open question, and the poorly heard words dropped unsent, ${size.name}`, async ({ page }) => {
      const control = await relay(page, "hıı", verdict("poor", "far", "quiet", -48, 9));
      const api = await open(page);
      // The booth asks the relay for its verdict on each utterance.
      await expect.poll(() => control).toContain(JSON.stringify({ type: "hearing", on: true }));
      // A yes/no question: no listening bar in the dock, so the hint stands in the tile over her and the dot on the mic.
      await expect(page.locator(".sg-heard:not(.is-gone)")).toContainText("Biraz yaklaşın", { timeout: 30_000 });
      await expect(page.locator(".sg-mic .sg-qmark")).toHaveAttribute("data-q", "poor");
      await expect(page.locator(".sg-mic .sg-qmark")).toHaveAttribute("aria-label", "Ses kalitesi düşük");
      // Viva says so, spoken and as text, while the question stays on screen.
      await expect(page.locator(".sg-aside")).toHaveText("Sizi tam duyamadım, biraz daha yakından konuşur musunuz?");
      await expect(page.locator(".sg-line")).toContainText("Ağrı kolunuza");
      await expect.poll(() => api.posts("/tts").map((b) => (b as { text_tr?: string }).text_tr)).toContain("Sizi tam duyamadım, biraz daha yakından konuşur musunuz?");
      // Counted for the panel's İzleme by its kind alone (issue 396): no audio, no words.
      await expect.poll(() => api.posts("/hearing")).toEqual([{ kind: "far" }]);
      // What was heard so poorly is not sent, nor held in the field as the answer.
      await page.waitForTimeout(3000);
      expect(api.posts("/answers")).toEqual([]);
      await expect(dock(page).getByRole("textbox", { name: "Yanıtınız" })).toHaveCount(0);
      await expectNoAxeViolations(page, `stage hearing: low voice (${size.name})`);
    });
  });
}

// Her aside is said over the open question with the microphone open: the speech service may hear it back. Those
// words are hers, never the patient's answer: nothing is sent and nothing stands in the field (T3-VERIFY D2).
// The patient's own words after it still are the answer.
test("her aside heard back through the microphone is never taken as the answer; the patient's words still are", async ({ page }) => {
  const line = "Sizi tam duyamadım, biraz daha yakından konuşur musunuz?";
  const stt = await relay(page, "hıı", verdict("poor", "far", "quiet", -48, 9));
  const api = await open(page);
  await expect(page.locator(".sg-aside")).toHaveText(line, { timeout: 30_000 });
  // Her words come back from the speaker through the recogniser as she says them (as the T3 harness does).
  stt.final(line);
  // Long enough for any answer to be taken (the usual pause is 1.8 s).
  await page.waitForTimeout(6000);
  expect(api.posts("/answers")).toEqual([]);
  await expect(dock(page).getByRole("textbox", { name: "Yanıtınız" })).toHaveCount(0);
  // Her words are in her aside only, never shown as what the patient said.
  await expect(page.locator(".sg-heard:not(.is-gone)", { hasText: "yakından konuşur" })).toHaveCount(0);
  // The patient answers: those words are theirs, alone (confirm_heard: in the field to check).
  stt.final("evet");
  await expect(dock(page).getByRole("textbox", { name: "Yanıtınız" })).toHaveValue("evet", { timeout: 30_000 });
});
