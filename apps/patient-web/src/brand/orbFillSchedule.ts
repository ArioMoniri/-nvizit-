/**
 * When the colourful Ö fills on the T.C. screen (owner request after decision 156): once on arrival, then
 * once every 25–40 s (random) while the screen is idle. Never while the patient types (it waits 10 s after
 * the last key), never while something holds it back (an error notice, the lookup in progress, Viva's
 * hand-over-eyes gesture, the welcome orb, a hidden page), and never on any other screen: the view mounts
 * it on the T.C. screen only and `stop()`s it when the screen changes.
 *
 * A plain class with its clock and timers injected, so it is tested with fake timers. It owns no DOM: it
 * calls `play()` when the fill should start and `cancel()` when a running fill must stop at once; the view
 * calls `ended()` when the fill has played out (or was cancelled).
 */

export const ORB_FILL = {
  /** The first fill, after the screen arrived (and after the welcome orb has gone). */
  arrivalMs: 700,
  /** Between two fills while nothing happens. */
  idleMinMs: 25_000,
  idleMaxMs: 40_000,
  /** No fill within this long after the last key. */
  typingQuietMs: 10_000,
  /** After a hold clears (the notice went, she uncovered her eyes), the screen settles this long first. */
  settleMs: 1_500,
  /** One fill (the view's animation plays in this). */
  durationMs: 2_500,
} as const;

export type HoldReason = "notice" | "busy" | "eyes" | "intro" | "hidden" | (string & {});

export interface OrbFillScheduleOptions {
  play: () => void;
  cancel?: () => void;
  now?: () => number;
  random?: () => number;
  setTimer?: (fn: () => void, ms: number) => unknown;
  clearTimer?: (id: unknown) => void;
  arrivalMs?: number;
  idleMinMs?: number;
  idleMaxMs?: number;
  typingQuietMs?: number;
  settleMs?: number;
}

export class OrbFillSchedule {
  private readonly o: Required<OrbFillScheduleOptions>;
  private timer: unknown = null;
  private running = false;
  private playing = false;
  /** When the next fill is due (ms, on `now()`'s clock). */
  private due = 0;
  private lastKey = Number.NEGATIVE_INFINITY;
  private readonly holds = new Set<string>();
  /** How many fills have started (for tests and the view's data attribute). */
  plays = 0;

  constructor(opts: OrbFillScheduleOptions) {
    this.o = {
      cancel: () => undefined,
      now: () => Date.now(),
      random: Math.random,
      setTimer: (fn, ms) => setTimeout(fn, ms),
      clearTimer: (id) => clearTimeout(id as ReturnType<typeof setTimeout>),
      arrivalMs: ORB_FILL.arrivalMs,
      idleMinMs: ORB_FILL.idleMinMs,
      idleMaxMs: ORB_FILL.idleMaxMs,
      typingQuietMs: ORB_FILL.typingQuietMs,
      settleMs: ORB_FILL.settleMs,
      ...opts,
    };
  }

  /** The screen arrived: the first fill is due shortly. */
  start(): void {
    if (this.running) return;
    this.running = true;
    this.due = this.o.now() + this.o.arrivalMs;
    this.arm();
  }

  /** The screen left (or the fill is turned off for this page): nothing more, and a running fill stops. */
  stop(): void {
    this.running = false;
    this.disarm();
    this.halt();
  }

  /** A key of the keypad: a running fill stops, and none starts within `typingQuietMs`. */
  key(): void {
    this.lastKey = this.o.now();
    this.halt();
    if (this.running) this.arm();
  }

  /** Holds the fill back while `on` (several reasons can hold at once). */
  hold(reason: HoldReason, on: boolean): void {
    const had = this.holds.has(reason);
    if (on === had) return;
    if (on) {
      this.holds.add(reason);
      this.halt();
      this.disarm();
      return;
    }
    this.holds.delete(reason);
    if (!this.running || this.holds.size) return;
    this.due = Math.max(this.due, this.o.now() + this.o.settleMs);
    this.arm();
  }

  /** The view's fill played out (or stopped): the next one is 25–40 s away. */
  ended(): void {
    if (!this.playing) return;
    this.playing = false;
    this.due = this.o.now() + this.idle();
    if (this.running) this.arm();
  }

  get isPlaying(): boolean {
    return this.playing;
  }

  get held(): boolean {
    return this.holds.size > 0;
  }

  /** When the next fill is due, or null while none is (stopped, held or playing). */
  get nextAt(): number | null {
    return this.running && !this.playing && !this.holds.size ? this.earliest() : null;
  }

  private idle(): number {
    const { idleMinMs: lo, idleMaxMs: hi } = this.o;
    return lo + Math.min(1, Math.max(0, this.o.random())) * (hi - lo);
  }

  private earliest(): number {
    return Math.max(this.due, this.lastKey + this.o.typingQuietMs);
  }

  private arm(): void {
    this.disarm();
    if (!this.running || this.playing || this.holds.size) return;
    const wait = Math.max(0, this.earliest() - this.o.now());
    this.timer = this.o.setTimer(() => this.fire(), wait);
  }

  private disarm(): void {
    if (this.timer !== null) this.o.clearTimer(this.timer);
    this.timer = null;
  }

  private fire(): void {
    this.timer = null;
    if (!this.running || this.playing || this.holds.size) return;
    // A key came in after the timer was set (it re-arms on each key, but a clock may jump): wait again.
    if (this.o.now() < this.earliest()) {
      this.arm();
      return;
    }
    this.playing = true;
    this.plays += 1;
    this.o.play();
  }

  /** A running fill stops at once; the next is a whole idle interval away (and after the quiet time). */
  private halt(): void {
    if (!this.playing) return;
    this.playing = false;
    this.o.cancel();
    this.due = this.o.now() + this.idle();
  }
}
