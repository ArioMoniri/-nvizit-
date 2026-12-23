/**
 * The research reading data (services/api research_readalong.py): how each line read aloud with the
 * read-along was listened to. Held in this page's memory only (never in storage, gone with the reload that
 * ends every visit), like the story takes: the research question comes at the end of the visit, so the
 * readings wait here until the patient joins (then they are sent with the withdrawal code, and the ones
 * after it go as they end) or declines (then they are dropped unsent).
 *
 * A reading is ids, hashes and counts only: the wording's id, the sha256 of the shown text (none for the
 * patient's own read-back and story), the timing source, when the playback started and ended (ms since this
 * visit's first reading), pauses, replays, "read again from here" taps, and whether the patient scrolled
 * ahead of the voice.
 */
import { sha256Hex } from "@/lib/consentText";

export type ReadScreen = "question" | "readback" | "story" | "consent" | "research" | "passage" | "intro" | "summary" | "other";
export type ReadEventKind = "play" | "pause" | "resume" | "replay" | "from_here" | "scroll_ahead" | "end";
export type ReadSource = "provider" | "forced" | "estimated" | "none";

export interface Reading {
  screen: ReadScreen;
  wording_id: string | null;
  text_sha256: string | null;
  alignment_source: ReadSource;
  text_chars: number;
  sentences: number;
  duration_ms: number | null;
  started_ms: number;
  ended_ms: number;
  played_ms: number;
  completed: boolean;
  pauses: number;
  pause_ms: number;
  replays: number;
  from_here: number[];
  scrolled_ahead: boolean;
  rate: number | null;
  events: [ReadEventKind, number, number | null][];
}

/** The patient's own words: only counts are kept, never a hash of them. */
const OWN: ReadonlySet<ReadScreen> = new Set(["readback", "story"]);
const MAX_HELD = 300;
const MAX_EVENTS = 200;

type Send = (code: string, readings: Reading[]) => Promise<unknown>;
interface Visit {
  origin: number;
  held: Reading[];
  code: string | null;
  send: Send | null;
  /** Declined: nothing of this visit is kept or sent. */
  declined?: boolean;
}
const visits = new Map<string, Visit>();
const now = () => (typeof performance !== "undefined" ? performance.now() : Date.now());

function visit(sessionId: string): Visit {
  let v = visits.get(sessionId);
  if (!v) {
    v = { origin: now(), held: [], code: null, send: null };
    visits.set(sessionId, v);
  }
  return v;
}

export interface ReadingInfo {
  screen: ReadScreen;
  /** `item:<id>`, `phrase:<id>`, `consent:research`, `passage:<id>`, `readback`, `story` … */
  wordingId: string | null;
  text: string;
  sentences: number;
  /** False: the text may be the patient's (a line spoken live): counted, never hashed. Default true. */
  hash?: boolean;
}

/** One reading of one line: call the methods as the playback goes, then `end`. */
export class ReadingTracker {
  private readonly v: Visit;
  private readonly started: number;
  private pausedAt: number | null = null;
  private readonly r: Omit<Reading, "text_sha256" | "started_ms" | "ended_ms"> & { text_sha256: Promise<string | null> };
  private done = false;

  constructor(
    sessionId: string,
    private readonly info: ReadingInfo,
    source: ReadSource,
  ) {
    this.v = visit(sessionId);
    this.started = now();
    this.r = {
      screen: info.screen,
      wording_id: info.wordingId,
      text_sha256: OWN.has(info.screen) || info.hash === false ? Promise.resolve(null) : sha256Hex(info.text).catch(() => null),
      alignment_source: source,
      text_chars: Math.min(20_000, info.text.length),
      sentences: Math.min(500, info.sentences),
      duration_ms: null,
      played_ms: 0,
      completed: false,
      pauses: 0,
      pause_ms: 0,
      replays: 0,
      from_here: [],
      scrolled_ahead: false,
      rate: null,
      events: [],
    };
    this.event("play", null);
  }

  private t(): number {
    return Math.max(0, Math.round(now() - this.started));
  }

  private event(kind: ReadEventKind, sentence: number | null): void {
    if (this.r.events.length < MAX_EVENTS) this.r.events.push([kind, this.t(), sentence]);
  }

  set source(source: ReadSource) {
    this.r.alignment_source = source;
  }

  pause(sentence: number | null = null): void {
    if (this.done || this.pausedAt !== null) return;
    this.pausedAt = now();
    this.r.pauses += 1;
    this.event("pause", sentence);
  }

  resume(sentence: number | null = null): void {
    if (this.done || this.pausedAt === null) return;
    this.r.pause_ms += Math.round(now() - this.pausedAt);
    this.pausedAt = null;
    this.event("resume", sentence);
  }

  replay(): void {
    if (this.done) return;
    this.r.replays += 1;
    this.event("replay", null);
  }

  fromHere(sentence: number): void {
    if (this.done) return;
    if (this.r.from_here.length < 100) this.r.from_here.push(sentence);
    this.event("from_here", sentence);
  }

  scrollAhead(sentence: number | null = null): void {
    if (this.done || this.r.scrolled_ahead) return;
    this.r.scrolled_ahead = true;
    this.event("scroll_ahead", sentence);
  }

  /** The reading ends: `playedMs` of media heard, the clip `durationMs` long, at voice speed `rate`. */
  end({ completed, playedMs, durationMs, rate }: { completed: boolean; playedMs: number; durationMs: number | null; rate: number | null }): void {
    if (this.done) return;
    this.resume();
    this.done = true;
    this.event("end", null);
    const startedMs = Math.round(this.started - this.v.origin);
    const endedMs = Math.round(now() - this.v.origin);
    const clamp = (x: number, hi: number) => Math.min(hi, Math.max(0, Math.round(x)));
    void this.r.text_sha256.then((sha) => {
      const reading: Reading = {
        ...this.r,
        text_sha256: sha,
        completed,
        played_ms: clamp(playedMs, 3_600_000),
        duration_ms: durationMs === null || !Number.isFinite(durationMs) ? null : clamp(durationMs, 600_000),
        rate: rate !== null && Number.isFinite(rate) ? Math.min(4, Math.max(0.25, rate)) : null,
        started_ms: clamp(startedMs, 86_400_000),
        ended_ms: clamp(Math.max(startedMs, endedMs), 86_400_000),
      };
      record(this.v, reading);
    });
  }

  get wording(): string | null {
    return this.info.wordingId;
  }
}

function record(v: Visit, reading: Reading): void {
  if (v.declined) return;
  if (v.code && v.send) {
    void v.send(v.code, [reading]).catch(() => undefined);
    return;
  }
  if (v.held.length < MAX_HELD) v.held.push(reading);
}

/** Start following one reading of a line (the clip has started to play). */
export function startReading(sessionId: string, info: ReadingInfo, source: ReadSource): ReadingTracker {
  return new ReadingTracker(sessionId, info, source);
}

/**
 * The patient joined the research: send what is held with the withdrawal code (in batches) and send the
 * readings that end from now on as they end. Best effort: a reading that cannot be sent is dropped, and
 * care never waits for it. Resolves with how many were accepted.
 */
export async function joinReadings(sessionId: string, code: string, send: Send): Promise<number> {
  const v = visit(sessionId);
  v.code = code;
  v.send = send;
  const held = v.held.splice(0);
  let sent = 0;
  for (let i = 0; i < held.length; i += 100) {
    const batch = held.slice(i, i + 100);
    try {
      await send(code, batch);
      sent += batch.length;
    } catch {
      // dropped: research data is never retried
    }
  }
  return sent;
}

/** The patient declined (or the visit ended): every held reading is dropped unsent. */
export function dropReadings(sessionId: string): void {
  const v = visit(sessionId);
  v.held = [];
  v.code = null;
  v.send = null;
  v.declined = true;
}

/** For tests: what is held for a visit. */
export function heldReadings(sessionId: string): readonly Reading[] {
  return visits.get(sessionId)?.held ?? [];
}
