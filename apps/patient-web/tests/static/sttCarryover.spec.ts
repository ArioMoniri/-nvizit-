import { spawn, type ChildProcessWithoutNullStreams } from "node:child_process";
import { join, resolve } from "node:path";
import { createInterface } from "node:readline";
import { expect, test, type Page } from "@playwright/test";
import { FixtureApi } from "../e2e/fixtureApi";
import { GesturelessBooth } from "./autoplay";
import { startStaticServer, type StaticServer } from "./staticServer";

/**
 * #472 (owner report, kit 3f), on the pod build with the pod's own speech path (the real inference relay with
 * the on-prem `http` adapter and the loopback stand-in, tests/static/onprem_stt.py): the patient speaks, opens
 * the keyboard while still speaking, the words come into the field (the pod's speech service sends them once the
 * patient stops), the patient edits them and sends. Real input only (mouse and keyboard); the microphone is a
 * synthetic voice the page starts itself; the field is read through the console (no query in the page).
 */
test.use({ launchOptions: { args: ["--autoplay-policy=user-gesture-required"] } });
const ROOT = resolve(process.cwd(), "../..");
const CONSENTS = ["health_data_processing", "ai_processing_cross_border", "voice_recording"];
const SAID = "iki gündür göğsümde baskı";
const STORY = { item_id: "pain_story", kind: "free_text", text_tr: "Ağrınızı biraz anlatır mısınız?", options: [], allow_skip: false, allow_unknown: false, examples: [], clip_url: null };

const PROBE = () => {
  const log = (e: Record<string, unknown>) => console.log("CARRY " + JSON.stringify({ t: Math.round(performance.now()), ...e }));
  let spoke = false;
  const play = HTMLMediaElement.prototype.play;
  HTMLMediaElement.prototype.play = function (this: HTMLMediaElement & { __c?: boolean }) {
    // eslint-disable-next-line @typescript-eslint/no-this-alias -- the element the listener watches
    const el = this;
    if (!el.__c && el.tagName === "AUDIO") {
      el.__c = true;
      el.addEventListener("ended", () => {
        if (spoke || (el.currentSrc || el.src).startsWith("blob:")) return;
        spoke = true;
        setTimeout(speak, 600);
      });
    }
    return play.call(el);
  };
  let ctx: AudioContext | null = null;
  let dest: MediaStreamAudioDestinationNode | null = null;
  const audio = () => {
    ctx ??= new AudioContext({ sampleRate: 48_000 });
    dest ??= ctx.createMediaStreamDestination();
    return { c: ctx, d: dest };
  };
  addEventListener("pointerdown", () => void ctx?.resume(), true);
  navigator.mediaDevices.getUserMedia = async () => {
    const { c, d } = audio();
    void c.resume();
    return d.stream;
  };
  function speak() {
    const { c, d } = audio();
    const n = Math.round(c.sampleRate * 1.6);
    const buf = c.createBuffer(1, n, c.sampleRate);
    const x = buf.getChannelData(0);
    for (let i = 0; i < n; i++) {
      const t = i / c.sampleRate;
      let v = 0;
      for (let h = 1; h <= 6; h++) v += Math.sin(2 * Math.PI * 140 * h * t + h) / h;
      x[i] = 0.05 * v * (0.4 + 0.6 * Math.max(0, Math.sin(2 * Math.PI * 4 * t)));
    }
    const src = c.createBufferSource();
    src.buffer = buf;
    src.connect(d);
    src.start();
    log({ ev: "mic_voice" });
  }
  const fetch0 = window.fetch;
  window.fetch = function (input: RequestInfo | URL, init?: RequestInit) {
    const url = String(input instanceof Request ? input.url : input);
    if ((init?.method ?? "GET") === "POST" && /\/(answers|narrative|interpret)$/.test(url) && typeof init?.body === "string") log({ ev: "sent", body: init.body });
    return fetch0.call(this, input, init);
  };
  let value: string | null = null;
  const frame = () => {
    const f = document.querySelector<HTMLTextAreaElement | HTMLInputElement>("textarea, input[type=text]");
    const v = f && f.offsetParent !== null ? f.value : null;
    if (v !== value) {
      value = v;
      log({ ev: "field", value: v });
    }
    requestAnimationFrame(frame);
  };
  requestAnimationFrame(frame);
};

let pod: ChildProcessWithoutNullStreams;
let relay: { relay: string; token: string; stt: string };
let srv: StaticServer;
test.beforeAll(async () => {
  srv = await startStaticServer({ out: join(process.cwd(), "out") });
  pod = spawn(join(ROOT, ".venv/bin/python"), [join(ROOT, "apps/patient-web/tests/static/onprem_stt.py"), SAID], { cwd: ROOT });
  relay = await new Promise((ok, fail) => {
    createInterface({ input: pod.stdout }).on("line", (l) => l.startsWith("{") && ok(JSON.parse(l)));
    pod.on("exit", (c) => fail(new Error(`the speech path exited (${c})`)));
    setTimeout(() => fail(new Error("the speech path did not start")), 60_000);
  });
});
test.afterAll(async () => {
  pod?.stdin.end();
  pod?.kill();
  await srv?.close();
});

type Ev = { t: number; ev: string; value?: string | null; body?: string };
async function open(page: Page) {
  await new FixtureApi({ resumeAt: "question_1", mode: "voice", firstQuestion: STORY, presentation: { host: { intro_lines: [] }, voice: { confirm_heard: true }, hearing: { prompts: false } }, clips: true }).install(page);
  await page.routeWebSocket(/\/api\/v1\/sessions\/[^/]+\/stt(\?.*)?$/, (ws) => {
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
  await page.addInitScript(PROBE);
  const booth = new GesturelessBooth(page);
  await booth.install();
  const log: Ev[] = [];
  page.on("console", (m) => m.text().startsWith("CARRY ") && log.push(JSON.parse(m.text().slice(6)) as Ev));
  await page.goto(`${srv.origin}/`);
  await booth.line("Kaldığımız yerden", 60_000);
  await booth.wait(500);
  await page.mouse.click(12, 450);
  return { booth, log };
}

test("#472: speak, open the keyboard while speaking, the words come into the field, edit them, send", async ({ page }) => {
  test.setTimeout(120_000);
  const { booth, log } = await open(page);
  const voice = await booth.until("the patient's voice", () => log.find((e) => e.ev === "mic_voice"), 40_000);
  // Mid-speech (the pod's speech service has sent nothing yet): the keyboard.
  // Half a second into what the patient says (the booth hears a voice), while still speaking.
  await booth.wait(500);
  await page.mouse.click(...(await keyAt(booth, "Yazarak yanıtla")));
  const filled = await booth.until("the words in the field", () => log.find((e) => e.ev === "field" && e.value === SAID), 20_000);
  expect(log.filter((e) => e.ev === "sent")).toEqual([]);
  // The patient edits at the end of the field and sends.
  await page.keyboard.press("End");
  await page.keyboard.type(" var");
  await booth.until("the edit", () => log.find((e) => e.ev === "field" && e.value === `${SAID} var`), 5000);
  await booth.tap(/gönder/i);
  const sent = await booth.until("sent", () => log.find((e) => e.ev === "sent" && e.body!.includes(`${SAID} var`)), 10_000);
  console.log(`field filled ${filled.t - voice.t} ms after the voice began; sent ${sent.t - filled.t} ms later`);
  expect(((await (await fetch(`${relay.stt}/__received`)).json()) as { posts: number }).posts).toBeGreaterThanOrEqual(1);
});

/** The centre of the control named `name`, from the probe's button list (a real click follows). */
async function keyAt(booth: GesturelessBooth, name: string): Promise<[number, number]> {
  const b = await booth.until(`button ${name}`, () => (booth as unknown as { buttons: { n: string; x: number; y: number }[] }).buttons.find((x) => x.n === name), 10_000);
  return [b.x, b.y];
}
