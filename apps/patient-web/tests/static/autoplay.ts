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
      el.addEventListener("playing", () => say({ ev: "audio_playing", src: (el.currentSrc || "").split("/").pop() }));
    }
    const p = play.call(el);
    if (el.tagName === "AUDIO") p.then(() => say({ ev: "audio_ok" }), (e) => say({ ev: "audio_err", err: e.name }));
    return p;
  };
  let line = "", buttons = "", mascot = "";
  const look = () => {
    const l = document.querySelector(".sg-line");
    const t = l ? l.textContent.trim() : "";
    if (t !== line) { line = t; if (t) say({ ev: "line", text: t }); }
    const m = document.querySelector(".sg-viva [data-mascot]") || document.querySelector("[data-mascot]");
    const ms = m ? m.getAttribute("data-mascot") + "/" + m.getAttribute("data-clip") : "";
    if (ms !== mascot) { mascot = ms; say({ ev: "mascot", mascot: ms }); }
    const list = [...document.querySelectorAll("button, input[type=checkbox], textarea, input[type=text], [role=textbox]")]
      .filter((b) => b.offsetParent !== null && !b.closest("[inert]") && !b.disabled)
      .map((b) => { const r = b.getBoundingClientRect(); return { n: name(b) || b.getAttribute("placeholder") || b.tagName, x: Math.round(r.x + r.width / 2), y: Math.round(r.y + r.height / 2) }; })
      .filter((b) => b.x > 0 && b.y > 0);
    const s = JSON.stringify(list);
    if (s !== buttons) { buttons = s; console.log("BUTTONS " + s); }
  };
  setInterval(look, 150);
})();`;

export class GesturelessBooth {
  readonly log: Played[] = [];
  private buttons: { n: string; x: number; y: number }[] = [];
  constructor(private readonly page: Page) {
    page.on("console", (m) => {
      const s = m.text();
      if (s.startsWith("PROBE ")) this.log.push(JSON.parse(s.slice(6)) as Played);
      else if (s.startsWith("BUTTONS ")) this.buttons = JSON.parse(s.slice(8)) as { n: string; x: number; y: number }[];
    });
  }
  async install(): Promise<void> {
    await this.page.addInitScript(PROBE);
  }
  private async until<T>(what: string, f: () => T | undefined | null | false, timeout = 60_000): Promise<T> {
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
  /** A real tap on the control named `name` (its centre), once it is on screen. */
  async tap(name: string | RegExp, timeout = 60_000): Promise<void> {
    const b = await this.until(`button ${name}`, () => this.buttons.find((x) => (typeof name === "string" ? x.n === name : name.test(x.n))), timeout);
    await this.page.mouse.click(b.x, b.y);
  }
  async type(text: string): Promise<void> {
    await this.page.keyboard.type(text);
  }
  async wait(ms: number): Promise<void> {
    await new Promise((r) => setTimeout(r, ms));
  }
  /** Every line shown, and whether her voice was heard while it was up. */
  lines(): { text: string; heard: boolean; blocked: number }[] {
    const out: { text: string; heard: boolean; blocked: number }[] = [];
    for (const e of this.log) {
      if (e.ev === "line") out.push({ text: e.text!, heard: false, blocked: 0 });
      const cur = out.at(-1);
      if (!cur) continue;
      if (e.ev === "audio_playing") cur.heard = true;
      if (e.ev === "audio_err") cur.blocked += 1;
    }
    return out;
  }
}
