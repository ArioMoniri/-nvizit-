import type { Page } from "@playwright/test";

/**
 * Drives the booth without granting it a user gesture. Playwright's evaluate, `expect(locator)` and other
 * queries run in the page with a user activation, which lifts the browser's autoplay policy: a test that
 * uses them can never see a voice the kiosk's browser would block. Here the page reports what it shows and
 * plays through the console (an init script), and the only activations are real taps (`page.mouse`).
 */
export type Played = { t: number; ev: string; text?: string; err?: string; src?: string; tag?: string; mascot?: string };

const PROBE = `(() => {
  const t0 = performance.now();
  const say = (e) => console.log("PROBE " + JSON.stringify({ t: Math.round(performance.now() - t0), ...e }));
  const name = (el) => (el.getAttribute("aria-label") || (el.labels && el.labels[0] ? el.labels[0].textContent : "") || el.textContent || "").trim().replace(/\\s+/g, " ");
  const play = HTMLMediaElement.prototype.play;
  HTMLMediaElement.prototype.play = function () {
    const el = this;
    if (!el.__probed && el.tagName === "AUDIO") {
      el.__probed = true;
      el.addEventListener("playing", () => { if (!el.currentSrc.startsWith("blob:")) say({ ev: "audio_playing", src: (el.currentSrc || "").split("/").pop() }); });
      el.addEventListener("pause", () => say({ ev: "audio_quiet" }));
      el.addEventListener("ended", () => say({ ev: "audio_quiet" }));
    }
    const p = play.call(el);
    if (el.tagName === "AUDIO" && !(el.currentSrc || el.src).startsWith("blob:")) p.then(() => say({ ev: "audio_ok" }), (e) => say({ ev: "audio_err", err: e.name }));
    return p;
  };
  let line = "", buttons = "", mascot = "";
  const look = () => {
    const l = document.querySelector(".sg-line");
    const t = l ? l.textContent.trim() : "";
    if (t !== line) { line = t; if (t) say({ ev: "line", text: t }); }
    const m = document.querySelector(".sg-viva[data-mascot], .sg-viva [data-mascot]") || document.querySelector("[data-mascot]");
    const ms = m ? m.getAttribute("data-mascot") || "" : "";
    if (ms !== mascot) { mascot = ms; say({ ev: "mascot", mascot: ms }); }
    const list = [...document.querySelectorAll("button, input[type=checkbox], textarea, input[type=text], [role=textbox]")]
      .filter((b) => b.offsetParent !== null && !b.closest("[inert]") && !b.disabled)
      .map((b) => { const r = b.getBoundingClientRect(); return { n: name(b) || b.getAttribute("placeholder") || b.tagName, x: Math.round(r.x + r.width / 2), y: Math.round(r.y + r.height / 2) }; })
      .filter((b) => b.x > 0);
    const s = JSON.stringify(list);
    if (s !== buttons) { buttons = s; console.log("BUTTONS " + s); }
  };
  // The line is read the moment the page changes (and on a slow poll as a backstop), so a voice that starts
  // as its line is drawn is never counted against the line before it.
  new MutationObserver(look).observe(document, { subtree: true, childList: true, characterData: true, attributes: true });
  setInterval(look, 150);
})();`;

export class GesturelessBooth {
  readonly log: Played[] = [];
  private buttons: { n: string; x: number; y: number }[] = [];
  constructor(private readonly page: Page) {
    page.on("console", (m) => {
      const s = m.text();
      if (s.startsWith("PROBE ")) this.log.push(JSON.parse(s.slice(6)) as Played);
      else if (process.env.PROBE_DEBUG && !s.startsWith("BUTTONS ")) console.log("page:", s.slice(0, 200));
      else if (s.startsWith("BUTTONS ")) this.buttons = JSON.parse(s.slice(8)) as { n: string; x: number; y: number }[];
    });
  }
  async install(): Promise<void> {
    await this.page.addInitScript(PROBE);
  }
  async until<T>(what: string, f: () => T | undefined | null | false, timeout = 60_000): Promise<T> {
    const end = Date.now() + timeout;
    for (;;) {
      const v = f();
      if (v) return v;
      if (Date.now() > end) throw new Error(`timed out waiting for ${what}; lines: ${this.lines().map((l) => l.text.slice(0, 30)).join(" / ")}; buttons: ${this.buttons.map((b) => b.n).join(", ")}`);
      await new Promise((r) => setTimeout(r, 100));
    }
  }
  /** Waits until a line containing `text` is on the stage. */
  async line(text: string | RegExp, timeout = 60_000): Promise<void> {
    await this.until(`line ${text}`, () => this.log.some((e) => e.ev === "line" && (typeof text === "string" ? e.text!.includes(text) : text.test(e.text!))), timeout);
  }
  /** Waits until the line containing `text` has been heard (the patient listens before answering). */
  async heard(text: string, timeout = 60_000): Promise<void> {
    await this.line(text, timeout);
    await this.until(`her voice on "${text}"`, () => this.lines().some((l) => l.text.includes(text) && l.heard), timeout);
  }
  /** A real tap on the control named `name` (its centre), once it is on screen. */
  async tap(name: string | RegExp, timeout = 60_000): Promise<void> {
    const find = () => this.buttons.find((x) => (typeof name === "string" ? x.n === name : name.test(x.n)));
    await this.until(`button ${name}`, find, timeout);
    // Let it come to rest (the dock and the cards move in), then tap where it is now.
    await this.wait(900);
    let b = await this.until(`button ${name}`, find, timeout);
    const view = this.page.viewportSize() ?? { width: 1280, height: 900 };
    for (let i = 0; i < 6 && b.y > view.height - 20; i++) {
      // Below the fold: scrolled by the wheel (no user activation), as a patient's swipe would.
      await this.page.mouse.move(view.width / 2, view.height / 2);
      await this.page.mouse.wheel(0, Math.min(600, b.y - view.height / 2));
      await this.wait(500);
      b = await this.until(`button ${name}`, find, timeout);
    }
    await this.page.mouse.click(b.x, b.y);
  }
  /** Whether a control named so is on screen now. */
  shows(name: string | RegExp): boolean {
    return this.buttons.some((x) => (typeof name === "string" ? x.n === name : name.test(x.n)));
  }
  /**
   * Times she was shown speaking while no voice sounded: each "speaking" pose that lasted over `graceMs`
   * without her audio playing in it (her mouth must follow the sound, #425).
   */
  silentMouths(graceMs = 400): number[] {
    let speakingSince: number | null = null;
    let sounding = false;
    let heardInPose = false;
    const bad: number[] = [];
    const close = (t: number) => {
      if (speakingSince !== null && !heardInPose && t - speakingSince > graceMs) bad.push(speakingSince);
      speakingSince = null;
    };
    for (const e of this.log) {
      if (e.ev === "audio_playing") {
        sounding = true;
        if (speakingSince !== null) heardInPose = true;
      }
      if (e.ev === "audio_quiet") sounding = false;
      if (e.ev === "mascot") {
        if (e.mascot === "speaking") {
          if (speakingSince === null) {
            speakingSince = e.t;
            heardInPose = sounding;
          }
        } else close(e.t);
      }
    }
    return bad;
  }
  async type(text: string): Promise<void> {
    await this.page.keyboard.type(text);
  }
  async wait(ms: number): Promise<void> {
    await new Promise((r) => setTimeout(r, ms));
  }
  /**
   * Every line shown, and whether her voice was heard while it was up. A voice that starts up to
   * `LEAD_MS` before the next line is drawn is that line's (the page starts the audio, then renders its words).
   */
  lines(): { text: string; heard: boolean; blocked: number }[] {
    const LEAD_MS = 250;
    const out: { text: string; heard: boolean; blocked: number }[] = [];
    const leads = (i: number) => {
      const e = this.log[i]!;
      for (let j = i + 1; j < this.log.length && this.log[j]!.t - e.t <= LEAD_MS; j++) if (this.log[j]!.ev === "line") return true;
      return false;
    };
    let early = false;
    this.log.forEach((e, i) => {
      if (e.ev === "line") {
        out.push({ text: e.text!, heard: early, blocked: 0 });
        early = false;
        return;
      }
      if (e.ev === "audio_playing" && leads(i)) {
        early = true;
        return;
      }
      const cur = out.at(-1);
      if (!cur) return;
      if (e.ev === "audio_playing") cur.heard = true;
      if (e.ev === "audio_err" && e.err === "NotAllowedError") cur.blocked += 1;
    });
    return out;
  }
}
