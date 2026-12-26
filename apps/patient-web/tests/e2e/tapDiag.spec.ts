import { expect, test, type WebSocketRoute } from "@playwright/test";
import { FixtureApi, type Scenario } from "./fixtureApi";

// PROOF ONLY (C-UI): why the 700 ms option-grid tap and the portrait mic tap post nothing on H1. Never merged.
const CONSENTS = ["health_data_processing", "ai_processing_cross_border"];
const GRID = { item_id: "pain_kind", kind: "single_choice", label_tr: "Ağrı nasıl bir ağrı", tier: "T2", red_flag: false, allow_unknown: true, options: [
  { code: "pressing", text_tr: "Baskı" }, { code: "burning", text_tr: "Yanma" }, { code: "throbbing", text_tr: "Zonklama" }, { code: "stabbing", text_tr: "Batma" }, { code: "squeezing", text_tr: "Sıkışma" }] };
const posts = (api: FixtureApi) => api.calls.filter((c) => c.method === "POST" && /answers$/.test(c.path));

test("DIAG 700ms: the first card's animations and moves from its appearance, and when a tap first posts", async ({ browser }) => {
  test.setTimeout(120_000);
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 }, deviceScaleFactor: 1, hasTouch: true, locale: "tr-TR", serviceWorkers: "block" });
  const page = await ctx.newPage();
  const api = new FixtureApi({ resumeAt: "question_1", firstQuestion: GRID, presentation: { host: { intro_lines: [] } }, collected: true } as Scenario);
  await api.install(page);
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), CONSENTS);
  await page.addInitScript(() => {
    const w = window as unknown as { __log: unknown[]; __t0: number | null };
    w.__log = []; w.__t0 = null;
    const frame = () => {
      const card = document.querySelector<HTMLElement>(".sg-dock .sg-opt:not(.sg-opt--quiet)");
      if (card) {
        const now = performance.now();
        if (w.__t0 === null) w.__t0 = now;
        const t = Math.round(now - w.__t0);
        if (t < 3200) {
          const anims: string[] = [];
          for (let el: Element | null = card; el && !el.classList.contains("stg"); el = el.parentElement)
            for (const a of el.getAnimations()) {
              const tm = a.effect?.getComputedTiming();
              const nm = (a as unknown as { animationName?: string; transitionProperty?: string }).animationName ?? (a as unknown as { transitionProperty?: string }).transitionProperty ?? "?";
              anims.push(`${el === card ? "CARD" : (el.className || el.tagName).toString().split(" ")[0]}:${nm}:${a.playState}:${Math.round(Number(a.currentTime ?? -1))}/${Math.round(Number(tm?.endTime ?? -1))}${a.pending ? ":pending" : ""}`);
            }
          const r = card.getBoundingClientRect();
          const op = card.offsetParent?.getBoundingClientRect();
          w.__log.push({ t, el: card.textContent?.trim(), gbcr: [Math.round(r.left), Math.round(r.top)], lay: op ? [Math.round(op.left + card.offsetLeft), Math.round(op.top + card.offsetTop)] : null, cols: document.querySelector(".sg-grid")?.getAttribute("data-cols"), anims });
        }
      }
      requestAnimationFrame(frame);
    };
    requestAnimationFrame(frame);
  });
  await page.goto("/");
  const sel = ".sg-dock .sg-opt:not(.sg-opt--quiet) >> nth=0";
  await expect(page.locator(sel)).toBeVisible({ timeout: 60_000 });
  const tries: string[] = [];
  for (let k = 0; k < 14 && posts(api).length === 0; k++) {
    const t = await page.evaluate(() => Math.round(performance.now() - ((window as unknown as { __t0: number }).__t0)));
    if (t < 500) { await page.waitForTimeout(500 - t); continue; }
    const b = (await page.locator(sel).boundingBox())!;
    await page.touchscreen.tap(b.x + b.width / 2, b.y + b.height / 2);
    await page.waitForTimeout(250);
    tries.push(`tap@${t}ms→${posts(api).length ? "POSTED" : "none"}`);
  }
  const log = (await page.evaluate(() => (window as unknown as { __log: { t: number; anims: string[]; gbcr: number[]; lay: number[] | null; cols: string }[] }).__log));
  let last = "";
  for (const l of log) {
    const s = JSON.stringify({ gbcr: l.gbcr, lay: l.lay, cols: l.cols, anims: l.anims });
    if (s !== last) console.log(`DIAG700 t=${l.t} ${s}`);
    last = s;
  }
  console.log(`DIAG700 TRIES ${tries.join(" ")}`);
  await ctx.close();
});

test("DIAG mic portrait: the top tile's centre each frame for 1.2 s after the mic card is asked for", async ({ browser }) => {
  test.setTimeout(120_000);
  const ctx = await browser.newContext({ viewport: { width: 1080, height: 1920 }, deviceScaleFactor: 1, hasTouch: true, locale: "tr-TR", serviceWorkers: "block", permissions: ["microphone"] });
  const page = await ctx.newPage();
  const api = new FixtureApi({ resumeAt: "question_1", firstQuestion: GRID, presentation: { host: { intro_lines: [] } }, collected: true } as Scenario);
  await api.install(page);
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), [...CONSENTS, "voice_recording"]);
  await page.addInitScript(() => { navigator.mediaDevices.getUserMedia = async () => new AudioContext().createMediaStreamDestination().stream; });
  let stt: WebSocketRoute | null = null;
  await page.routeWebSocket(/\/api\/v1\/sessions\/[^/]+\/stt$/, (ws) => { stt = ws; });
  await page.goto("/");
  await expect(page.locator(".sg-dock .sg-opt").first()).toBeVisible({ timeout: 60_000 });
  await page.waitForTimeout(3000);
  await expect.poll(() => stt !== null, { timeout: 30_000 }).toBe(true);
  await page.evaluate(() => {
    const w = window as unknown as { __mic: string[]; __m0: number };
    w.__mic = []; w.__m0 = performance.now();
    const f = () => {
      const t = Math.round(performance.now() - w.__m0);
      const c = document.querySelector(".sg-dock .sg-opt");
      const r = c?.getBoundingClientRect();
      const card = document.querySelector(".sg-micerr")?.getBoundingClientRect();
      w.__mic.push(`${t}:${r ? Math.round(r.top) : "-"}:${card ? Math.round(card.top) + "+" + Math.round(card.height) : "nocard"}`);
      if (t < 1200) requestAnimationFrame(f);
    };
    requestAnimationFrame(f);
  });
  (stt as WebSocketRoute | null)?.send(JSON.stringify({ type: "error", code: "stt_unavailable", stt_run_id: null }));
  await page.waitForTimeout(1400);
  const mic = await page.evaluate(() => (window as unknown as { __mic: string[] }).__mic);
  let prev = "";
  for (const m of mic) { const k = m.split(":").slice(1).join(":"); if (k !== prev) console.log(`DIAGMIC ${m}`); prev = k; }
  expect(posts(api).length).toBe(0);
  await ctx.close();
});
