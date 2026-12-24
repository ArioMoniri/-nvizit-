import { expect, test, type Page, type WebSocketRoute } from "@playwright/test";
import { join } from "node:path";
import { FixtureApi } from "../e2e/fixtureApi";
import { GesturelessBooth } from "./autoplay";
import { startStaticServer, type StaticServer } from "./staticServer";

/**
 * C-VERIFY-3F, voice P0 (b): her hearing line plays at most once per screen and 3 per visit, never while she
 * speaks or within 2.5 s after, never without a measured microphone level. A fixture STT relay keeps sending a
 * poor "far" verdict (the pod's echo case) every 1.5 s through a long visit. MIC_FILE: the fake microphone.
 */
const VIEWS = { portrait: { width: 1080, height: 1920 }, landscape: { width: 1920, height: 1080 }, phone: { width: 390, height: 844 } } as const;
const VIEW = (process.env.VIEW ?? "portrait") as keyof typeof VIEWS;
const EXPECT_NONE = process.env.EXPECT_NONE === "1";
test.use({
  viewport: VIEWS[VIEW],
  hasTouch: VIEW === "phone",
  launchOptions: { args: ["--autoplay-policy=user-gesture-required", "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", ...(process.env.MIC_FILE ? [`--use-file-for-fake-audio-capture=${process.env.MIC_FILE}`] : [])] },
  permissions: ["microphone"],
});
const RUN = "0193a1b2-0004-7000-8000-000000000001";
const LINES = ["Sizi tam duyamadım", "Sesiniz biraz yüksek", "Ortam biraz gürültülü", "Sizi tam anlayamadım"];
const PROBE = `(() => {
  const t0 = performance.now();
  const say = (e) => console.log("HPROBE " + JSON.stringify({ t: Math.round(performance.now() - t0), ...e }));
  const play = HTMLMediaElement.prototype.play;
  HTMLMediaElement.prototype.play = function () {
    const el = this;
    if (!el.__h && el.tagName === "AUDIO") { el.__h = true;
      el.__id = (window.__aid = (window.__aid || 0) + 1);
      el.addEventListener("playing", () => say({ ev: "playing", text: el.__id + " " + (el.currentSrc || "").split("/").pop() + " dur=" + el.duration }));
      for (const k of ["pause", "ended", "emptied", "abort"]) el.addEventListener(k, () => say({ ev: k === "pause" || k === "ended" ? "quiet" : k, text: el.__id + " at=" + el.currentTime })); }
    return play.call(el);
  };
  let aside = "", line = "";
  const look = () => {
    const a = [...document.querySelectorAll(".sg-aside, .sg-say .sg-pre, .sg-say .sg-line")].map((e) => e.textContent.trim()).join(" | ");
    if (a !== aside) { aside = a; say({ ev: "text", text: a.slice(0, 200) }); }
    const l = document.querySelector(".sg-say .sg-line")?.textContent?.trim() ?? "";
    if (l !== line) { line = l; say({ ev: "line", text: l.slice(0, 60) }); }
  };
  new MutationObserver(look).observe(document, { subtree: true, childList: true, characterData: true });
  setInterval(look, 100);
})();`;
let srv: StaticServer;
test.beforeAll(async () => { srv = await startStaticServer({ out: join(process.cwd(), "out") }); });
test.afterAll(() => srv.close());

test(`hearing prompts in a long visit [${VIEW}] ${process.env.MIC_FILE?.split("/").pop() ?? "beeps"}`, async ({ page }) => {
  test.setTimeout(400_000);
  const log: { t: number; ev: string; text?: string }[] = [];
  page.on("console", (m) => m.text().startsWith("HPROBE ") && log.push(JSON.parse(m.text().slice(7))));
  const ttsHearing: { t: number; text: string }[] = [];
  const t0 = Date.now();
  let sock: WebSocketRoute | null = null;
  await page.routeWebSocket(/\/api\/v1\/sessions\/[^/]+\/stt$/, (ws) => { sock = ws; ws.onMessage(() => undefined); });
  const api = new FixtureApi({ resumeAt: "question_1", presentation: { host: { intro_lines: [] } }, collected: true, clips: true });
  await api.install(page);
  await page.route("**/api/v1/tts", async (r) => {
    const b = r.request().postDataJSON() as { text_tr: string };
    if (LINES.some((l) => b.text_tr.includes(l))) ttsHearing.push({ t: Date.now() - t0, text: b.text_tr });
    const h = [...b.text_tr].reduce((a, c) => (a * 31 + c.charCodeAt(0)) >>> 0, 7).toString(16).padStart(8, "0");
    await r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ clip_url: `/api/v1/clips/${h.repeat(8)}.mp3`, speaker: "viva" }) });
  });
  const counted: string[] = [];
  await page.route("**/api/v1/sessions/*/hearing", async (r) => { counted.push((r.request().postDataJSON() as { kind: string }).kind); await r.fulfill({ status: 202, contentType: "application/json", body: '{"counted":true}' }); });
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), ["health_data_processing", "ai_processing_cross_border", "voice_recording"]);
  await page.addInitScript(PROBE);
  const booth = new GesturelessBooth(page);
  await booth.install();
  await page.goto(`${srv.origin}/`);
  await booth.line("Ağrı kolunuza", 60_000);
  const v = VIEWS[VIEW];
  await page.mouse.click(v.width / 2, Math.round(v.height * 0.3));
  // The pod's echo case: a "far, poor" verdict after a short final, every 1.5 s, for the whole visit.
  const verdict = { type: "hearing", stt_run_id: RUN, utterance: 0, rms_dbfs: -48, noise_dbfs: -52, snr_db: 4, clipping_pct: 0, speech_ratio: 0.5, speech_ms: 600, confidence: null, quality: "poor", distance: "far", reason: "quiet" };
  const tick = setInterval(() => { if (!process.env.NOVERDICT) sock?.send(JSON.stringify(verdict)); }, 1500);
  try {
    for (let screen = 0; screen < Number(process.env.SCREENS ?? 6); screen++) {
      await booth.wait(12_000);
      if (process.env.FIRST === "hayir" && booth.shows("Hayır")) await booth.tap("Hayır", 5000).catch(() => undefined);
      else if (booth.shows("Bilmiyorum")) await booth.tap("Bilmiyorum", 5000).catch(() => undefined);
      else if (booth.shows("Hayır")) await booth.tap("Hayır", 5000).catch(() => undefined);
      else if (booth.shows("Yanıtınız")) { await booth.tap("Yanıtınız"); await booth.type("100"); await booth.tap(/^Gönder/, 5000).catch(() => undefined); }
    }
  } finally {
    clearInterval(tick);
  }
  // When she was sounding (her lines and her asides).
  const spans: [number, number][] = [];
  let on: number | null = null;
  for (const e of log) {
    if (e.ev === "playing" && /[0-9a-f]{8}-[0-9a-f]{4}-/.test(e.text ?? "")) continue; // the silent unlock blob
    if (e.ev === "playing" && on === null) on = e.t;
    if ((e.ev === "quiet" || e.ev === "abort" || e.ev === "emptied") && on !== null) { spans.push([on, e.t]); on = null; }
  }
  const asides = log.filter((e) => e.ev === "text" && LINES.some((l) => e.text!.includes(l)));
  // First appearance of each aside text.
  const firsts: { t: number; text: string }[] = [];
  let shown = false;
  for (const e of log.filter((x) => x.ev === "text")) { const has = LINES.some((l) => e.text!.includes(l)); if (has && !shown) firsts.push({ t: e.t, text: e.text! }); shown = has; }
  const screens = log.filter((e) => e.ev === "line").map((e) => `${e.t}:${e.text}`);
  console.log("TIMELINE", JSON.stringify(log.filter((e) => e.t < 21000 && (e.ev !== "text")).map((e) => `${e.t}:${e.ev}${e.text ? ":" + e.text.slice(0, 25) : ""}`)), "FIRSTS", JSON.stringify(firsts.map((f) => f.t)));
  console.log(`[${VIEW} ${process.env.MIC_FILE?.split("/").pop() ?? "beeps"}] prompts shown:`, JSON.stringify(firsts.map((f) => `${f.t}:${f.text.slice(0, 50)}`)), "tts hearing:", ttsHearing.length, "counted:", JSON.stringify(counted), "screens:", JSON.stringify(screens), "answers:", api.posts("/answers").length);
  if (EXPECT_NONE) {
    expect(firsts).toEqual([]);
    expect(ttsHearing).toEqual([]);
    return;
  }
  expect(firsts.length).toBeLessThanOrEqual(3);
  expect(ttsHearing.length).toBeLessThanOrEqual(3);
  // Never while her line plays or within 2.5 s after it ended (each prompt's first frame).
  for (const f of firsts) {
    const before = spans.filter(([, b]) => b <= f.t).map(([, b]) => b);
    const last = before.length ? Math.max(...before) : -Infinity;
    const during = spans.some(([a, b]) => a < f.t && f.t < b && f.t - a > 200);
    expect(during, `prompt at ${f.t} while she was sounding`).toBe(false);
    expect(f.t - last, `prompt at ${f.t}, ${f.t - last} ms after her voice`).toBeGreaterThanOrEqual(2400);
  }
  // One per screen: no two prompts on the same line.
  const lineAt = (t: number) => [...log].reverse().find((e) => e.ev === "line" && e.t <= t)?.text ?? "";
  const per = firsts.map((f) => lineAt(f.t));
  expect(new Set(per).size).toBe(per.length);
});
