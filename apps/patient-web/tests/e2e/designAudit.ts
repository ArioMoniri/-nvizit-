import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import AxeBuilder from "@axe-core/playwright";
import type { Page } from "@playwright/test";

/** Her proportions (head, chin, torso) from the clip manifest, as layoutMatrix.spec.ts reads them. */
const CHARACTERS = (JSON.parse(readFileSync(fileURLToPath(new URL("../../public/stage/clips/manifest.json", import.meta.url)), "utf8")) as { characters: Record<"host" | "colleague", { head: number; chin: number; half: number; body: number }> }).characters;

/**
 * The design-regression checks of one screen as it stands (designRegression.spec.ts): each finding is
 * `kind: what`, so a run can be counted by kind. Kinds:
 *
 * - `overlap`   an interactive element over another one, or over text that is read (words, not blocks); the
 *               answer tray over her words; her figure (head and torso, from the clip manifest) over text;
 * - `offscreen` a control cut at a side, a page wider than the screen, or a control below the fold of a
 *               page that cannot scroll there;
 * - `target`    a control under 48 px on a side (the T.C. keypad: 64 px, 48 px on a phone);
 * - `contrast`  text under 4.5:1 (axe-core's color-contrast rule, which follows the real backgrounds);
 * - `corner`    a filled or outlined control or pop-up with sharp corners, or a glass one not drawn as a
 *               squircle (`corner-shape`), where the design system says squircle.
 */
export type Finding = string;

const CONTROLS = "button, input:not([type='hidden']), textarea, select, a[href], [role='button'], [role='radio'], [role='checkbox'], [role='option'], [role='slider'], [role='tab']";

export async function layoutFindings(page: Page): Promise<Finding[]> {
  return page.evaluate(({ controlsSel, characters }) => {
    type B = { l: number; t: number; r: number; b: number };
    const W = document.documentElement.clientWidth;
    const H = window.innerHeight;
    const out: string[] = [];
    const shown = (el: Element) => {
      if (el.closest("[inert], [aria-hidden='true'], .is-gone, .sg-sr, .sr-only, .visually-hidden")) return false;
      for (let n: Element | null = el; n; n = n.parentElement) {
        const cs = getComputedStyle(n);
        if (cs.display === "none" || cs.visibility === "hidden" || Number(cs.opacity) < 0.05) return false;
      }
      const r = el.getBoundingClientRect();
      return r.width > 1 && r.height > 1;
    };
    const rect = (el: Element): B => {
      const r = el.getBoundingClientRect();
      return { l: r.left, t: r.top, r: r.right, b: r.bottom };
    };
    const clipped = (el: Element): B => {
      const b = rect(el);
      for (let n = el.parentElement; n && n !== document.body; n = n.parentElement) {
        const cs = getComputedStyle(n);
        if (cs.overflowX === "visible" && cs.overflowY === "visible") continue;
        const c = rect(n);
        b.l = Math.max(b.l, c.l);
        b.t = Math.max(b.t, c.t);
        b.r = Math.min(b.r, c.r);
        b.b = Math.min(b.b, c.b);
      }
      return b;
    };
    const area = (b: B) => b.r > b.l + 1 && b.b > b.t + 1;
    const hit = (a: B, b: B) => a.l < b.r - 1 && a.r > b.l + 1 && a.t < b.b - 1 && a.b > b.t + 1;
    const fmt = (b: B) => [b.l, b.t, b.r, b.b].map(Math.round).join(",");
    const label = (el: Element) => {
      const name = (el.getAttribute("aria-label") ?? el.textContent ?? "").trim().replace(/\s+/g, " ").slice(0, 24);
      return `${el.tagName.toLowerCase()}${el.classList.length ? `.${[...el.classList].slice(0, 2).join(".")}` : ""}${name ? ` "${name}"` : ""}`;
    };

    const dialog = [...document.querySelectorAll("dialog[open]")].find(shown) ?? null;
    const scope: ParentNode = dialog ?? document;
    const controls = [...scope.querySelectorAll<HTMLElement>(controlsSel)]
      .filter(shown)
      // A native checkbox or radio drawn by its row: the row (its label) is the target.
      .filter((el) => !(el instanceof HTMLInputElement && (el.type === "checkbox" || el.type === "radio") && el.closest("label")))
      .map((el) => ({ el, name: label(el), box: clipped(el) }))
      .filter((c) => area(c.box));
    // The sticky action bar floats over the page as it scrolls, by design (layoutMatrix checks the page's end clears it).
    const floating = (el: Element) => !!el.closest(".pw-actionbar, .sg-top, .pw-top, .rp-slot");

    // Text that is read: the words of each text block with no control inside it (a range, not the block).
    const texts: { el: Element; name: string; box: B }[] = [];
    for (const el of scope.querySelectorAll("h1, h2, h3, p, li, dt, dd, label, .sg-line, .sg-pre, .sg-echo, .sg-tc")) {
      if (!shown(el) || el.closest(controlsSel) || el.querySelector(controlsSel)) continue;
      if (!(el.textContent ?? "").trim()) continue;
      const range = document.createRange();
      range.selectNodeContents(el);
      const r = range.getBoundingClientRect();
      const c = clipped(el);
      const box = { l: Math.max(r.left, c.l), t: Math.max(r.top, c.t), r: Math.min(r.right, c.r), b: Math.min(r.bottom, c.b) };
      if (area(box)) texts.push({ el, name: label(el), box });
    }

    for (let i = 0; i < controls.length; i += 1) {
      const a = controls[i]!;
      for (let j = i + 1; j < controls.length; j += 1) {
        const b = controls[j]!;
        if (a.el.contains(b.el) || b.el.contains(a.el) || floating(a.el) !== floating(b.el)) continue;
        // Regions of one drawing (the body map) are shapes: their boxes overlap, their shapes do not.
        const svgA = a.el.closest("svg");
        if (svgA && svgA === b.el.closest("svg")) continue;
        // Inline controls that wrap (the read-along sentences, #307) are line fragments: their bounding boxes
        // overlap where one sentence ends and the next begins on a line, their fragments do not.
        const inline = (el: Element) => getComputedStyle(el).display === "inline";
        if (inline(a.el) && inline(b.el)) {
          const fr = (el: Element) => [...el.getClientRects()].map((r) => ({ l: r.left, t: r.top, r: r.right, b: r.bottom }));
          if (fr(a.el).some((x) => fr(b.el).some((y) => hit(x, y)))) out.push(`overlap: ${a.name} [${fmt(a.box)}] over ${b.name} [${fmt(b.box)}]`);
          continue;
        }
        if (hit(a.box, b.box)) out.push(`overlap: ${a.name} [${fmt(a.box)}] over ${b.name} [${fmt(b.box)}]`);
      }
      for (const t of texts) {
        if (floating(a.el) !== floating(t.el) || t.el.contains(a.el)) continue;
        if (hit(a.box, t.box)) out.push(`overlap: ${a.name} [${fmt(a.box)}] over the text ${t.name} [${fmt(t.box)}]`);
      }
    }

    // On the screen: no page wider than the screen; no control cut at a side; nothing below a fold that cannot scroll.
    const doc = document.documentElement;
    if (doc.scrollWidth > W + 1) {
      // Name what sticks out (the outermost element past the edge, not each of its children).
      const wide = [...document.body.querySelectorAll("*")].filter((el) => {
        const r = el.getBoundingClientRect();
        return (r.right > W + 1 || r.left < -1) && r.width > 0 && !(el.parentElement && (el.parentElement.getBoundingClientRect().right > W + 1 || el.parentElement.getBoundingClientRect().left < -1) && el.parentElement !== document.body);
      });
      out.push(`offscreen: the page is ${doc.scrollWidth} px wide on a ${W} px screen (${wide.slice(0, 3).map((el) => `${label(el)} [${fmt(rect(el))}]`).join("; ")})`);
    }
    const scrolls = doc.scrollHeight > H + 1 && getComputedStyle(doc).overflowY !== "hidden" && getComputedStyle(document.body).overflowY !== "hidden";
    for (const c of controls) {
      const whole = rect(c.el);
      // A row that scrolls sideways of its own (the body map's chips) is reached by scrolling it, as a scroller
      // below the fold is; its own box must stay on the screen.
      let rowScroller: Element | null = null;
      for (let n = c.el.parentElement; n && n !== document.body && !rowScroller; n = n.parentElement) {
        const cs = getComputedStyle(n);
        if ((cs.overflowX === "auto" || cs.overflowX === "scroll") && n.scrollWidth > n.clientWidth + 1) rowScroller = n;
      }
      const side = rowScroller ? rect(rowScroller) : whole;
      if (side.l < -1 || side.r > W + 1) out.push(`offscreen: ${c.name} [${fmt(whole)}] cut at a side`);
      // Inside a scroller of its own it is reached by scrolling it; on the page, only if the page scrolls.
      let scroller = false;
      for (let n = c.el.parentElement; n && n !== document.body; n = n.parentElement) {
        const cs = getComputedStyle(n);
        if ((cs.overflowY === "auto" || cs.overflowY === "scroll") && n.scrollHeight > n.clientHeight + 1) scroller = true;
      }
      if (whole.t > H - 1 && !scrolls && !scroller && !dialog) out.push(`offscreen: ${c.name} [${fmt(whole)}] below the fold of a page that does not scroll`);
    }

    // Touch targets: 48 px a side; the T.C. keypad's keys 64 px.
    for (const c of controls) {
      if (c.el.closest("p, li") && c.el.tagName === "A") continue; // a link inside a sentence (WCAG 2.5.8 inline exception)
      const r = c.el.getBoundingClientRect();
      // The body map's regions are drawn shapes, kept at 48 px from the view's smallest drawn width up
      // (bodyMapShapes.ts VIEWS.minWidth, unit-tested); on a narrower tray (a 360 px phone) 44 px is the floor.
      // The T.C. keypad's keys: 64 px, 48 px on a phone (under 600 px wide), as tcScreen.spec.ts (#413) has it.
      const keypad = c.el.closest('.sg-dock[data-d="keypad"]') && c.el.matches(".sg-key") ? (W < 600 ? 48 : 64) : 0;
      const min = keypad || (c.el.matches(".sg-bm-r, .sg-bm-zoom") ? 44 : 48);
      if (r.width < min - 0.5 || r.height < min - 0.5) out.push(`target: ${c.name} is ${Math.round(r.width)}×${Math.round(r.height)} (< ${min})`);
    }

    // Corners: a control or pop-up with a surface (fill or outline) is never sharp; a glass one is a squircle.
    const surfaces = [...scope.querySelectorAll<HTMLElement>(`${controlsSel}, dialog[open], .gl-surface, [data-ui^="glass"], .sg-card, .pw-card, .rp-sheet`)].filter(shown);
    for (const el of surfaces) {
      const cs = getComputedStyle(el);
      const filled = cs.backgroundColor !== "rgba(0, 0, 0, 0)" && cs.backgroundColor !== "transparent";
      const outlined = parseFloat(cs.borderTopWidth) > 0 && cs.borderTopStyle !== "none";
      const glass = cs.backdropFilter !== "none" && cs.backdropFilter !== "";
      if (!filled && !outlined && !glass && cs.backgroundImage === "none") continue;
      if (el instanceof HTMLInputElement && (el.type === "checkbox" || el.type === "radio" || el.type === "range")) continue;
      const r = el.getBoundingClientRect();
      const radii = [cs.borderTopLeftRadius, cs.borderTopRightRadius, cs.borderBottomLeftRadius, cs.borderBottomRightRadius].map((v) => parseFloat(v) || 0);
      // A segment of a group (joined to its neighbour on one side) may be square on that side, never on all four.
      if (Math.max(...radii) < 4 && Math.min(r.width, r.height) > 12) out.push(`corner: ${label(el)} has sharp corners (${cs.borderRadius})`);
      const round = Math.min(...radii) >= Math.min(r.width, r.height) / 2 - 1;
      const shape = cs.getPropertyValue("corner-shape").trim();
      if (glass && !round && Math.max(...radii) >= 4 && shape && !/superellipse|squircle/.test(shape)) out.push(`corner: ${label(el)} is glass but not a squircle (corner-shape ${shape})`);
    }
    // Her figure (head and torso) over text, and the answer tray over her words (a sheet is in front of her: its text is not under her).
    if (!dialog) {
      for (const [cls, who] of [["sg-viva", "host"], ["sg-col", "colleague"]] as const) {
        for (const el of document.querySelectorAll<HTMLElement>(`.stg > .${cls}:not(.sg-rest)`)) {
          const cs = getComputedStyle(el);
          if (cs.display === "none" || cs.visibility === "hidden" || Number(cs.opacity) < 0.05) continue;
          const r = rect(el);
          const a = characters[who];
          const size = r.r - r.l;
          if (size < 2) continue;
          const cx = (r.l + r.r) / 2;
          const parts = [
            ["head", { l: cx - a.half * size, r: cx + a.half * size, t: r.t + a.head * size, b: r.t + a.chin * size }],
            ["torso", { l: cx - a.body * size, r: cx + a.body * size, t: r.t + a.chin * size, b: r.t + 0.94 * size }],
          ] as const;
          for (const [part, box] of parts) for (const t of texts) if (!t.el.closest(".sg-dock, .sg-sheet") && hit(box, t.box)) out.push(`overlap: the ${who}'s ${part} [${fmt(box)}] over the text ${t.name} [${fmt(t.box)}]`);
        }
      }
      for (const d of document.querySelectorAll(".stg .sg-dock:not(.is-gone)")) {
        if (!shown(d)) continue;
        const b = rect(d);
        for (const t of texts) if (!d.contains(t.el) && t.el.closest(".sg-say") && hit(b, t.box)) out.push(`overlap: the answer tray [${fmt(b)}] over her words ${t.name} [${fmt(t.box)}]`);
      }
    }
    return [...new Set(out)];
  }, { controlsSel: CONTROLS, characters: CHARACTERS });
}

/** Text contrast under 4.5:1 (axe-core's color-contrast rule). */
export async function contrastFindings(page: Page): Promise<Finding[]> {
  const r = await new AxeBuilder({ page }).withRules(["color-contrast"]).analyze();
  return r.violations.flatMap((v) => v.nodes.map((n) => `contrast: ${n.target.join(" ")} ${(n.any[0]?.message ?? "").replace(/\s+/g, " ").slice(0, 140)}`));
}

/** Waits until the finite animations on the screen have ended (or 2.5 s), so a check reads the final layout. */
export async function settle(page: Page): Promise<void> {
  await page.evaluate(() =>
    Promise.race([
      Promise.all(
        document
          .getAnimations()
          .filter((a) => a.effect?.getComputedTiming().iterations !== Infinity)
          .map((a) => a.finished.catch(() => undefined)),
      ),
      new Promise((r) => setTimeout(r, 2500)),
    ]),
  );
  await page.waitForTimeout(150);
}

/**
 * Motion probes, installed before the page loads: every layout shift after first paint (CLS, not after a
 * tap), every animation that starts (element, properties, duration) and the rAF frame times while one runs.
 */
export async function installMotionProbe(page: Page): Promise<void> {
  await page.addInitScript(() => {
    type Probe = { shifts: { value: number; at: number; sources: string[] }[]; frames: number[]; anims: { el: string; props: string[]; d: number; at: number; name: string }[]; lastInput: number };
    const probe: Probe = { shifts: [], frames: [], anims: [], lastInput: -1 };
    (window as unknown as { __design: Probe }).__design = probe;
    addEventListener("pointerdown", () => (probe.lastInput = performance.now()), true);
    addEventListener("keydown", () => (probe.lastInput = performance.now()), true);
    try {
      new PerformanceObserver((list) => {
        for (const e of list.getEntries() as (PerformanceEntry & { value: number; hadRecentInput: boolean; sources?: { node?: Node }[] })[]) {
          if (e.hadRecentInput) continue;
          const sources = (e.sources ?? []).map((s) => {
            const n = s.node as Element | undefined;
            return n && "className" in n ? `${n.tagName?.toLowerCase()}.${String(n.className).split(" ").slice(0, 2).join(".")}` : "?";
          });
          probe.shifts.push({ value: e.value, at: e.startTime, sources });
        }
      }).observe({ type: "layout-shift", buffered: true });
    } catch {
      // no layout-shift entries in this browser
    }
    let last = 0;
    const seen = new WeakSet<Animation>();
    const tick = (t: number) => {
      const running = document.getAnimations().filter((a) => a.playState === "running" && a.effect?.getComputedTiming().iterations !== Infinity);
      for (const a of running) {
        if (seen.has(a)) continue;
        seen.add(a);
        const el = (a.effect as KeyframeEffect | null)?.target as Element | null;
        const props = [...new Set(((a.effect as KeyframeEffect | null)?.getKeyframes() ?? []).flatMap((k) => Object.keys(k).filter((p) => !["offset", "easing", "composite", "computedOffset"].includes(p))))];
        probe.anims.push({ el: el ? `${el.tagName.toLowerCase()}.${String(el.className).split(" ").slice(0, 2).join(".")}` : "?", props, d: Number(a.effect?.getComputedTiming().duration ?? 0), at: t, name: (a as CSSAnimation).animationName ?? (a as CSSTransition).transitionProperty ?? "" });
      }
      if (running.length && last) probe.frames.push(t - last);
      last = running.length ? t : 0;
      requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  });
}

export type MotionReport = { shifts: { value: number; at: number; sources: string[] }[]; frames: number[]; anims: { el: string; props: string[]; d: number; at: number; name: string }[] };

export async function motionReport(page: Page, reset = false): Promise<MotionReport> {
  return page.evaluate((reset) => {
    const p = (window as unknown as { __design: MotionReport }).__design;
    const out = JSON.parse(JSON.stringify(p)) as MotionReport;
    if (reset) {
      p.shifts.length = 0;
      p.frames.length = 0;
      p.anims.length = 0;
    }
    return out;
  }, reset);
}

/** Properties a transition may animate without a layout or paint each frame (plus a few paint-only ones). */
export const COMPOSITED = new Set(["opacity", "transform", "translate", "scale", "rotate", "filter", "backdropFilter", "clipPath", "offsetDistance"]);
