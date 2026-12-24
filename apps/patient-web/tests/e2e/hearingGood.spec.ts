import { expect, test } from "@playwright/test";
import { expectNoAxeViolations } from "./helpers";
import { dock, open, relay, verdict, voiceWav } from "./hearingKit";

/** Hearing (stage view, `hearing.prompts` at its signed default, on), a good voice: no hint, no line, the words wait in the field as usual. */
test.use({
  launchOptions: { args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", `--use-file-for-fake-audio-capture=${voiceWav("good", 0.3)}`] },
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
    test(`no hint and no line; the words wait in the field as usual, ${size.name}`, async ({ page }) => {
      await relay(page, "hayır", verdict("good", "good", "ok", -22, 30));
      await open(page);
      const field = dock(page).getByRole("textbox", { name: "Yanıtınız" });
      await expect(field).toHaveValue("hayır", { timeout: 30_000 });
      await expect(page.locator(".sg-aside")).toHaveCount(0);
      await expect(page.getByText(/Biraz (yaklaşın|uzaklaşın)/)).toHaveCount(0);
      // The keyboard is open with the words, so the microphone (and its dot) is closed; never a poor dot.
      await expect(page.locator('.sg-qmark[data-q="poor"]')).toHaveCount(0);
      await expectNoAxeViolations(page, `stage hearing: good voice (${size.name})`);
    });
  });
}
