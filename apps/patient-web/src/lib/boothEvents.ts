/**
 * What went wrong at the booth, for whoever reads the log and for the "Sorun bildir" report: a closed code
 * and a short trace id per event. Never shown to the patient, never a number the patient typed, never a
 * word they said: the code is from a fixed list and `detail` is a status or close code only.
 *
 * Each event is written to the browser log as one line (`[booth-event] {...}`) and kept in a small ring
 * that the report flow reads (`recentBoothEvents()`), so a report sent after an error carries its code and
 * trace id. The ring lives in memory only and is emptied when the booth resets (a page load).
 */
export type BoothEventArea = "tc" | "mic";
export interface BoothEvent {
  area: BoothEventArea;
  code: string;
  trace: string;
  /** A status or close code (e.g. 429, 4403), never free text. */
  detail?: number | null;
  at: string;
}

const KEEP = 20;
let ring: BoothEvent[] = [];

/** Eight hex characters: enough to find the line in a log, nothing to identify anyone. */
function traceId(): string {
  const c = typeof crypto !== "undefined" ? crypto : undefined;
  if (c?.getRandomValues) {
    const b = c.getRandomValues(new Uint8Array(4));
    return [...b].map((x) => x.toString(16).padStart(2, "0")).join("");
  }
  return Math.floor(Math.random() * 0xffffffff)
    .toString(16)
    .padStart(8, "0");
}

const SAFE_CODE = /^[a-z0-9_]{1,48}$/;

/** Records one event and returns its trace id. A code outside the closed form is recorded as `other`. */
export function logBoothEvent(area: BoothEventArea, code: string, detail?: number | null): string {
  const event: BoothEvent = { area, code: SAFE_CODE.test(code) ? code : "other", trace: traceId(), detail: Number.isFinite(detail) ? Number(detail) : null, at: new Date().toISOString() };
  ring = [...ring, event].slice(-KEEP);
  try {
    console.info(`[booth-event] ${JSON.stringify(event)}`);
  } catch {
    // a log that cannot be written costs the patient nothing
  }
  return event.trace;
}

/** The latest events, oldest first (the report flow attaches them). */
export function recentBoothEvents(): readonly BoothEvent[] {
  return ring;
}

/** Tests only: start from an empty ring. */
export function clearBoothEvents(): void {
  ring = [];
}
