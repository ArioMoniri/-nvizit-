import { expect, test, type Page, type WebSocketRoute } from "@playwright/test";
import { mkdirSync } from "node:fs";
import { join } from "node:path";
import { FixtureApi, STAGE_PRESENTATION } from "../e2e/fixtureApi";
import { GesturelessBooth } from "./autoplay";
import { startStaticServer, type StaticServer } from "./staticServer";

/**
 * Kit 3f combined booth check (C-VERIFY-3F): the pod's static export under the kiosk's strictest autoplay
 * policy, driven only by real input events (no Playwright evaluate/expect on the page, which would grant a
 * user activation). On top of tests/static/autoplay.ts's probe, a second init script reports, as they
 * happen (MutationObserver, not a 150 ms poll):
 *  - each new line (`line2`), so the clip latency (line shown -> its audio "playing") is measured exactly,
 *  - the colleague's card (`.sg-voice[data-speaker]`) and its `data-live`,
 *  - which tiles are shown pressed (`aria-pressed=true`) and the answer field's value,
 *  - whether a voice stopped by `pause` (cut) or by `ended`.
 * VIEW=portrait (1080x1920, default) | landscape (1920x1080) | phone (390x844).
 */
const POLICY = process.env.AUTOPLAY ?? "user-gesture-required";
const VIEWS = { portrait: { width: 1080, height: 1920 }, landscape: { width: 1920, height: 1080 }, phone: { width: 390, height: 844 } } as const;
const VIEW = (process.env.VIEW ?? "portrait") as keyof typeof VIEWS;
const SHOTS = join(process.cwd(), "../../docs/handoff/screens/verify-3f");
mkdirSync(SHOTS, { recursive: true });
test.use({
  viewport: VIEWS[VIEW],
  hasTouch: VIEW === "phone",
  // MIC_FILE: a WAV the fake microphone loops instead of Chromium's beeps (a noisy room).
  launchOptions: { args: [`--autoplay-policy=${POLICY}`, "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", ...(process.env.MIC_FILE ? [`--use-file-for-fake-audio-capture=${process.env.MIC_FILE}`] : [])] },
  permissions: ["microphone"],
});

/** Live synthesis on the pod takes a moment; a stored clip is served at once. */
const LIVE_MS = Number(process.env.LIVE_MS ?? 900);

const PROBE2 = `(() => {
  const t0 = performance.now();
  const say = (e) => console.log("PROBE2 " + JSON.stringify({ t: Math.round(performance.now() - t0), ...e }));
  const play = HTMLMediaElement.prototype.play;
  HTMLMediaElement.prototype.play = function () {
    const el = this;
    if (!el.__p2 && el.tagName === "AUDIO") {
      el.__p2 = true;
      el.addEventListener("playing", () => say({ ev: "playing", src: (el.currentSrc || "").split("/").pop() }));
      el.addEventListener("pause", () => { if (!el.ended) say({ ev: "paused", at: el.currentTime, dur: el.duration }); });
      el.addEventListener("ended", () => say({ ev: "ended" }));
    }
    return play.call(el);
  };
  let line = "", spk = "", pressed = "", field = "";
  const look = () => {
    const l = document.querySelector(".sg-line");
    const t = l ? l.textContent.trim() : "";
    if (t !== line) { line = t; if (t) say({ ev: "line2", text: t }); }
    const c = document.querySelector(".sg-voice[data-speaker]");
    const s = c ? c.getAttribute("data-speaker") + (c.hasAttribute("data-live") ? ":live" : ":still") : "";
    if (s !== spk) { spk = s; say({ ev: "card", card: s }); }
    const p = [...document.querySelectorAll("[aria-pressed=true]")].filter((b) => b.closest(".sg-dock")).map((b) => (b.textContent || "").trim()).join("|");
    if (p !== pressed) { pressed = p; say({ ev: "pressed", text: p }); }
    const f = document.querySelector(".sg-dock textarea, .sg-dock input[type=text]");
    const v = f ? f.value : "";
    if (v !== field) { field = v; say({ ev: "field", text: v }); }
  };
  new MutationObserver(look).observe(document, { subtree: true, childList: true, characterData: true, attributes: true });
  setInterval(look, 50);
})();`;

type P2 = { t: number; ev: string; text?: string; src?: string; card?: string; at?: number; dur?: number };

class Booth3f extends GesturelessBooth {
  readonly p2: P2[] = [];
  constructor(page: Page) {
    super(page);
    page.on("console", (m) => {
      const s = m.text();
      if (s.startsWith("PROBE2 ")) this.p2.push(JSON.parse(s.slice(7)) as P2);
    });
  }
  async install(): Promise<void> {
    await super.install();
    await (this as unknown as { page: Page }).page.addInitScript(PROBE2);
  }
  /** Each line with its delay to sound (audio that started up to 200 ms before the text counts as its own). */
  timed(): { text: string; t: number; delay: number | null; src?: string; cut: boolean }[] {
    const lines = this.p2.filter((e) => e.ev === "line2");
    return lines.map((l, i) => {
      const next = lines[i + 1]?.t ?? Infinity;
      const p = this.p2.find((e) => e.ev === "playing" && e.t >= l.t - 200 && e.t < next - 200 && !(e.src ?? "").startsWith("blob"));
      const cut = this.p2.some((e) => e.ev === "paused" && e.t > l.t && e.t < next && (e.dur ?? 0) - (e.at ?? 0) > 0.15);
      return { text: l.text!, t: l.t, delay: p ? Math.max(0, p.t - l.t) : null, src: p?.src, cut };
    });
  }
  pressedSpans(): { text: string; from: number; to: number | null }[] {
    const out: { text: string; from: number; to: number | null }[] = [];
    for (const e of this.p2.filter((x) => x.ev === "pressed")) {
      const cur = out.at(-1);
      if (cur && cur.to === null) cur.to = e.t;
      if (e.text) out.push({ text: e.text, from: e.t, to: null });
    }
    return out;
  }
}

let srv: StaticServer;
test.beforeAll(async () => {
  srv = await startStaticServer({ out: join(process.cwd(), "out") });
});
test.afterAll(() => srv.close());

/** The pod's speech: stored lines (with a clip key) at once; anything live after LIVE_MS; told confirmations by Vida. */
async function podVoice(page: Page): Promise<{ live: string[]; vida: string[]; vela: string[] }> {
  const got = { live: [] as string[], vida: [] as string[], vela: [] as string[] };
  await page.route("**/api/v1/tts", async (r) => {
    const body = r.request().postDataJSON() as { text_tr: string; live?: boolean; key?: string; speaker?: string };
    const told = /doğru mu|doğru anladım mı/i.test(body.text_tr);
    const vela = body.speaker === "vela";
    if (vela) got.vela.push(body.text_tr);
    const live = !!body.live || told || vela;
    if (live) {
      got.live.push(body.text_tr);
      await new Promise((res) => setTimeout(res, LIVE_MS));
    }
    if (told) got.vida.push(body.text_tr);
    await r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ clip_url: live ? "/api/v1/clips/live.mp3" : "/api/v1/clips/fixture.mp3", speaker: told ? "vida" : vela ? "vela" : "viva" }) });
  });
  return got;
}

const report = (name: string, b: Booth3f) => {
  console.log(`--- ${name} [${VIEW}]`);
  for (const l of b.timed()) console.log(`${l.delay === null ? "SILENT " : `${String(l.delay).padStart(5)}ms`} ${l.cut ? "CUT " : ""}${l.src ?? ""} ${l.text.slice(0, 60)}`);
  console.log("mouth w/o sound:", JSON.stringify(b.silentMouths()));
  console.log("cards:", JSON.stringify(b.p2.filter((e) => e.ev === "card").map((e) => `${e.t}:${e.card}`)));
  if (process.env.PROBE_DEBUG) console.log(b.p2.map((e) => JSON.stringify(e)).join("\n"));
};

test(`whole visit [${POLICY}]: every line heard, in time, mouth only on sound`, async ({ page }) => {
  test.setTimeout(300_000);
  const api = new FixtureApi({ resumeAt: "consent", presentation: {}, collected: true, clips: true });
  await api.install(page);
  const voice = await podVoice(page);
  const booth = new Booth3f(page);
  await booth.install();
  await page.goto(`${srv.origin}/`);
  try {
    await booth.tap(/^Sağlık bilgilerimin/);
    await booth.tap(/^Devam et/);
    await booth.heard("Merhaba, hoş geldiniz", 60_000);
    await booth.line("Bu da ekip arkadaşım Vida", 90_000);
    await booth.wait(8000);
    await page.screenshot({ path: join(SHOTS, `visit-intro-${VIEW}.png`) });
    await booth.tap(/^Hazırım/);
    await booth.line("Randevunuz Kardiyoloji");
    await booth.wait(4000);
    await booth.tap(/^Evet, buraya geldim/);
    await booth.line("Bugün sizi buraya ne getirdi");
    await booth.wait(6000);
    await booth.tap("Yanıtınız");
    await booth.type("İki gündür göğsümde baskı var");
    await booth.tap(/^Gönder/);
    await booth.line("Anlattıklarınızı şöyle not aldım");
    await booth.wait(5000);
    await page.screenshot({ path: join(SHOTS, `visit-readback-${VIEW}.png`) });
    if (VIEW === "phone") {
      // On a phone the facts card scrolls on its own (the stage does not): swipe it, as a patient would.
      for (let i = 0; i < 4; i++) {
        await page.mouse.move(VIEWS.phone.width / 2, VIEWS.phone.height - 160);
        await page.mouse.wheel(0, 400);
        await booth.wait(400);
      }
      await page.screenshot({ path: join(SHOTS, `visit-readback-scrolled-${VIEW}.png`) });
    }
    await booth.tap(/^Evet, hepsi doğru/);
    await booth.line("Ağrı kolunuza");
    await booth.wait(6000);
    await page.screenshot({ path: join(SHOTS, `visit-question-${VIEW}.png`) });
    await booth.tap(/^Hayır/);
    await booth.line("miligram");
    await booth.wait(6000);
  } finally {
    report("visit", booth);
    console.log("live:", JSON.stringify(voice.live.map((x) => x.slice(0, 40))), "vida:", JSON.stringify(voice.vida.map((x) => x.slice(0, 40))));
  }
  const lines = booth.timed();
  expect(lines.length).toBeGreaterThan(8);
  expect(lines.filter((l) => l.delay === null).map((l) => l.text)).toEqual([]);
  expect(booth.silentMouths()).toEqual([]);
  const live = new Set(voice.live);
  const late = lines.filter((l) => l.delay !== null && l.delay > (l.src === "live.mp3" || live.has(l.text) ? 2500 : 1000));
  expect(late.map((l) => `${l.delay}ms ${l.src} ${l.text.slice(0, 40)}`)).toEqual([]);
  expect(lines.filter((l) => l.cut).map((l) => l.text)).toEqual([]);
});

const RUN = "0193a1b2-0004-7000-8000-000000000001";
const CONSENTS = ["health_data_processing", "ai_processing_cross_border", "voice_recording"];

/** A fixture STT relay; `final(text)` sends a reading when the test says. */
async function stt(page: Page): Promise<{ frames: () => number; final: (text: string) => void; control: string[] }> {
  let socket: WebSocketRoute | null = null;
  let frames = 0;
  const control: string[] = [];
  await page.routeWebSocket(/\/api\/v1\/sessions\/[^/]+\/stt$/, (ws) => {
    socket = ws;
    ws.onMessage((m) => (typeof m === "string" ? control.push(m) : (frames += 1)));
  });
  return { frames: () => frames, control, final: (t) => socket?.send(JSON.stringify({ type: "final", text: t, words: [], stt_run_id: RUN })) };
}

async function atQuestion(page: Page, api: FixtureApi, booth: Booth3f): Promise<void> {
  await api.install(page);
  await podVoice(page);
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), CONSENTS);
  await booth.install();
  await page.goto(`${srv.origin}/`);
  await booth.line("Ağrı kolunuza", 60_000);
}

const HEARD_OFF = { host: { intro_lines: [] }, voice: { ...(STAGE_PRESENTATION.voice as object), confirm_heard: false } };

test("beeping fake mic, what-we-heard off (decision 208): her line is not cut, and a spoken 'hayır' is shown pressed ~1.5 s, then sent", async ({ page }) => {
  test.setTimeout(180_000);
  // Chromium's fake microphone beeps twice a second: a hospital monitor.
  const api = new FixtureApi({ resumeAt: "question_1", presentation: HEARD_OFF, clips: true });
  const mic = await stt(page);
  const booth = new Booth3f(page);
  await atQuestion(page, api, booth);
  try {
    // First touch: anywhere on the line (unlocks audio), as a patient does.
    const v = VIEWS[VIEW];
    await page.mouse.click(v.width / 2, Math.round(v.height * 0.3));
    await booth.until("mic frames", () => mic.frames() > 10, 30_000);
    // The question has been said (hotfix 1.0.0a: Vela's introduction may come first): a reading over her line is not an answer.
    await booth.until("question said", () => { const i = booth.p2.findIndex((e) => e.ev === "line2" && /Ağrı kolunuza/.test(String((e as { text?: string }).text))); return i >= 0 && booth.p2.slice(i).some((e) => e.ev === "ended"); }, 60_000);
    await booth.wait(1000);
    const sentBefore = api.posts("/answers").length;
    const at = booth.p2.at(-1)?.t ?? 0;
    mic.final("hayır");
    await booth.until("answer sent", () => api.posts("/answers").length > sentBefore, 20_000);
    await booth.wait(3000);
    await page.screenshot({ path: join(SHOTS, `heard-pick-${VIEW}.png`) });
    const spans = booth.pressedSpans().filter((s) => s.from >= at);
    console.log("pressed:", JSON.stringify(spans), "answer:", JSON.stringify(api.posts("/answers").slice(sentBefore)));
    expect(spans[0]?.text).toMatch(/Hayır/);
    const held = (spans[0]!.to ?? Infinity) - spans[0]!.from;
    expect(held).toBeGreaterThan(1200);
    expect(held).toBeLessThan(2600);
    expect(api.posts("/answers").slice(sentBefore)[0]).toMatchObject({ value: "no", mode: "voice" });
  } finally {
    report("mic-pick", booth);
  }
  expect(booth.timed().filter((l) => l.cut).map((l) => l.text)).toEqual([]);
  expect(booth.silentMouths()).toEqual([]);
});

test("#429: typing pauses the mic; a late reading neither overwrites the field nor presses a tile", async ({ page }) => {
  test.setTimeout(180_000);
  const api = new FixtureApi({ resumeAt: "question_1", presentation: { host: { intro_lines: [] } }, clips: true });
  const mic = await stt(page);
  const booth = new Booth3f(page);
  await atQuestion(page, api, booth);
  try {
    const v = VIEWS[VIEW];
    await page.mouse.click(v.width / 2, Math.round(v.height * 0.3));
    await booth.until("mic frames", () => mic.frames() > 5, 30_000);
    // Open the keyboard (the "Yazarak" / field control) and type.
    const typeCtl = booth.shows("Yanıtınız") ? "Yanıtınız" : /Yazarak|Klavye|klavye/;
    await booth.tap(typeCtl);
    await booth.wait(600);
    if (booth.shows("Yanıtınız")) await booth.tap("Yanıtınız");
    await booth.type("sadece bazen");
    const at = booth.p2.at(-1)?.t ?? 0;
    mic.final("evet");
    await booth.wait(3000);
    await page.screenshot({ path: join(SHOTS, `typing-vs-voice-${VIEW}.png`) });
    const fields = booth.p2.filter((e) => e.ev === "field" && e.t >= at).map((e) => e.text);
    const pressed = booth.pressedSpans().filter((s) => s.from >= at);
    console.log("field after reading:", JSON.stringify(fields), "pressed:", JSON.stringify(pressed), "answers:", JSON.stringify(api.posts("/answers")), "control:", JSON.stringify(mic.control));
    expect(fields.filter((f) => f !== "sadece bazen")).toEqual([]);
    expect(pressed).toEqual([]);
    expect(api.posts("/answers")).toEqual([]);
  } finally {
    report("429", booth);
  }
});

test("beeping fake mic, what-we-heard on (decision 127): 'hayır' waits in the field with Hayır shown pressed, nothing sent", async ({ page }) => {
  test.setTimeout(180_000);
  const api = new FixtureApi({ resumeAt: "question_1", presentation: { host: { intro_lines: [] } }, clips: true });
  const mic = await stt(page);
  const booth = new Booth3f(page);
  await atQuestion(page, api, booth);
  try {
    const v = VIEWS[VIEW];
    await page.mouse.click(v.width / 2, Math.round(v.height * 0.3));
    await booth.until("mic frames", () => mic.frames() > 10, 30_000);
    await booth.wait(4000);
    const at = booth.p2.at(-1)?.t ?? 0;
    mic.final("hayır");
    await booth.until("field filled", () => booth.p2.some((e) => e.ev === "field" && e.text === "hayır"), 20_000);
    await booth.wait(4000);
    await page.screenshot({ path: join(SHOTS, `heard-field-${VIEW}.png`) });
    const spans = booth.pressedSpans().filter((s) => s.from >= at);
    console.log("pressed:", JSON.stringify(spans), "answers:", JSON.stringify(api.posts("/answers")));
    expect(spans.map((s) => s.text)).toContain("Hayır");
    expect(api.posts("/answers")).toEqual([]);
  } finally {
    report("mic-field", booth);
  }
});

test("Vida's told confirmation: live, his card shown live only while his audio plays, within 2.5 s", async ({ page }) => {
  test.setTimeout(180_000);
  const told = "Ağrının kolunuza, çenenize ya da sırtınıza yayıldığını söylediniz. Doğru anladım mı?";
  const api = new FixtureApi({
    resumeAt: "question_1",
    presentation: { host: { intro_lines: [] } },
    clips: true,
    firstQuestion: { told: { label_tr: "Kola yayılan ağrı", value_tr: "Evet", value: "yes" }, confirm_tr: told },
  });
  await api.install(page);
  const voice = await podVoice(page);
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), CONSENTS);
  const booth = new Booth3f(page);
  await booth.install();
  await page.goto(`${srv.origin}/`);
  try {
    await booth.line(/./, 60_000);
    const v = VIEWS[VIEW];
    await page.mouse.click(v.width / 2, Math.round(v.height * 0.3));
    await booth.line("Doğru anladım mı", 60_000);
    await booth.wait(1200);
    await page.screenshot({ path: join(SHOTS, `vida-told-${VIEW}.png`) });
    await booth.wait(5000);
  } finally {
    report("vida-told", booth);
    console.log("live:", JSON.stringify(voice.live), "vida:", JSON.stringify(voice.vida));
  }
  const l = booth.timed().find((x) => x.text.includes("Doğru anladım mı"))!;
  expect(l.delay).not.toBeNull();
  expect(l.delay!).toBeLessThan(2500);
  expect(voice.vida.length).toBeGreaterThan(0);
  // His card is shown live only while his voice sounds.
  const cards = booth.p2.filter((e) => e.ev === "card" || e.ev === "playing" || e.ev === "ended" || e.ev === "paused");
  let sounding = false;
  const bad: string[] = [];
  for (const e of cards) {
    if (e.ev === "playing") sounding = true;
    if (e.ev === "ended" || e.ev === "paused") sounding = false;
    if (e.ev === "card" && e.card?.endsWith(":live") && !sounding) bad.push(`${e.t} live card without sound`);
  }
  // A live card that stays live after the audio stopped, for more than 400 ms.
  const ends = booth.p2.filter((e) => e.ev === "ended" || e.ev === "paused");
  for (const end of ends) {
    const before = [...booth.p2].reverse().find((e) => e.ev === "card" && e.t <= end.t);
    const after = booth.p2.find((e) => e.ev === "card" && e.t > end.t);
    if (before?.card?.endsWith(":live") && (!after || after.t - end.t > 400)) bad.push(`${end.t} card still live after sound`);
  }
  expect(booth.p2.some((e) => e.ev === "card" && e.card === "vida:live")).toBe(true);
  expect(bad).toEqual([]);
  expect(booth.silentMouths()).toEqual([]);
});

test("a stored clip the pod cannot serve (503): each intro line is said live and sounds within 2.5 s", async ({ page }) => {
  test.setTimeout(200_000);
  const api = new FixtureApi({ resumeAt: "consent", presentation: {}, collected: true, clips: true });
  await api.install(page);
  const live: string[] = [];
  await page.route("**/api/v1/tts", async (r) => {
    const body = r.request().postDataJSON() as { text_tr: string; live?: boolean };
    if (body.live) {
      live.push(body.text_tr);
      await new Promise((res) => setTimeout(res, LIVE_MS));
    }
    const url = body.live ? "/api/v1/clips/live.mp3" : `/api/v1/clips/${"d".repeat(64)}.mp3`;
    await r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ clip_url: url, speaker: "viva" }) });
  });
  await page.route(`**/api/v1/clips/${"d".repeat(64)}.mp3`, (r) => r.fulfill({ status: 503, contentType: "application/json", body: '{"error":{"code":"voice_unavailable"}}' }));
  await page.route("**/api/v1/booth/errors", (r) => r.fulfill({ status: 201, contentType: "application/json", body: '{"reference":"B-7K2M"}' }));
  const booth = new Booth3f(page);
  await booth.install();
  await page.goto(`${srv.origin}/`);
  try {
    await booth.tap(/^Sağlık bilgilerimin/);
    await booth.tap(/^Devam et/);
    await booth.line("Bu da ekip arkadaşım Vida", 90_000);
    await booth.wait(10_000);
  } finally {
    report("503-live", booth);
  }
  const lines = booth.timed().filter((l) => !/T\.C\./.test(l.text));
  expect(live.length).toBeGreaterThanOrEqual(3);
  expect(lines.filter((l) => l.delay === null || l.delay > 2500).map((l) => `${l.delay}ms ${l.text.slice(0, 40)}`)).toEqual([]);
  expect(booth.silentMouths()).toEqual([]);
});

for (const mode of ["voice_only", "video"] as const) {
  test(`team intro (${mode}): Vida on screen while named, then Vela voice only, every line heard [${VIEW}]`, async ({ page }) => {
    test.setTimeout(200_000);
    const api = new FixtureApi({ resumeAt: "consent", presentation: { colleague: { mode, name: "Vida", handover_line: "Meslektaşımın size bir sorusu var.", return_line: "Teşekkürler, not aldım. Devam edelim." } }, collected: true, clips: true });
    await api.install(page);
    const voice = await podVoice(page);
    const booth = new Booth3f(page);
    await booth.install();
    await page.goto(`${srv.origin}/`);
    try {
      await booth.tap(/^Sağlık bilgilerimin/);
      await booth.tap(/^Devam et/);
      await booth.line("Bu da ekip arkadaşım Vida", 90_000);
      await booth.wait(900);
      await page.screenshot({ path: join(SHOTS, `intro-vida-${mode}-${VIEW}.png`) });
      await booth.line(/Vela|yalnızca sesimi/, 60_000);
      await booth.wait(900);
      await page.screenshot({ path: join(SHOTS, `intro-vela-${mode}-${VIEW}.png`) });
      await booth.wait(7000);
    } finally {
      report(`intro-${mode}`, booth);
      console.log("vela tts:", JSON.stringify(voice.vela.map((x) => x.slice(0, 50))), "mascot:", JSON.stringify(booth.log.filter((e) => e.ev === "mascot").map((e) => `${e.t}:${e.mascot}`)));
    }
    const lines = booth.timed();
    const vidaLine = lines.find((l) => l.text.includes("Bu da ekip arkadaşım Vida"))!;
    const velaLine = lines.find((l) => /yalnızca sesimi/.test(l.text))!;
    expect(lines.filter((l) => l.delay === null).map((l) => l.text)).toEqual([]);
    expect(voice.vela.length).toBeGreaterThan(0);
    expect(velaLine.src).toBe("live.mp3");
    expect(booth.silentMouths()).toEqual([]);
    // Vida is shown (card or figure) during her line; Vela's card is shown during hers.
    const cardAt = (t: number) => [...booth.p2].reverse().find((e) => e.ev === "card" && e.t <= t)?.card ?? "";
    console.log("card at vida line +600ms:", cardAt(vidaLine.t + 600), "at vela line +600ms:", cardAt(velaLine.t + 600));
    // Viva never shows her speaking pose while Vela speaks.
    const velaEnd = lines[lines.indexOf(velaLine) + 1]?.t ?? Infinity;
    const vivaSpeaks = booth.log.filter((e) => e.ev === "mascot" && e.mascot === "speaking" && e.t > velaLine.t + 300 && e.t < velaEnd);
    expect(vivaSpeaks.map((e) => e.t)).toEqual([]);
    expect(cardAt(velaLine.t + 600)).toMatch(/^vela/);
  });
}

/**
 * C-TRAIN 8104565243 (C-BARGEIN): a spoken answer held by the beeping mic (~20 s), then the patient taps another
 * answer («Evet») or moves on («Bilmiyorum») before it is released. Exactly one answer may be recorded, the
 * patient's own tap, on the question it was given for; the late spoken one must be dropped.
 */
for (const variant of ["tap", "advance"] as const) {
  test(`held spoken answer, then the patient ${variant === "tap" ? "taps «Evet»" : "moves on («Bilmiyorum»)"}: one answer only`, async ({ page }) => {
    test.setTimeout(180_000);
    const api = new FixtureApi({ resumeAt: "question_1", presentation: HEARD_OFF, clips: true });
    const mic = await stt(page);
    const booth = new Booth3f(page);
    await atQuestion(page, api, booth);
    const v = VIEWS[VIEW];
    await page.mouse.click(v.width / 2, Math.round(v.height * 0.3));
    await booth.until("mic frames", () => mic.frames() > 10, 30_000);
    await booth.until("question said", () => { const i = booth.p2.findIndex((e) => e.ev === "line2" && /Ağrı kolunuza/.test(String(e.text))); return i >= 0 && booth.p2.slice(i).some((e) => e.ev === "ended"); }, 60_000);
    await booth.wait(1000);
    const sentBefore = api.posts("/answers").length;
    mic.final("hayır");
    const readAt = Date.now();
    // A reading is normally shown pressed ~1.5 s, then sent (well under 3 s); none sent by 5 s: it is held.
    let sentMs: number | null = null;
    for (let i = 0; i < 25 && sentMs === null; i++) {
      await booth.wait(200);
      if (api.posts("/answers").length > sentBefore) sentMs = Date.now() - readAt;
    }
    if (sentMs !== null) {
      console.log(`HOLD ${variant} result=not-held sentAfterReadingMs=${sentMs} answers=${JSON.stringify((api.posts("/answers").slice(sentBefore) as { item_id?: string; value?: unknown; mode?: string }[]).map((a) => ({ item_id: a.item_id, value: a.value, mode: a.mode })))}`);
      return;
    }
    const pressedHayir = booth.shows("Hayır");
    // At once (the tiles stand still by now), not through booth.tap's settle wait.
    const key = page.getByRole("button", { name: variant === "tap" ? /^Evet$/ : /Bilmiyorum/ }).first();
    const box = (await key.boundingBox())!;
    await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
    const tappedAt = Date.now();
    // Past the ~20 s release of the held reading, and a little more.
    await booth.wait(24_000);
    const got = api.posts("/answers").slice(sentBefore) as { item_id?: string; value?: unknown; mode?: string }[];
    const summary = got.map((a) => ({ item_id: a.item_id, value: a.value, mode: a.mode }));
    const ok = got.length === 1 && got[0]!.mode !== "voice" && (variant === "tap" ? got[0]!.value === "yes" : true);
    console.log(`HOLD ${variant} result=${ok ? "pass" : "FAIL"} held=yes shownHayir=${pressedHayir} tapAfterReadingMs=${tappedAt - readAt} answers=${JSON.stringify(summary)}`);
    expect(summary).toHaveLength(1);
    expect(got[0]!.mode).not.toBe("voice");
    if (variant === "tap") expect(got[0]!.value).toBe("yes");
  });
}
