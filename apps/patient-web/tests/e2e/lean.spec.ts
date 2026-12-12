import { expect, test, type Page } from "@playwright/test";
import { FixtureApi } from "./fixtureApi";
import { expectNoAxeViolations } from "./helpers";

/**
 * Fewer approvals: older answers keep a quiet "Düzelt" (hover, focus, or a tap on the answer), and with
 * ONVIZIT_LEAN_CONFIRM the read-back is confirmed and signed with one "Onaylıyorum ve imzalıyorum".
 */

const said = (page: Page, text: string | RegExp) => page.locator(".pw-bubble__text").filter({ hasText: text }).last();
const opacity = (page: Page, i: number) => page.locator(".pw-receipt .pw-factcard__fix").nth(i).evaluate((el) => getComputedStyle(el).opacity);

async function sign(page: Page) {
  const pad = page.getByRole("img", { name: "İmzanız" });
  await pad.evaluate((el) => el.scrollIntoView({ block: "center" }));
  const box = await pad.boundingBox();
  if (!box) throw new Error("signature pad not visible");
  await page.mouse.move(box.x + 40, box.y + box.height / 2);
  await page.mouse.down();
  for (let i = 1; i <= 12; i++) await page.mouse.move(box.x + 40 + i * 22, box.y + box.height / 2 + (i % 2 ? -18 : 18));
  await page.mouse.up();
}

test("lean flow: quiet 'Düzelt' on older answers, then one tap to confirm and sign", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "question_1", lean: true });
  await api.install(page);
  await page.goto("/");

  // Two answers: only the latest receipt shows "Düzelt" at rest.
  await expect(said(page, /kolunuza/)).toBeVisible();
  await page.getByRole("button", { name: "Hayır", exact: true }).click();
  await expect(said(page, "Bugün kaç miligram aspirin aldınız?")).toBeVisible();
  await page.getByRole("textbox", { name: "Mesajınız" }).fill("100");
  await page.getByRole("textbox", { name: "Mesajınız" }).press("Enter");
  await expect(said(page, "Ağrıyla birlikte bunlardan hangileri oluyor?")).toBeVisible();
  await expect(page.locator(".pw-receipt")).toHaveCount(2);
  await expect.poll(() => opacity(page, 0)).toBe("0");
  await expect.poll(() => opacity(page, 1)).toBe("1");
  // Hover (and keyboard focus) shows it; it is a real button either way.
  await page.locator(".pw-chat__item--patient").filter({ has: page.locator(".pw-receipt") }).first().hover();
  await expect.poll(() => opacity(page, 0)).toBe("1");
  await page.mouse.move(5, 5);
  await page.locator(".pw-receipt .pw-factcard__fix").first().focus();
  await expect.poll(() => opacity(page, 0)).toBe("1");
  await expectNoAxeViolations(page, "Sohbet: sessiz Düzelt");

  await page.getByRole("button", { name: "Terleme" }).click();
  await page.getByRole("button", { name: "Tamam" }).click();

  // Summary, then the read-back: the full text, the statements, one sign button; no "Evet, doğru", no checkboxes.
  await expect(page.getByRole("heading", { name: "Ön görüşme özetiniz" })).toBeVisible();
  await page.getByRole("button", { name: "Hepsi doğru, onaylıyorum" }).click();
  await expect(page.getByRole("heading", { name: "Lütfen bu metni okuyup kontrol edin" })).toBeVisible();
  await expect(page.getByText(api.summary.readback_text_tr as string)).toBeVisible();
  await expect(page.getByRole("button", { name: "Evet, doğru" })).toHaveCount(0);
  await expect(page.getByRole("checkbox")).toHaveCount(0);
  const statements = page.getByRole("list", { name: "İmzalayarak şunları onaylıyorum:" });
  await expect(statements.getByRole("listitem")).toHaveCount(3);
  await expect(page.getByRole("button", { name: "Düzeltmek istiyorum" })).toBeVisible();
  const go = page.getByRole("button", { name: "Onaylıyorum ve imzalıyorum" });
  await expect(go).toBeDisabled();
  await expectNoAxeViolations(page, "P8 Tek dokunuşla onay ve imza");
  await sign(page);
  await go.click();
  await expect.poll(() => api.posts("/signature").length).toBe(1);
  const sig = api.posts("/signature")[0] as { attestations: string[] };
  expect([...sig.attestations].sort()).toEqual(["content_correct", "kvkk_ack", "read_aloud"]);
  await expect(page.getByRole("heading", { name: "Özetiniz imzalandı" })).toBeVisible();
});
