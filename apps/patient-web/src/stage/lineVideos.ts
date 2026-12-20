"use client";
import { useCallback, useEffect, useState } from "react";

/**
 * Lip-synced line videos (owner decisions 11, 13, 93): silent videos of the host saying one line, keyed by
 * the clip key of that line (sha256 of the spoken text), served by the gateway's mascot mount next to the
 * booth. The booth plays one together with the line's voice clip, at the same rate. A line without a video
 * gets the generic speaking loop; a booth without the folder (the cloud product) asks once and plays none.
 */
export const LINE_VIDEO_BASE = "/media/mascot/lines";

const SHA = /^[0-9a-f]{64}$/;

/** The keys of the videos the pod has, from `<base>/index.json`; empty when there is none. */
export async function loadLineVideos(fetcher: typeof fetch = (...a) => fetch(...a)): Promise<ReadonlySet<string>> {
  try {
    const res = await fetcher(`${LINE_VIDEO_BASE}/index.json`, { cache: "no-store", credentials: "same-origin" });
    if (!res.ok) return new Set();
    const body = (await res.json()) as { schema?: unknown; lines?: unknown };
    if (body.schema !== 1 || !body.lines || typeof body.lines !== "object") return new Set();
    return new Set(Object.keys(body.lines).filter((k) => SHA.test(k)));
  } catch {
    return new Set();
  }
}

/** sha256 of the text as the clip store keys it (UTF-8 of the spoken text). */
export async function textKey(text: string): Promise<string> {
  const bytes = new TextEncoder().encode(text);
  const digest = await crypto.subtle.digest("SHA-256", bytes);
  return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, "0")).join("");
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
}

/** The pod's line videos and the keys of the texts asked about. `texts` may change; keys are cached. */
export function useLineVideos(texts: readonly string[]): LineVideos {
  const [have, setHave] = useState<ReadonlySet<string> | null>(null);
  const [keys, setKeys] = useState<ReadonlyMap<string, string>>(new Map());
  useEffect(() => {
    let live = true;
    void loadLineVideos().then((s) => live && setHave(s));
    return () => {
      live = false;
    };
  }, []);
  const missing = have && have.size > 0 && typeof crypto !== "undefined" && crypto.subtle ? texts.filter((t) => !keys.has(t)) : [];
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
    (list: readonly string[]) => !have || have.size === 0 || typeof crypto === "undefined" || !crypto.subtle || list.every((t) => keys.has(t)),
    [have, keys],
  );
  const videoFor = useCallback(
    (text: string, clip?: string | null) => {
      if (!have || have.size === 0) return null;
      const key = [clipKey(clip), keys.get(text)].find((k): k is string => !!k && have.has(k));
      return key ? `${LINE_VIDEO_BASE}/${key}.mp4` : null;
    },
    [have, keys],
  );
  return { ready: have !== null, keyed, videoFor };
}
