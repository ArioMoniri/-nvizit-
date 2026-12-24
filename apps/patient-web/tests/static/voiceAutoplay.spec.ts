import { expect, test, type Page } from "@playwright/test";
import { join } from "node:path";
import { FixtureApi } from "../e2e/fixtureApi";
import { GesturelessBooth } from "./autoplay";
import { startStaticServer, type StaticServer } from "./staticServer";

/**
 * Owner reports (kit 3c, #425): on the booth monitor the pre-visit voice "works sometimes, mostly not", and
 * "she acts as if speaking, but there is no sound". The pod build (static export) under the kiosk browser's
 * autoplay policy, driven without any synthetic user activation (tests/static/autoplay.ts): every line must
 * be heard after the patient's first touch, her mouth moves only while her voice sounds, a stored clip the
 * pod cannot serve is said live, and a line that stays silent keeps a "Dinle" and is reported.
 *
 * `user-gesture-required` is the strictest policy a kiosk web view uses (Android's WebView: each audio
 * element must be started during a touch); AUTOPLAY=document-user-activation-required runs desktop Chrome's.
 */
const POLICY = process.env.AUTOPLAY ?? "user-gesture-required";
test.use({ launchOptions: { args: [`--autoplay-policy=${POLICY}`] } });

let srv: StaticServer;
test.beforeAll(async () => {
  srv = await startStaticServer({ out: join(process.cwd(), "out") });
});
test.afterAll(() => srv.close());

/** The kiosk-error reports the booth sent (`POST /api/v1/booth/errors`). */
async function kioskErrors(page: Page): Promise<{ code: string; endpoint: string; status: number }[]> {
  const sent: { code: string; endpoint: string; status: number }[] = [];
  await page.route("**/api/v1/booth/errors", async (r) => {
    sent.push(r.request().postDataJSON() as { code: string; endpoint: string; status: number });
    await r.fulfill({ status: 201, contentType: "application/json", body: JSON.stringify({ reference: "B-7K2M" }) });
  });
  return sent;
}

const report = (booth: GesturelessBooth) => {
  if (process.env.PROBE_DEBUG) console.log(booth.log.map((e) => JSON.stringify(e)).join("\n"));
  console.log(booth.lines().map((l) => `${l.heard ? "HEARD " : "SILENT"} blocked=${l.blocked} ${l.text.slice(0, 50)}`).join("\n"));
};

test(`a full visit (${POLICY}): every line is heard after the first touch, and she speaks only while it sounds`, async ({ page }) => {
  test.setTimeout(300_000);
  const api = new FixtureApi({ resumeAt: "consent", presentation: {}, collected: true, clips: true });
  await api.install(page);
  const booth = new GesturelessBooth(page);
  await booth.install();
  await page.goto(`${srv.origin}/`);
  try {
    // The first touches (on the pod the T.C. keypad comes before these), then no touch for a while: the
    // patient listens to each line before answering.
    await booth.tap(/^Sağlık bilgilerimin/);
    await booth.tap(/^Devam et/);
    await booth.heard("Merhaba, hoş geldiniz", 60_000);
    await booth.heard("Bu da ekip arkadaşım Vida", 90_000);
    await booth.wait(8000);
    await booth.tap(/^Hazırım/);
    await booth.heard("Randevunuz Kardiyoloji");
    await booth.tap(/^Evet, buraya geldim/);
    await booth.heard("Bugün sizi buraya ne getirdi");
    await booth.wait(6000);
    await booth.tap("Yanıtınız");
    await booth.type("İki gündür göğsümde baskı var");
    await booth.tap(/^Gönder/);
    await booth.heard("Anlattıklarınızı şöyle not aldım");
    await booth.tap(/^Evet, hepsi doğru/);
    await booth.heard("Ağrı kolunuza");
    await booth.wait(6000);
    await booth.tap(/^Hayır/);
    await booth.heard("miligram");
    await booth.wait(6000);
  } finally {
    report(booth);
  }
  const lines = booth.lines();
  expect(lines.length).toBeGreaterThan(8);
  expect(lines.filter((l) => !l.heard).map((l) => l.text)).toEqual([]);
  expect(booth.silentMouths()).toEqual([]);
});

test("a stored clip the pod cannot serve (503): the line is said live, heard, and the failure is on the kiosk-error page", async ({ page }) => {
  test.setTimeout(200_000);
  const api = new FixtureApi({ resumeAt: "consent", presentation: {}, collected: true, clips: true });
  await api.install(page);
  const errors = await kioskErrors(page);
  const live: string[] = [];
  // The pod after an upgrade without its media: every stored clip answers 503; live speech works.
  await page.route("**/api/v1/tts", async (r) => {
    const body = r.request().postDataJSON() as { text_tr: string; live?: boolean };
    if (body.live) live.push(body.text_tr);
    const url = body.live ? "/api/v1/clips/fixture.mp3" : `/api/v1/clips/${"d".repeat(64)}.mp3`;
    await r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ clip_url: url, speaker: "viva" }) });
  });
  await page.route(`**/api/v1/clips/${"d".repeat(64)}.mp3`, (r) => r.fulfill({ status: 503, contentType: "application/json", body: '{"error":{"code":"voice_unavailable"}}' }));
  const booth = new GesturelessBooth(page);
  await booth.install();
  await page.goto(`${srv.origin}/`);
  try {
    await booth.tap(/^Sağlık bilgilerimin/);
    await booth.tap(/^Devam et/);
    await booth.line("Bu da ekip arkadaşım Vida", 90_000);
    await booth.wait(12_000);
  } finally {
    report(booth);
  }
  const lines = booth.lines();
  // The introduction's four lines: Vela introduces herself too (signed, owner decision 162, PR #354).
  expect(lines.length).toBe(4);
  expect(lines.filter((l) => !l.heard).map((l) => l.text)).toEqual([]);
  expect(live.length).toBe(4);
  expect(booth.silentMouths()).toEqual([]);
  // Reported once (not per line), with the status the pod answered.
  await expect.poll(() => errors.filter((e) => e.code === "clip_unplayable")).toEqual([expect.objectContaining({ status: 503 })]);
});

test("no touch at all: the line is tried once more, she never mouths it, a 'Dinle' plays it at a touch, and it is reported", async ({ page }) => {
  test.setTimeout(200_000);
  // A session resumed on a fresh page (no touch on it yet).
  const api = new FixtureApi({ resumeAt: "department", presentation: {}, collected: true, clips: true });
  await api.install(page);
  const errors = await kioskErrors(page);
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), ["health_data_processing"]);
  const booth = new GesturelessBooth(page);
  await booth.install();
  await page.goto(`${srv.origin}/`);
  try {
    await booth.line("Merhaba, hoş geldiniz");
    await booth.until("the retry", () => (booth.lines()[0]?.blocked ?? 0) >= 2, 30_000);
    await booth.wait(500);
    // Tried twice (the first play and its retry), both refused; she did not move her lips.
    expect(booth.lines()[0]!.blocked).toBe(2);
    expect(booth.lines()[0]!.heard).toBe(false);
    expect(booth.silentMouths()).toEqual([]);
    await expect.poll(() => errors.map((e) => e.code)).toContain("audio_blocked");
    // The last line of the introduction stays on screen (she waits for "Hazırım") and keeps its "Dinle":
    // one touch and it is heard. It is Vela's own line (signed, owner decision 162, PR #354): the lines
    // before it go on after their reading time, so their Dinle is not the one that waits.
    await booth.line("Ben de Vela", 60_000);
    await booth.until("its Dinle", () => booth.lines().at(-1)!.text.includes("Ben de Vela") && booth.shows("Dinle"), 30_000);
    const missed = booth.lines().length;
    await booth.tap("Dinle");
    await booth.until("her voice", () => booth.log.some((e) => e.ev === "audio_playing"), 15_000);
    expect(booth.lines().length).toBeGreaterThanOrEqual(missed);
  } finally {
    report(booth);
  }
});

/** A 1 s silent WAV, standing in for a stored clip. */
function wav(seconds = 1): Buffer {
  const n = Math.round(8000 * seconds);
  const b = Buffer.alloc(44 + n * 2);
  b.write("RIFF", 0);
  b.writeUInt32LE(36 + n * 2, 4);
  b.write("WAVEfmt ", 8);
  b.writeUInt32LE(16, 16);
  b.writeUInt16LE(1, 20);
  b.writeUInt16LE(1, 22);
  b.writeUInt32LE(8000, 24);
  b.writeUInt32LE(16000, 28);
  b.writeUInt16LE(2, 32);
  b.writeUInt16LE(16, 34);
  b.write("data", 36);
  b.writeUInt32LE(n * 2, 40);
  return b;
}

test("the T.C. screen: its signed line is said from its stored clip after the first touch, never live while the clip is there", async ({ page }) => {
  // The orchestrator's decision (2026-12-23): the train keeps its own T.C. voice (useTcIntro: the line's stored
  // clip by its content key, live speech only when the pod has none). What matters: a signed T.C. line the pod
  // has a clip of plays from that clip after the first touch, and is never asked of live speech.
  test.setTimeout(200_000);
  await new FixtureApi({ presentation: {} }).install(page);
  const clips: string[] = [];
  const live: string[] = [];
  await page.route("**/api/v1/clips/*.mp3", (r) => {
    clips.push(new URL(r.request().url()).pathname.split("/").pop()!);
    return r.fulfill({ status: 200, contentType: "audio/wav", body: wav() });
  });
  await page.route("**/api/v1/booth/phrase-clips/*", (r) => {
    clips.push(new URL(r.request().url()).pathname.split("/").pop()!);
    return r.fulfill({ status: 200, contentType: "audio/wav", body: wav() });
  });
  await page.route("**/api/v1/tts", async (r) => {
    live.push(String((r.request().postDataJSON() as { text_tr?: string }).text_tr ?? ""));
    await r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ clip_url: "/api/v1/clips/fixture.mp3", speaker: "viva" }) });
  });
  const booth = new GesturelessBooth(page);
  await booth.install();
  await page.goto(`${srv.origin}/`);
  try {
    await booth.line("Başlamak için T.C. kimlik numaranızı tuşlayın");
    // Nothing plays before a touch (the kiosk's autoplay policy).
    await booth.wait(1500);
    expect(booth.log.filter((e) => e.ev === "audio_playing")).toEqual([]);
    await booth.tap("1");
    await booth.until("her line from its clip", () => booth.log.find((e) => e.ev === "audio_playing"), 30_000);
  } finally {
    report(booth);
  }
  expect(clips.length).toBeGreaterThan(0);
  expect(live, "a line the pod has a clip of is never asked of live speech").toEqual([]);
  expect(booth.log.filter((e) => e.ev === "audio_playing").map((e) => e.src)).not.toContain("fixture.mp3");
});
