/**
 * The story sentences a patient read aloud for research on the pod (RB-37), held in this page's memory
 * only: never in storage, gone with the reload that ends every visit. The research consent comes after
 * the story, so the takes wait here until the patient joins (then they are sent with the withdrawal code
 * and dropped) or declines (then they are dropped unsent). A take belongs to one story: when the story
 * changes (a corrected fact) the earlier takes are dropped.
 */
export type StoryTake = { n: number; blob: Blob };

type Held = { sha: string; takes: Map<number, Blob> };
const held = new Map<string, Held>();

/** Keep the take of sentence `n` of the story `sha` (a new take of the same sentence replaces the old). */
export function holdTake(sessionId: string, sha: string, n: number, blob: Blob): void {
  const cur = held.get(sessionId);
  const entry = cur && cur.sha === sha ? cur : { sha, takes: new Map<number, Blob>() };
  entry.takes.set(n, blob);
  held.set(sessionId, entry);
}

/** The sentence numbers held for the story `sha`. */
export function heldSentences(sessionId: string, sha: string): number[] {
  const cur = held.get(sessionId);
  return cur && cur.sha === sha ? [...cur.takes.keys()].sort((a, b) => a - b) : [];
}

export function dropTakes(sessionId: string): void {
  held.delete(sessionId);
}

/**
 * Send every held take with `send` (one call per sentence, in order) and drop them all, sent or not: a
 * take is never retried later. Resolves with how many were accepted.
 */
export async function sendTakes(sessionId: string, send: (sha: string, take: StoryTake) => Promise<unknown>): Promise<number> {
  const cur = held.get(sessionId);
  held.delete(sessionId);
  if (!cur) return 0;
  let sent = 0;
  for (const n of [...cur.takes.keys()].sort((a, b) => a - b)) {
    try {
      await send(cur.sha, { n, blob: cur.takes.get(n) as Blob });
      sent += 1;
    } catch {
      // best effort: a take that could not be sent is dropped; care never waits for research
    }
  }
  return sent;
}
