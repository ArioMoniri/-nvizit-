import pkg from "../../package.json";
import { api, type LineReport, type LineTiming } from "@/lib/api";
import { sha256Hex } from "@/lib/sha256";

/**
 * RB-57: what the booth measures about the lines it says, and the line a report is about.
 *
 * The speech player tells this module when a line starts and when its first audio sounds; a pre-made clip
 * is a cached line (`clip`), one said live is `live_tts`; speech to text tells it the time from the last words
 * heard to their final text (`stt`). Samples are sent in small batches for the session bound here, as ids and
 * milliseconds only (never the words), and a failure is dropped: measuring never costs the interview.
 */
type Speaker = "viva" | "vida" | "vela";
/** A line said: its words (kept in this page only, never sent), its clip's id and address (null when said
 * live), who said it and the question on screen then. */
export type SpokenLine = { text: string; clip: string | null; clipUrl: string | null; live: boolean; speaker: Speaker | null; item_id: string | null };

/** The most the booth keeps of a report's note (the api keeps the same, de-identified). */
export const NOTE_MAX = 200;
/** The booth build sent with a report (`app_version`). */
export const APP_VERSION: string = pkg.version;

const FLUSH_MS = 4000;
const BATCH = 10;
let session: string | null = null;
let item: string | null = null;
let buffer: LineTiming[] = [];
let timer: ReturnType<typeof setTimeout> | null = null;
/** The lines said, latest first: the one a report is about and the one before it ("Önceki cümle"). */
let recent: SpokenLine[] = [];

/** The session the samples belong to; a new one (or none) drops what was not sent. */
export function bindLineTiming(sessionId: string | null): void {
  if (sessionId !== session) {
    buffer = [];
    recent = [];
    item = null;
  }
  session = sessionId;
}

/** The question on screen: the lines said now are about it. */
export function setLineItem(itemId: string | null | undefined): void {
  item = itemId ?? null;
}

/** The pre-made clip's id from its address (`…/clips/<sha256>.mp3`); null for a line said live. */
export function clipIdOf(url: string | null | undefined): string | null {
  const m = url?.match(/\/clips\/([a-f0-9]{16,64})(?:\.[a-z0-9]+)?(?:[?#].*)?$/i);
  return m ? m[1]!.toLowerCase() : null;
}

/** First 16 hex of the sha256 of the words: the same wording id the traces and the catalogue use. */
export async function wordingId(text: string): Promise<string | null> {
  const subtle = typeof crypto !== "undefined" ? crypto.subtle : undefined;
  if (!text) return null;
  try {
    if (!subtle) return sha256Hex(text).slice(0, 16); // plain http: no Web Crypto
    const digest = await subtle.digest("SHA-256", new TextEncoder().encode(text));
    return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, "0")).join("").slice(0, 16);
  } catch {
    return null;
  }
}

function flush(): void {
  if (timer) clearTimeout(timer);
  timer = null;
  const sid = session;
  const samples = buffer.splice(0, 20);
  if (!sid || samples.length === 0) return;
  void api.timings(sid, samples).catch(() => undefined);
}

export function recordTiming(sample: LineTiming): void {
  if (!session || !(sample.ms >= 0) || sample.ms > 120_000) return;
  buffer.push({ ...sample, ms: Math.round(sample.ms), item_id: sample.item_id ?? item });
  if (buffer.length >= BATCH) flush();
  else timer ??= setTimeout(flush, FLUSH_MS);
}

/** A line could be heard neither from its clip nor live (RB-57 booth event `silent`): counted, never the words. */
export function lineSilent(text: string, clip: string | null): void {
  const clipId = clipIdOf(clip);
  void wordingId(text).then((wording) =>
    recordTiming({ route: "silent", ms: 0, wording_id: wording, clip_id: clipId, speaker: null, cached: null }),
  );
}

/** Keeps a line among the recent ones: a new text goes first; the same text again (shown, then said, or said
 * again) is updated in its place, so a line said late never moves ahead of the one now on screen. */
function remember(text: string, clipUrl: string | null): SpokenLine {
  const clip = clipIdOf(clipUrl);
  const found = recent.find((l) => l.text === text);
  if (found) {
    if (clip) Object.assign(found, { clip, clipUrl, live: false });
    found.item_id ??= item;
    return found;
  }
  const line: SpokenLine = { text, clip, clipUrl: clip ? clipUrl : null, live: !clip, speaker: null, item_id: item };
  recent = [line, ...recent].slice(0, 2);
  return line;
}

/** A line is on screen (shown, whether or not it is said aloud): it is the one a report is about from now on. */
export function lineShown(text: string, clip: string | null | undefined): void {
  if (session && text.trim()) remember(text, clip ?? null);
}

/** A line started (the player asked for it; `clip` is its pre-made clip, null when it is said live):
 * returns the callback for its first audio, told who said it once that is known. */
export function lineStarted(text: string, clip: string | null): (speaker: Speaker | null) => void {
  const started = typeof performance !== "undefined" ? performance.now() : Date.now();
  const clipId = clipIdOf(clip);
  const live = !clipId;
  const line = remember(text, clipId ? clip : null);
  let done = false;
  return (speaker) => {
    line.speaker = speaker;
    if (done) return;
    done = true;
    const ms = (typeof performance !== "undefined" ? performance.now() : Date.now()) - started;
    void wordingId(text).then((wid) => recordTiming({ route: live ? "live_tts" : "clip", ms, cached: !live, clip_id: clipId, speaker, wording_id: wid, item_id: line.item_id }));
  };
}

/** The line a report is about: the last one said. */
export function lastLine(): SpokenLine | null {
  return recent[0] ?? null;
}

/** The last line said and the one before it (either may be missing), as the report sheet offers them. */
export function recentLines(): readonly SpokenLine[] {
  return recent;
}

/** What a report says besides its reason and note: the line (the last one said unless another is given),
 * who says the question on screen when the line itself did not tell, the question on screen and the screen. */
export interface ReportContext {
  line?: SpokenLine | null;
  speaker?: Speaker | null;
  itemId?: string | null;
  screen?: string | null;
}

/** Sends a report about a line; resolves true when the api kept it. The words are never sent: the line's
 * ids, the screen and the booth build only, and a note of at most {@link NOTE_MAX} characters (the api
 * de-identifies it before it is stored). */
export async function reportLine(category: LineReport["category"], note: string, context: ReportContext | Speaker | null = {}): Promise<boolean> {
  const sid = session;
  if (!sid) return false;
  const ctx: ReportContext = typeof context === "string" || context === null ? { speaker: context } : context;
  const line = ctx.line === undefined ? lastLine() : ctx.line;
  const screen = ctx.screen && /^[a-z][a-z0-9_]{0,31}$/.test(ctx.screen) ? ctx.screen : null;
  const body: LineReport = {
    category,
    item_id: line?.item_id ?? ctx.itemId ?? item,
    wording_id: line ? await wordingId(line.text) : null,
    clip_id: line?.clip ?? null,
    live: line?.live ?? false,
    speaker: line?.speaker ?? ctx.speaker ?? null,
    note: note.trim().slice(0, NOTE_MAX) || null,
    ...(screen ? { screen } : {}),
    app_version: APP_VERSION,
  };
  try {
    await api.lineReport(sid, body);
    return true;
  } catch {
    return false;
  }
}

/** Tests: forget everything. */
export function resetLineTiming(): void {
  if (timer) clearTimeout(timer);
  timer = null;
  session = null;
  item = null;
  buffer = [];
  recent = [];
}
