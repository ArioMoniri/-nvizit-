/** One assistant bubble to speak: a stored clip, or text for dynamic TTS. */
export interface SpeechItem {
  id: number;
  text: string;
  clip: string | null;
  /**
   * The assistant turn it belongs to (latest wins): an item of a newer turn stops the older turn at
   * once and drops its backlog. Items without a turn join the current one.
   */
  turn?: number;
  /**
   * Who must say it when it is said live (owner addendum 2026-12-22, item 7): `vela`, the off-screen voice of
   * the on-prem text-to-speech, for every line that has no playable pre-rendered clip. Absent: the api decides
   * (on the pod: Vela as well).
   */
  speaker?: "vela";
  /**
   * #425: ask live speech for this text even where a stored clip of it exists (the stored clip could not be
   * played here: a pod without its clip files answers them with 503).
   */
  live?: boolean;
}

/** How a play went: heard (true or nothing said), not playable (false), or refused by the autoplay policy. */
export type PlayResult = boolean | "blocked" | void;
/** Why a line stayed silent: the browser refused the sound (no touch yet), or no voice could be played. */
export type SilentReason = "blocked" | "failed";

export interface SpeechIo {
  /** Clip URL for an item without one (dynamic TTS); null skips it. `signal` aborts when its turn is over. */
  resolve: (item: SpeechItem, signal: AbortSignal) => Promise<string | null>;
  /**
   * Plays a clip; settles when it ends, fails or is stopped. `current()` is false once a newer turn (or
   * a stop) has taken over: a play() that resolves late must not keep sounding. Settles with `false` when
   * the clip could not be played at all (missing on this pod, unreadable): the line is then said live.
   */
  play: (url: string, current: () => boolean, retry?: boolean) => Promise<PlayResult>;
  /**
   * Neither the line's clip nor live speech could be heard, the retry included: the text stays on screen
   * (and can be replayed with a touch).
   */
  onSilent?: (item: SpeechItem & { reason: SilentReason }) => void;
  /** Stops whatever is playing now. */
  stop: () => void;
  /** The item being spoken (null when quiet). */
  onSpeaking?: (id: number | null) => void;
}

/**
 * Speaks assistant bubbles in order, one at a time, for the latest turn only. A newer turn, a stop or
 * `hold(true)` (the patient is recording) silences at once, drops the backlog and aborts clip fetches
 * still in flight; the bubbles stay on screen. Bubbles that arrive while held are spoken once released.
 */
export class SpeechQueue {
  private items: SpeechItem[] = [];
  private current: SpeechItem | null = null;
  private held = false;
  private gen = 0;
  private turn: number | null = null;
  private abort = new AbortController();

  constructor(private readonly io: SpeechIo) {}

  /** Aborted when the turn it was taken for is over (prefetches use it too). */
  get signal(): AbortSignal {
    return this.abort.signal;
  }

  enqueue(item: SpeechItem): void {
    if (item.turn !== undefined && item.turn !== this.turn) {
      if (this.turn !== null && item.turn < this.turn) return; // a late item of an older turn
      if (this.turn !== null) this.clear();
      this.turn = item.turn;
    }
    this.items.push(item);
    void this.pump();
  }

  hold(on: boolean): void {
    if (on === this.held) return;
    this.held = on;
    if (on) {
      this.items = [];
      this.interrupt();
    } else void this.pump();
  }

  /** Silence now and forget the backlog (speaker turned off, the patient answered, page left). */
  clear(): void {
    this.items = [];
    this.interrupt();
  }

  get speaking(): number | null {
    return this.current?.id ?? null;
  }

  get pending(): number {
    return this.items.length;
  }

  private interrupt(): void {
    this.gen += 1;
    this.abort.abort();
    this.abort = new AbortController();
    if (this.current) {
      this.current = null;
      this.io.onSpeaking?.(null);
    }
    this.io.stop();
  }

  private async pump(): Promise<void> {
    if (this.current || this.held) return;
    const item = this.items.shift();
    if (!item) return;
    const gen = ++this.gen;
    const live = () => gen === this.gen;
    this.current = item;
    this.io.onSpeaking?.(item.id);
    let result: PlayResult = false;
    try {
      const url = item.clip ?? (await this.io.resolve(item, this.abort.signal));
      result = url && live() ? await this.io.play(url, live) : false;
      // Once more, and only once (#425). The browser refused the sound (no touch yet): the same audio is
      // tried again, at the patient's next touch or a moment later. Otherwise the audio could not be played
      // (the line's clip is not on this pod, 404 or 503; the live voice did not answer): the line is asked of
      // live speech again, which never offers that stored clip a second time.
      if (!heard(result) && live()) {
        const again = result === "blocked" && url ? url : await this.io.resolve({ ...item, clip: null, speaker: "vela", live: true }, this.abort.signal);
        const second: PlayResult = again && live() ? await this.io.play(again, live, true) : false;
        result = second === false && result === "blocked" ? "blocked" : second;
      }
    } catch {
      // unplayable or aborted: go on with the next bubble
    }
    if (!heard(result) && live()) this.io.onSilent?.({ ...item, reason: result === "blocked" ? "blocked" : "failed" });
    if (!live()) return;
    this.current = null;
    this.io.onSpeaking?.(null);
    void this.pump();
  }
}

const heard = (r: PlayResult): boolean => r === true || r === undefined;
