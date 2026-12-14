import { writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { expect, test, type WebSocketRoute } from "@playwright/test";
import { FixtureApi } from "./fixtureApi";

/**
 * Real browser capture path: Chromium's fake microphone plays a speech-like WAV, and the fixture STT
 * socket checks what the booth actually sends (PCM16 LE mono 16 kHz, not silence, ~32 kB/s).
 */

/** 4 s, 48 kHz, 16-bit mono: harmonic "voice" at 140 Hz with syllable-rate (4 Hz) amplitude modulation. */
function speechLikeWav(): string {
  const rate = 48_000;
  const n = rate * 4;
  const data = Buffer.alloc(n * 2);
  for (let i = 0; i < n; i++) {
    const t = i / rate;
    let v = 0;
    for (let h = 1; h <= 8; h++) v += Math.sin(2 * Math.PI * 140 * h * t + h) / h;
    const env = 0.25 + 0.75 * Math.max(0, Math.sin(2 * Math.PI * 4 * t));
    data.writeInt16LE(Math.round(Math.max(-1, Math.min(1, v * env * 0.35)) * 32767), i * 2);
  }
  const head = Buffer.alloc(44);
  head.write("RIFF", 0);
  head.writeUInt32LE(36 + data.length, 4);
  head.write("WAVEfmt ", 8);
  head.writeUInt32LE(16, 16);
  head.writeUInt16LE(1, 20);
  head.writeUInt16LE(1, 22);
  head.writeUInt32LE(rate, 24);
  head.writeUInt32LE(rate * 2, 28);
  head.writeUInt16LE(2, 32);
  head.writeUInt16LE(16, 34);
  head.write("data", 36);
  head.writeUInt32LE(data.length, 40);
  const path = join(tmpdir(), "onvizit-e2e-speech.wav");
  writeFileSync(path, Buffer.concat([head, data]));
  return path;
}

test.use({
  launchOptions: {
    args: [
      "--use-fake-ui-for-media-stream",
      "--use-fake-device-for-media-stream",
      `--use-file-for-fake-audio-capture=${speechLikeWav()}`,
      // Like the kiosk browser: audio needs a user gesture.
      "--autoplay-policy=user-gesture-required",
    ],
  },
  permissions: ["microphone"],
});

/** RMS of PCM16 little-endian samples, 0..32768. */
function rms(frames: Buffer[]): number {
  let sum = 0;
  let count = 0;
  for (const f of frames) {
    for (let i = 0; i + 1 < f.length; i += 2) {
      const s = f.readInt16LE(i);
      sum += s * s;
      count += 1;
    }
  }
  return count ? Math.sqrt(sum / count) : 0;
}

test("voice capture: the STT socket receives non-silent PCM16 16 kHz frames at ~32 kB/s", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "narrative", mode: "voice" });
  await api.install(page);
  await page.addInitScript(() => {
    window.sessionStorage.setItem("onvizit.consents", JSON.stringify(["health_data_processing", "ai_processing_cross_border", "voice_recording"]));
  });
  const frames: Buffer[] = [];
  const texts: string[] = [];
  let first = 0;
  let last = 0;
  const socket: { current: WebSocketRoute | null } = { current: null };
  await page.routeWebSocket(/\/api\/v1\/sessions\/[^/]+\/stt$/, (ws) => {
    socket.current = ws;
    ws.onMessage((m) => {
      if (typeof m === "string") {
        texts.push(m);
        return;
      }
      const now = Date.now();
      if (!frames.length) first = now;
      last = now;
      frames.push(m);
      if (frames.length === 3) ws.send(JSON.stringify({ type: "partial", text: "başım ağrıyor", words: [], stt_run_id: "run-capture" }));
    });
  });

  await page.goto("/");
  await page.getByRole("button", { name: "Konuşarak cevap ver" }).click();
  await expect(page.locator(".pw-composer__live")).toContainText("başım ağrıyor", { timeout: 15_000 });
  // Let about three seconds of audio through.
  await expect.poll(() => (frames.length ? last - first : 0), { timeout: 15_000 }).toBeGreaterThan(3_000);

  // Stop: the booth asks the server to commit the last words, and still shows their final.
  await page.getByRole("button", { name: "Konuşmayı bitir" }).click();
  await expect.poll(() => texts).toEqual([JSON.stringify({ type: "end" })]);
  socket.current?.send(JSON.stringify({ type: "final", text: "başım ağrıyor iki gündür", words: [], stt_run_id: "run-capture" }));
  await expect(page.getByRole("textbox", { name: "Mesajınız" })).toHaveValue("başım ağrıyor iki gündür");

  const bytes = frames.reduce((n, f) => n + f.length, 0);
  // Every frame is whole PCM16 samples.
  expect(frames.every((f) => f.length > 0 && f.length % 2 === 0)).toBe(true);
  // 16 kHz × 2 bytes = 32 000 B/s; the first frame's own audio precedes `first`, so allow for one frame.
  const lastFrame = frames.at(-1)?.length ?? 0;
  const rate = (bytes - lastFrame) / ((last - first) / 1000);
  expect(rate).toBeGreaterThan(24_000);
  expect(rate).toBeLessThan(40_000);
  // The fake microphone plays speech-like audio at about −20 dBFS: far above silence (RMS < 100).
  expect(rms(frames)).toBeGreaterThan(500);
});

test("voice capture: on a resumed question, a tap on the mic streams audio (no listening without a tap)", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "question_1", mode: "voice" });
  await api.install(page);
  await page.addInitScript(() => {
    window.sessionStorage.setItem("onvizit.consents", JSON.stringify(["health_data_processing", "ai_processing_cross_border", "voice_recording"]));
  });
  const frames: Buffer[] = [];
  await page.routeWebSocket(/\/api\/v1\/sessions\/[^/]+\/stt$/, (ws) => {
    ws.onMessage((m) => {
      if (typeof m !== "string") frames.push(m);
    });
  });
  await page.goto("/");
  await expect(page.locator(".pw-bubble__text").filter({ hasText: /kolunuza/ }).last()).toBeVisible();
  await page.waitForTimeout(500);
  expect(frames).toHaveLength(0);
  await page.getByRole("button", { name: "Konuşarak cevap ver" }).click();
  await expect.poll(() => frames.length, { timeout: 10_000 }).toBeGreaterThan(4);
  expect(rms(frames)).toBeGreaterThan(500);
});

test("voice capture: an STT error from the server is shown, not silent listening", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "narrative", mode: "voice" });
  await api.install(page);
  await page.addInitScript(() => {
    window.sessionStorage.setItem("onvizit.consents", JSON.stringify(["health_data_processing", "ai_processing_cross_border", "voice_recording"]));
  });
  await page.routeWebSocket(/\/api\/v1\/sessions\/[^/]+\/stt$/, (ws) => {
    ws.send(JSON.stringify({ type: "error", code: "upstream_unavailable", stt_run_id: "run-x" }));
  });
  await page.goto("/");
  await page.getByRole("button", { name: "Konuşarak cevap ver" }).click();
  await expect(page.getByRole("status").getByText("Sesinizi şu an yazıya çeviremiyorum. Yazarak devam edebilirsiniz.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Konuşmayı bitir" })).toHaveCount(0);
  // Typing still works.
  await page.getByRole("textbox", { name: "Mesajınız" }).fill("Başım ağrıyor");
  await page.getByRole("button", { name: "Gönder" }).click();
  await expect.poll(() => api.posts("/narrative").length).toBe(1);
});
