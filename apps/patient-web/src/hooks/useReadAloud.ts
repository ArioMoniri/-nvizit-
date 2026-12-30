"use client";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { applySpeechRate } from "@/lib/speechRate";
import { alignmentUrl, estimate, parseAlignment, positionAt, presentClock, project, sentenceStartMs, wordSpans, type AlignmentSource, type CharTiming, type ReadPosition } from "@/lib/charAlign";
import { splitSentences } from "@/lib/readAlong";
import { startReading, type ReadScreen, type ReadingTracker } from "@/lib/readingLog";

export type ReadAloudState = "idle" | "loading" | "playing" | "paused" | "failed";

export interface ReadAloudOptions {
  /** The text on screen; the clip says it (its spoken form). */
  text: string;
  /** Where the clip is (`POST …/tts` and the like). */
  fetchClip: (signal: AbortSignal) => Promise<{ clip_url: string | null }>;
  /** For the research reading data (lib/readingLog.ts); null: not recorded. */
  reading?: { sessionId: string; screen: ReadScreen; wordingId: string | null } | null;
  /** The timing file of a clip; injectable for tests. */
  fetchTiming?: (url: string, signal: AbortSignal) => Promise<unknown>;
}

const defaultFetchTiming = async (url: string, signal: AbortSignal) => {
  const r = await fetch(url, { signal, credentials: "same-origin" });
  return r.ok ? r.json() : null;
};

/**
 * Reads `text` aloud with a letter-level read-along: the clip's own letter times (`provider`, `forced`) when
 * its timing file exists, else an estimate from its length (`estimated`), put on the shown text. The
 * position follows the clip's media time every frame (the voice speed is followed as it plays), and changes
 * only when the letter changes. "Read again from here" (`fromSentence`) jumps to a sentence's first letter.
 */
export function useReadAloud({ text, fetchClip, reading = null, fetchTiming = defaultFetchTiming }: ReadAloudOptions) {
  const [state, setState] = useState<ReadAloudState>("idle");
  const [position, setPosition] = useState<ReadPosition | null>(null);
  const [source, setSource] = useState<AlignmentSource | null>(null);
  const sentences = useMemo(() => splitSentences(text), [text]);
  const sentenceStarts = useMemo(() => {
    const out: number[] = [];
    let at = 0;
    for (const s of sentences) {
      out.push(at);
      at += s.length;
    }
    return out;
  }, [sentences]);
  const spans = useMemo(() => wordSpans(text), [text]);
  const audio = useRef<HTMLAudioElement | null>(null);
  const abort = useRef<AbortController | null>(null);
  const timing = useRef<CharTiming | null>(null);
  const tracker = useRef<ReadingTracker | null>(null);
  const played = useRef({ ms: 0, last: 0, completed: false });
  const pendingSeek = useRef<number | null>(null);
  const listeners = useRef(new Set<(p: ReadPosition) => void>());
  /** The word and sentence React shows now. */
  const shownKey = useRef("");
  /** Every frame's position while it plays (the letters lit), without a render. */
  const subscribe = useCallback((fn: (p: ReadPosition) => void) => {
    listeners.current.add(fn);
    return () => {
      listeners.current.delete(fn);
    };
  }, []);
  const live = useRef({ text, reading, fetchClip, fetchTiming });
  // Read by the controls, so they stay the same functions while the letters move.
  const where = useRef<number | null>(null);
  useEffect(() => {
    live.current = { text, reading, fetchClip, fetchTiming };
    where.current = position?.sentence ?? null;
  });

  const finish = useCallback(() => {
    const t = tracker.current;
    const a = audio.current;
    if (t) {
      t.end({
        completed: played.current.completed,
        playedMs: played.current.ms,
        durationMs: a && Number.isFinite(a.duration) ? a.duration * 1000 : null,
        rate: a?.playbackRate ?? null,
      });
    }
    tracker.current = null;
  }, []);

  const halt = useCallback(() => {
    abort.current?.abort();
    abort.current = null;
    const a = audio.current;
    if (a) {
      a.onended = null;
      a.onpause = null;
      a.pause();
    }
    audio.current = null;
    timing.current = null;
    shownKey.current = "";
    setPosition(null);
  }, []);

  // Leaving the screen or a new text ends the reading.
  useEffect(
    () => () => {
      finish();
      halt();
    },
    [text, finish, halt],
  );

  const follow = useCallback(
    (a: HTMLAudioElement) => {
      let lastFrame: number | null = null;
      const present = presentClock();
      const tick = () => {
        if (audio.current !== a || a.paused || a.ended) {
          lastFrame = null;
          return;
        }
        const ms = a.currentTime * 1000;
        if (ms > played.current.last) played.current.ms += Math.min(250 * Math.max(1, a.playbackRate), ms - played.current.last);
        played.current.last = ms;
        const now = performance.now();
        const frameMs = lastFrame === null ? null : now - lastFrame;
        lastFrame = now;
        const tm = timing.current;
        if (tm) {
          // drawn for the moment this frame is seen, about a frame from now (lib/charAlign presentMs, never going back: presentClock)
          const p = positionAt(tm, present(ms, frameMs, a.playbackRate, a.duration * 1000), spans, sentenceStarts);
          // React follows the word (a render a word, never a frame); the letters follow every frame, outside React.
          const key = `${p.sentence}:${p.word?.[0] ?? -1}`;
          if (key !== shownKey.current) {
            shownKey.current = key;
            setPosition(p);
          }
          for (const fn of listeners.current) fn(p);
        }
        requestAnimationFrame(tick);
      };
      requestAnimationFrame(tick);
    },
    [spans, sentenceStarts],
  );

  const seekTo = useCallback((a: HTMLAudioElement, sentence: number) => {
    const tm = timing.current;
    if (!tm) {
      pendingSeek.current = sentence;
      return;
    }
    pendingSeek.current = null;
    const at = Math.max(0, sentenceStartMs(tm, sentenceStarts[sentence] ?? 0) - 60) / 1000;
    a.currentTime = at;
    played.current.last = at * 1000;
  }, [sentenceStarts]);

  const start = useCallback(
    async (from: number | null) => {
      const { text: shown, reading: info, fetchClip: getClip, fetchTiming: getTiming } = live.current;
      halt();
      const ctl = new AbortController();
      abort.current = ctl;
      setState("loading");
      try {
        const r = await getClip(ctl.signal);
        if (ctl.signal.aborted) return;
        if (!r.clip_url) throw new Error("no clip");
        const a = new Audio(r.clip_url);
        applySpeechRate(a);
        audio.current = a;
        // a replay adds to what this reading has heard
        played.current = { ms: tracker.current ? played.current.ms : 0, last: 0, completed: played.current.completed };
        const url = alignmentUrl(r.clip_url);
        const raw = url ? getTiming(url, ctl.signal).then(parseAlignment, () => null) : Promise.resolve(null);
        const metadata = new Promise<void>((resolve) => {
          if (Number.isFinite(a.duration) && a.duration > 0) resolve();
          else a.addEventListener("loadedmetadata", () => resolve(), { once: true });
        });
        void raw.then(async (found) => {
          let tm = found;
          if (!tm) {
            await metadata;
            tm = estimate(shown, a.duration * 1000);
          }
          if (ctl.signal.aborted || audio.current !== a) return;
          const shownTiming = project(tm, shown);
          timing.current = shownTiming;
          setSource(shownTiming.source);
          if (tracker.current) tracker.current.source = shownTiming.source;
          if (pendingSeek.current !== null) seekTo(a, pendingSeek.current);
        });
        a.onended = () => {
          if (audio.current !== a) return;
          played.current.completed = true;
          audio.current = null;
          setState("idle");
          shownKey.current = "";
          setPosition(null);
        };
        a.onpause = () => {
          if (audio.current === a && !a.ended) setState("paused");
        };
        if (info) {
          if (!tracker.current) tracker.current = startReading(info.sessionId, { screen: info.screen, wordingId: info.wordingId, text: shown, sentences: sentences.length }, "none");
          else tracker.current.replay();
        }
        if (from !== null) {
          tracker.current?.fromHere(from);
          seekTo(a, from);
        }
        await a.play();
        if (audio.current !== a) return;
        setState("playing");
        follow(a);
      } catch {
        if (!ctl.signal.aborted) setState("failed");
      }
    },
    // `sentences.length` only names the reading; the rest is read through refs
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [halt, follow, seekTo],
  );

  const play = useCallback(() => {
    const a = audio.current;
    if (a && a.paused && !a.ended) {
      tracker.current?.resume(where.current);
      void a.play().then(() => {
        if (audio.current !== a) return;
        setState("playing");
        follow(a);
      });
      return;
    }
    void start(null);
  }, [start, follow]);

  const pause = useCallback(() => {
    const a = audio.current;
    if (!a || a.paused) return;
    tracker.current?.pause(where.current);
    a.pause();
    setState("paused");
  }, []);

  const stop = useCallback(() => {
    halt();
    setState("idle");
  }, [halt]);

  /** "Read again from here": the voice goes back (or on) to sentence `i`. */
  const fromSentence = useCallback(
    (i: number) => {
      const a = audio.current;
      if (a) {
        tracker.current?.fromHere(i);
        seekTo(a, i);
        if (a.paused) play();
        return;
      }
      void start(i);
    },
    [seekTo, play, start],
  );

  const scrolledAhead = useCallback(() => tracker.current?.scrollAhead(where.current), []);

  return { state, position, subscribe, source, sentences, sentenceStarts, play, pause, stop, fromSentence, scrolledAhead };
}
