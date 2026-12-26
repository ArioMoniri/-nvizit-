// Lip-sync playback, before and after (apps/patient-web/src/lib/voiceClock.ts): the start delay (voice heard ->
// first moving lip frame shown) and the A/V offset (|video time - voice time| while both play), on real line
// videos and their voice clips, in headless Chromium under kiosk-like conditions (gateway latency, 4x CPU).
//   "before": the line video's element is made when the line starts, and video and voice play on their own clocks
//   "after":  the video loaded ahead (the turn's preload), then slaved to the voice (followVoice)
// Run from apps/patient-web (for playwright and typescript):
//   node ../../scripts/media/lipsync_measure.cjs <lines dir> <re-encoded lines dir> <clips dir> <out.json> [n]
const { chromium } = require(require.resolve("playwright", { paths: [process.cwd()] }));
const ts = require(require.resolve("typescript", { paths: [process.cwd()] }));
const fs = require("fs");
const path = require("path");
const [origDir, remuxDir, clipsDir, outFile, nArg] = process.argv.slice(2);
const N = Number(nArg || 12);
const LATENCY_MS = 180; // first byte from the pod gateway, measured order of the booth on site
const clockTs = fs.readFileSync(path.join(__dirname, "../../apps/patient-web/src/lib/voiceClock.ts"), "utf8");
const clockJs = ts.transpileModule(clockTs, { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 } }).outputText;
const clock = `window.VC=(function(){var exports={};${clockJs};return exports;})();`;

const keys = fs.readdirSync(origDir).filter((f) => f.endsWith(".mp4")).map((f) => f.slice(0, 64)).filter((k) => fs.existsSync(path.join(clipsDir, `${k}.mp3`))).sort().slice(0, N);

async function run(mode, dir) {
  const browser = await chromium.launch({ args: ["--autoplay-policy=no-user-gesture-required"] });
  const page = await browser.newPage();
  const cdp = await page.context().newCDPSession(page);
  await cdp.send("Emulation.setCPUThrottlingRate", { rate: 4 });
  await page.route("http://pod.test/**", async (route) => {
    const url = new URL(route.request().url());
    if (url.pathname === "/index.html") return route.fulfill({ status: 200, body: "<!doctype html><body></body>", headers: { "content-type": "text/html" } });
    const file = url.pathname.startsWith("/v/") ? path.join(dir, url.pathname.slice(3)) : path.join(clipsDir, url.pathname.slice(3));
    await new Promise((r) => setTimeout(r, LATENCY_MS));
    const body = fs.readFileSync(file);
    await route.fulfill({ status: 200, body, headers: { "content-type": file.endsWith(".mp4") ? "video/mp4" : "audio/mpeg", "accept-ranges": "bytes", "cache-control": "no-store" } });
  });
  await page.goto("http://pod.test/index.html");
  await page.addScriptTag({ content: clock });
  const results = [];
  for (const key of keys) {
    const r = await page.evaluate(
      async ({ key, mode }) => {
        const voice = new Audio();
        const video = document.createElement("video");
        video.muted = true;
        video.playsInline = true;
        video.preload = "auto";
        video.width = 360;
        document.body.replaceChildren(video);
        const t = { voice: null, lips: null };
        const offsets = [];
        let done = false;
        const sample = () => {
          if (done) return;
          if (!voice.paused && !video.paused && voice.currentTime > 0.2) offsets.push(Math.abs(video.currentTime - voice.currentTime));
          requestAnimationFrame(sample);
        };
        voice.addEventListener("playing", () => (t.voice ??= performance.now()), { once: true });
        // The first lip frame shown after the voice is heard, with the video's time moving (not the poster frame).
        const firstFrame = () =>
          video.requestVideoFrameCallback(function seen(_now, meta) {
            if (t.voice !== null && meta.mediaTime > 0.02) t.lips ??= performance.now();
            else video.requestVideoFrameCallback(seen);
          });
        if (mode === "after") {
          // Loaded while the previous line is said (turn preload), then slaved to the voice's clock.
          video.src = `http://pod.test/v/${key}.mp4`;
          await new Promise((r) => video.addEventListener("canplaythrough", r, { once: true }));
          firstFrame();
          window.VC.followVoice(video, voice, () => (t.late = true));
          voice.src = `http://pod.test/c/${key}.mp3`;
          void voice.play();
        } else {
          // Today: the line video's element is made when the line starts, and both play on their own clocks.
          voice.src = `http://pod.test/c/${key}.mp3`;
          video.src = `http://pod.test/v/${key}.mp4`;
          firstFrame();
          void voice.play();
          void video.play();
        }
        requestAnimationFrame(sample);
        await new Promise((r) => voice.addEventListener("ended", r, { once: true }));
        done = true;
        offsets.sort((a, b) => a - b);
        const q = (p) => (offsets.length ? offsets[Math.min(offsets.length - 1, Math.floor(p * offsets.length))] : null);
        return { start_delay_ms: t.lips !== null && t.voice !== null ? Math.round(t.lips - t.voice) : null, offset_p50_ms: Math.round(q(0.5) * 1000), offset_p95_ms: Math.round(q(0.95) * 1000), offset_max_ms: Math.round(q(1) * 1000), late: !!t.late };
      },
      { key, mode },
    );
    results.push({ key: key.slice(0, 12), ...r });
  }
  await browser.close();
  return results;
}

(async () => {
  const before = await run("before", origDir);
  const after = await run("after", remuxDir);
  const afterOrig = await run("after", origDir);
  const med = (xs) => { const s = xs.filter((x) => x !== null).sort((a, b) => a - b); return s.length ? s[Math.floor(s.length / 2)] : null; };
  const max = (xs) => Math.max(...xs.filter((x) => x !== null));
  const sum = (rs) => ({ lines: rs.length, start_delay_ms_median: med(rs.map((r) => r.start_delay_ms)), start_delay_ms_max: max(rs.map((r) => r.start_delay_ms)), offset_p95_ms_median: med(rs.map((r) => r.offset_p95_ms)), offset_max_ms_max: max(rs.map((r) => r.offset_max_ms)), late: rs.filter((r) => r.late).length });
  const out = { conditions: { latency_ms: LATENCY_MS, cpu_throttle: 4 }, before: sum(before), after: sum(after), after_original_files: sum(afterOrig), lines: { before, after, after_original_files: afterOrig } };
  fs.writeFileSync(outFile, JSON.stringify(out, null, 1));
  console.log(JSON.stringify({ before: out.before, after: out.after, after_original_files: out.after_original_files }));
})();
