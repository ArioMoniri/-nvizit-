import { expect, test } from "@playwright/test";
import { FixtureApi } from "./fixtureApi";
import { expectNoAxeViolations } from "./helpers";

/** The research "read this short passage aloud" step: its own unticked line, Start/Stop/Re-record/Send, Skip. */
test.use({
  launchOptions: { args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"] },
  permissions: ["microphone"],
});

const RESEARCH = "Kimliğim gizlenmiş bir kopyanın araştırma için saklanmasını kabul ediyorum.";
const PASSAGE_LINE = /^Kısa bir metni sesli okumamı/;
const TITLE = "Bu kısa metni sesli okur musunuz?";

async function joinWithPassage(page: import("@playwright/test").Page, api: FixtureApi) {
  await api.install(page);
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Bilimsel araştırmaya katılmak ister misiniz?" })).toBeVisible();
  const line = page.getByRole("checkbox", { name: PASSAGE_LINE });
  await expect(line).not.toBeChecked(); // opt-in: never pre-checked
  await expect(line).toBeDisabled(); // only with the research consent
  await page.getByRole("checkbox", { name: RESEARCH }).check();
  await line.check();
  await expectNoAxeViolations(page, "P9 Araştırma with the passage line");
  await page.getByRole("button", { name: "Katılıyorum" }).click();
  await expect(page.getByRole("heading", { name: TITLE })).toBeVisible();
  const body = api.posts("/research")[0] as Record<string, unknown>;
  expect(body).toMatchObject({ consent: true, passage_consent: true });
  expect(body.passage_text_sha256).toMatch(/^[0-9a-f]{64}$/);
  expect(body.passage_text_sha256).not.toBe(body.text_sha256);
}

test("research passage: the step shows when research is on, in large type; Skip goes on to the code", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "research", research: true });
  await joinWithPassage(page, api);
  const text = page.getByRole("region", { name: "Okunacak metin" });
  await expect(text.getByText("Pazar sabahı erkenden kalktım ve pencereyi açtım.")).toBeVisible();
  expect(await text.locator(".pw-passage").evaluate((el) => parseFloat(getComputedStyle(el).fontSize))).toBeGreaterThanOrEqual(32);
  await expect(page.getByText("K7QM-2XRP-9DTA")).toHaveCount(0);
  await expectNoAxeViolations(page, "P9 passage step");

  await page.getByRole("button", { name: "Atla" }).click();
  await expect(page.getByText("K7QM-2XRP-9DTA")).toBeVisible();
  expect(api.posts("/research/passage")).toHaveLength(0);
  await page.getByRole("button", { name: "Devam" }).click();
  await expect(page.getByRole("heading", { name: "Teşekkür ederiz" })).toBeVisible();
});

test("research passage: Start highlights the lines, Stop, Re-record, Send with the code", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "research", research: true });
  await joinWithPassage(page, api);
  await page.getByRole("button", { name: "Başla" }).click();
  await expect(page.getByText("Kaydediliyor…")).toBeVisible();
  const current = page.locator(".pw-passage [aria-current='true']");
  await expect(current).toHaveText(/Pazar sabahı/);
  await expect(current).not.toHaveText(/Pazar sabahı/, { timeout: 10_000 }); // the guide moves on
  await page.getByRole("button", { name: "Durdur" }).click();
  await expect(page.getByText("Kayıt hazır.")).toBeVisible();
  await expect(current).toHaveCount(0);

  await page.getByRole("button", { name: "Yeniden kaydet" }).click();
  await expect(page.getByText("Kaydediliyor…")).toBeVisible();
  await page.getByRole("button", { name: "Durdur" }).click();
  await page.getByRole("button", { name: "Kaydı gönder" }).click();
  await expect(page.getByText("K7QM-2XRP-9DTA")).toBeVisible();
  const sent = api.posts("/research/passage");
  expect(sent).toHaveLength(1); // only the final take
  const form = (sent[0] as { multipart: string }).multipart;
  for (const field of ["audio", "withdrawal_code", "passage_id", "passage_version", "duration_ms"]) expect(form).toContain(`name="${field}"`);
  expect(form).toContain("K7QM-2XRP-9DTA");
  expect(form).toContain("everyday-1");
});

test("research passage: without the passage line, no step", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "research", research: true });
  await api.install(page);
  await page.goto("/");
  await page.getByRole("checkbox", { name: RESEARCH }).check();
  await page.getByRole("button", { name: "Katılıyorum" }).click();
  await expect(page.getByText("K7QM-2XRP-9DTA")).toBeVisible();
  await expect(page.getByRole("heading", { name: TITLE })).toHaveCount(0);
  expect(api.posts("/research")[0]).toEqual({ consent: true, terms_version: "kvkk-aydinlatma-v2", text_sha256: expect.stringMatching(/^[0-9a-f]{64}$/) });
});
