"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import type { Lang } from "@/i18n";
import { api } from "@/lib/api";
import type { Speaker } from "@/lib/schemas";
import { lineSilent, lineStarted } from "@/lib/lineTiming";
import { applySpeechRate } from "@/lib/speechRate";
import { readLevel } from "@/hooks/audioLevel";
import { setVoiceElement, setVoiceLevel } from "@/lib/voiceClock";
import { primeEnvelope } from "@/lib/mouthEnvelope";
import { SpeechQueue, type SpeechItem } from "./speech";
import { splitSentences } from "@/lib/readAlong";
import { startReading, type ReadScreen, type ReadSource, type ReadingTracker } from "@/lib/readingLog";

/** For the research reading data (lib/readingLog.ts): which visit and screen the lines are spoken on. */
export interface SpeechLog {
  sessionId: string;
  screen: ReadScreen;
  /** How the screen lights the words while a line is spoken. */
  source: ReadSource;
}

/**
 * The assistant's voice: the latest turn's bubbles are spoken in order while `enabled` (scripted
 * questions use their stored clip, other bubbles dynamic TTS in the session language). A newer turn
 * stops the older one and aborts its fetches (latest wins). `hold` pauses it while the patient
 * records; `stop` (the patient answered) and turning it off silence it at once.
 * `level()` reads the playback level (0..1) for the voice orb: an AnalyserNode on the audio element's
 * captured stream, so the element keeps playing to the speakers exactly as before (no rerouting).
 */
export function useSpeech(enabled: boolean, lang: Lang, hold: boolean, log: SpeechLog | null = null) {
  const [speaking, setSpeaking] = useState<number | null>(null);
  const audio = useRef<HTMLAudioElement | null>(null);
  const settle = useRef<(() => void) | null>(null);
  const clips = useRef(new Map<string, Promise<string | null>>());
  /** Who the api said speaks each text spoken live (owner decision 103): Viva, or Vela off screen. */
  const [voices, setVoices] = useState<ReadonlyMap<string, Speaker>>(new Map());
  /** RB-57: who said each live text (read when its first audio sounds), the items by id, and the callback
   * that records the first audio of the line being spoken. */
  const voiceOf = useRef(new Map<string, Speaker>());
  const byId = useRef(new Map<number, SpeechItem>());
  const firstAudio = useRef<((speaker: Speaker | null) => void) | null>(null);
  const speakingItem = useRef<SpeechItem | null>(null);
  const onFirst = useRef<(() => void) | null>(null);
  const langRef = useRef(lang);
  const enabledRef = useRef(enabled);
  const holdRef = useRef(hold);
  const queue = useRef<SpeechQueue | null>(null);
  const meter = useRef<{ read: () => number; close: () => void } | null>(null);
  useEffect(() => {
    langRef.current = lang;
  });
  // The research reading data: one reading per line spoken; a line heard again counts as a replay.
  const logRef = useRef(log);
  useEffect(() => {
    logRef.current = log;
  });
  const reading = useRef<{ tracker: ReadingTracker; ended: boolean } | null>(null);
  const heard = useRef(new Map<string, number>());
  const endReading = useCallback(() => {
    const cur = reading.current;
    reading.current = null;
    if (!cur) return;
    const a = audio.current;
    const duration = a && Number.isFinite(a.duration) ? a.duration * 1000 : null;
    const at = a && Number.isFinite(a.currentTime) ? a.currentTime * 1000 : 0;
    cur.tracker.end({ completed: cur.ended, playedMs: cur.ended && duration !== null ? duration : at, durationMs: duration, rate: a?.playbackRate ?? null });
  }, []);
  const beginReading = useCallback((item: SpeechItem) => {
    const l = logRef.current;
    if (!l) return;
    // Only a stored clip is a scripted line: a line spoken live may carry the patient's words, so it is
    // counted without a hash of its text.
    const tracker = startReading(
      l.sessionId,
      { screen: l.screen, wordingId: "line", text: item.text, sentences: splitSentences(item.text).length, hash: !!item.clip },
      l.source,
    );
    const times = heard.current.get(item.text) ?? 0;
    for (let i = 0; i < Math.min(times, 20); i += 1) tracker.replay();
    heard.current.set(item.text, times + 1);
    reading.current = { tracker, ended: false };
  }, []);
  useEffect(() => endReading, [endReading]);
  useEffect(
    () => () => {
      meter.current?.close();
      meter.current = null;
    },
    [],
  );

  // Dynamic TTS, fetched as soon as a bubble is queued and cached per text; an aborted fetch (its turn
  // is over) is forgotten so a later turn can ask again.
  const tts = useCallback((text: string, signal?: AbortSignal, speaker?: "vela"): Promise<string | null> => {
    // Vela's live line is kept apart from the same text asked of the api without a speaker.
    const key = speaker ? `${speaker}\u0000${text}` : text;
    const hit = clips.current.get(key);
    if (hit) return hit;
    const p = api.tts(text, langRef.current, signal, speaker).then(
      (r) => {
        const who = r.speaker ?? "viva";
        voiceOf.current.set(text, who);
        setVoices((m) => (m.get(text) === who ? m : new Map([...m, [text, who]])));
        // Its mouth envelope (and the clip itself) load now, so the mouth is ready when the voice starts.
        if (r.clip_url) void primeEnvelope(r.clip_url);
        return r.clip_url;
      },
      () => {
        if (signal?.aborted) clips.current.delete(key);
        return null;
      },
    );
    clips.current.set(key, p);
    return p;
  }, []);

  // One queue per mounted page, made after render (it holds the player).
  useEffect(() => {
    if (audio.current) setVoiceElement(audio.current);
    const q = new SpeechQueue({
      resolve: (item, signal) => tts(item.text, signal, item.speaker),
      play: (url, current) =>
        new Promise<boolean>((resolve) => {
          if (typeof Audio === "undefined") return resolve(false);
          let a = audio.current;
          if (!a) {
            a = audio.current = new Audio();
            setVoiceElement(a); // the line video follows this player's time (lib/voiceClock)
          }
          meter.current ??= playbackMeter(a);
          setVoiceLevel(() => meter.current?.read() ?? 0);
          void primeEnvelope(url);
          let failed = false;
          const done = () => {
            a.onended = null;
            a.onerror = null;
            settle.current = null;
            resolve(!failed);
          };
          settle.current = done;
          a.onended = () => {
            if (reading.current) reading.current.ended = true;
            done();
          };
          // The clip is not on this pod or cannot be decoded: reported, so the line is said live instead.
          a.onerror = () => {
            failed = true;
            done();
          };
          if (!current()) return done();
          // RB-57: this line's first audio (an older line's listener that never fired is dropped first).
          if (typeof a.addEventListener === "function") {
            if (onFirst.current) a.removeEventListener("playing", onFirst.current);
            const heard = firstAudio.current;
            const item = speakingItem.current;
            onFirst.current = heard ? () => heard(item ? (voiceOf.current.get(item.text) ?? (item.clip ? null : "vela")) : null) : null;
            if (onFirst.current) a.addEventListener("playing", onFirst.current, { once: true });
          }
          a.src = url;
          applySpeechRate(a);
          try {
            const playing = a.play() as Promise<void> | undefined;
            // A play() that resolves after a newer turn started is silenced at once.
            if (playing && typeof playing.then === "function")
              playing.then(
                () => {
                  if (!current()) {
                    a.pause();
                    done();
                  }
                },
                (err: unknown) => {
                  // NotAllowedError (no gesture yet) is not a missing clip: a live line would be refused too.
                  failed = !(err instanceof DOMException && err.name === "NotAllowedError");
                  done();
                },
              );
            else done();
          } catch {
            failed = true;
            done();
          }
        }),
      stop: () => {
        const a = audio.current;
        if (a) {
          a.pause();
          a.removeAttribute("src");
        }
        settle.current?.();
      },
      onSilent: (item) => lineSilent(item.text, item.clip),
      onSpeaking: (id) => {
        const item = id === null ? undefined : byId.current.get(id);
        endReading();
        if (item) beginReading(item);
        speakingItem.current = item ?? null;
        firstAudio.current = item ? lineStarted(item.text, item.clip) : null;
        setSpeaking(id);
      },
    });
    q.hold(holdRef.current);
    queue.current = q;
    return () => {
      q.clear();
      queue.current = null;
      if (audio.current) setVoiceElement(null);
      setVoiceLevel(null);
    };
  }, [tts, endReading, beginReading]);

  useEffect(() => {
    enabledRef.current = enabled;
    if (!enabled) queue.current?.clear();
  }, [enabled]);
  useEffect(() => {
    holdRef.current = hold;
    queue.current?.hold(hold);
  }, [hold]);

  const say = useCallback(
    (item: SpeechItem) => {
      const q = queue.current;
      if (!enabledRef.current || !q) return;
      byId.current.set(item.id, item);
      q.enqueue(item);
      // The next lines load while this one is said: their clip (and its mouth envelope), or their live speech.
      if (item.clip) void primeEnvelope(item.clip);
      else if (q.pending > 0) void tts(item.text, q.signal, item.speaker);
    },
    [tts],
  );

  /** Explicit "Tekrar dinle" / "Bu ne demek?": plays now, even with the speaker off, replacing what was playing. */
  const replay = useCallback(
    (item: SpeechItem | SpeechItem[]) => {
      const q = queue.current;
      if (!q) return;
      q.clear();
      for (const it of Array.isArray(item) ? item : [item]) {
        byId.current.set(it.id, it);
        q.enqueue({ ...it, turn: undefined });
      }
    },
    [],
  );
  /**
   * A line said soon (the turn's next steps): its clip and mouth envelope load now, or its live speech is asked
   * for now, so it starts with its voice and its mouth without waiting for the network or the decoder.
   */
  const preload = useCallback(
    (item: Pick<SpeechItem, "text" | "clip" | "speaker">) => {
      if (!enabledRef.current) return;
      if (item.clip) void primeEnvelope(item.clip);
      else if (queue.current) void tts(item.text, queue.current.signal, item.speaker);
    },
    [tts],
  );
  const stop = useCallback(() => queue.current?.clear(), []);
  const level = useCallback(() => meter.current?.read() ?? 0, []);
  /** How far the clip being spoken has played (0..1), for words lit in time with the voice; null when unknown. */
  const progress = useCallback((): number | null => {
    const a = audio.current;
    if (!a || a.paused || !Number.isFinite(a.duration) || a.duration <= 0) return null;
    return Math.min(1, a.currentTime / a.duration);
  }, []);

  /** Who speaks a text spoken live, once the api has answered; undefined until then. */
  const speakerOf = useCallback((text: string): Speaker | undefined => voices.get(text), [voices]);

  return { say, replay, stop, preload, speaking, level, progress, speakerOf };
}

type Capturable = HTMLAudioElement & { captureStream?: () => MediaStream; mozCaptureStream?: () => MediaStream };

/**
 * Playback level of an audio element, best effort: its captured stream into an AnalyserNode that is not
 * connected to the speakers (so playback itself is untouched, even if the context stays suspended).
 * Without captureStream or Web Audio the level is just 0 and the orb stays calm.
 */
function playbackMeter(a: HTMLAudioElement): { read: () => number; close: () => void } {
  const none = { read: () => 0, close: () => undefined };
  const el = a as Capturable;
  const capture = el.captureStream ?? el.mozCaptureStream;
  if (typeof window === "undefined" || typeof window.AudioContext !== "function" || typeof capture !== "function") return none;
  try {
    const ctx = new window.AudioContext();
    const analyser = ctx.createAnalyser();
    analyser.fftSize = 512;
    const buf = new Uint8Array(analyser.frequencyBinCount);
    let source: MediaStreamAudioSourceNode | null = null;
    const wake = () => {
      if (ctx.state === "suspended") void ctx.resume().catch(() => undefined);
    };
    const connect = () => {
      wake();
      try {
        const stream = capture.call(el);
        if (stream.getAudioTracks().length === 0) return;
        source?.disconnect();
        source = ctx.createMediaStreamSource(stream);
        source.connect(analyser);
      } catch {
        // no level for this clip
      }
    };
    a.addEventListener("playing", connect);
    window.addEventListener("pointerdown", wake, true);
    return {
      read: () => (source && ctx.state === "running" ? readLevel(analyser, buf) : 0),
      close: () => {
        a.removeEventListener("playing", connect);
        window.removeEventListener("pointerdown", wake, true);
        void ctx.close().catch(() => undefined);
      },
    };
  } catch {
    return none;
  }
}
