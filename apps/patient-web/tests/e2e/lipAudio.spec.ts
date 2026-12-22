import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { expect, test } from "@playwright/test";
import { FixtureApi } from "./fixtureApi";

/**
 * On-site report (2026-12-22): a pod whose media pack did not match had the line videos but not their voice
 * clips, and the booth showed a muted talking face with no sound at all. A line whose own clip is missing on
 * the pod must be said live (POST /api/v1/tts) and played, and the lips made for the missing clip are not
 * shown over another voice.
 */
const KEY = "c".repeat(64);
const MP4 = readFileSync(fileURLToPath(new URL("../../public/stage/clips/check.mp4", import.meta.url)));
const CONSENTS = ["health_data_processing", "ai_processing_cross_border"];

test("a line video whose voice clip is missing here: the line is said live and that audio plays", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "question_1", presentation: { host: { intro_lines: [] } }, firstQuestion: { clip_url: `/api/v1/clips/${KEY}.mp3` } });
  await api.install(page);
  const asked: string[] = [];
  const fetched: string[] = [];
  page.on("request", (r) => {
    const path = new URL(r.url()).pathname;
    if (path === "/api/v1/tts" && r.method() === "POST") asked.push(String((r.postDataJSON() as { text_tr?: string }).text_tr));
    if (path.startsWith("/api/v1/clips/")) fetched.push(path);
  });
  // The pod has the line video and its index, but not the clip the video was lip-synced to.
  await page.route("**/media/mascot/lines/index.json", (r) => r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ schema: 1, lines: { [KEY]: {} } }) }));
  await page.route(`**/media/mascot/lines/${KEY}.mp4`, (r) => r.fulfill({ status: 200, contentType: "video/mp4", body: MP4 }));
  await page.route(`**/api/v1/clips/${KEY}.mp3`, (r) => r.fulfill({ status: 404, body: "" }));
  await page.route("**/api/v1/clips/fixture.mp3", (r) => r.fulfill({ status: 200, contentType: "audio/wav", body: silentWav(1.2) }));
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), CONSENTS);
  await page.goto("/");
  await expect(page.locator(".stg")).toBeVisible({ timeout: 30_000 });
  await expect(page.locator(".sg-line")).toContainText("Ağrı kolunuza", { timeout: 30_000 }); // after the resume line
  // Its own clip was tried, then the line was asked of live speech, and that clip was fetched to play.
  await expect.poll(() => fetched.includes(`/api/v1/clips/${KEY}.mp3`), { timeout: 15_000 }).toBe(true);
  await expect.poll(() => asked.some((t) => t.startsWith("Ağrı kolunuza")), { timeout: 15_000 }).toBe(true);
  await expect.poll(() => fetched.includes("/api/v1/clips/fixture.mp3"), { timeout: 15_000 }).toBe(true);
  // The lips made for the missing clip never move over the live voice.
  const lips = page.locator(`video[data-src$="${KEY}.mp4"]`);
  if (await lips.count()) expect(await lips.evaluate((v) => (v as HTMLVideoElement).paused)).toBe(true);
});

/** A short silent WAV (16-bit mono 8 kHz), so the player has a real clip to play and end. */
function silentWav(seconds: number): Buffer {
  const rate = 8000;
  const samples = Math.round(rate * seconds);
  const b = Buffer.alloc(44 + samples * 2);
  b.write("RIFF", 0);
  b.writeUInt32LE(36 + samples * 2, 4);
  b.write("WAVEfmt ", 8);
  b.writeUInt32LE(16, 16);
  b.writeUInt16LE(1, 20);
  b.writeUInt16LE(1, 22);
  b.writeUInt32LE(rate, 24);
  b.writeUInt32LE(rate * 2, 28);
  b.writeUInt16LE(2, 32);
  b.writeUInt16LE(16, 34);
  b.write("data", 36);
  b.writeUInt32LE(samples * 2, 40);
  return b;
}
