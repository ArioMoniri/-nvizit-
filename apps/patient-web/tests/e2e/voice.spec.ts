import { expect, test } from "@playwright/test";
import { FixtureApi, narrativeText } from "./fixtureApi";
import { expectNoAxeViolations, shot } from "./helpers";

test.use({
  launchOptions: { args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"] },
  permissions: ["microphone"],
});

test("voice narrative: live transcript over the STT socket, then editable text", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "narrative", mode: "voice", research: true });
  await api.install(page);
  await page.addInitScript(() => {
    window.sessionStorage.setItem("onvizit.consents", JSON.stringify(["health_data_processing", "voice_recording"]));
  });
  const runId = "0193a1b2-0004-7000-8000-000000000001";
  let frames = 0;
  await page.routeWebSocket(/\/api\/v1\/sessions\/[^/]+\/stt$/, (ws) => {
    const words = narrativeText.split(" ");
    ws.onMessage(() => {
      frames += 1;
      // Each audio frame "recognises" a few more words; the first sentence is finalised mid-way.
      const n = Math.min(words.length, frames * 3);
      if (n === 12) ws.send(JSON.stringify({ type: "final", text: words.slice(0, 12).join(" "), words: [], stt_run_id: runId }));
      else if (n > 12) ws.send(JSON.stringify({ type: "partial", text: words.slice(12, n).join(" "), words: [], stt_run_id: runId }));
      else ws.send(JSON.stringify({ type: "partial", text: words.slice(0, n).join(" "), words: [], stt_run_id: runId }));
    });
  });

  await page.goto("/");
  await expect(page.getByRole("radiogroup", { name: "Yanıt şekli" })).toBeVisible();
  await expect(page.getByRole("radio", { name: "Sesli" })).toHaveAttribute("aria-checked", "true");
  await page.getByRole("button", { name: "Konuşmaya başla" }).click();
  await expect(page.getByRole("button", { name: "Bitirdim" })).toBeVisible();
  await expect(page.getByRole("region", { name: "Söyledikleriniz" })).toContainText("göğsümde", { timeout: 15_000 });
  await expect(page.getByRole("complementary", { name: "Önvizit asistanı" })).toHaveAttribute("data-state", "listening");
  await expectNoAxeViolations(page, "P4 Anlatın (sesli)");
  await shot(page, "p4-narrative");
  await expect.poll(() => frames, { timeout: 15_000 }).toBeGreaterThan(8);
  await page.getByRole("button", { name: "Bitirdim" }).click();
  const box = page.getByLabel("Söyledikleriniz");
  await expect(box).toHaveValue(/İki gündür göğsümde/);
  await page.getByRole("button", { name: "Gönder" }).click();
  await expect.poll(() => api.posts("/narrative").length).toBe(1);
  const posted = api.posts("/narrative")[0] as { source: string; stt_run_id: string; text: string };
  expect(posted.source).toBe("voice");
  expect(posted.stt_run_id).toBe(runId);
  expect(posted.text.startsWith("İki gündür göğsümde")).toBe(true);
  // With research on and voice_recording consent, the spoken narrative's audio is uploaded as an intake recording.
  await expect.poll(() => api.calls.filter((c) => c.method === "POST" && c.path.endsWith("/recordings/intake")).length).toBe(1);
});
