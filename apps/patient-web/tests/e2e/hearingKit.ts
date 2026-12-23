import { writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { expect, type Page, type WebSocketRoute } from "@playwright/test";
import { FixtureApi } from "./fixtureApi";

/** Shared pieces of the hearing e2e (hearing.spec.ts, hearingGood.spec.ts). */

/** 4 s, 48 kHz mono: 1.2 s of a harmonic 140 Hz "voice" with syllable-rate modulation, then silence. */
export function voiceWav(name: string, peak: number): string {
  const rate = 48_000;
  const n = rate * 4;
  const data = Buffer.alloc(n * 2);
  for (let i = 0; i < n; i++) {
    const t = i / rate;
    let v = 0;
    if (t < 1.2) {
      for (let h = 1; h <= 6; h++) v += Math.sin(2 * Math.PI * 140 * h * t + h) / h;
      v *= 0.4 + 0.6 * Math.max(0, Math.sin(2 * Math.PI * 4 * t));
    }
    data.writeInt16LE(Math.round(Math.max(-1, Math.min(1, v * peak)) * 32767), i * 2);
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
  const path = join(tmpdir(), `onvizit-e2e-${name}.wav`);
  writeFileSync(path, Buffer.concat([head, data]));
  return path;
}

const CONSENTS = ["health_data_processing", "ai_processing_cross_border", "voice_recording"];
const RUN = "0193a1b2-0004-7000-8000-000000000001";
export const dock = (page: Page) => page.locator(".sg-dock");

export function verdict(quality: "good" | "poor", distance: "far" | "good" | "close", reason: string, rms: number, snr: number) {
  return { type: "hearing", stt_run_id: RUN, utterance: 0, rms_dbfs: rms, noise_dbfs: rms - snr, snr_db: snr, clipping_pct: 0, speech_ratio: 0.9, speech_ms: 1100, confidence: null, quality, distance, reason };
}

/**
 * The fixture relay: what the booth sent as text, and, after a few frames, a final and the verdict.
 * `final(text)`: one more final, sent when the test says (words the microphone picked up from the booth's own
 * speaker, or the patient's answer).
 */
export async function relay(page: Page, text: string, heard: object): Promise<string[] & { final: (text: string) => void }> {
  const control: string[] = [];
  let socket: WebSocketRoute | null = null;
  const final = (t: string) => socket?.send(JSON.stringify({ type: "final", text: t, words: [], stt_run_id: RUN }));
  await page.routeWebSocket(/\/api\/v1\/sessions\/[^/]+\/stt$/, (ws: WebSocketRoute) => {
    socket = ws;
    let frames = 0;
    ws.onMessage((m) => {
      if (typeof m === "string") {
        control.push(m);
        return;
      }
      frames += 1;
      if (frames === 8) {
        ws.send(JSON.stringify({ type: "final", text, words: [], stt_run_id: RUN }));
        ws.send(JSON.stringify(heard));
      }
    });
  });
  return Object.assign(control, { final });
}

export async function open(page: Page): Promise<FixtureApi> {
  // `hearing.prompts` is left to its default: signed (owner decision 162), so on at install.
  const api = new FixtureApi({ resumeAt: "question_1", presentation: { host: { intro_lines: [] } } });
  await api.install(page);
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), CONSENTS);
  await page.goto("/");
  await expect(page.locator(".stg")).toBeVisible({ timeout: 30_000 });
  await expect(page.locator(".sg-line")).toContainText("Ağrı kolunuza", { timeout: 30_000 });
  return api;
}

