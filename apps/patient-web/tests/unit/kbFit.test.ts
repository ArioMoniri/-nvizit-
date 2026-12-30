import { describe, expect, it } from "vitest";
import { BM_MAX, bmShort, figHoldInitial, figureHold, KB_GIVE, KB_LEND, KB_LEND_MAX_SHORT, kbInitial, kbStep } from "../../src/stage/kbFit";

/**
 * HF2 (C-MED, c6dde59cd): her words' size settles and holds when the room leaves only about a pixel to spare: it never
 * swings between growing and shrinking. The stage is simulated pass by pass: the sheet gives its room back as --kbf
 * (KB_GIVE px at 1), her words are as tall as their size makes them (rounded, as the browser reads scrollHeight), and
 * the size is applied as stage.css gets it (--say-fit to three decimals).
 */
type Sim = { fits: number[]; sizes: number[]; changes: number; reversals: number; settledAt: number; grows: number };

/** room0 may move with time (ms): the end of a slide, read every pass as a float, as the layout reads it. */
function simulate(room0: number | ((ms: number) => number), full: number, every: number, passes = 400): Sim {
  const s = kbInitial();
  const underL = 40;
  const fits: number[] = [];
  const sizes: number[] = [];
  let changes = 0;
  let reversals = 0;
  let dir = 0;
  let settledAt = 0;
  let grows = 0;
  for (let i = 0; i < passes; i++) {
    const applied = Number(s.sayFit.toFixed(3));
    const r0 = typeof room0 === "number" ? room0 : room0(i * 16.7);
    const bare = r0 + Number(s.kbf.toFixed(3)) * KB_GIVE + underL;
    // Arabic lines measure a pixel apart between passes (KB_AIM's note): one pass in `every` reads one more
    const need = Math.round(full * applied) + (every && i % every === every - 1 ? 1 : 0);
    kbStep(s, { bare, underL, need, w: 900, now: i * 16.7 });
    const next = Number(s.sayFit.toFixed(3));
    if (next !== applied) {
      const d = Math.sign(next - applied);
      if (dir && d !== dir) reversals++;
      if (d > 0) grows++;
      dir = d;
      changes++;
      settledAt = i + 1;
    }
    fits.push(bare - underL - Math.round(full * next));
    sizes.push(next);
  }
  return { fits, sizes, changes, reversals, settledAt, grows };
}

/** The largest size, to three decimals, at which her words fit the room with the sheet fully given way. */
const best = (room: number, full: number) => {
  let f = 1;
  while (f > 0.6 && Math.round(full * f) > room) f = Number((f - 0.001).toFixed(3));
  return f;
};

describe("HF2 her words' size at about a pixel to spare", () => {
  const FULL = 173.4; // Arabic at 1280x800: four lines, 173 px at size 1
  // rooms from 20 px short to 2 px over, a quarter pixel apart; the sheet's 60 px are given first, so short of FULL by 60 + d
  const rooms: number[] = [];
  for (let d = -2; d <= 20; d += 0.25) rooms.push(FULL - KB_GIVE - d);

  for (const every of [0, 2, 3, 5]) {
    const jitter = every > 0;
    it(`settles once and holds, never shrinking and growing in turn${jitter ? ` (a pixel of jitter, 1 pass in ${every})` : ""}`, () => {
      let worst = 0;
      for (const room0 of rooms) {
        const r = simulate(room0, FULL, every);
        worst = Math.max(worst, r.reversals);
        const tail = r.sizes.slice(-200);
        const end = tail[0] ?? 0;
        // it stands still: the last 200 passes hold one size
        expect(new Set(tail).size, `room ${room0}`).toBe(1);
        // no flip-flop, and no dip (C-MED gate): in a room that stands still her words only ever shrink, never grow back
        expect(r.reversals, `room ${room0}`).toBe(0);
        expect(r.grows, `room ${room0}`).toBe(0);
        expect(r.changes, `room ${room0}`).toBeLessThanOrEqual(8);
        // whole above the sheet, and not smaller than needed: within half a percent of the largest size that fits
        const room = room0 + KB_GIVE;
        expect(Math.round(FULL * end), `room ${room0}`).toBeLessThanOrEqual(room);
        // (run 52149168410: aimed a pixel under, Arabic stopped at 0.991 where 0.998 fits): with a steady measure it
        // stops at the largest size that fits, to the thousandth; with a pixel of jitter, at the largest that fits it
        expect(end, `room ${room0}`).toBeGreaterThanOrEqual(best(room - (jitter ? 1 : 0), FULL));
        // it walks down a thousandth at a time from just over the largest size that can fit: settled within 40 passes
        expect(r.settledAt, `room ${room0}`).toBeLessThanOrEqual(40);
      }
      console.log(`KBFIT every=${every} worst reversals ${worst}`);
    });
  }

  it("a size that wraps to a line fewer settles at the largest size that fits, not under it", () => {
    // five lines of 34.7 px at size 1 (173.4 px); at 0.9 and under they wrap to four: in a room of 150 px the largest
    // fitting size with four lines is about 1.07, so it stops just under the wrap, at 0.899
    const s = kbInitial();
    const lines = (f: number) => (f < 0.9 ? 4 : 5);
    let last = 1;
    let changes = 0;
    for (let i = 0; i < 400; i++) {
      const applied = Number(s.sayFit.toFixed(3));
      const bare = 90 + Number(s.kbf.toFixed(3)) * KB_GIVE + 40;
      kbStep(s, { bare, underL: 40, need: Math.round(lines(applied) * 34.68 * applied), w: 900, now: i * 16.7 });
      const next = Number(s.sayFit.toFixed(3));
      if (next !== last) changes++;
      last = next;
    }
    expect(last).toBeGreaterThanOrEqual(0.894);
    expect(last).toBeLessThan(0.9);
    expect(changes).toBeLessThanOrEqual(6);
  });

  it("PIN C-MED AR 1280x800 (run 52149168410): 173 px room, 174 px at size 1: the first shrink leaves no spare pixel, ends 0.998 or over, never grows", () => {
    // its height at size 1 is 173.6 px (174 read; at 0.998, 173.25: 173 read, and before's 36.407 px font). 12c6d213b
    // aimed a pixel under and held 0.991 with a 172 px question in the 173 px room; here it walks down from 0.999
    const r = simulate(173 - KB_GIVE, 173.6, 0);
    expect(r.sizes.at(-1)).toBeGreaterThanOrEqual(0.998);
    expect(r.grows).toBe(0);
    expect(r.reversals).toBe(0);
    // whole, and less than a pixel to spare: no pixel left that a later growth would take back (the dip)
    expect(r.fits.at(-1)).toBeGreaterThanOrEqual(0);
    expect(r.fits.at(-1)).toBeLessThan(1);
    expect(Math.min(...r.sizes)).toBe(r.sizes.at(-1));
    // and if it reads a hair taller (173.8 px at size 1), still the largest size that fits
    const t = simulate(173 - KB_GIVE, 173.8, 0);
    expect(t.sizes.at(-1)).toBe(best(173, 173.8));
    expect(t.grows).toBe(0);
  });

  it("PIN C-MED AR 1280x800, 12c6d213b's held state: 0.991 with a 172 px question in a 173 px room grows, and never shrinks after", () => {
    // 12c6d213b shrank in a room read mid-slide and held 0.991 (a 172 px question) once the room was 173 px. Seeded
    // there (the sheet given way, that shrink made in the smaller room), the step must grow, only to a size sure to
    // fit, so no shrink follows. (Reaching that state is itself the dip: the stillness read to the hundredth of a
    // pixel, pinned below, keeps a shrink from being made before the room stands.)
    const s = kbInitial();
    s.kbf = 1;
    s.sayFit = 0.991;
    s.fail = { fit: 1, bare: 172.3 + 40, w: 900, per: 173.5 };
    const sizes: number[] = [];
    for (let i = 0; i < 200; i++) {
      const applied = Number(s.sayFit.toFixed(3));
      const need = Math.round(173.6 * applied);
      if (i === 0) expect(need).toBe(172);
      kbStep(s, { bare: 173 + 40, underL: 40, need, w: 900, now: i * 16.7 });
      sizes.push(Number(s.sayFit.toFixed(3)));
    }
    const end = sizes.at(-1) ?? 0;
    expect(end).toBeGreaterThan(0.991);
    expect(Math.round(173.6 * end)).toBeLessThanOrEqual(173);
    // it grows and never shrinks after
    for (let i = 1; i < sizes.length; i++) expect(sizes[i]).toBeGreaterThanOrEqual(sizes[i - 1] ?? 0);
    console.log(`KBFIT pin held-state: 0.991 -> ${end} (${new Set(sizes).size - 1} change)`);
  });

  it("a room still growing its last pixel at the end of a slide is not fitted until it stands still: no dip", () => {
    // the end of a 340 ms slide: the room grows by 0.9 px in ever smaller steps, less than a pixel a frame (three
    // whole-pixel reads agreed at 9 ms in run 52149168410 and shrank Arabic to 0.987; the room was whole at 278 ms)
    for (const full of [173.4, 173.6, 173.8]) {
      const room = (ms: number) => 173 - KB_GIVE - 0.9 * Math.pow(Math.max(0, 1 - ms / 340), 3);
      const r = simulate(room, full, 0);
      expect(r.grows, `full ${full}`).toBe(0);
      expect(r.reversals, `full ${full}`).toBe(0);
      expect(r.sizes.at(-1), `full ${full}`).toBe(best(173, full));
    }
  });

  it("passes called within one frame are one read: a slide with three passes a frame is not fitted until it stands", () => {
    // run 52195655090, Arabic at 1920x1080: three passes 9 ms after the tap read the same layout (the observers call
    // the pass more than once a frame) and shrank to 0.944 mid-slide, then grew back to 1 (a dip). Here the room grows
    // 30 px over 340 ms, three passes a frame; it must not shrink before it stands, and never grow.
    const s = kbInitial();
    s.kbf = 1;
    const full = 173.6;
    const sizes: number[] = [];
    for (let f = 0; f < 120; f++) {
      const ms = f * 16.7;
      const room = 173 - 30 * Math.pow(Math.max(0, 1 - ms / 340), 2);
      for (let k = 0; k < 3; k++) {
        const applied = Number(s.sayFit.toFixed(3));
        kbStep(s, { bare: room + 40, underL: 40, need: Math.round(full * applied), w: 900, now: ms + k * 0.2 });
      }
      sizes.push(Number(s.sayFit.toFixed(3)));
    }
    for (let i = 1; i < sizes.length; i++) expect(sizes[i]).toBeLessThanOrEqual(sizes[i - 1] ?? 1);
    expect(sizes.at(-1)).toBe(best(173, full));
  });

  it("while it waits and walks down, no line is cut: the box is lent what it lacks (at most KB_LEND), nothing once they fit", () => {
    // run 52197382896, Arabic at 1280x800: 2 px out of sight for two frames while the room still moved
    const s = kbInitial();
    s.kbf = 1;
    const full = 173.6;
    for (let f = 0; f < 120; f++) {
      const ms = f * 16.7;
      const room = 173 - 4 * Math.pow(Math.max(0, 1 - ms / 340), 2);
      const applied = Number(s.sayFit.toFixed(3));
      const need = Math.round(full * applied);
      kbStep(s, { bare: room + 40, underL: 40, need, w: 900, now: ms });
      // a hair short: what this pass sets as the box (--cap less the «Dinle») holds her words as read;
      // further short (the room still on its way): nothing lent
      if (need - room <= KB_LEND_MAX_SHORT) expect(Math.round(room) + s.lend + 0.02, `frame ${f}`).toBeGreaterThanOrEqual(need);
      else expect(s.lend, `frame ${f}`).toBe(0);
      expect(s.lend, `frame ${f}`).toBeLessThanOrEqual(KB_LEND);
    }
    expect(s.lend).toBe(0);
    expect(Number(s.sayFit.toFixed(3))).toBe(best(173, full));
  });

  it("PIN C-MED laptop 1440x900 AR (run 52199784890): a first pass 5 px short lends nothing; 1 px short lends 2", () => {
    const s = kbInitial();
    s.kbf = 1;
    kbStep(s, { bare: 165 + 40, underL: 40, need: 170, w: 1000, now: 9 });
    expect(s.lend).toBe(0);
    kbStep(s, { bare: 169 + 40, underL: 40, need: 170, w: 1000, now: 24 });
    expect(s.lend).toBe(2);
  });

  it("PIN C-UI HF2 traces 52661517297, 52663606228 (AR 1440x900): the sheet's room is given back only in a room that stands still", () => {
    // a room read 20 px roomy on single passes amid others (a layout still moving) gave the sheet's room back, the
    // words lacked 9 px, it was taken again: a swing every half second. Given back only after KB_SAME still reads.
    const s = kbInitial();
    s.kbf = 0.3;
    // one roomy read, then the room it really is (4 px to spare at kbf 0.3)
    kbStep(s, { bare: 170 + 20 + 40, underL: 40, need: 170, w: 900, now: 0 });
    expect(s.kbf).toBe(0.3);
    kbStep(s, { bare: 170 + 4 + 40, underL: 40, need: 170, w: 900, now: 16.7 });
    expect(s.kbf).toBe(0.3);
    // a room that stands roomy is given back to KB_AIM to spare
    for (let i = 2; i < 12; i++) kbStep(s, { bare: 170 + 20 + 40, underL: 40, need: 170, w: 900, now: i * 16.7 });
    expect(s.kbf).toBeLessThan(0.3);
    // given back by the most the sheet gives (KB_GIVE_MAX), never more than what was to spare: on a screen where the
    // sheet gives 89 px at kbf 1 (1920x1080), 7 px over KB_AIM gives back under 7 px
    const g = kbInitial();
    g.kbf = 0.3;
    // the room as the sheet gives it: 11 px to spare at kbf 0.3, 89 px a unit of kbf
    const roomAt = (k: number) => 194.3 + Number(k.toFixed(3)) * 89;
    for (let i = 0; i < 60; i++) {
      kbStep(g, { bare: roomAt(g.kbf), underL: 40, need: 170, w: 900, now: i * 16.7 });
      expect(roomAt(g.kbf) - 40 - 170, `pass ${i}`).toBeGreaterThanOrEqual(3.9);
    }
    expect(g.kbf).toBeLessThan(0.3);
    // what stands under her words gone for two frames (the "Dinle") gives nothing back
    const u = kbInitial();
    u.kbf = 0.3;
    for (let i = 0; i < 40; i++) {
      const gone = i % 12 === 8 || i % 12 === 9;
      kbStep(u, { bare: 170 + 6 + 82, underL: gone ? 0 : 82, need: 170, w: 900, now: i * 16.7 });
    }
    expect(u.kbf).toBeGreaterThan(0.29);
    // a pass reading the question 20 px short in a room that stands (mid re-render) gives nothing back
    const t = kbInitial();
    t.kbf = 0.3;
    for (let i = 0; i < 12; i++) kbStep(t, { bare: 170 + 4 + 40, underL: 40, need: i === 8 ? 150 : 170, w: 900, now: i * 16.7 });
    expect(t.kbf).toBe(0.3);
  });

  it("right at a pixel to spare it never moves at all", () => {
    // the room leaves exactly 1 px under full size: no shrink, no grow, size 1 throughout
    const r = simulate(Math.round(FULL) + 1 - KB_GIVE, FULL, 0);
    expect(r.changes).toBe(0);
    expect(r.sizes.at(-1)).toBe(1);
  });
});

describe("bmShort: the body map's question whole above its tray", () => {
  it("PIN C-MED designRegression 1280x800: tray at 137, words from 112, a 23 px line: gives up what it lacks", () => {
    // room 137 - 112 - 8 = 17 for 23 px: 6 px short; read again (from the same first tray top): no change
    const s = bmShort(0, { trayTop0: 137, wordsTop: 112, need: 23 });
    expect(s).toBe(6);
    expect(bmShort(s, { trayTop0: 137, wordsTop: 112, need: 23 })).toBe(6);
  });
  it("PIN map proof 52370675483: read pass after pass it never runs away (was 96 px, an 84 px gap)", () => {
    let s = 0;
    for (let n = 0; n < 200; n++) s = bmShort(s, { trayTop0: 137, wordsTop: 112, need: 23 });
    expect(s).toBe(6);
  });
  it("the TR resume line and the question (two lines): more; words coming in never take it back", () => {
    let s = bmShort(0, { trayTop0: 137, wordsTop: 112, need: 23 });
    s = bmShort(s, { trayTop0: 137, wordsTop: 112, need: 50 });
    expect(s).toBe(33);
    expect(bmShort(s, { trayTop0: 137, wordsTop: 112, need: 0 })).toBe(33);
  });
  it("room to spare: nothing; never past BM_MAX", () => {
    expect(bmShort(0, { trayTop0: 300, wordsTop: 112, need: 50 })).toBe(0);
    expect(bmShort(0, { trayTop0: 137, wordsTop: 112, need: 500 })).toBe(BM_MAX);
  });

  it("PIN C-UI HF2 traces 52664897833, 52669588440 (AR 1920x1080): the keyboard down and back up within 90 ms, her figure never moves", () => {
    // passes every frame: up, down for 90 ms (her words' column gliding the whole time), up again
    const h = figHoldInitial();
    const moved: number[] = [];
    for (let ms = 0; ms <= 600; ms += 16) {
      const kb = !(ms >= 200 && ms < 290);
      if (!figureHold(h, kb, true, !kb) && !kb) moved.push(ms);
    }
    expect(moved).toEqual([]);
    // down for good: held while the column glides, placed once it has its width
    const d = figHoldInitial();
    figureHold(d, true, true, false);
    expect(figureHold(d, false, true, true)).toBe(true);
    expect(figureHold(d, false, true, true)).toBe(true);
    expect(figureHold(d, false, true, false)).toBe(false);
    expect(figureHold(d, false, true, true)).toBe(false);
    // a portrait screen (the keyboard is the ordinary tray there) and a column that does not glide: never held
    const q = figHoldInitial();
    figureHold(q, true, false, false);
    expect(figureHold(q, false, false, true)).toBe(false);
    const r = figHoldInitial();
    figureHold(r, true, true, false);
    expect(figureHold(r, false, true, false)).toBe(false);
  });
});
