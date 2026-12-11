import { expect, test, type Page } from "@playwright/test";
import { FixtureApi } from "./fixtureApi";

/**
 * `/interpret` as services/api answers it: `display` (the reply in proper spelling) and `yes_no` (set only
 * when the whole reply is a yes/no word). The booth shows `display`, never the raw words, and reads a
 * pending check's "he" as yes without storing it as an answer.
 */

const said = (page: Page, text: string | RegExp) => page.locator(".pw-bubble__text").filter({ hasText: text }).last();
const composer = (page: Page) => page.getByRole("textbox", { name: "Mesajınız" });

const MAIN_COMPLAINT = {
  item_id: "main_complaint",
  kind: "free_text",
  text_tr: "Sizi bugün buraya ne getirdi?",
  label_tr: "Ana şikayet",
  help_tr: null,
  options: [],
};

test("slang free text: the receipt shows 'başım çatlıyor' (display); the raw words are never echoed", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "question_1", firstQuestion: MAIN_COMPLAINT });
  await api.install(page);
  await page.goto("/");
  await expect(said(page, "Sizi bugün buraya ne getirdi?")).toBeVisible();
  await composer(page).fill("basim catliyo");
  await composer(page).press("Enter");
  await expect.poll(() => api.posts("/answers").length).toBe(1);
  expect(api.posts("/main_complaint/interpret")).toEqual([{ text: "basim catliyo" }]);
  // Posted as the corrected text; the patient's own words only as `text`.
  expect(api.posts("/answers")[0]).toMatchObject({ item_id: "main_complaint", value: "başım çatlıyor", text: "basim catliyo" });
  const receipt = page.locator(".pw-receipt").first();
  await expect(receipt).toContainText("Not aldım: başım çatlıyor");
  await expect(receipt).not.toContainText("basim catliyo");
  // Only the patient's own bubble holds their words: no assistant line or receipt repeats them.
  await expect(said(page, /aspirin/)).toBeVisible();
  await expect(page.locator(".pw-chat__item--assistant").filter({ hasText: "basim catliyo" })).toHaveCount(0);
  await expect(page.locator(".pw-sr-only[aria-live]")).not.toContainText("basim catliyo");
  await expect(page.locator(".pw-chat__item--patient").filter({ hasText: "basim catliyo" })).toHaveCount(1);
});

test("a check pending: 'he' is read as yes locally (no interpret round trip) and is never stored as an answer", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "confirm", checkQuestion: true });
  await api.install(page);
  await page.goto("/");
  await expect(page.getByRole("group", { name: "Not aldıklarım" })).toBeVisible();
  await composer(page).fill("he");
  await composer(page).press("Enter");
  await expect.poll(() => api.posts("/confirmations").length).toBe(1);
  // Read by the booth's own yes/no reader: interpret is 409 outside the question screen anyway.
  expect(api.posts("/interpret")).toHaveLength(0);
  expect((api.posts("/confirmations")[0] as { decisions: { decision: string }[] }).decisions.map((d) => d.decision)).toEqual(["confirm", "confirm", "confirm"]);
  expect(api.posts("/answers")).toHaveLength(0);
  // Not "he" as a reading of anything either: no receipt for it.
  await expect(page.locator(".pw-receipt").filter({ hasText: "he" })).toHaveCount(0);
});

test("a reply that merely starts with 'he' is not a yes (yes_no null): the check stays open", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "confirm", checkQuestion: true });
  await api.install(page);
  await page.goto("/");
  await expect(page.getByRole("group", { name: "Not aldıklarım" })).toBeVisible();
  await composer(page).fill("he ama bence");
  await composer(page).press("Enter");
  await expect.poll(() => api.posts("/interpret").length).toBe(1);
  await page.waitForTimeout(300);
  expect(api.posts("/confirmations")).toHaveLength(0);
  expect(api.posts("/answers")).toHaveLength(0);
  await expect(page.getByRole("group", { name: "Not aldıklarım" })).toBeVisible();
});
