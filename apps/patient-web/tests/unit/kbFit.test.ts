import { describe, expect, it } from "vitest";
import { KB_GIVE, kbInitial, kbStep } from "../../src/stage/kbFit";

/**
 * HF2 (C-MED, c6dde59cd): her words' size settles and holds when the room leaves only about a pixel to spare: it never
 * swings between growing and shrinking. The stage is simulated pass by pass: the sheet gives its room back as --kbf
 * (KB_GIVE px at 1), her words are as tall as their size makes them (rounded, as the browser reads scrollHeight), and
 * the size is applied as stage.css gets it (--say-fit to three decimals).
 */
type Sim = { fits: number[]; sizes: number[]; changes: number; reversals: number; settledAt: number };

function simulate(room0: number, full: number, every: number, passes = 400): Sim {
  const s = kbInitial();
  const underL = 40;
  const fits: number[] = [];
  const sizes: number[] = [];
  let changes = 0;
  let reversals = 0;
  let dir = 0;
  let settledAt = 0;
  for (let i = 0; i < passes; i++) {
    const applied = Number(s.sayFit.toFixed(3));
    const bare = room0 + Number(s.kbf.toFixed(3)) * KB_GIVE + underL;
    // Arabic lines measure a pixel apart between passes (KB_AIM's note): one pass in `every` reads one more
    const need = Math.round(full * applied) + (every && i % every === every - 1 ? 1 : 0);
    kbStep(s, { bare, underL, need, w: 900, now: i * 16.7 });
    const next = Number(s.sayFit.toFixed(3));
    if (next !== applied) {
      const d = Math.sign(next - applied);
      if (dir && d !== dir) reversals++;
      dir = d;
      changes++;
      settledAt = i + 1;
    }
    fits.push(bare - underL - Math.round(full * next));
    sizes.push(next);
  }
  return { fits, sizes, changes, reversals, settledAt };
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
        // no flip-flop: at most one turn from shrinking to growing back (a shrink read a pixel short, then the fit)
        expect(r.reversals, `room ${room0}`).toBe(0);
        expect(r.changes, `room ${room0}`).toBeLessThanOrEqual(4);
        // whole above the sheet, and not smaller than needed: within half a percent of the largest size that fits
        const room = room0 + KB_GIVE;
        expect(Math.round(FULL * end), `room ${room0}`).toBeLessThanOrEqual(room);
        expect(end, `room ${room0}`).toBeGreaterThanOrEqual(best(room - (jitter ? 1 : 0) - 1, FULL) - 0.005);
        // it settles within 40 passes of the tap
        expect(r.settledAt, `room ${room0}`).toBeLessThanOrEqual(20);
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

  it("right at a pixel to spare it never moves at all", () => {
    // the room leaves exactly 1 px under full size: no shrink, no grow, size 1 throughout
    const r = simulate(Math.round(FULL) + 1 - KB_GIVE, FULL, 0);
    expect(r.changes).toBe(0);
    expect(r.sizes.at(-1)).toBe(1);
  });
});
