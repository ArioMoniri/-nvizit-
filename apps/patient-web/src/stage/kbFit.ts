/**
 * HF2-grid (owner 2026-12-26): with the keyboard sheet up on a landscape screen, how far the sheet gives way (0..1,
 * stage.css --kbf) and how far her words shrink (--say-fit), so the question is always whole above it. One pass of the
 * stage layout reads the room and calls kbStep; it is pure, so the settling can be tested pass by pass (kbFit.test.ts).
 */

/** How far the keyboard sheet can give way, in px, at --kbf 1 (stage.css: keys 49.6 → 48 px, the gaps, the padding and the
 *  bottom margin): the measured shortfall is turned into --kbf by this. */
export const KB_GIVE = 60;
/** The most the sheet can give way, in px, at --kbf 1, on the largest screen (its keys, gaps and padding are in rem: about
 *  65 px at 1280x800, 74 at 1440x900, 89 at 1920x1080, C-UI HF2 trace 52665896944). Its room is given back by this, so a
 *  give-back never takes more than the room to spare (by KB_GIVE it took 11 px for 7 at 1920x1080 and left none, and
 *  the next pixel of measure cut the question): it takes by the least (KB_GIVE) and gives back by the most. */
export const KB_GIVE_MAX = 110;
/** The fit aims for KB_AIM px to spare under her words; the sheet's room is given back only past KB_SLACK px spare: in between it
 *  holds still, so a pixel of text measure (Arabic lines move by one or two between passes) never sets it swinging. */
export const KB_AIM = 4;
export const KB_SLACK = 10;
/** The longest her words wait for the layout to stand still before they shrink to the room as it is read (C-MED: a room
 *  that never settles, a looping animation or a sheet that keeps resizing, never leaves the question too big for it). */
export const KB_WAIT = 500;
/** The most her words shrink in one pass (of --say-fit). */
export const KB_STEP = 0.05;
/** Her words' own size is grown back only to a size sure to fit with this many px to spare (KB_AIM is the sheet's). */
export const KB_FIT_AIM = 0;
/** Less than this short of a pixel is taken as the pixel (Chrome lays out in 1/64 px). */
export const KB_HAIR = 0.02;
/** Passes in a row that must read the same room and width before her words shrink, */
export const KB_SAME = 3;
/** ... over at least this long (ms): passes called by the observers within one frame read the same layout, so three
 *  of them agreed 9 ms after the tap and shrank Arabic at 1920x1080 to 0.944 mid-move (run 52195655090). */
export const KB_STILL = 50;
/** While the fit waits for the room to stand still, her words' box may reach this many px into the 8 px kept above the
 *  sheet (place.ts captionRoom), so no line is cut while they keep their size (C-MED, run 52197382896: Arabic at
 *  1280x800, 2 px out of sight for two frames while the room still moved). */
export const KB_LEND = 3;
/** A shortfall past this many px is a room still on its way (her words' column entering, the sheet rising), not a
 *  hair: nothing is lent then, since the box would reach the sheet while the column still moves (C-MED, run
 *  52199784890: laptop 1440x900 Arabic, a first frame 9 px under the sheet with 6 px lent). */
export const KB_LEND_MAX_SHORT = 2;

export type KbState = {
  kbf: number;
  sayFit: number;
  // The last size of her words seen not to fit once the layout stood still, with the room and width it was read in:
  // the fit never grows back to it in that same or a smaller room (so a pixel of text measure cannot swing it), and
  // forgets it when the room grows or the width changes; with how tall they were per unit of size then (per).
  fail: { fit: number; bare: number; w: number; per: number } | null;
  // The room and width the previous pass read, and how many passes in a row read it: her words shrink only when
  // KB_SAME passes agree (the layout stands still; two agreeing mid-move shrank Arabic early in run 52101498158).
  last: string;
  same: number;
  sameAt: number;
  // When her words first lacked room with the sheet given way and the layout still moving (0: they do not).
  short: number;
  // The tallest her words were read at this size in this room: they grow back only from it, so a pass that reads
  // Arabic a pixel short never grows them to a size the next pass finds too big (kbFit.test.ts, measure jitter).
  peak: number;
  peakAt: string;
  peakN: number;
  peakT: number;
  // The least her words can be per unit of size at this column width, from every read (their height less the half
  // pixel scrollHeight rounds off, over --say-fit as applied): no size above (room + ½) / tall can fit, so a shrink aims
  // just under it and walks down from there, never past the largest size that fits (run 52149168410: aimed a pixel
  // under, Arabic stopped at 0.991 where 0.998 fits). A pixel of measure seen once is never forgotten; a line fewer
  // (a fall of more than 3%) starts it afresh.
  tall: number;
  tallW: number;
  // px her words' box is lent past the room (--cap) while they lack room with the sheet given way: 0 once they fit.
  lend: number;
};

export const kbInitial = (): KbState => ({ kbf: 0, sayFit: 1, fail: null, last: "", same: 0, sameAt: 0, short: 0, peak: 0, peakAt: "", peakN: 0, peakT: 0, tall: 0, tallW: -1, lend: 0 });

/** What one pass read: her words' room without her (bare), the line under them (underL), their height (need), the
 *  column's width (w) and the time (now, ms). */
export type KbRead = { bare: number; underL: number; need: number; w: number; now: number };

/**
 * One pass: first the sheet gives way (its 48 px keys, about KB_GIVE px in all), then her words' own size. Both are
 * given back once there is room to spare. Returns true when the pass must be read again next frame.
 */
export function kbStep(s: KbState, r: KbRead): boolean {
  // a hair under a whole pixel is layout's own rounding (1/64 px units), not a pixel lacking
  const fits = r.bare - r.underL + KB_HAIR;
  const spare = fits - r.need;
  // The moment after the tap her words' column, the sheet and she are still on their way: what is read then
  // is not where they stand (run 52025530251: her Arabic words shrank to 0.88 in the first frames). Her words shrink
  // only once KB_SAME passes read the same room and width, to the hundredth of a pixel: the end of a slide moves less
  // than a pixel a frame, and three whole-pixel reads agreed there and shrank Arabic before the room had grown its
  // last pixel (run 52149168410, 0.987 at 9 ms, the room whole at 278 ms). Until then only the sheet gives way.
  // A room that never settles still gets fitted: past KB_WAIT ms of lacking room it is taken as it is read.
  // (what stands under her words is part of the room: the "Dinle" left the page for a frame or two every few hundred
  // ms, and a pass that read the room without it gave the sheet's room all back, to take it again a frame later, a
  // 12 px cut each time: C-UI HF2 trace 52668117856, Arabic at 1280x800 and 1920x1080)
  const read = `${r.bare.toFixed(2)}:${r.underL.toFixed(2)}:${r.w}`;
  if (spare >= 0 || s.kbf < 1) s.short = 0;
  else if (!s.short) s.short = r.now;
  if (read !== s.last) s.sameAt = r.now;
  s.same = read === s.last ? s.same + 1 : 1;
  s.last = read;
  const at = `${read}:${s.sayFit}`;
  if (at !== s.peakAt) s.peakT = r.now;
  s.peak = at === s.peakAt ? Math.max(s.peak, r.need) : r.need;
  s.peakN = at === s.peakAt ? s.peakN + 1 : 1;
  s.peakAt = at;
  const applied = Math.max(0.01, Number(s.sayFit.toFixed(3)));
  const per = (r.need - 0.5) / applied;
  s.tall = r.w === s.tallW && per > s.tall * 0.97 ? Math.max(s.tall, per) : per;
  s.tallW = r.w;
  // scrollHeight is whole: her words fit while their true height stays under the room's last whole pixel and a half
  const top = Math.floor(fits) + 0.5;
  const held = s.peakN >= KB_SAME && r.now - s.peakT >= KB_STILL;
  const still = (s.same >= KB_SAME && r.now - s.sameAt >= KB_STILL) || (s.short > 0 && r.now - s.short >= KB_WAIT);
  const fail = s.fail;
  // In the room of the last shrink, or a smaller one, her words never grow back: a shrink then a growth is the dip
  // the patient sees. A room grown since, or another width, lets them grow (only to a size sure to fit).
  // Only a line fewer since (a fall of more than 3% per unit of size: the shrink crossed where they wrap) lets them
  // grow back in that room, to just under the size seen not to fit.
  const same = fail && fail.w === r.w && r.bare <= fail.bare + 0.01;
  const ceil = !fail || !same ? 1 : per < fail.per * 0.97 ? fail.fit - 0.001 : s.sayFit;
  // while it waits for the room to stand and while it walks down (lacking room, the sheet given way): lend the box what
  // it lacks, a pixel over for scrollHeight's rounding, never past KB_LEND; nothing once her words fit,
  // and nothing for a shortfall past KB_LEND_MAX_SHORT (a room still on its way)
  s.lend = spare < 0 && s.kbf >= 1 && -spare <= KB_LEND_MAX_SHORT ? Math.min(KB_LEND, Math.ceil(-spare) + 1) : 0;
  if (spare < 0) {
    if (s.kbf < 1) s.kbf = Math.min(1, s.kbf + (KB_AIM - spare) / KB_GIVE);
    else if (still) {
      s.fail = { fit: s.sayFit, bare: r.bare, w: r.w, per };
      // Down only: just under the largest size that can fit (from the least her words can be per unit), at least a
      // thousandth, at most KB_STEP a pass (what one odd measure says never shrinks her words at once). Read again
      // next frame; it walks down a thousandth at a time until they fit, so it stops at the largest size that does.
      // (A thousandth may not change their box, capped at the room, so nothing else would call the next pass.)
      const most = Math.floor((top / s.tall) * 1000 - 1e-6) / 1000;
      const was = s.sayFit;
      s.sayFit = Math.max(0.6, Number((s.sayFit - KB_STEP).toFixed(3)), Math.min(Number((s.sayFit - 0.001).toFixed(3)), most));
      if (s.sayFit !== was) return true;
    }
    return !still || s.kbf < 1;
  }
  // Grown back only to a size sure to fit (from the tallest read at this size, half a pixel up), once KB_SAME passes
  // have read it in this room: it never overshoots, so it never shrinks again after.
  const sure = s.peak > 0 ? Math.floor(applied * ((top - KB_FIT_AIM) / (s.peak + 0.5)) * 1000 + 1e-6) / 1000 : 1;
  const to = Math.min(1, ceil, sure);
  if (s.sayFit < 1 && to > s.sayFit + 0.0005) {
    if (!held) return true;
    s.sayFit = to;
  } else if (s.sayFit >= 1 && fits - s.peak > KB_SLACK && s.kbf > 0) {
    // The sheet's room is given back only in a room that stands still, and by what the tallest read in it leaves to
    // spare, not this pass's: given back on single passes (a room still moving, or the question read a few lines short
    // mid re-render) it swung, taken, given back, taken, every half second, a 9 to 12 px cut each time (C-UI HF2 traces
    // 52661517297, 52663606228: Arabic at 1280x800, 1440x900 and 1920x1080). Not read again for it: a room that keeps
    // jittering keeps the sheet as it is and never sets the pass running every frame; the next pass the layout calls
    // gives it back once the room stands.
    if (!still) return false;
    s.kbf = Math.max(0, s.kbf - (fits - s.peak - KB_AIM) / KB_GIVE_MAX);
  }
  return false;
}

/** The body map's question is whole above the map's tray (C-MED, designRegression 1280x800: the tray 10 px over it).
 *  The gap kept between the question's foot and the tray, as captionRoom keeps above a control. */
export const BM_GAP = 8;
/** The most the map gives up: one 16 px step under the largest value at which every region still takes a tap at
 *  1280x800 and 1280x900 (C-MED; map proof 52375498753 sweep, 0..96 px: all hit), margin for the pod's fonts. */
export const BM_MAX = 80;

/** px the body map gives up (--bm-short) so `need` (the words' scrollHeight) fits between `wordsTop` and `trayTop0`,
 *  the tray's top as first read with nothing given up (map proof 52370675483: read again after each step, the tray's
 *  top lagged the step and the map gave up all 96 px). It only grows while the map is up: words coming in never move
 *  it back. */
export function bmShort(was: number, r: { trayTop0: number; wordsTop: number; need: number }): number {
  const lack = Math.ceil(r.need - (r.trayTop0 - r.wordsTop - BM_GAP) - KB_HAIR);
  return Math.min(BM_MAX, Math.max(was, lack, 0));
}

/** Her figure while the keyboard goes down on a landscape screen: whether it was up at the last pass, and whether she
 *  is held at its size and place. */
export type FigHold = { was: boolean; hold: boolean };
export const figHoldInitial = (): FigHold => ({ was: false, hold: false });

/**
 * One layout pass: true while she stays where the keyboard put her. The keyboard gone down (landscape), she is held
 * until her words' column has its new width (it glides there, stage.css .sg-say: `reflowing`); moved at once she grew
 * into a question line still as wide as the keyboard's column (C-UI HF2 traces 52664897833, 52669588440: up to
 * 56149 px² at 1920x1080, Arabic). The keyboard back up before that (between two typed questions, within 90 ms): she
 * never moved. Nothing is hidden: she keeps the place and size she had a moment before.
 */
export function figureHold(s: FigHold, kbNow: boolean, landscape: boolean, reflowing: boolean): boolean {
  if (s.was && !kbNow && landscape) s.hold = true;
  if (kbNow) s.hold = false;
  s.was = kbNow;
  if (s.hold && !reflowing) s.hold = false;
  return s.hold;
}
