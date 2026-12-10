/** One assistant bubble to speak: a stored clip, or text for dynamic TTS. */
export interface SpeechItem {
  id: number;
  text: string;
  clip: string | null;
}

export interface SpeechIo {
  /** Clip URL for an item without one (dynamic TTS); null skips it. */
  resolve: (item: SpeechItem) => Promise<string | null>;
  /** Plays a clip; settles when it ends, fails or is stopped. */
  play: (url: string) => Promise<void>;
  /** Stops whatever is playing now. */
  stop: () => void;
  /** The item being spoken (null when quiet). */
  onSpeaking?: (id: number | null) => void;
}

/**
 * Speaks assistant bubbles in order, one at a time. `hold(true)` (the patient is recording) stops the
 * voice at once and drops what was still waiting: the bubbles stay on screen, and talking over the
 * patient's own words would only confuse. Bubbles that arrive while held are spoken once released.
 */
export class SpeechQueue {
  private items: SpeechItem[] = [];
  private current: SpeechItem | null = null;
  private held = false;
  private gen = 0;

  constructor(private readonly io: SpeechIo) {}

  enqueue(item: SpeechItem): void {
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

  /** Silence now and forget the backlog (speaker turned off, page left). */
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
    this.current = item;
    this.io.onSpeaking?.(item.id);
    try {
      const url = item.clip ?? (await this.io.resolve(item));
      if (url && gen === this.gen) await this.io.play(url);
    } catch {
      // unplayable: go on with the next bubble
    }
    if (gen !== this.gen) return;
    this.current = null;
    this.io.onSpeaking?.(null);
    void this.pump();
  }
}
