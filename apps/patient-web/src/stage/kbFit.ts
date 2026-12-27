/**
 * HF2-grid (owner 2026-12-26): with the keyboard sheet up on a landscape screen, how far the sheet gives way (0..1,
 * stage.css --kbf) and how far her words shrink (--say-fit), so the question is always whole above it. One pass of the
 * stage layout reads the room and calls kbStep; it is pure, so the settling can be tested pass by pass (kbFit.test.ts).
 */

/** How far the keyboard sheet can give way, in px, at --kbf 1 (stage.css: keys 49.6 → 48 px, the gaps, the padding and the
 *  bottom margin): the measured shortfall is turned into --kbf by this. */
export const KB_GIVE = 60;
/** The fit aims for KB_AIM px to spare under her words; the sheet's room is given back only past KB_SLACK px spare: in between it
 *  holds still, so a pixel of text measure (Arabic lines move by one or two between passes) never sets it swinging. */
export const KB_AIM = 4;
export const KB_SLACK = 10;
/** The longest her words wait for the layout to stand still before they shrink to the room as it is read (C-MED: a room
 *  that never settles, a looping animation or a sheet that keeps resizing, never leaves the question too big for it). */
export const KB_WAIT = 500;
/** The most her words shrink in one pass (of --say-fit). */
export const KB_STEP = 0.05;
/** Her words' own size aims at KB_FIT_AIM px to spare (not KB_AIM: run 52062082174 settled Arabic 3% under the size that fits). */
export const KB_FIT_AIM = 1;
/** Passes in a row that must read the same room and width before her words shrink. */
export const KB_SAME = 3;

export type KbState = {
  kbf: number;
  sayFit: number;
  // The last size of her words seen not to fit once the layout stood still, with the room and width it was read in:
  // the fit never grows back to it in that same or a smaller room (so a pixel of text measure cannot swing it), and
  // forgets it when the room grows by a pixel or the width changes.
  fail: { fit: number; bare: number; w: number } | null;
  // The room and width the previous pass read, and how many passes in a row read it: her words shrink only when
  // KB_SAME passes agree (the layout stands still; two agreeing mid-move shrank Arabic early in run 52101498158).
  last: string;
  same: number;
  // When her words first lacked room with the sheet given way and the layout still moving (0: they do not).
  short: number;
  // The tallest her words were read at this size in this room: they grow back only from it, so a pass that reads
  // Arabic a pixel short never grows them to a size the next pass finds too big (kbFit.test.ts, measure jitter).
  peak: number;
  peakAt: string;
  peakN: number;
  // The tallest her words were ever read per unit of size at this column width (their height over --say-fit as
  // applied): sizes are aimed from it, so a pixel of measure seen once is never forgotten (one pass in five read a
  // pixel more and swung the fit three times, kbFit.test.ts). A line fewer starts it afresh.
  tall: number;
  tallW: number;
};

export const kbInitial = (): KbState => ({ kbf: 0, sayFit: 1, fail: null, last: "", same: 0, short: 0, peak: 0, peakAt: "", peakN: 0, tall: 0, tallW: -1 });

/** What one pass read: her words' room without her (bare), the line under them (underL), their height (need), the
 *  column's width (w) and the time (now, ms). */
export type KbRead = { bare: number; underL: number; need: number; w: number; now: number };

/**
 * One pass: first the sheet gives way (its 48 px keys, about KB_GIVE px in all), then her words' own size. Both are
 * given back once there is room to spare. Returns true when the pass must be read again next frame.
 */
export function kbStep(s: KbState, r: KbRead): boolean {
  const fits = r.bare - r.underL;
  const spare = fits - r.need;
  const read = `${Math.round(r.bare)}:${r.w}`;
  // The moment after the tap her words' column, the sheet and she are still on their way: what is read then
  // is not where they stand (run 52025530251: her Arabic words shrank to 0.88 in the first frames, then the
  // dead band kept them at 0.93-0.97 where 1.0 fits). Her words shrink only once KB_SAME passes read the same
  // room and width; until then only the sheet gives way, and the pass is read again next frame.
  // A room that never settles still gets fitted: past KB_WAIT ms of lacking room it is taken as it is read.
  if (spare >= 0 || s.kbf < 1) s.short = 0;
  else if (!s.short) s.short = r.now;
  s.same = read === s.last ? s.same + 1 : 1;
  s.last = read;
  const at = `${read}:${s.sayFit}`;
  s.peak = at === s.peakAt ? Math.max(s.peak, r.need) : r.need;
  s.peakN = at === s.peakAt ? s.peakN + 1 : 1;
  s.peakAt = at;
  const applied = Number(s.sayFit.toFixed(3));
  const per = r.need / Math.max(0.01, applied);
  // a fall of more than 3% is a line fewer (a pixel of measure is 0.6% of Arabic's 173 px): it starts afresh
  s.tall = r.w === s.tallW && per > s.tall * 0.97 ? Math.max(s.tall, per) : per;
  s.tallW = r.w;
  // grown only once KB_SAME passes have read her words at this size in this room
  const held = s.peakN >= KB_SAME;
  const still = s.same >= KB_SAME || (s.short > 0 && r.now - s.short >= KB_WAIT);
  const fail = s.fail;
  const ceil = fail && fail.w === r.w && r.bare <= fail.bare ? fail.fit - 0.005 : 1;
  if (spare < 0) {
    if (s.kbf < 1) s.kbf = Math.min(1, s.kbf + (KB_AIM - spare) / KB_GIVE);
    else if (still) {
      s.fail = { fit: s.sayFit, bare: r.bare, w: r.w };
      // never more than KB_STEP a pass: what one odd measure says never shrinks her words at once
      s.sayFit = Math.max(0.6, s.sayFit - KB_STEP, Math.min(s.sayFit * ((fits - KB_FIT_AIM) / r.need), (fits - KB_FIT_AIM) / s.tall));
    }
    return !still || s.kbf < 1;
  }
  // room to grow back before this size is read KB_SAME times: read it again next frame
  if (s.sayFit < 1 && !held && fits - s.peak > KB_FIT_AIM) return true;
  if (s.sayFit < 1 && held && fits - s.peak > KB_FIT_AIM) {
    // back up to the size that fits with KB_FIT_AIM px to spare, once the layout stands still and from the tallest
    // read at this size, never to a size seen not to fit in this room
    const to = Math.min(1, ceil, s.sayFit * ((fits - KB_FIT_AIM) / Math.max(1, s.peak)), (fits - KB_FIT_AIM) / s.tall);
    if (to > s.sayFit + 0.001) s.sayFit = to;
  } else if (s.sayFit >= 1 && spare > KB_SLACK && s.kbf > 0) {
    s.kbf = Math.max(0, s.kbf - (spare - KB_AIM) / KB_GIVE);
  }
  return false;
}
