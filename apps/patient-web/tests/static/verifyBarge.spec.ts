import { expect, test, type Page } from "@playwright/test";
import { join } from "node:path";
import { FixtureApi } from "../e2e/fixtureApi";
import { GesturelessBooth } from "./autoplay";
import { startStaticServer, type StaticServer } from "./staticServer";

/**
 * C-VERIFY-3F check of #443 through Chromium's real fake-microphone path (no page-side mic stand-in):
 * MIC_FILE loops a WAV into getUserMedia. Her lines are 4 s clips. EXPECT=keep: no line of hers is cut
 * (her residual echo, a beeping monitor, room noise); EXPECT=cut: a patient's normal voice stops her
 * within 600 ms of her sounding. VIEW = portrait | landscape | phone.
 */
const VIEWS = { portrait: { width: 1080, height: 1920 }, landscape: { width: 1920, height: 1080 }, phone: { width: 390, height: 844 } } as const;
const VIEW = (process.env.VIEW ?? "portrait") as keyof typeof VIEWS;
const EXPECT = process.env.EXPECT ?? "keep";
test.use({
  viewport: VIEWS[VIEW],
  hasTouch: VIEW === "phone",
  launchOptions: {
    args: ["--autoplay-policy=user-gesture-required", "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", ...(process.env.MIC_FILE ? [`--use-file-for-fake-audio-capture=${process.env.MIC_FILE}`] : [])],
  },
  permissions: ["microphone"],
});

const PROBE = `(() => {
  const t0 = performance.now();
  const say = (e) => console.log("BPROBE " + JSON.stringify({ t: Math.round(performance.now() - t0), ...e }));
  const play = HTMLMediaElement.prototype.play;
  HTMLMediaElement.prototype.play = function () {
    const el = this;
    if (!el.__b && el.tagName === "AUDIO") {
      el.__b = true;
      el.addEventListener("playing", () => say({ ev: "playing", src: (el.currentSrc || "").split("/").pop() }));
      el.addEventListener("pause", () => { if (!el.ended) say({ ev: "paused", at: el.currentTime, dur: el.duration }); });
      el.addEventListener("ended", () => say({ ev: "ended" }));
    }
    return play.call(el);
  };
})();`;

function wav(seconds: number): Buffer {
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

let srv: StaticServer;
test.beforeAll(async () => {
  srv = await startStaticServer({ out: join(process.cwd(), "out") });
});
test.afterAll(() => srv.close());

const CONSENTS = ["health_data_processing", "ai_processing_cross_border", "voice_recording"];

async function open(page: Page): Promise<{ log: { t: number; ev: string; at?: number; dur?: number }[]; booth: GesturelessBooth }> {
  const log: { t: number; ev: string; at?: number; dur?: number }[] = [];
  page.on("console", (m) => m.text().startsWith("BPROBE ") && log.push(JSON.parse(m.text().slice(7))));
  await page.routeWebSocket(/\/api\/v1\/sessions\/[^/]+\/stt$/, (ws) => ws.onMessage(() => undefined));
  await new FixtureApi({ resumeAt: "question_1", presentation: { host: { intro_lines: [] } }, clips: true }).install(page);
  await page.route("**/api/v1/clips/**", (r) => r.fulfill({ status: 200, contentType: "audio/wav", body: wav(4) }));
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), CONSENTS);
  await page.addInitScript(PROBE);
  const booth = new GesturelessBooth(page);
  await booth.install();
  await page.goto(`${srv.origin}/`);
  return { log, booth };
}

test(`her lines with the mic on (${EXPECT}) [${VIEW}] ${process.env.MIC_FILE?.split("/").pop() ?? "beeps"}`, async ({ page }) => {
  test.setTimeout(120_000);
  const { log, booth } = await open(page);
  await booth.line("Ağrı kolunuza", 60_000);
  // First touch (unlocks audio), away from the dock, then she says the question again ("Tekrar dinle" or the line itself).
  await booth.wait(9000);
  const plays = log.filter((e) => e.ev === "playing");
  const cuts = log.filter((e) => e.ev === "paused" && (e.dur ?? 0) - (e.at ?? 0) > 0.2);
  const ends = log.filter((e) => e.ev === "ended");
  console.log(`[${VIEW} ${EXPECT}]`, JSON.stringify(log));
  expect(plays.length).toBeGreaterThan(0);
  if (EXPECT === "keep") {
    expect(cuts.map((c) => `cut at ${c.at?.toFixed(2)}s of ${c.dur}s (t=${c.t})`)).toEqual([]);
    expect(ends.length).toBeGreaterThan(0);
  } else {
    expect(cuts.length).toBeGreaterThan(0);
    const first = plays[0]!;
    expect(cuts[0]!.t - first.t).toBeLessThan(600);
  }
});
