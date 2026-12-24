"use client";
import { useCallback, useEffect, useMemo, useState } from "react";
import { sha256Hex } from "@/lib/sha256";
import { reportLipFallback, type LipFallback } from "@/lib/lipReport";

/**
 * Lip-synced line videos (owner decisions 11, 13, 93): silent videos of the host saying one line, keyed by
 * the clip key of that line (sha256 of the spoken text), served by the gateway's mascot mount next to the
 * booth. The booth plays one together with the line's voice clip, at the same rate. A line without a video
 * keeps her calm rest loop, mouth closed (owner finding 6, never the generic speaking loop); a booth without the folder (the cloud product) asks once and plays none.
 *
 * Owner decision 110: a line whose voice was regenerated (a higher quality) after its video was made is listed
 * under `stale` in the index: its video no longer matches the voice, so none is played and the host takes the
 * listening pose for that line (owner decision 103) until the video is made again.
 */
export const LINE_VIDEO_BASE = "/media/mascot/lines";

const SHA = /^[0-9a-f]{64}$/;

/**
 * Decision A (#481): the mark of a Turkish line video lent to a line in another language that has none of its
 * own (`?lent=1`; the server ignores it). Lent lips follow that line's own voice (lib/voiceClock.ts).
 */
const LENT = "lent=1";

export interface LineIndex {
  /** Keys of the videos to play. */
  lines: ReadonlySet<string>;
  /** Keys of lines whose video no longer matches their regenerated voice. */
  stale: ReadonlySet<string>;
  /** The pod's index could not be read (missing, not JSON, another schema): reported as `lip_no_index`. */
  missing?: boolean;
}

const keysOf = (o: unknown): Set<string> => new Set(o && typeof o === "object" ? Object.keys(o).filter((k) => SHA.test(k)) : []);

/** The pod's line index, `<base>/index.json`; empty when there is none. */
export async function loadLineIndex(fetcher: typeof fetch = (...a) => fetch(...a)): Promise<LineIndex> {
  const none = { lines: new Set<string>(), stale: new Set<string>(), missing: true };
  try {
    const res = await fetcher(`${LINE_VIDEO_BASE}/index.json`, { cache: "no-store", credentials: "same-origin" });
    if (!res.ok) return none;
    const body = (await res.json()) as { schema?: unknown; lines?: unknown; stale?: unknown };
    if (body.schema !== 1 || !body.lines || typeof body.lines !== "object") return none;
    return { lines: keysOf(body.lines), stale: keysOf(body.stale) };
  } catch {
    return none;
  }
}

/** The keys of the videos the pod has; empty when there is none. */
export async function loadLineVideos(fetcher: typeof fetch = (...a) => fetch(...a)): Promise<ReadonlySet<string>> {
  return (await loadLineIndex(fetcher)).lines;
}

/**
 * sha256 of the text as the clip store keys it (UTF-8 of the spoken text). Web Crypto where the page has it;
 * a booth opened over plain http has none (secure contexts only), and was left with no key, so no text-keyed
 * line video ever played there (the intro, the colleague's lines, every line without a clip address).
 */
export async function textKey(raw: string): Promise<string> {
  // The clip store's form of the text (services/inference hashing.normalise_for_hash): NFC, whitespace
  // collapsed, trimmed. A line typed with NFD letters or a stray newline is keyed as the clip was. (Numerals
  // spelled out by the compiler are not redone here: such a line is found by its clip address.)
  const text = raw.normalize("NFC").split(/\s+/).filter(Boolean).join(" ");
  const subtle = typeof crypto !== "undefined" ? crypto.subtle : undefined;
  if (subtle) {
    try {
      const digest = await subtle.digest("SHA-256", new TextEncoder().encode(text));
      return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, "0")).join("");
    } catch {
      // falls through to the plain implementation
    }
  }
  return sha256Hex(text);
}

/** The clip key inside a clip address (`…/<sha>.mp3`), when there is one. */
export function clipKey(clip: string | null | undefined): string | null {
  const m = clip ? /([0-9a-f]{64})\.mp3(?:$|\?)/.exec(clip) : null;
  return m ? m[1]! : null;
}

export interface LineVideos {
  /** The index has answered (with videos or without). */
  ready: boolean;
  /** Every text in `texts` has its key worked out (only waited for when the pod has videos). */
  keyed: (texts: readonly string[]) => boolean;
  /** The video for this line, or null. */
  videoFor: (text: string, clip?: string | null) => string | null;
  /** The line's video no longer matches its regenerated voice: the host listens instead (owner decision 110). */
  staleFor: (text: string, clip?: string | null) => boolean;
  /** Decision A: the Turkish line's video (by its clip key `video_key_tr`), lent to a line with none of its own; or null. */
  lentFor: (keyTr: string | null | undefined) => string | null;
  /** Says (console; the admin for pod faults) why this line of hers has no video; call once per line sent. */
  noVideo: (text: string, clip?: string | null) => void;
}

/** The pod's line videos and the keys of the texts asked about. `texts` may change; keys are cached. */
export function useLineVideos(texts: readonly string[]): LineVideos {
  const [index, setIndex] = useState<LineIndex | null>(null);
  const [keys, setKeys] = useState<ReadonlyMap<string, string>>(new Map());
  // Keys are worked out while the pod lists any line, to play or to hold back.
  const have = useMemo(() => (index ? new Set([...index.lines, ...index.stale]) : null), [index]);
  useEffect(() => {
    let live = true;
    void loadLineIndex().then((s) => live && setIndex(s));
    return () => {
      live = false;
    };
  }, []);
  const missing = have && have.size > 0 ? texts.filter((t) => !keys.has(t)) : [];
  const want = missing.join("\u0000");
  useEffect(() => {
    if (!want) return;
    let live = true;
    const list = want.split("\u0000");
    void Promise.all(list.map(async (t) => [t, await textKey(t)] as const)).then(
      (pairs) => live && setKeys((m) => new Map([...m, ...pairs])),
      () => undefined,
    );
    return () => {
      live = false;
    };
  }, [want]);
  const keyed = useCallback(
    (list: readonly string[]) => !have || have.size === 0 || list.every((t) => keys.has(t)),
    [have, keys],
  );
  const find = useCallback(
    (set: ReadonlySet<string> | undefined, text: string, clip?: string | null) => (set && set.size ? [clipKey(clip), keys.get(text)].find((k): k is string => !!k && set.has(k)) : undefined),
    [keys],
  );
  const videoFor = useCallback(
    (text: string, clip?: string | null) => {
      const key = find(index?.lines, text, clip);
      return key ? `${LINE_VIDEO_BASE}/${key}.mp4` : null;
    },
    [find, index],
  );
  const staleFor = useCallback((text: string, clip?: string | null) => !!find(index?.stale, text, clip), [find, index]);
  const lentFor = useCallback((keyTr: string | null | undefined) => (keyTr && SHA.test(keyTr) && index?.lines.has(keyTr) && !index.stale.has(keyTr) ? `${LINE_VIDEO_BASE}/${keyTr}.mp4?${LENT}` : null), [index]);
  const noVideo = useCallback(
    (text: string, clip?: string | null) => {
      if (!index) return;
      const key = clipKey(clip) ?? keys.get(text) ?? null;
      const reason: LipFallback = index.missing ? "no_index" : key && index.stale.has(key) ? "stale" : "not_in_index";
      reportLipFallback(reason, key);
    },
    [index, keys],
  );
  return { ready: index !== null, keyed, videoFor, staleFor, lentFor, noVideo };
}
