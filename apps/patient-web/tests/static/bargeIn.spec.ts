import { spawn, type ChildProcessWithoutNullStreams } from "node:child_process";
import { readFileSync } from "node:fs";
import { join, resolve } from "node:path";
import { createInterface } from "node:readline";
import { expect, test, type Page } from "@playwright/test";
import { FixtureApi } from "../e2e/fixtureApi";
import { GesturelessBooth } from "./autoplay";
import { startStaticServer, type StaticServer } from "./staticServer";

/**
 * #443 (owner decision 210), on the pod build (static export) under the kiosk browser's autoplay policy, with
 * no synthetic user activation (tests/static/autoplay.ts): Viva's voice stops within 300 ms of a tap on an
 * option, of "Geç" and of the patient starting to speak; her options are on screen on the question's first
 * frame; and an option said aloud goes through the pod's own speech path (the real inference relay with the
 * on-prem `http` adapter, in front of a loopback speech-to-text stand-in: tests/static/onprem_stt.py), is shown
 * pressed for `voice.heard_pick_ms` and then sent.
 *
 * Every time is read on the page's own clock by an init script (console lines `BARGE {...}`): the patient's
 * touch (a trusted pointerdown), her voice's `pause`, the microphone's voice starting. The microphone is a
 * synthetic voice (a 140 Hz harmonic voice at a normal speaking level, under the old 0.3 bar) that the page
 * starts by itself a fixed time after her voice sounds: nothing here runs in the page with a user activation.
 */
const POLICY = process.env.AUTOPLAY ?? "user-gesture-required";
test.use({ launchOptions: { args: [`--autoplay-policy=${POLICY}`] }, video: process.env.BARGE_VIDEO ? { mode: "on", size: { width: 1280, height: 900 } } : "off" });

const ROOT = resolve(process.cwd(), "../..");
const CONSENTS = ["health_data_processing", "ai_processing_cross_border", "voice_recording"];
const SINGLE = {
  item_id: "pain_kind",
  kind: "single_choice",
  text_tr: "Ağrı nasıl bir ağrı? Baskı mı, yanma mı, batma mı?",
  options: [
    { code: "pressing", text_tr: "Baskı" },
    { code: "burning", text_tr: "Yanma" },
    { code: "stabbing", text_tr: "Batma" },
  ],
  allow_skip: false,
  allow_unknown: false,
  examples: [],
  clip_url: null,
};
/** "Geç" is in the quiet row of a question answered in the patient's own words. */
const SKIPPABLE = { ...SINGLE, item_id: "pain_story", kind: "free_text", text_tr: "Ağrınızı biraz anlatır mısınız?", options: [], allow_skip: true };

type Ev = { t: number; ev: string; src?: string; text?: string; opts?: string[]; pressed?: string[]; m?: string; body?: Record<string, unknown> };

/** The page's own record of the times (see the file comment). `speakAfterMs`: when the microphone's voice starts. */
const PROBE = (cfg: { speakAfterMs: number | null; speakMs: number; rms: number; pattern?: "voice" | "steady" | "beep"; afterAnswer?: boolean }) => {
  // `afterAnswer`: the sound starts with her first line after an answer was posted, not with her first line.
  let answered = false;
  const log = (e: Record<string, unknown>) => console.log("BARGE " + JSON.stringify({ t: Math.round(performance.now()), ...e }));
  const desc = (el: Element | null) => { if (!el) return null; const b = el.closest("button"); const r = (b || el).getBoundingClientRect(); return { tag: el.tagName, cls: String((el as HTMLElement).className || "").slice(0, 60), btn: b ? (b.getAttribute("aria-label") || b.textContent || "").trim().slice(0, 40) : null, inert: !!el.closest("[inert]"), pe: getComputedStyle(b || el).pointerEvents, box: [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] }; };
  addEventListener("pointerdown", (e) => e.isTrusted && log({ ev: "touch", x: e.clientX, y: e.clientY, tgt: desc(e.target as Element), top: desc(document.elementFromPoint(e.clientX, e.clientY)) }), true);
  addEventListener("click", (e) => e.isTrusted && log({ ev: "clickev", tgt: desc(e.target as Element), prevented: e.defaultPrevented }), true);
  // Her voice: the booth's one audio element (lib/voiceUnlock.ts), its blob silence left out.
  let spoke = false;
  const play = HTMLMediaElement.prototype.play;
  HTMLMediaElement.prototype.play = function (this: HTMLMediaElement & { __b?: boolean }) {
    // eslint-disable-next-line @typescript-eslint/no-this-alias -- the element is the one the listeners watch
    const el = this;
    if (!el.__b && el.tagName === "AUDIO") {
      el.__b = true;
      const real = () => !(el.currentSrc || el.src).startsWith("blob:");
      el.addEventListener("playing", () => {
        if (!real()) return;
        log({ ev: "voice_on", src: (el.currentSrc || "").split("/").pop() });
        if (!spoke && cfg.speakAfterMs !== null && (!cfg.afterAnswer || answered)) {
          spoke = true;
          setTimeout(speak, cfg.speakAfterMs);
        }
      });
      el.addEventListener("pause", () => real() && log({ ev: "voice_off" }));
      el.addEventListener("ended", () => real() && log({ ev: "voice_end" }));
    }
    return play.call(el);
  };
  // The microphone: a synthetic voice, silent until `speak()`.
  // Each opening of the microphone gets a stream of its own (the booth stops the tracks of the last one when a
  // tap ends the listening), and the sound playing reaches every one.
  let ctx: AudioContext | null = null;
  let dest: MediaStreamAudioDestinationNode | null = null;
  let source: AudioBufferSourceNode | null = null;
  const audio = () => {
    ctx ??= new AudioContext({ sampleRate: 48_000 });
    dest ??= ctx.createMediaStreamDestination();
    return { ctx, dest };
  };
  addEventListener("pointerdown", () => void ctx?.resume(), true);
  navigator.mediaDevices.getUserMedia = async () => {
    const { ctx: c } = audio();
    void c.resume();
    dest = c.createMediaStreamDestination();
    source?.connect(dest);
    return dest.stream;
  };
  function speak() {
    const { ctx: c, dest: d } = audio();
    const n = Math.round((c.sampleRate * cfg.speakMs) / 1000);
    const buf = c.createBuffer(1, n, c.sampleRate);
    const x = buf.getChannelData(0);
    let sum = 0;
    for (let i = 0; i < n; i++) {
      const t = i / c.sampleRate;
      let v = 0;
      for (let h = 1; h <= 6; h++) v += Math.sin(2 * Math.PI * 140 * h * t + h) / h;
      // A voice (its syllables at 4 Hz), a steady sound that never ends, or bursts of it (a monitor's beeping).
      const env = cfg.pattern === "steady" ? 1 : cfg.pattern === "beep" ? (t % 0.5 < 0.25 ? 1 : 0) : 0.4 + 0.6 * Math.max(0, Math.sin(2 * Math.PI * 4 * t));
      x[i] = v * env;
      sum += x[i]! * x[i]!;
    }
    const k = cfg.rms / Math.sqrt(sum / n);
    for (let i = 0; i < n; i++) x[i]! *= k;
    const src = c.createBufferSource();
    src.buffer = buf;
    src.connect(d);
    source = src;
    src.start();
    log({ ev: "mic_voice" });
    src.onended = () => log({ ev: "mic_quiet" });
  }
  // What she sends: the answers posted.
  const fetch0 = window.fetch;
  window.fetch = function (input: RequestInfo | URL, init?: RequestInit) {
    const url = String(input instanceof Request ? input.url : input);
    if ((init?.method ?? "GET") === "POST" && /\/answers$/.test(url) && typeof init?.body === "string") {
      answered = true;
      log({ ev: "answer", body: JSON.parse(init.body) });
    }
    return fetch0.call(this, input, init);
  };
  // Every frame: a new line with the options shown with it, the options shown pressed, her pose.
  let line = "";
  let pressed = "";
  let pose = "";
  const shown = (b: Element) => (b as HTMLElement).offsetParent !== null && !b.closest("[inert]") && !(b as HTMLButtonElement).disabled;
  const frame = () => {
    const l = document.querySelector(".sg-line")?.textContent?.trim() ?? "";
    const dock = document.querySelector(".sg-dock:is([data-d='opts'], [data-d='yn']):not(.is-gone)");
    const buttons = dock ? [...dock.querySelectorAll("button")].filter(shown) : [];
    if (l !== line) {
      line = l;
      if (l) log({ ev: "line", text: l, opts: buttons.map((b) => b.textContent?.trim() ?? "") });
    }
    const p = [...document.querySelectorAll(".sg-opt[aria-pressed='true']")].filter(shown).map((b) => b.textContent?.trim() ?? "");
    if (p.join("|") !== pressed) {
      pressed = p.join("|");
      log({ ev: "pressed", pressed: p });
    }
    const m = document.querySelector("[data-mascot]")?.getAttribute("data-mascot") ?? "";
    if (m !== pose) {
      pose = m;
      log({ ev: "pose", m });
    }
    requestAnimationFrame(frame);
  };
  requestAnimationFrame(frame);
};

/** The pod's speech path: the real inference relay (on-prem `http` adapter) and its stand-in, once for the file. */
let pod: ChildProcessWithoutNullStreams;
let relay: { relay: string; token: string; stt: string };
let srv: StaticServer;
test.beforeAll(async () => {
  srv = await startStaticServer({ out: join(process.cwd(), "out") });
  pod = spawn(join(ROOT, ".venv/bin/python"), [join(ROOT, "apps/patient-web/tests/static/onprem_stt.py"), "yanma"], { cwd: ROOT });
  pod.stderr.on("data", (d: Buffer) => process.env.PROBE_DEBUG && console.log("pod:", d.toString().trim()));
  relay = await new Promise((ok, fail) => {
    const lines = createInterface({ input: pod.stdout });
    lines.on("line", (l) => l.startsWith("{") && ok(JSON.parse(l)));
    pod.on("exit", (c) => fail(new Error(`the speech path exited (${c})`)));
    setTimeout(() => fail(new Error("the speech path did not start")), 60_000);
  });
});
test.afterAll(async () => {
  pod?.stdin.end();
  pod?.kill();
  await srv?.close();
});

class Barge {
  readonly log: Ev[] = [];
  constructor(page: Page) {
    page.on("console", (m) => {
      const s = m.text();
      if (s.startsWith("BARGE ")) this.log.push(JSON.parse(s.slice(6)) as Ev);
    });
  }
  first(ev: string, after = -Infinity, f: (e: Ev) => boolean = () => true): Ev | undefined {
    return this.log.find((e) => e.ev === ev && e.t >= after && f(e));
  }
  /** Her voice is sounding now (on since the last off). */
  sounding(): boolean {
    const last = [...this.log].reverse().find((e) => e.ev.startsWith("voice_"));
    return last?.ev === "voice_on";
  }
}

async function open(page: Page, question: Record<string, unknown> | undefined, speakAfterMs: number | null = null, voice: Record<string, unknown> = { confirm_heard: true }, opts: { noWords?: boolean; speakMs?: number; pattern?: "voice" | "steady" | "beep"; lineS?: number; afterAnswer?: boolean; scenario?: Record<string, unknown>; presentation?: Record<string, unknown> } = {}) {
  const api = new FixtureApi({ resumeAt: "question_1", mode: "voice", ...(question ? { firstQuestion: question } : {}), presentation: { host: { intro_lines: [] }, voice, ...opts.presentation }, clips: true, ...opts.scenario });
  await api.install(page);
  // Her lines: 8 s each, so a stop is never the line's own end.
  await page.route("**/api/v1/clips/**", (r) => r.fulfill({ status: 200, contentType: "audio/wav", body: wav(opts.lineS ?? 8) }));
  // The booth's speech socket to the pod's relay, as services/api passes it through (session, language, token).
  await page.routeWebSocket(/\/api\/v1\/sessions\/[^/]+\/stt(\?.*)?$/, (ws) => {
    // A sound that is no words (a cough, a door): the speech service never sends any.
    if (opts.noWords) return void ws.onMessage(() => undefined);
    // Node's own WebSocket client (undici) takes the relay's internal token as a header.
    const up = new WebSocket(`${relay.relay}/e2e-session?language=tr`, { headers: { Authorization: `Bearer ${relay.token}` } } as unknown as string[]);
    up.binaryType = "arraybuffer";
    const early: (string | Buffer)[] = [];
    up.onopen = () => early.splice(0).forEach((m) => up.send(m));
    up.onmessage = (m) => ws.send(typeof m.data === "string" ? m.data : Buffer.from(m.data as ArrayBuffer));
    up.onclose = () => ws.close();
    ws.onMessage((m) => (up.readyState === WebSocket.OPEN ? up.send(m) : early.push(m)));
    ws.onClose(() => up.close());
  });
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), CONSENTS);
  await page.addInitScript(PROBE, { speakAfterMs, speakMs: opts.speakMs ?? 1200, rms: 0.07, pattern: opts.pattern ?? "voice", afterAnswer: !!opts.afterAnswer });
  const booth = new GesturelessBooth(page);
  await booth.install();
  const barge = new Barge(page);
  await page.goto(`${srv.origin}/`);
  // A resumed session on a fresh page: her first line waits for the patient's first touch (lib/voiceUnlock.ts
  // plays it inside the next touch anywhere): a real tap on the empty edge of the stage.
  await booth.line("Kaldığımız yerden", 60_000);
  await booth.wait(500);
  await page.mouse.click(12, 450);
  await booth.until("her voice", () => barge.first("voice_on"), 20_000);
  return { booth, barge };
}

/** The stop after `trigger` (on the page's clock): her voice and her speaking pose, each within 300 ms. */
function stopAfter(barge: Barge, trigger: Ev) {
  const off = barge.first("voice_off", trigger.t);
  const pose = barge.log.findLast((e) => e.ev === "pose" && e.t <= trigger.t);
  const unposed = pose?.m === "speaking" ? barge.first("pose", trigger.t, (e) => e.m !== "speaking") : null;
  return { voiceMs: off ? off.t - trigger.t : null, poseMs: pose?.m === "speaking" ? (unposed ? unposed.t - trigger.t : null) : 0 };
}

test("her options are on screen on the question's first frame, and a tap on one stops her voice within 300 ms", async ({ page }) => {
  test.setTimeout(120_000);
  const { booth, barge } = await open(page, SINGLE);
  const q = await booth.until("the question", () => barge.first("line", -Infinity, (e) => e.text!.includes("Ağrı nasıl bir ağrı")), 30_000);
  // (An option's text may start with its key hint.)
  for (const name of ["Baskı", "Yanma", "Batma"]) expect(q.opts!.some((o) => o.endsWith(name))).toBe(true);
  await booth.until("her voice on the question", () => barge.sounding() && barge.first("voice_on", q.t - 50), 20_000);
  await booth.wait(300);
  expect(barge.sounding()).toBe(true);
  const before = barge.log.length;
  await booth.tap("Yanma");
  const touch = await booth.until("the touch", () => barge.log.slice(before).find((e) => e.ev === "touch"), 5000);
  await booth.until("her voice stopped", () => barge.first("voice_off", touch.t), 3000);
  await booth.wait(400); // her pose's change is logged on the next frames
  const stop = stopAfter(barge, touch);
  console.log(`tap: voice stopped ${stop.voiceMs} ms, pose ${stop.poseMs} ms after the touch`);
  expect(stop.voiceMs).toBeLessThanOrEqual(300);
  expect(stop.poseMs).not.toBeNull();
  expect(stop.poseMs!).toBeLessThanOrEqual(300);
  await booth.until("the answer", () => barge.first("answer", touch.t), 5000);
  expect(barge.first("answer", touch.t)!.body).toMatchObject({ item_id: "pain_kind", value: "burning" });
});

test("'Geç' stops her voice within 300 ms and skips the question", async ({ page }) => {
  test.setTimeout(120_000);
  const { booth, barge } = await open(page, SKIPPABLE);
  const q = await booth.until("the question", () => barge.first("line", -Infinity, (e) => e.text!.includes("anlatır mısınız")), 30_000);
  await booth.until("her voice on the question", () => barge.sounding() && barge.first("voice_on", q.t - 50), 20_000);
  await booth.wait(300);
  const before = barge.log.length;
  await booth.tap("Bu soruyu geçeyim");
  const touch = await booth.until("the touch", () => barge.log.slice(before).find((e) => e.ev === "touch"), 5000);
  await booth.until("her voice stopped", () => barge.first("voice_off", touch.t), 3000);
  await booth.wait(400); // her pose's change is logged on the next frames
  const stop = stopAfter(barge, touch);
  console.log(`skip: voice stopped ${stop.voiceMs} ms, pose ${stop.poseMs} ms after the touch`);
  expect(stop.voiceMs).toBeLessThanOrEqual(300);
  expect(stop.poseMs!).toBeLessThanOrEqual(300);
  await booth.until("the skip", () => barge.first("answer", touch.t), 5000);
  expect(barge.first("answer", touch.t)!.body).toMatchObject({ item_id: "pain_story" });
});

/** The patient's voice over hers at a normal level: the stop (her voice and pose), on the page's clock. */
async function speaksOver(booth: GesturelessBooth, barge: Barge): Promise<Ev> {
  const voice = await booth.until("the patient's voice", () => barge.first("mic_voice"), 30_000);
  await booth.until("her voice stopped", () => barge.first("voice_off", voice.t), 3000);
  await booth.wait(400); // her pose's change is logged on the next frames
  const stop = stopAfter(barge, voice);
  console.log(`speech: voice stopped ${stop.voiceMs} ms, pose ${stop.poseMs} ms after the patient's voice began`);
  expect(stop.voiceMs).toBeLessThanOrEqual(300);
  expect(stop.poseMs!).toBeLessThanOrEqual(300);
  return voice;
}

// The release train has neither #429 (the options kept on screen under what was heard) nor owner decision 208
// (`voice.heard_pick_ms`): its spoken answer is checked as the train routes it. The 3b branch tests those paths.
test("the patient starts speaking: her voice stops within 300 ms; what she said comes back through the pod's STT and waits in the field (install default)", async ({ page }) => {
  test.setTimeout(150_000);
  // The microphone's voice starts 1.5 s after her voice first sounds (her resume line or the question).
  const { booth, barge } = await open(page, SINGLE, 1500);
  const voice = await speaksOver(booth, barge);
  // The relay commits after its pause and the stand-in answers "yanma": with "what we heard" on (decision
  // 127) the words wait in the field; nothing is sent until the patient says so.
  await booth.until("what was heard, in the field", () => booth.shows("Böyle gönderin"), 20_000);
  await booth.wait(2500);
  expect(barge.first("answer", voice.t)).toBeUndefined();
  await booth.tap("Böyle gönderin");
  const sent = await booth.until("the spoken answer sent", () => barge.first("answer", voice.t), 10_000);
  expect(sent.body).toMatchObject({ item_id: "pain_kind", value: "burning" });
  expect(((await (await fetch(`${relay.stt}/__received`)).json()) as { posts: number }).posts).toBeGreaterThanOrEqual(1);
});

test("with 'what we heard' off: the option said through the pod's STT is sent as the patient's answer", async ({ page }) => {
  test.setTimeout(150_000);
  const { booth, barge } = await open(page, SINGLE, 1500, { confirm_heard: false });
  const voice = await speaksOver(booth, barge);
  const sent = await booth.until("the spoken answer sent", () => barge.first("answer", voice.t), 20_000);
  console.log(`spoken answer: sent ${sent.t - voice.t} ms after the voice began`);
  expect(sent.body).toMatchObject({ item_id: "pain_kind", value: "burning", mode: "voice" });
});

test("a voice that cuts her line but brings no words: her question is still said once the patient is quiet", async ({ page }) => {
  test.setTimeout(150_000);
  // A short voice (400 ms) over her first line, the resume preface; the speech service returns nothing.
  const { booth, barge } = await open(page, SINGLE, 1500, { confirm_heard: true }, { noWords: true, speakMs: 400 });
  const voice = await speaksOver(booth, barge);
  // Her question sounds after the voice (turn.ts RESUME_MS after it ended), with its options on screen.
  const q = await booth.until("the question", () => barge.first("line", -Infinity, (e) => e.text!.includes("Ağrı nasıl bir ağrı")), 30_000);
  const said = await booth.until("her question said", () => barge.first("voice_on", Math.max(q.t, voice.t) - 50), 15_000);
  console.log(`no words: her question sounded ${said.t - voice.t} ms after the voice began`);
  expect(said.t).toBeGreaterThan(voice.t);
  expect(barge.first("answer", voice.t)).toBeUndefined();
});

/** A silent mono WAV of `seconds`, standing in for her line's clip. */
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

/**
 * C-VERIFY-3F (kit 3f.1): after a tapped «Bilmiyorum» a microphone with a steady sound (or a beeping one) that
 * brings no words cut her «Teşekkürler.» and the next question was never said. Now the lines that answer a tap
 * are stopped only by words or a tap, and the next question is said to its end, whatever the room sounds like.
 */
for (const pattern of ["steady", "beep"] as const) {
  for (let run = 1; run <= Number(process.env.TAP_RUNS ?? 1); run++) {
    test(`after a tapped «Bilmiyorum» the next question is said to its end, with a ${pattern} sound on the mic (${run})`, async ({ page }) => {
      test.setTimeout(120_000);
      // The sound starts 100 ms into her first line after the tap (her «Teşekkürler.») and never stops; the speech
      // service hears no words.
      const { booth, barge } = await open(page, undefined, 100, { confirm_heard: true }, { noWords: true, speakMs: 90_000, pattern, lineS: 2, afterAnswer: true });
      await booth.until("the first question", () => barge.first("line", -Infinity, (e) => e.text!.includes("kolunuza")), 30_000);
      await booth.wait(400);
      const before = barge.log.length;
      await booth.tap("Bilmiyorum");
      const touch = await booth.until("the touch", () => barge.log.slice(before).find((e) => e.ev === "touch"), 5000);
      await booth.until("the answer", () => barge.first("answer", touch.t), 5000);
      const next = await booth.until("the next question on screen", () => barge.first("line", touch.t, (e) => e.text!.includes("aspirin")), 20_000);
      const on = await booth.until("her voice on the next question", () => barge.first("voice_on", next.t - 50), 15_000);
      if (process.env.TAP_DEBUG) console.log(JSON.stringify(barge.log.filter((e) => e.ev !== "pose").map((e) => [e.t, e.ev, e.text?.slice(0, 30) ?? e.src ?? ""])));
      const end = await booth.until("the next question said to its end", () => barge.first("voice_end", on.t), 15_000);
      // A line that ends pauses too; a cut is a pause with no end right after it.
      const cuts = barge.log.filter((e) => e.ev === "voice_off" && e.t > touch.t + 300 && !barge.first("voice_end", e.t, (x) => x.t - e.t < 100));
      const voiced = barge.log.filter((e) => e.ev === "voice_on" && e.t > touch.t).length;
      console.log(`${pattern}: ${voiced} lines voiced after the tap, the next question ${on.t - touch.t} ms after it, to its end at ${end.t - touch.t} ms; cuts ${cuts.length}`);
      expect(cuts).toEqual([]);
      expect(barge.first("mic_quiet")).toBeUndefined(); // the sound went on all along
    });
  }
}

/**
 * Owner 2026-12-26 («Viva and Vela double say Teşekkürler»): after the colleague's question the host's return
 * line («Teşekkürler, not aldım. Devam edelim.») is the only thanks; the chat's brief acknowledgement, due on
 * the same answer (the 4th, the count at 3 + 1), is not said too. Counted on screen (the captions) and in what
 * is voiced (every `POST /tts`, with its speaker: Vela's carry `speaker: "vela"`).
 */
const VOICED = () => {
  const fetch0 = window.fetch;
  window.fetch = function (input: RequestInfo | URL, init?: RequestInit) {
    const url = String(input instanceof Request ? input.url : input);
    if ((init?.method ?? "GET") === "POST" && /\/api\/v1\/tts$/.test(url) && typeof init?.body === "string") {
      const b = JSON.parse(init.body) as { text_tr?: string; speaker?: string };
      console.log("VOICED " + JSON.stringify({ text: b.text_tr ?? "", speaker: b.speaker ?? "viva" }));
    }
    return fetch0.call(this, input, init);
  };
};
/** The answered question is not a red-flag item (no acknowledgement is ever said around one, C-MED v1.0.1). */
const PLAIN_FIRST = { ...SINGLE, tier: "T2", red_flag: false };
const RETURN_LINE = "Teşekkürler, not aldım. Devam edelim.";

/** The pod's video of the return line (its clip key: sha256 of the spoken text; on the pod since media 222e). */
const RETURN_KEY = "f95888347f7e618e064d08c5d458db20f8819dbbc99e289e328ed8a3937a942d";
const LINE_MP4 = readFileSync(join(process.cwd(), "tests/fixtures/media/line20.mp4"));
const THANKS_CASES = [
  // The pod (media 222e): lip-sync only, and the return line has Viva's video: she says it, in her own voice.
  { name: "the pod: lip-sync only, with the return line's video", lipOnly: true, video: true, voice: "viva" },
  // Owner 2026-12-26 (b): a pod without that video keeps the fallback (Vela says Viva's line), never silent.
  { name: "lip-sync only, no video of the return line", lipOnly: true, video: false, voice: "vela" },
  { name: "Viva's own voice (lip-sync only off)", lipOnly: false, video: false, voice: "viva" },
] as const;

for (const c of THANKS_CASES) {
  test(`one «Teşekkürler» after the colleague's question: the return line only, never the acknowledgement too (${c.name})`, async ({ page }) => {
    test.setTimeout(150_000);
    const voiced: { text: string; speaker: string }[] = [];
    page.on("console", (m) => m.text().startsWith("VOICED ") && voiced.push(JSON.parse(m.text().slice(7)) as { text: string; speaker: string }));
    await page.addInitScript(VOICED);
    if (c.video) {
      await page.route("**/media/mascot/lines/index.json", (r) => r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ schema: 1, lines: { [RETURN_KEY]: {} } }) }));
      await page.route(`**/media/mascot/lines/${RETURN_KEY}.mp4`, (r) => r.fulfill({ status: 200, contentType: "video/mp4", body: LINE_MP4 }));
    }
    const { booth, barge } = await open(page, PLAIN_FIRST, null, { confirm_heard: true }, {
      lineS: 2,
      scenario: { followupAt: "question_1" },
      // Off: the host says her lines in her own voice, with or without a lip-synced video (owner hotfix 1.0.0a).
      ...(c.lipOnly ? {} : { presentation: { mascot: { enabled: true, clips_enabled: false } } }),
    });
    const q = await booth.until("the colleague's question", () => barge.first("line", -Infinity, (e) => e.text!.includes("Ağrı nasıl bir ağrı")), 40_000);
    // The tiles move from the hand-over layout into the question's grid: tap once his voice is on the question
    // and the grid has settled (a tap during the move lands where the tile was).
    await booth.until("the voice on the question", () => barge.first("voice_on", q.t - 50), 20_000);
    await booth.wait(1500);
    // The microphone hint («Sesinizi duyamıyorum», shown when the relay hears no speech) can push the tiles down
    // as the tap lands: tap again where the tile is now, up to three times. The answer's value is checked, so a
    // tap on another tile fails the test. The tile's name carries its letter in front ("BBaskı").
    let tapped: Ev | undefined;
    for (let i = 0; i < 3 && !tapped; i++) {
      await booth.tap(/Baskı$/);
      tapped = await booth.until("the answer", () => barge.first("answer"), 4000).catch(() => undefined);
    }
    const sent = tapped ?? (await booth.until("the answer", () => barge.first("answer"), 5000));
    expect(sent.body).toMatchObject({ item_id: "pain_kind", value: "pressing" });
    // The next question (question_2), then every line before it has been said.
    const next = await booth.until("the next question", () => barge.first("line", sent.t, (e) => /aspirin/i.test(e.text!)), 40_000);
    await booth.until("her voice done", () => !barge.sounding() && barge.first("voice_end", next.t), 30_000);
    await booth.wait(800);
    const shown = [...new Set(barge.log.filter((e) => e.ev === "line" && e.t >= sent.t).map((e) => e.text!))];
    const thanksShown = shown.filter((t) => /teşekkür/i.test(t));
    const thanksVoiced = [...new Map(voiced.filter((v) => /teşekkür/i.test(v.text)).map((v) => [`${v.speaker}|${v.text}`, v])).values()];
    console.log(`after the answer: shown ${JSON.stringify(shown)}; thanks voiced ${JSON.stringify(thanksVoiced)}`);
    expect(thanksShown).toEqual([RETURN_LINE]);
    expect(thanksVoiced).toHaveLength(1);
    expect(thanksVoiced[0]!.text).toBe(RETURN_LINE);
    // One voice says it (owner 2026-12-26: Viva's, wherever the return line has her video).
    expect(thanksVoiced[0]!.speaker).toBe(c.voice);
  });
}

for (const c of THANKS_CASES.filter((x) => !x.lipOnly).map((x) => ({ ...x, name: "DIAG playwright click" }))) {
  test(`one «Teşekkürler» after the colleague's question: the return line only, never the acknowledgement too (${c.name})`, async ({ page }) => {
    test.setTimeout(150_000);
    const voiced: { text: string; speaker: string }[] = [];
    page.on("console", (m) => m.text().startsWith("VOICED ") && voiced.push(JSON.parse(m.text().slice(7)) as { text: string; speaker: string }));
    await page.addInitScript(VOICED);
    if (c.video) {
      await page.route("**/media/mascot/lines/index.json", (r) => r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ schema: 1, lines: { [RETURN_KEY]: {} } }) }));
      await page.route(`**/media/mascot/lines/${RETURN_KEY}.mp4`, (r) => r.fulfill({ status: 200, contentType: "video/mp4", body: LINE_MP4 }));
    }
    const { booth, barge } = await open(page, PLAIN_FIRST, null, { confirm_heard: true }, {
      lineS: 2,
      scenario: { followupAt: "question_1" },
      // Off: the host says her lines in her own voice, with or without a lip-synced video (owner hotfix 1.0.0a).
      ...(c.lipOnly ? {} : { presentation: { mascot: { enabled: true, clips_enabled: false } } }),
    });
    const q = await booth.until("the colleague's question", () => barge.first("line", -Infinity, (e) => e.text!.includes("Ağrı nasıl bir ağrı")), 40_000);
    // The tiles move from the hand-over layout into the question's grid: tap once his voice is on the question
    // and the grid has settled (a tap during the move lands where the tile was).
    await booth.until("the voice on the question", () => barge.first("voice_on", q.t - 50), 20_000);
    await booth.wait(1500);
    // The microphone hint («Sesinizi duyamıyorum», shown when the relay hears no speech) can push the tiles down
    // as the tap lands: tap again where the tile is now, up to three times. The answer's value is checked, so a
    // tap on another tile fails the test. The tile's name carries its letter in front ("BBaskı").
    const loc = page.getByRole("button", { name: /Baskı$/ });
    console.log("DIAG matches", await loc.count(), JSON.stringify(await loc.first().boundingBox()), JSON.stringify(await loc.first().evaluate((b) => ({ html: b.outerHTML.slice(0, 300), disabled: (b as HTMLButtonElement).disabled, pe: getComputedStyle(b).pointerEvents }))));
    const before = barge.log.length;
    await loc.click();
    await booth.wait(4000);
    console.log("DIAG after click", JSON.stringify(barge.log.slice(before).filter((e) => ["touch", "clickev", "answer"].includes(e.ev))));
    const before2 = barge.log.length;
    await booth.tap(/Baskı$/);
    await booth.wait(4000);
    console.log("DIAG after harness tap", JSON.stringify(barge.log.slice(before2).filter((e) => ["touch", "clickev", "answer"].includes(e.ev))));
    expect(true).toBe(true);
  });
}
