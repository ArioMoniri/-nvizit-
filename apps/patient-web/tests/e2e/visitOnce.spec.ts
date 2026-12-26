import { expect, test, type Browser, type Page } from "@playwright/test";
import { FixtureApi } from "./fixtureApi";

/**
 * One pre-visit per appointment (on-site request 2026-12-23; owner decision 168), in the pod's booth:
 * a pre-visit left mid-way comes back where it stopped once the same person picks the same appointment
 * after a booth reset, and a completed one is said with its signed line and "Başa dön" only.
 */
const ONE = {
  lookup_id: "0193d2c4-7a10-7c3e-9b1a-5f2e8c4d6a0c",
  appointments: [{ choice_id: "c1", display_name: "Deneme Hasta", sex: "F", age_years: 47, department: "Kardiyoloji", doctor: "Dr. Deneme Hekim", date: "2026-12-19", time: "10:30", existing: { status: "in_progress" } }],
};
const SID = "0193d2c4-7a10-7c3e-9b1a-5f2e8c4d6a0d";

async function open(browser: Browser, api: FixtureApi, start: (body: unknown) => { status: number; body: unknown }): Promise<{ page: Page; bodies: unknown[] }> {
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 }, hasTouch: true, locale: "tr-TR", serviceWorkers: "block", reducedMotion: "reduce" });
  const page = await ctx.newPage();
  await api.install(page);
  await page.route("**/api/v1/booth/lookup", (route) => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(ONE) }));
  const bodies: unknown[] = [];
  await page.route("**/api/v1/booth/sessions", (route) => {
    const body = route.request().postDataJSON();
    bodies.push(body);
    const answer = start(body);
    return route.fulfill({ status: answer.status, contentType: "application/json", body: JSON.stringify(answer.body) });
  });
  await page.addInitScript(() => (window.__ONVIZIT_ORB__ = "still"));
  return { page, bodies };
}

async function confirm(page: Page): Promise<void> {
  await page.goto("/");
  const keypad = page.locator('.sg-dock[data-d="keypad"]');
  await expect(keypad).toBeVisible({ timeout: 60_000 });
  for (const d of "10000000146") await keypad.getByRole("button", { name: d, exact: true }).click();
  await keypad.locator(".sg-key--pri").click();
  await page.getByRole("button", { name: "Evet, benim randevum" }).click({ timeout: 30_000 });
}

test("a pre-visit left mid-way comes back at its next unanswered question after a reset", async ({ browser }) => {
  test.setTimeout(120_000);
  const api = new FixtureApi({ presentation: { host: { intro_lines: [] } } });
  const { page, bodies } = await open(browser, api, () => {
    api.resumeTo("question_2");
    return { status: 201, body: { session_id: SID, resume_until: "2026-12-26T10:00:00Z", state: api.state(), resumed: true } };
  });
  await confirm(page);
  await expect(page.getByText("Bugün kaç miligram aspirin aldınız?").first()).toBeVisible({ timeout: 30_000 });
  // No consent page in between: the texts are those the patient consented to (the booth says which).
  await expect(page.locator('.pw-screen[data-screen="consent"]')).toHaveCount(0);
  const sent = bodies[0] as { consent_sha256: Record<string, string>; on_existing: unknown };
  expect(Object.keys(sent.consent_sha256).sort()).toEqual(["ai_processing_cross_border", "health_data_processing", "voice_recording"]);
  expect(Object.values(sent.consent_sha256).every((h) => /^[0-9a-f]{64}$/.test(h))).toBe(true);
  expect(sent.on_existing).toBeNull();
  await page.context().close();
});

test("a completed pre-visit is an info screen with Tamam and Yeniden doldur (owner rules of 24 Dec 2026)", async ({ browser }) => {
  test.setTimeout(120_000);
  const api = new FixtureApi({ presentation: { host: { intro_lines: [] } } });
  const { page, bodies } = await open(browser, api, () => ({ status: 409, body: { error: { code: "previsit_done", message_tr: "x", retryable: false } } }));
  await confirm(page);
  await expect(page.getByRole("heading", { name: "Bu randevu için ön görüşmeniz tamamlandı." })).toBeVisible({ timeout: 30_000 });
  await expect(page.getByRole("button", { name: "Benim değil" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Baştan başla" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: /Görevli/ })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Yeniden doldur" })).toBeVisible();
  await page.getByRole("button", { name: "Tamam" }).click();
  await expect(page.locator('.sg-dock[data-d="keypad"]')).toBeVisible();
  expect(bodies).toHaveLength(1);
  await page.context().close();
});
