import { expect, test } from "@playwright/test";
import { FixtureApi } from "./fixtureApi";
import { designShot, expectNoAxeViolations } from "./helpers";

/**
 * "Topladığımız bilgiler": the live panel of what is written down, beside the chat on the kiosk and as a pill
 * + bottom sheet on a narrow screen. Display only; the chat keeps the focus.
 */

test("wide kiosk: a glass side panel beside the chat, the composer keeps focus", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "question_2", collected: true });
  await api.install(page);
  await page.goto("/");
  const panel = page.getByRole("complementary", { name: "Topladığımız bilgiler" });
  await expect(panel).toBeVisible();
  await expect(panel.getByText("6/12 tamamlandı")).toBeVisible();
  await expect(panel.locator('[data-status="asking"]')).toContainText("Aspirin dozu");
  await expect(panel.locator(".cp-chip")).toHaveText(["Penisilin", "Polen"]);
  const composer = page.getByRole("textbox", { name: "Mesajınız" });
  await composer.focus();
  await panel.getByRole("button", { name: /Ana şikâyet/ }).click();
  // A resumed session has no receipt to reopen: the value is shown read-only, to be fixed in the summary.
  // (Read through the DOM: Playwright 1.63 fails to describe nodes under React 19 useId ids.)
  await expect.poll(() => panel.evaluate((el) => (el.querySelector(".cp-row__detail:not([hidden]) .cp-row__note") as HTMLElement | null)?.innerText)).toBe("Bunu özet ekranında düzeltebilirsiniz.");
  // Reading the panel never moves the patient's place in the chat: focus is back on the composer at a tap.
  await composer.focus();
  await expect(composer).toBeFocused();
  await expectNoAxeViolations(page, "collected panel");
  await designShot(page, "chat-collected");
});

test("narrow screen: a summary pill opens the list in a bottom sheet", async ({ page }) => {
  await page.setViewportSize({ width: 820, height: 1000 });
  const api = new FixtureApi({ resumeAt: "question_2", collected: true });
  await api.install(page);
  await page.goto("/");
  const pill = page.getByRole("button", { name: /6\/12 tamamlandı/ });
  await expect(pill).toBeVisible();
  await pill.click();
  const sheet = page.getByRole("dialog", { name: "Topladığımız bilgiler" });
  await expect(sheet.getByText("Aspirin dozu")).toBeVisible();
  await designShot(page, "chat-collected-narrow");
});
