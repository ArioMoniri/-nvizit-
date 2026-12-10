import { expect, test, type Page, type WebSocketRoute } from "@playwright/test";
import { FixtureApi, narrativeText } from "./fixtureApi";
import { designShot, expectNoAxeViolations } from "./helpers";

test.use({
  launchOptions: { args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"] },
  permissions: ["microphone"],
});

const said = (page: Page, text: string | RegExp) => page.locator(".pw-bubble__text").filter({ hasText: text }).last();
const composer = (page: Page) => page.getByRole("textbox", { name: "Mesajınız" });

/**
 * The fixture STT socket: each microphone session "recognises" the next scripted utterance word by word
 * (partials), then finalises it. `hold` keeps the last words as a partial until the patient stops.
 */
async function sttScript(page: Page, runId: string) {
  const queue: { text: string; hold?: boolean }[] = [];
  const sockets: WebSocketRoute[] = [];
  await page.routeWebSocket(/\/api\/v1\/sessions\/[^/]+\/stt$/, (ws) => {
    sockets.push(ws);
    const next = queue.shift();
    const words = next?.text.split(" ") ?? [];
    let frames = 0;
    let committed = false;
    const commit = () => {
      if (committed || !next) return;
      committed = true;
      ws.send(JSON.stringify({ type: "final", text: next.text, words: [], stt_run_id: runId }));
    };
    ws.onMessage((m) => {
      // "end" commits whatever is still provisional, once.
      if (typeof m === "string") {
        if (m.includes('"end"')) commit();
        return;
      }
      frames += 1;
      if (committed) return;
      const n = Math.min(words.length, Math.ceil(frames / 2));
      if (n < words.length || next?.hold) ws.send(JSON.stringify({ type: "partial", text: words.slice(0, n).join(" "), words: [], stt_run_id: runId }));
      else commit();
    });
  });
  return { say: (text: string, hold = false) => queue.push({ text, hold }), sockets };
}

test("Turkish voice + typing session: onboarding, mixed narrative, spoken answers read back, to the summary", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "department", research: true });
  await api.install(page);
  await page.addInitScript(() => {
    window.sessionStorage.setItem("onvizit.consents", JSON.stringify(["health_data_processing", "voice_recording"]));
  });
  const stt = await sttScript(page, "0193a1b2-0004-7000-8000-000000000001");
  await page.goto("/");

  // Onboarding: who it is, how it works, speak or type; the assistant reads each bubble aloud.
  await expect(said(page, /^Merhaba, hoş geldiniz/)).toBeVisible();
  await expect(said(page, /İsterseniz konuşun, isterseniz yazın/)).toBeVisible();
  await expect(said(page, /Randevunuz Kardiyoloji/)).toBeVisible();
  await page.getByRole("button", { name: "Diğer seçenekler" }).click();
  await expect(page.getByRole("button", { name: "Sesli okuma" })).toHaveAttribute("aria-pressed", "true");
  await page.keyboard.press("Escape");
  await expect.poll(() => api.posts("/api/v1/tts").length).toBeGreaterThan(2);
  expect(api.posts("/api/v1/tts")[0]).toMatchObject({ language: "tr" });
  await expect(page.getByRole("button", { name: "Konuşarak cevap ver" })).toBeVisible();
  await expect(composer(page)).toHaveAttribute("placeholder", "Konuşun veya yazın…");
  await expectNoAxeViolations(page, "Sohbet: karşılama (sesli)");
  await designShot(page, "chat-onboarding");

  // Department, typed in the patient's own words.
  await composer(page).fill("evet buraya geldim");
  await composer(page).press("Enter");
  await expect.poll(() => api.posts("/department")[0]).toEqual({ code: "kardiyoloji" });

  // Narrative: a few typed words, then speech; the live words fill the composer, then stay editable.
  await expect(said(page, "Bugün sizi buraya ne getirdi?")).toBeVisible();
  await composer(page).fill("Merhaba.");
  stt.say(narrativeText, true);
  await page.getByRole("button", { name: "Konuşarak cevap ver" }).click();
  const live = page.locator(".pw-composer__live");
  await expect(live).toContainText("göğsümde", { timeout: 15_000 });
  await expect(live.locator(".is-partial").first()).toBeVisible();
  await expect(page.getByRole("button", { name: "Konuşmayı bitir" })).toHaveAttribute("aria-pressed", "true");
  // The recording capsule: cancel, a visible "Dinliyorum…", a timer and the live waveform.
  const capsule = page.getByRole("group", { name: "Ses kaydı" });
  await expect(capsule.getByText("Dinliyorum…")).toBeVisible();
  await expect(capsule.getByRole("timer")).toBeVisible();
  await expect(capsule.getByRole("button", { name: "Kaydı iptal et" })).toBeVisible();
  await expect(capsule.locator(".chatx-wave__bar").first()).toBeAttached();
  await expectNoAxeViolations(page, "Sohbet: canlı ses");
  await designShot(page, "chat-voice");
  await page.getByRole("button", { name: "Konuşmayı bitir" }).click();
  await expect(composer(page)).toHaveValue(`Merhaba. ${narrativeText}`);
  await expect(page.getByText("Söylediklerinizi kontrol edin, sonra gönderin.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Sil" })).toBeVisible();
  await page.getByRole("button", { name: "Gönder" }).click();
  await expect.poll(() => api.posts("/narrative").length).toBe(1);
  expect(api.posts("/narrative")[0]).toEqual({ text: `Merhaba. ${narrativeText}`, source: "voice", stt_run_id: "0193a1b2-0004-7000-8000-000000000001" });
  // The first spoken words make this a voice session (read-back aloud later).
  expect(api.posts("/mode")[0]).toEqual({ mode: "voice" });
  // Research on + voice consent: the spoken part is kept as an intake recording.
  await expect.poll(() => api.posts("/recordings/intake").length).toBe(1);

  // Facts: one card; a spoken or typed "evet" confirms them all in one call.
  await expect(page.getByRole("group", { name: "Not aldıklarım" })).toBeVisible();
  await composer(page).fill("evet");
  await composer(page).press("Enter");
  await expect.poll(() => api.posts("/confirmations").length).toBe(1);
  expect((api.posts("/confirmations")[0] as { decisions: { decision: string }[] }).decisions.map((d) => d.decision)).toEqual(["confirm", "confirm", "confirm"]);

  // A spoken answer in looser words: interpreted, shown in the one check card, only then submitted.
  await expect(said(page, /kolunuza/)).toBeVisible();
  stt.say("hayır yok");
  await page.getByRole("button", { name: "Konuşarak cevap ver" }).click();
  await expect(page.locator(".pw-composer__live")).toContainText("yok", { timeout: 15_000 });
  await page.getByRole("button", { name: "Konuşmayı bitir" }).click();
  await expect(composer(page)).toHaveValue("hayır yok");
  await page.getByRole("button", { name: "Gönder" }).click();
  await expect(page.getByRole("group", { name: "Doğru anladım mı?" })).toBeVisible();
  await expect(page.getByText("Yani hayır, doğru mu?")).toHaveCount(0);
  expect(api.posts("/answers")).toHaveLength(0);
  await page.getByRole("button", { name: "Evet, doğru" }).click();
  await expect.poll(() => api.posts("/answers")[0]).toMatchObject({ item_id: "cp_radiation_arm", value: "no", mode: "voice" });

  // A typed number word is a direct answer: taken at once, with a receipt.
  await expect(said(page, /aspirin/)).toBeVisible();
  await composer(page).fill("yüz");
  await composer(page).press("Enter");
  await expect.poll(() => api.posts("/answers")[1]).toMatchObject({ item_id: "med_aspirin_dose", value: 100 });
  await expect(page.locator(".pw-receipt").last()).toContainText("Not aldım: 100 miligram");

  // Several options in one sentence: checked together in the card.
  await expect(said(page, /hangileri/)).toBeVisible();
  await composer(page).fill("terleme ve bulantı");
  await composer(page).press("Enter");
  await expect(page.getByRole("group", { name: "Doğru anladım mı?" }).getByText("Terleme, Bulantı")).toBeVisible();
  await page.getByRole("button", { name: "Evet, doğru" }).click();
  await expect.poll(() => api.posts("/answers")[2]).toMatchObject({ item_id: "assoc_symptoms", value: ["sweat", "nausea"] });

  await expect(page.getByRole("heading", { name: "Ön görüşme özetiniz" })).toBeVisible();
});
