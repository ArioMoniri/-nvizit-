import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { expect, test, type Page } from "@playwright/test";
import { FixtureApi } from "./fixtureApi";

/**
 * Kit 3f.2 (owner): on the T.C. screen every Viva line plays as her lip-synced line video together with its voice,
 * in all four languages, as the stage's lines do: the line's own video; else the Turkish line's video under this
 * language's voice (C-MOTION's fallback); else the stage's own way (her rest pose with the voice's mouth, finding 6); and only while the voice sounds. WebKit
 * as well (E2E_WEBKIT=1).
 */
const SIZES = [
  { name: "kiosk-portrait", width: 1080, height: 1920 },
  { name: "kiosk-landscape", width: 1920, height: 1080 },
  { name: "phone", width: 390, height: 844 },
] as const;
/** The clip store's keys of the "invalid" line (onvizit_protocols clip_sha256; tests/unit/tcLines.test.ts). */
const INVALID_TR = "5511eab1def8025a7fa3a8e9133665021b5257be71f643fdbbaff1b25f6fb90c";
const MP4 = readFileSync(fileURLToPath(new URL("../../public/stage/clips/check.mp4", import.meta.url)));

async function open(page: Page, lookup: "tc_invalid" | "lookup_no_result") {
  await new FixtureApi({ presentation: {} }).install(page);
  const voiced: string[] = [];
  await page.route("**/api/v1/booth/phrase-clips/**", (r) => {
    voiced.push(new URL(r.request().url()).pathname.split("/").pop() + "?" + new URL(r.request().url()).searchParams.get("language"));
    return r.fulfill({ status: 200, contentType: "audio/wav", body: silentWav(2.5) });
  });
  await page.route("**/media/mascot/lines/index.json", (r) => r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ schema: 1, lines: { [INVALID_TR]: {} } }) }));
  await page.route(`**/media/mascot/lines/${INVALID_TR}.mp4`, (r) => r.fulfill({ status: 200, contentType: "video/mp4", body: MP4 }));
  await page.route("**/api/v1/booth/lookup", (r) =>
    r.fulfill({ status: lookup === "tc_invalid" ? 422 : 404, contentType: "application/json", body: JSON.stringify({ error: { code: lookup, message_tr: "x", retryable: false } }) }),
  );
  await page.goto("/");
  const keypad = page.locator('.sg-dock[data-d="keypad"]');
  await expect(keypad).toBeVisible({ timeout: 30_000 });
  // Her greeting ("ask", 2.5 s here) is said first; a line never cuts into one that still sounds.
  await page.waitForTimeout(3200);
  return { voiced, keypad };
}
const send = async (page: Page, keypad: ReturnType<Page["locator"]>) => {
  for (const d of "10000000146") await keypad.getByRole("button", { name: d, exact: true }).click();
  await keypad.locator(".sg-key--pri").click();
};
/** What she does now: "lips" (a line video under the voice), "mouth" (her rest pose, the voice's mouth), or null (silent). */
const voice = (page: Page) => page.locator(".stg").getAttribute("data-voice");
/** Her figure's clip now ("speaking" with a line video, "still" otherwise). */
const clip = (page: Page) => page.locator(".sg-viva").getAttribute("data-clip");
/** The video shown on her figure (its address). */
const shown = (page: Page) => page.locator(".sg-viva video.is-on:not(.is-under)").last().getAttribute("data-src");

for (const size of SIZES) {
  test.describe(size.name, () => {
    test.use({ viewport: { width: size.width, height: size.height } });

    test(`a refused number: she says it with her lips, the line's own video under its voice (${size.name})`, async ({ page }) => {
      const { voiced, keypad } = await open(page, "tc_invalid");
      await send(page, keypad);
      await expect.poll(() => voiced.includes("invalid?tr"), { timeout: 10_000 }).toBe(true);
      await expect.poll(() => voice(page), { timeout: 5000 }).toBe("lips");
      await expect.poll(() => shown(page), { timeout: 5000 }).toContain(`/media/mascot/lines/${INVALID_TR}.mp4`);
      // The voice ends (2.5 s): she stands still again.
      await expect.poll(() => voice(page), { timeout: 8000 }).toBeNull();
      await expect.poll(() => clip(page), { timeout: 3000 }).toBe("still");
    });

    test(`in English, the Turkish line's video under the English voice (${size.name})`, async ({ page }) => {
      const { voiced, keypad } = await open(page, "tc_invalid");
      await page.getByRole("radio", { name: "English" }).click();
      await page.waitForTimeout(3200);
      await send(page, keypad);
      await expect.poll(() => voiced.includes("invalid?en"), { timeout: 10_000 }).toBe(true);
      await expect.poll(() => voice(page), { timeout: 5000 }).toBe("lips");
      await expect.poll(() => shown(page), { timeout: 5000 }).toContain(`/media/mascot/lines/${INVALID_TR}.mp4`);
    });

    test(`a line without any video: her rest pose with the voice's mouth while she speaks (${size.name})`, async ({ page }) => {
      const { voiced, keypad } = await open(page, "lookup_no_result");
      await send(page, keypad);
      await expect.poll(() => voiced.includes("notFound?tr"), { timeout: 10_000 }).toBe(true);
      await expect.poll(() => voice(page), { timeout: 5000 }).toBe("mouth");
      await expect(page.locator(".sg-viva .sg-mouth")).toHaveCount(1);
      await expect.poll(() => voice(page), { timeout: 8000 }).toBeNull();
      await expect(page.locator(".sg-viva .sg-mouth")).toHaveCount(0);
      expect(await clip(page)).toBe("still");
    });
  });
}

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
