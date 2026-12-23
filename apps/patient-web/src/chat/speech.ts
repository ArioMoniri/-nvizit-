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
}

export interface SpeechIo {
  /** Clip URL for an item without one (dynamic TTS); null skips it. `signal` aborts when its turn is over. */
  resolve: (item: SpeechItem, signal: AbortSignal) => Promise<string | null>;
  /**
   * Plays a clip; settles when it ends, fails or is stopped. `current()` is false once a newer turn (or
   * a stop) has taken over: a play() that resolves late must not keep sounding. Settles with `false` when
   * the clip could not be played at all (missing on this pod, unreadable): the line is then said live.
   */
  play: (url: string, current: () => boolean) => Promise<boolean | void>;
  /** Neither the line's clip nor live speech could be heard: the text stays on screen (and can be replayed). */
  onSilent?: (item: SpeechItem) => void;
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
    let heard = false;
    try {
      const url = item.clip ?? (await this.io.resolve(item, this.abort.signal));
      heard = !!url && live() && (await this.io.play(url, live)) !== false;
      // The line's own clip is not on this pod (no matching media pack, a 404): it is said live instead,
      // never left silent, and by Vela (the voice of lines with no clip), never in the host's voice.
      if (!heard && item.clip && live()) {
        const said = await this.io.resolve({ ...item, clip: null, speaker: "vela" }, this.abort.signal);
        heard = !!said && live() && (await this.io.play(said, live)) !== false;
      }
    } catch {
      // unplayable or aborted: go on with the next bubble
    }
    if (!heard && live()) this.io.onSilent?.(item);
    if (!live()) return;
    this.current = null;
    this.io.onSpeaking?.(null);
    void this.pump();
  }
}
