// Safari proof harness (CI only, throwaway branch): walks the booth in REAL Safari through safaridriver.
// Never stops at the first failure: every step is recorded (screenshot, console, errors, media, layout),
// then the walk goes on. Findings go to $OUT/findings-safari.json.
//
// env: SD_DIR (where selenium-webdriver is installed), BASE (http://localhost:3200), OUT (output folder)
import { createRequire } from "node:module";
import { mkdirSync, writeFileSync } from "node:fs";
import { execSync } from "node:child_process";

const require = createRequire(`${process.env.SD_DIR ?? process.cwd()}/`);
const { Builder, Origin } = require("selenium-webdriver");
const safari = require("selenium-webdriver/safari");

const BASE = process.env.BASE ?? "http://localhost:3200";
const OUT = process.env.OUT ?? "safari-out";
const TC = "10000000146"; // the test T.C. number of tests/e2e
const SHOTS = `${OUT}/shots`;
mkdirSync(SHOTS, { recursive: true });

const findings = { browser: "real Safari", base: BASE, started: new Date().toISOString(), env: {}, steps: [], probes: {}, apiCalls: {} };
const save = () => writeFileSync(`${OUT}/findings-safari.json`, JSON.stringify(findings, null, 2));
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
try {
  findings.env.safari = execSync("defaults read /Applications/Safari.app/Contents/Info CFBundleShortVersionString").toString().trim();
  findings.env.macos = execSync("sw_vers -productVersion").toString().trim();
} catch {}

/** Page helpers, serialised into every executeScript. */
function pageHelpers() {
  const norm = (s) => String(s ?? "").replace(/\s+/g, " ").trim();
  const vis = (el) => {
    if (!el || !el.isConnected) return false;
    const r = el.getBoundingClientRect();
    const cs = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && cs.visibility !== "hidden" && cs.display !== "none" && Number(cs.opacity) > 0.01;
  };
  const labelOf = (el) => {
    if (el.getAttribute("aria-label")) return norm(el.getAttribute("aria-label"));
    const lb = el.getAttribute("aria-labelledby");
    if (lb) return norm(lb.split(" ").map((id) => document.getElementById(id)?.textContent ?? "").join(" "));
    if (el.tagName === "INPUT") {
      const l = el.closest("label") ?? (el.id ? document.querySelector(`label[for="${el.id}"]`) : null);
      if (l) return norm(l.textContent);
    }
    return norm(el.innerText ?? el.textContent);
  };
  const desc = (el) => (el ? `${el.tagName.toLowerCase()}${el.id ? "#" + el.id : ""}${typeof el.className === "string" && el.className ? "." + el.className.trim().split(/\s+/).join(".") : ""}` : null);
  const find = (name, scope, exact = true) => {
    const root = scope ? document.querySelector(scope) : document;
    if (!root) return null;
    const all = [...root.querySelectorAll('button,[role="button"],a,[role="radio"],[role="checkbox"],input[type="checkbox"],[role="link"]')];
    const want = norm(name);
    return all.find((el) => vis(el) && (exact ? labelOf(el) === want : labelOf(el).includes(want))) ?? null;
  };
  const focusInfo = (el) => {
    if (!el) return null;
    const cs = getComputedStyle(el);
    const r = el.getBoundingClientRect();
    let fv = null;
    try { fv = el.matches(":focus-visible"); } catch {}
    return {
      el: desc(el), role: el.getAttribute("role"), tabindex: el.getAttribute("tabindex"), focusVisible: fv,
      outline: `${cs.outlineStyle} ${cs.outlineWidth} ${cs.outlineColor} offset ${cs.outlineOffset}`, boxShadow: cs.boxShadow,
      rect: [Math.round(r.left), Math.round(r.top), Math.round(r.width), Math.round(r.height)],
    };
  };
  const outlined = () =>
    [...document.querySelectorAll("body, body *")]
      .filter((el) => { const cs = getComputedStyle(el); return cs.outlineStyle !== "none" && parseFloat(cs.outlineWidth) > 0 && vis(el); })
      .slice(0, 8)
      .map((el) => focusInfo(el));
  const metrics = () => {
    const W = innerWidth, H = innerHeight;
    const se = document.scrollingElement ?? document.documentElement;
    const off = [];
    for (const el of document.querySelectorAll("body *")) {
      if (off.length >= 8) break;
      const r = el.getBoundingClientRect();
      if (r.width < 2 || r.height < 2) continue;
      if (r.right > W + 2 || r.left < -2) {
        const cs = getComputedStyle(el);
        if (cs.position === "fixed" && cs.visibility === "hidden") continue;
        if (!vis(el)) continue;
        off.push({ el: desc(el), l: Math.round(r.left), r: Math.round(r.right), w: Math.round(r.width) });
      }
    }
    const dock = document.querySelector(".sg-dock");
    const dr = dock?.getBoundingClientRect();
    return {
      W, H, dpr: devicePixelRatio, scrollW: se.scrollWidth, scrollH: se.scrollHeight, scrollY: Math.round(scrollY),
      sideways: se.scrollWidth > W + 1,
      screen: document.querySelector(".pw-screen")?.getAttribute("data-screen") ?? null,
      line: norm(document.querySelector(".sg-line")?.textContent).slice(0, 200) || null,
      h1: [...document.querySelectorAll("h1,h2")].filter(vis).map((h) => norm(h.textContent).slice(0, 100)).slice(0, 4),
      dock: dr ? { d: dock.getAttribute("data-d"), t: Math.round(dr.top), b: Math.round(dr.bottom), l: Math.round(dr.left), r: Math.round(dr.right), belowFold: dr.bottom > H + 1 } : null,
      active: focusInfo(document.activeElement),
      selection: String(getSelection()?.toString() ?? "").length,
      offscreenX: off,
    };
  };
  return { norm, vis, labelOf, desc, find, focusInfo, outlined, metrics };
}
const HELPERS = `const H=(${pageHelpers.toString()})();`;

let driver;
const js = (body, ...args) => driver.executeScript(`${HELPERS}\n${body}`, ...args);

let captureSrc = "";
const capIdx = { logs: 0, errors: 0, media: 0, csp: 0, t0: 0 };
async function ensureCapture() {
  const has = await driver.executeScript("return !!window.__cap");
  if (!has) {
    if (!captureSrc) captureSrc = await (await fetch(`${BASE}/__fx/capture.js`)).text();
    await driver.executeScript(captureSrc);
    return "injected-late";
  }
  return "early";
}
async function drainCapture() {
  try {
    const cap = await driver.executeScript("return window.__cap ? {t0: window.__cap.t0, logs: window.__cap.logs, errors: window.__cap.errors, media: window.__cap.media, csp: window.__cap.csp} : null");
    if (!cap) return { note: "no capture in page" };
    if (cap.t0 !== capIdx.t0) Object.assign(capIdx, { logs: 0, errors: 0, media: 0, csp: 0, t0: cap.t0 });
    const out = {};
    for (const k of ["logs", "errors", "media", "csp"]) {
      out[k] = cap[k].slice(capIdx[k]);
      capIdx[k] = cap[k].length;
    }
    return out;
  } catch (e) {
    return { note: `capture read failed: ${e.message}` };
  }
}

let shotN = 0;
async function shot(name) {
  shotN += 1;
  const file = `${String(shotN).padStart(2, "0")}-${name.replace(/[^a-z0-9-]+/gi, "-")}.png`;
  try {
    writeFileSync(`${SHOTS}/${file}`, Buffer.from(await driver.takeScreenshot(), "base64"));
    return file;
  } catch (e) {
    return `screenshot failed: ${e.message}`;
  }
}

/** Poll a page predicate (a JS body returning truthy) until true; throws with the label on timeout. */
async function waitFor(label, body, timeout = 30_000, ...args) {
  const end = Date.now() + timeout;
  let last;
  while (Date.now() < end) {
    try {
      last = await js(body, ...args);
      if (last) return last;
    } catch (e) {
      last = `err: ${e.message}`;
    }
    await sleep(300);
  }
  throw new Error(`timeout ${timeout} ms waiting for ${label} (last: ${JSON.stringify(last)?.slice(0, 200)})`);
}

/** A visible control by its accessible name (exact, else contains), returned as a WebElement. */
async function control(name, { scope = null, timeout = 30_000, exact = true } = {}) {
  return waitFor(`control "${name}"${scope ? ` in ${scope}` : ""}`, "return H.find(arguments[0], arguments[1], arguments[2]);", timeout, name, scope, exact);
}
async function el(selector, timeout = 30_000) {
  return waitFor(`element ${selector}`, "const e=[...document.querySelectorAll(arguments[0])].find(H.vis); return e ?? null;", timeout, selector);
}

let notes = [];
/** A real click (WebDriver); recorded fallbacks if Safari refuses it. */
async function click(element, label) {
  try {
    await element.click();
    return "webdriver";
  } catch (e1) {
    notes.push(`WebDriver click on "${label}" failed: ${e1.message.split("\n")[0]}`);
    try {
      await driver.actions({ async: true }).move({ origin: element }).press().release().perform();
      return "actions";
    } catch (e2) {
      notes.push(`pointer actions on "${label}" failed: ${e2.message.split("\n")[0]}`);
      await driver.executeScript("arguments[0].click()", element);
      notes.push(`"${label}" clicked by script (element.click()) as last resort`);
      return "script";
    }
  }
}

let walk = "";
async function step(name, fn) {
  const t = Date.now();
  notes = [];
  const rec = { walk, step: name, ok: true };
  try {
    rec.result = (await fn()) ?? null;
  } catch (e) {
    rec.ok = false;
    rec.error = String(e?.message ?? e).split("\n").slice(0, 3).join(" | ");
  }
  await sleep(700);
  try { rec.capture = await ensureCapture(); } catch {}
  rec.shot = await shot(`${walk}-${name}`);
  try { rec.metrics = await js("return H.metrics();"); } catch (e) { rec.metrics = { error: e.message }; }
  rec.url = await driver.getCurrentUrl().catch(() => null);
  Object.assign(rec, await drainCapture());
  rec.notes = notes;
  rec.ms = Date.now() - t;
  findings.steps.push(rec);
  console.log(`${rec.ok ? "ok  " : "FAIL"} ${walk}/${name}${rec.error ? " — " + rec.error : ""}  [${rec.shot}]`);
  save();
  return rec.ok;
}

async function fx(scenario) {
  await fetch(`${BASE}/__fx/reset`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(scenario) });
}
async function calls() {
  return (await (await fetch(`${BASE}/__fx/calls`)).json());
}

/** Coordinator's probe: what draws "a box around the whole page" on the consent step. */
async function consentProbe() {
  const probe = [];
  const look = async (action, extra = {}) => {
    await sleep(500);
    const st = await js("return {active: H.focusInfo(document.activeElement), selection: String(getSelection()?.toString() ?? '').length, selectionIn: H.desc(getSelection()?.anchorNode?.parentElement ?? null), outlined: H.outlined()};");
    st.shot = await shot(`A-consent-probe-${action}`);
    probe.push({ action, ...extra, ...st });
  };
  await look("arrival");
  // What paints the coloured frame around the consent page (it is there before any tap): the stack at its edges.
  try {
    findings.probes.consentFrame = await js(`
      const pick=(e)=>{const cs=getComputedStyle(e), r=e.getBoundingClientRect();
        const ps=(w)=>{const p=getComputedStyle(e,w); return p.content && p.content!=='none' ? {bg:p.backgroundImage.slice(0,160), bgc:p.backgroundColor, shadow:p.boxShadow.slice(0,120), border:p.borderTopWidth+' '+p.borderTopStyle+' '+p.borderTopColor, radius:p.borderTopLeftRadius, inset:[p.top,p.right,p.bottom,p.left].join(' '), filter:p.filter, mask:(p.webkitMaskImage||p.maskImage||'').slice(0,100), opacity:p.opacity} : null;};
        return {el:H.desc(e), rect:[Math.round(r.left),Math.round(r.top),Math.round(r.width),Math.round(r.height)], bg:cs.backgroundImage.slice(0,160), bgc:cs.backgroundColor, shadow:cs.boxShadow.slice(0,160), border:cs.borderTopWidth+' '+cs.borderTopStyle+' '+cs.borderTopColor, radius:cs.borderTopLeftRadius, filter:cs.filter, backdrop:cs.webkitBackdropFilter||cs.backdropFilter||'', outline:cs.outlineStyle+' '+cs.outlineWidth, before:ps('::before'), after:ps('::after')};};
      const W=innerWidth; const panel=document.querySelector('.pw-panel')?.getBoundingClientRect();
      const L=panel?Math.round(panel.left)-8:186, R=panel?Math.round(panel.right)+6:1077;
      const pts=[[L,450],[R,450],[Math.round(W/2),108],[L+2,300]];
      const stacks=pts.map(([x,y])=>({x,y,stack:document.elementsFromPoint(x,y).slice(0,7).map(pick)}));
      const cands=[...document.querySelectorAll('body *')].filter(e=>{const r=e.getBoundingClientRect(); return panel && r.width>panel.width-40 && r.width<panel.width+80 && Math.abs(r.left-panel.left)<40 && r.height>300;}).slice(0,12).map(pick);
      return {panel: panel && [Math.round(panel.left),Math.round(panel.top),Math.round(panel.width),Math.round(panel.height)], stacks, cands};`);
  } catch (e) {
    findings.probes.consentFrame = { error: e.message.split("\n")[0] };
  }
  // 1) a tap on an empty spot of the page
  try {
    const spot = await js(`
      const W=innerWidth,H2=innerHeight; const pts=[[8,H2/2],[W-8,H2/2],[W/2,H2-6],[8,8],[W-8,H2-8],[W/2,8]];
      for (const [x,y] of pts){ const e=document.elementFromPoint(x,y); if(!e) continue;
        if (e.closest('button,a,input,label,[role=button],[role=checkbox],textarea,select')) continue;
        const own=[...e.childNodes].some(n=>n.nodeType===3&&n.textContent.trim()); if(own) continue;
        return {x:Math.round(x),y:Math.round(y),hit:H.desc(e)}; }
      return {x:Math.round(W/2),y:Math.round(H2-6),hit:H.desc(document.elementFromPoint(W/2,H2-6))};`);
    await driver.actions({ async: true }).move({ origin: Origin.VIEWPORT, x: spot.x, y: spot.y }).press().release().perform();
    await look("tap-empty", { at: spot });
  } catch (e) {
    probe.push({ action: "tap-empty", error: e.message.split("\n")[0] });
  }
  // 2) a double click on a paragraph
  try {
    const p = await js("const r=document.querySelector('.pw-screen[data-screen=\"consent\"]')??document; return [...r.querySelectorAll('p')].find(H.vis)??null;");
    const pd = await js("return H.desc(arguments[0]) + ' «' + H.norm(arguments[0].textContent).slice(0,60) + '»';", p);
    await driver.actions({ async: true }).doubleClick(p).perform();
    await look("double-click-paragraph", { target: pd });
  } catch (e) {
    probe.push({ action: "double-click-paragraph", error: e.message.split("\n")[0] });
  }
  // 3) a long press (pointer down ~1 s) on the intro text
  try {
    const p = await js(`const r=document.querySelector('.pw-screen[data-screen="consent"]')??document;
      const h=[...r.querySelectorAll('h1,h2')].find(H.vis); let n=h?h.nextElementSibling:null;
      while(n && !(H.vis(n) && H.norm(n.textContent))) n=n.nextElementSibling;
      return n ?? [...r.querySelectorAll('p')].find(H.vis) ?? null;`);
    const pd = await js("return H.desc(arguments[0]) + ' «' + H.norm(arguments[0].textContent).slice(0,60) + '»';", p);
    await driver.actions({ async: true }).move({ origin: p }).press().pause(1000).release().perform();
    await look("long-press-intro", { target: pd });
  } catch (e) {
    probe.push({ action: "long-press-intro", error: e.message.split("\n")[0] });
  }
  // and the keyboard: one Tab (what the first focus ring looks like)
  try {
    await driver.actions({ async: true }).sendKeys("\uE004").perform();
    await look("tab-once");
  } catch (e) {
    probe.push({ action: "tab-once", error: e.message.split("\n")[0] });
  }
  findings.probes.consentFocus = probe;
  save();
  return probe.map((x) => `${x.action}: ${x.active?.el ?? x.error} sel=${x.selection}`);
}

async function signPad() {
  const pad = await waitFor("signature pad", "return [...document.querySelectorAll('canvas.ov-sig__canvas')].find(H.vis) ?? null;", 20_000);
  await driver.executeScript("arguments[0].scrollIntoView({block:'center'})", pad);
  await driver.executeScript("const c=arguments[0]; window.__padEv={}; for (const t of ['pointerdown','pointermove','pointerup','pointercancel','mousedown','mousemove','mouseup','touchstart']) c.addEventListener(t, (e)=>{window.__padEv[t]=(window.__padEv[t]||0)+1; if(e.pointerType) window.__padEv.type=e.pointerType;}, true);", pad);
  await sleep(400);
  const a = driver.actions({ async: true }).move({ origin: pad, x: -120, y: 0 }).press();
  for (let i = 1; i <= 12; i += 1) a.move({ origin: pad, x: -120 + i * 20, y: i % 2 ? -18 : 18, duration: 40 });
  await a.release().perform();
  await sleep(300);
  return await driver.executeScript(`const c=document.querySelector('canvas.ov-sig__canvas'); let url=null, inked=0;
    try { url=c.toDataURL('image/png'); } catch(e) { url='throw: '+e.message; }
    try { const g=c.getContext('2d'); const d=g.getImageData(0,0,c.width,c.height).data; for(let i=3;i<d.length;i+=4) if(d[i]>0) inked++; } catch(e) { inked='throw: '+e.message; }
    const undo=[...document.querySelectorAll('.ov-sig__tools button')].map(b=>(b.textContent||'').trim()+':'+(b.disabled?'off':'on'));
    return {events: window.__padEv, canvas:{w:c.width,h:c.height,cw:c.clientWidth,ch:c.clientHeight,color:getComputedStyle(c).color}, dataUrl: url && url.slice(0,30), dataUrlLen: url && url.length, inkedPixels: inked, tools: undo};`);
}

async function tickAll(skip) {
  const boxes = await js("return [...document.querySelectorAll('input[type=\"checkbox\"],[role=\"checkbox\"]')].filter(H.vis).map(b=>({b, name:H.labelOf(b), checked: b.checked ?? b.getAttribute('aria-checked')==='true'}));");
  const ticked = [];
  for (const { b, name, checked } of boxes) {
    if (checked || (skip && skip.test(name))) continue;
    await click(b, `checkbox ${name.slice(0, 40)}`);
    ticked.push(name.slice(0, 60));
    await sleep(200);
  }
  return ticked;
}

async function main() {
  const opts = new safari.Options();
  for (let i = 1; i <= 3 && !driver; i += 1) {
    try {
      driver = await new Builder().forBrowser("safari").setSafariOptions(opts).build();
    } catch (e) {
      console.log(`session attempt ${i} failed: ${e.message}`);
      findings.env[`session_attempt_${i}`] = e.message.split("\n")[0];
      await sleep(5000);
    }
  }
  if (!driver) throw new Error("no Safari session");
  await driver.manage().setTimeouts({ script: 30_000, pageLoad: 120_000 });
  await driver.manage().window().setRect({ x: 0, y: 0, width: 1280, height: 900 }).catch((e) => (findings.env.setRect = e.message));
  const caps = await driver.getCapabilities();
  findings.env.browserVersion = caps.get("browserVersion");

  // ───────── Walk A: keypad → appointment → consent → stage interview → summary → read-back/sign → done
  walk = "A";
  await fx({ presentation: {}, clips: true });
  await step("load-keypad", async () => {
    await driver.get(`${BASE}/`);
    await ensureCapture();
    await el('.sg-dock[data-d="keypad"]', 90_000);
    const intro = await js("return document.querySelectorAll('[data-testid=\"orb-intro\"]').length");
    if (intro) await waitFor("orb intro gone", "return document.querySelectorAll('[data-testid=\"orb-intro\"]').length===0", 30_000).catch((e) => notes.push(e.message));
    return { ua: await driver.executeScript("return navigator.userAgent") };
  });
  await step("tc-typed", async () => {
    for (const d of TC) {
      const k = await control(d, { scope: '.sg-dock[data-d="keypad"]', timeout: 10_000 });
      await click(k, `key ${d}`);
      await sleep(120);
    }
    const filled = await js("return document.querySelectorAll('.sg-tc i.is-f').length");
    if (filled !== 11) throw new Error(`${filled}/11 T.C. slots filled after 11 key taps`);
    return { filled };
  });
  await step("tc-sent", async () => {
    const send = await el('.sg-dock[data-d="keypad"] .sg-key--pri', 10_000);
    await click(send, "keypad send");
    await waitFor("appointment card", "return !!(document.querySelector('.sg-alt, .sg-appt, .sg-pick') && [...document.querySelectorAll('.sg-alt, .sg-appt, .sg-pick')].some(H.vis));", 40_000);
  });
  await step("appointment-confirmed", async () => {
    const radio = await js("return [...document.querySelectorAll('.sg-pick [role=\"radio\"]')].find(H.vis) ?? null;");
    if (radio) {
      await click(radio, "appointment radio");
      await click(await control("Devam"), "Devam");
    }
    await click(await control("Evet, benim randevum", { timeout: 30_000 }), "Evet, benim randevum");
    await waitFor("consent heading", "return [...document.querySelectorAll('h1,h2')].some(h=>H.vis(h)&&/Bilgilendirme ve onay/.test(h.textContent));", 60_000);
  });
  await step("consent-shown", async () => {
    await sleep(1500); // the orb wipe
    return { boxes: await js("return [...document.querySelectorAll('input[type=\"checkbox\"]')].map(b=>({name:H.labelOf(b).slice(0,70), opacity:getComputedStyle(b).opacity, vis:H.vis(b)}));") };
  });
  await step("consent-focus-probe", consentProbe);
  await step("consent-read-all", async () => {
    const more = await js("return H.find('Tamamını oku');");
    if (more) await click(more, "Tamamını oku");
    else notes.push("no 'Tamamını oku' control");
  });
  await step("consent-ticked", async () => {
    const ticked = await tickAll(/Sesli|sesimin|araştırma/i);
    const proceed = await control("Devam et");
    const enabled = await driver.executeScript("return !arguments[0].disabled && arguments[0].getAttribute('aria-disabled')!=='true'", proceed);
    if (!enabled) throw new Error(`"Devam et" still disabled after ticking ${ticked.length} boxes`);
    return { ticked };
  });
  await step("consent-sent", async () => {
    await click(await control("Devam et"), "Devam et");
    await waitFor("the stage (intro or department)", "return !!document.querySelector('.sg-dock') && !document.querySelector('.pw-screen[data-screen=\"consent\"]');", 60_000);
  });
  await step("intro-hazirim", async () => {
    const ready = await control("Hazırım", { scope: ".sg-dock", timeout: 45_000 });
    await sleep(1000);
    await click(ready, "Hazırım");
  });
  await step("department", async () => {
    await waitFor("department line", "return /Kardiyoloji/.test(document.querySelector('.sg-line')?.textContent ?? '')", 45_000).catch((e) => notes.push(e.message));
    await click(await control("Evet, buraya geldim", { scope: ".sg-dock", timeout: 45_000 }), "Evet, buraya geldim");
  });
  await step("narrative-shown", async () => {
    await waitFor("narrative question", "return /getirdi/.test(document.querySelector('.sg-line')?.textContent ?? '')", 45_000);
    await el(".sg-field", 30_000);
  });
  await step("narrative-typed", async () => {
    const field = await el(".sg-field");
    await click(field, "answer field");
    await field.sendKeys("İki gündür göğsümde baskı var");
    const v = await driver.executeScript("return arguments[0].value", field);
    if (v !== "İki gündür göğsümde baskı var") throw new Error(`field holds «${v}» after typing`);
    return { value: v };
  });
  await step("narrative-sent", async () => {
    await click(await control("Gönder", { scope: ".sg-dock" }), "Gönder");
    await waitFor("narrative posted", "return true", 1000);
    const posted = (await calls()).calls.filter((c) => c.path.endsWith("/narrative")).length;
    if (!posted) throw new Error("no POST /narrative after Gönder");
  });
  await step("facts-check", async () => {
    await click(await control("Evet, hepsi doğru", { timeout: 45_000 }), "Evet, hepsi doğru");
  });
  await step("q1-yesno-shown", async () => {
    await waitFor("yes/no question", "return /Ağrı kolunuza/.test(document.querySelector('.sg-line')?.textContent ?? '') && !!document.querySelector('.sg-dock .sg-yes');", 45_000);
    return await js("const y=document.querySelector('.sg-dock .sg-yes'), n=[...document.querySelectorAll('.sg-dock button')].find(b=>H.labelOf(b)==='Hayır'); return {yes: y && y.getBoundingClientRect().toJSON(), no: n && n.getBoundingClientRect().toJSON(), yesRadius: y && getComputedStyle(y).borderRadius, noRadius: n && getComputedStyle(n).borderRadius};");
  });
  await step("q1-answered-no", async () => {
    await click(await control("Hayır", { scope: ".sg-dock" }), "Hayır");
    await waitFor("answer posted", "return true", 500);
  });
  await step("q2-number", async () => {
    await waitFor("number question", "return /miligram/.test(document.querySelector('.sg-line')?.textContent ?? '')", 45_000);
    let field = await js("return [...document.querySelectorAll('.sg-field')].find(H.vis) ?? null;");
    if (!field) {
      const kb = await js("return H.find('Yazarak yanıtla', '.sg-dock');");
      if (kb) await click(kb, "Yazarak yanıtla");
      field = await el(".sg-field");
    }
    await click(field, "number field");
    await field.sendKeys("100");
    await field.sendKeys("\uE007"); // Enter
    await sleep(800);
    const n = (await calls()).calls.filter((c) => c.method === "POST" && c.path.endsWith("/answers")).length;
    if (n < 2) throw new Error(`only ${n} answers posted after the number + Enter`);
  });
  await step("q3-options-shown", async () => {
    await waitFor("option cards", "return /hangileri/.test(document.querySelector('.sg-line')?.textContent ?? '') && [...document.querySelectorAll('.sg-opt')].some(H.vis);", 45_000);
    return await js("return [...document.querySelectorAll('.sg-opt')].map(o=>{const r=o.getBoundingClientRect(); return {name:H.labelOf(o).slice(0,30), w:Math.round(r.width), h:Math.round(r.height), t:Math.round(r.top), b:Math.round(r.bottom)};});");
  });
  await step("q3-option-picked", async () => {
    const opt = await control("Terleme", { scope: ".sg-dock", exact: false });
    await click(opt, "Terleme");
    await sleep(500);
    return { pressed: await driver.executeScript("return arguments[0].getAttribute('aria-pressed')", opt) };
  });
  await step("q3-sent", async () => {
    await click(await control("Devam", { scope: ".sg-dock" }), "Devam");
    await waitFor("summary heading", "return [...document.querySelectorAll('h1,h2')].some(h=>H.vis(h)&&/Ön görüşme özetiniz/.test(h.textContent));", 60_000);
  });
  await step("summary-approved", async () => {
    await click(await control("Hepsi doğru, onaylıyorum", { timeout: 30_000 }), "Hepsi doğru, onaylıyorum");
    await waitFor("read-back heading", "return [...document.querySelectorAll('h1,h2')].some(h=>H.vis(h)&&/okuyup kontrol/.test(h.textContent));", 60_000);
  });
  await step("readback-attest", async () => {
    const yes = await js("return H.find('Evet, doğru');");
    if (yes) await click(yes, "Evet, doğru");
    else notes.push("no 'Evet, doğru' on the read-back");
    await sleep(600);
    return { ticked: await tickAll(null) };
  });
  let drew = null;
  await step("readback-drawn", async () => {
    drew = await signPad();
    const enabled = await js("const b=H.find('İmzala'); return b ? {disabled: b.disabled, aria: b.getAttribute('aria-disabled')} : null;");
    if (!drew?.events?.pointerdown) throw new Error(`the pad got no pointerdown from the drawn stroke (events ${JSON.stringify(drew?.events)})`);
    return { drew, button: enabled };
  });
  await step("readback-signed", async () => {
    let sign = await control("İmzala");
    let enabled = await driver.executeScript("return !arguments[0].disabled && arguments[0].getAttribute('aria-disabled')!=='true'", sign);
    if (!enabled) {
      notes.push("İmzala disabled after drawing: signing with the keyboard alternative instead");
      await click(await control("Klavye ile imzala"), "Klavye ile imzala");
      const typed = await el("input.ov-sig__typed", 10_000);
      await click(typed, "typed signature");
      await typed.sendKeys("Deneme Hasta");
      sign = await control("İmzala");
    }
    await click(sign, "İmzala");
    await sleep(1500);
    let posted = (await calls()).calls.filter((c) => c.path.endsWith("/signature")).length;
    const after = await js("const b=H.find('İmzala') ?? document.querySelector('.pw-signbtn'); return {btn: b && {phase: b.getAttribute('data-phase'), disabled: b.disabled, text: H.norm(b.textContent)}, err: [...document.querySelectorAll('.ov-inline-error,[role=alert]')].filter(H.vis).map(e=>H.norm(e.textContent).slice(0,120))};");
    if (!posted) {
      notes.push(`no POST /signature after a WebDriver click on İmzala (${JSON.stringify(after)}); trying element.click()`);
      await driver.executeScript("(document.querySelector('.pw-signbtn')||arguments[0]).click()", sign);
      await sleep(1500);
      posted = (await calls()).calls.filter((c) => c.path.endsWith("/signature")).length;
    }
    if (!posted) {
      notes.push("still no POST /signature: signing with the keyboard alternative (Klavye ile imzala)");
      await click(await control("Klavye ile imzala"), "Klavye ile imzala");
      const typed = await el("input.ov-sig__typed", 10_000);
      await click(typed, "typed signature");
      await typed.sendKeys("Deneme Hasta");
      await click(await control("İmzala"), "İmzala");
      await sleep(1500);
      const typedPosted = (await calls()).calls.filter((c) => c.path.endsWith("/signature")).length;
      throw new Error(`the drawn signature never posted (İmzala after drawing: ${JSON.stringify(after)}); the typed signature ${typedPosted ? "did post" : "did not post either"}`);
    }
    return { after };
  });
  await step("done", async () => {
    const cont = await js("return H.find('Devam');");
    if (cont) await click(cont, "Devam");
    await waitFor("done screen", "return [...document.querySelectorAll('h1,h2')].some(h=>H.vis(h)&&/Tamamlandı|Teşekkür ederiz|imzalandı/.test(h.textContent));", 60_000);
    await sleep(2500);
  });
  findings.apiCalls.A = await calls();

  // ───────── Walk B: the story read-back (pod flow 2) → approve → done
  walk = "B";
  await fx({ resumeAt: "story", presentation: {}, clips: true });
  await step("story-load", async () => {
    await driver.get(`${BASE}/`);
    await driver.executeScript("sessionStorage.setItem('onvizit.consents', JSON.stringify(['health_data_processing','ai_processing_cross_border']))");
    await driver.navigate().refresh();
    await ensureCapture();
    await waitFor("story scene or sheet", "return [...document.querySelectorAll('[data-testid=\"scene-skip\"],[data-testid=\"story-sheet\"]')].some(e=>e.getBoundingClientRect().width>0);", 60_000);
  });
  await step("story-scene", async () => {
    await sleep(2500);
    const skip = await js("return document.querySelector('[data-testid=\"scene-skip\"]');");
    if (skip) {
      await driver.actions({ async: true }).move({ origin: Origin.VIEWPORT, x: 640, y: 400 }).press().release().perform();
      notes.push("tapped the printing scene to skip it");
    }
  });
  await step("story-sheet", async () => {
    await el('[data-testid="story-sheet"]', 30_000);
    await sleep(3000);
    return await js("const s=document.querySelector('[data-testid=\"story-sheet\"]'); const r=s.getBoundingClientRect(); return {text:H.norm(s.textContent).slice(0,300), rect:[Math.round(r.left),Math.round(r.top),Math.round(r.width),Math.round(r.height)], overflowY: s.scrollHeight>s.clientHeight+1};");
  });
  await step("story-reading", async () => {
    await sleep(6000);
    return await js("const k=document.querySelector('.sg-dock .sg-key--pri'); return {pri: k && H.labelOf(k), disabled: k ? (k.disabled || k.getAttribute('aria-disabled')==='true') : null};");
  });
  await step("story-approved", async () => {
    const k = await waitFor("approve enabled", "const k=document.querySelector('.sg-dock .sg-key--pri'); return k && H.vis(k) && !k.disabled && k.getAttribute('aria-disabled')!=='true' ? k : null;", 45_000);
    await click(k, "story approve");
    await sleep(1000);
    const posted = (await calls()).calls.filter((c) => c.path.endsWith("/story/decision")).length;
    if (!posted) throw new Error("no POST /story/decision after the approve key");
  });
  await step("story-done", async () => {
    await waitFor("done screen", "return [...document.querySelectorAll('h1,h2')].some(h=>H.vis(h)&&/Tamamlandı|Teşekkür/.test(h.textContent));", 60_000);
    await sleep(2500);
  });
  findings.apiCalls.B = await calls();

  // ───────── Walk C: a physical keyboard on the keypad (walkthrough item 9) and Tab through the consent
  walk = "C";
  await fx({ presentation: {}, clips: true });
  await step("kbd-load", async () => {
    await driver.get(`${BASE}/`);
    await ensureCapture();
    await el('.sg-dock[data-d="keypad"]', 90_000);
    await waitFor("orb intro gone", "return document.querySelectorAll('[data-testid=\"orb-intro\"]').length===0", 30_000).catch((e) => notes.push(e.message));
  });
  await step("kbd-digits", async () => {
    await driver.actions({ async: true }).sendKeys("1000000014").perform();
    await sleep(500);
    const ten = await js("return document.querySelectorAll('.sg-tc i.is-f').length");
    await driver.actions({ async: true }).sendKeys("\uE003").perform(); // Backspace
    await sleep(300);
    const nine = await js("return document.querySelectorAll('.sg-tc i.is-f').length");
    await driver.actions({ async: true }).sendKeys("46").perform();
    await sleep(300);
    const eleven = await js("return document.querySelectorAll('.sg-tc i.is-f').length");
    if (ten !== 10 || nine !== 9 || eleven !== 11) throw new Error(`slots after typing 10 digits / Backspace / 2 more: ${ten} / ${nine} / ${eleven} (want 10 / 9 / 11)`);
    return { ten, nine, eleven };
  });
  await step("kbd-enter", async () => {
    await driver.actions({ async: true }).sendKeys("\uE007").perform();
    await waitFor("appointment card", "return [...document.querySelectorAll('.sg-alt, .sg-appt, .sg-pick')].some(H.vis);", 40_000);
  });
  await step("kbd-consent-tab", async () => {
    await click(await control("Evet, benim randevum", { timeout: 30_000 }), "Evet, benim randevum");
    await waitFor("consent heading", "return [...document.querySelectorAll('h1,h2')].some(h=>H.vis(h)&&/Bilgilendirme ve onay/.test(h.textContent));", 60_000);
    await sleep(1500);
    const seen = [];
    for (let i = 0; i < 14; i += 1) {
      await driver.actions({ async: true }).sendKeys("\uE004").perform();
      await sleep(150);
      seen.push(await js("const a=document.activeElement; return H.desc(a) + (a && a.type ? '[' + a.type + ']' : '') + ' ' + H.labelOf(a).slice(0,30);"));
    }
    const reached = seen.some((x) => /\[checkbox\]/.test(x));
    if (!reached) throw new Error(`14 Tabs never reached a consent checkbox; focus went: ${[...new Set(seen)].join(" → ")}`);
    return { seen };
  });
  findings.apiCalls.C = await calls();
}

try {
  await main();
} catch (e) {
  findings.fatal = String(e?.stack ?? e);
  console.log("FATAL", e);
} finally {
  findings.finished = new Date().toISOString();
  findings.summary = { steps: findings.steps.length, failed: findings.steps.filter((s) => !s.ok).map((s) => `${s.walk}/${s.step}: ${s.error}`) };
  save();
  if (driver) await driver.quit().catch(() => {});
}
