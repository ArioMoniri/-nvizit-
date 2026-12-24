"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import type { Lang } from "@/i18n";
import { api } from "@/lib/api";
import type { Speaker } from "@/lib/schemas";
import { lineSilent, lineStarted } from "@/lib/lineTiming";
import { applySpeechRate } from "@/lib/speechRate";
import { readLevel } from "@/hooks/audioLevel";
import { lipsReady, setVoiceElement, setVoiceLevel } from "@/lib/voiceClock";
import { primeEnvelope } from "@/lib/mouthEnvelope";
import { afterTouch, installVoiceUnlock, isUnlockSound, markUnlocked, voicePlayer } from "@/lib/voiceUnlock";
import { reportVoiceFailure } from "@/lib/voiceReport";
import { SpeechQueue, type PlayResult, type SpeechItem } from "./speech";
import { splitSentences } from "@/lib/readAlong";
import { startReading, type ReadScreen, type ReadSource, type ReadingTracker } from "@/lib/readingLog";

/** For the research reading data (lib/readingLog.ts): which visit and screen the lines are spoken on. */
export interface SpeechLog {
  sessionId: string;
  screen: ReadScreen;
  /** How the screen lights the words while a line is spoken. */
  source: ReadSource;
}

/** A line the browser refused (no touch yet) is tried again at the next touch, or after this long without one. */
export const RETRY_TOUCH_MS = 1500;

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
  /** #425: the line whose voice is sounding now (its audio fired "playing" and has not paused or ended). Her
   * mouth and the speaking badges follow this, never the script: no silent talking face. */
  const [sounding, setSounding] = useState<number | null>(null);
  /** The last line that could not be heard (the retry included), for its "Dinle"; cleared when a line sounds. */
  const [missed, setMissed] = useState<SpeechItem | null>(null);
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
  const tts = useCallback((text: string, signal?: AbortSignal, speaker?: "vela", live = false): Promise<string | null> => {
    // Vela's live line, and a line asked live because its stored clip did not play (#425), are kept apart from
    // the same text asked of the api without either.
    const key = speaker || live ? `${speaker ?? ""}\u0000${live ? "live" : ""}\u0000${text}` : text;
    const hit = clips.current.get(key);
    if (hit) return hit;
    const p = api.tts(text, langRef.current, signal, speaker, live).then(
      (r) => {
        const who = r.speaker ?? "viva";
        voiceOf.current.set(text, who);
        setVoices((m) => (m.get(text) === who ? m : new Map([...m, [text, who]])));
        // Its mouth envelope (and the clip itself) load now, so the mouth is ready when the voice starts.
        if (r.clip_url) void primeEnvelope(r.clip_url);
        return r.clip_url;
      },
      (err: unknown) => {
        if (signal?.aborted) clips.current.delete(key);
        else {
          // Not kept: a voice that did not answer this time may answer the retry.
          clips.current.delete(key);
          reportVoiceFailure("tts_failed", "/api/v1/tts", "POST", err);
        }
        return null;
      },
    );
    clips.current.set(key, p);
    return p;
  }, []);

  // One queue per mounted page, made after render. The player is the page's one voice element
  // (lib/voiceUnlock): the patient's first touch, wherever it was, has unlocked it.
  useEffect(() => {
    installVoiceUnlock();
    const player = voicePlayer();
    if (player) {
      audio.current = player;
      setVoiceElement(player); // the line video follows this player's time (lib/voiceClock)
    }
    const lineOf = () => speakingItem.current?.id ?? null;
    const onPlaying = () => {
      const a = audio.current;
      if (!a || isUnlockSound(a)) return;
      markUnlocked();
      const id = lineOf();
      setSounding(id);
      if (id !== null) setMissed(null);
    };
    const onQuiet = () => setSounding(null);
    if (player && typeof player.addEventListener === "function") {
      player.addEventListener("playing", onPlaying);
      for (const ev of ["pause", "ended", "emptied", "error"]) player.addEventListener(ev, onQuiet);
    }
    let cancelTouch: (() => void) | null = null;
    /** The audio the browser refused last: its retry waits for a touch. */
    let blockedUrl: string | null = null;
    const q = new SpeechQueue({
      resolve: (item, signal) => tts(item.text, signal, item.speaker, !!item.live),
      play: (url, current, retry) =>
        new Promise<PlayResult>((resolve) => {
          const a = audio.current;
          if (!a) return resolve(false);
          meter.current ??= playbackMeter(a);
          setVoiceLevel(() => meter.current?.read() ?? 0);
          void primeEnvelope(url);
          let outcome: PlayResult = true;
          let settled = false;
          const done = () => {
            if (settled) return;
            settled = true;
            a.onended = null;
            a.onerror = null;
            cancelTouch?.();
            cancelTouch = null;
            settle.current = null;
            resolve(outcome);
          };
          settle.current = done;
          a.onended = () => {
            if (reading.current) reading.current.ended = true;
            done();
          };
          // The clip is not on this pod or cannot be decoded (a pod without its clip files answers 503):
          // reported, and the line is said live instead.
          a.onerror = () => {
            outcome = false;
            reportVoiceFailure(url.includes("/clips/") ? "clip_unplayable" : "audio_unplayable", url, "GET", null, true);
            done();
          };
          if (!current()) return done();
          const start = () => {
            if (settled) return;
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
            // A line with its lip-synced video waits (at most HOLD_VOICE_MS) for the video's first frame to be decoded
            // and on show, so the lips start with the voice; a word that cuts the line meanwhile settles it, and it
            // never plays.
            const held = retry ? null : lipsReady(url);
            if (held) {
              void held.then(go);
              return;
            }
            go();
          };
          const go = () => {
            if (settled) return;
            if (!current()) return done();
            try {
              const playing = a.play() as Promise<void> | undefined;
              // A play() that resolves after a newer turn started is silenced at once.
              if (playing && typeof playing.then === "function")
                playing.then(
                  () => {
                    markUnlocked();
                    if (!current()) {
                      a.pause();
                      done();
                    }
                  },
                  (err: unknown) => {
                    // NotAllowedError: the browser wants a touch first. Not a missing clip (a live line would be
                    // refused as well): the queue tries this audio once more, at the next touch.
                    const blocked = err instanceof DOMException && err.name === "NotAllowedError";
                    if (!blocked && settled) return; // the error event came first
                    outcome = blocked ? "blocked" : false;
                    blockedUrl = blocked ? url : null;
                    done();
                  },
                );
              else done();
            } catch {
              outcome = false;
              done();
            }
          };
          // The second try of a refused line starts inside the patient's next touch (or a moment later).
          if (retry && blockedUrl === url) cancelTouch = afterTouch(start, RETRY_TOUCH_MS);
          else start();
        }),
      stop: () => {
        const a = audio.current;
        if (a) {
          a.pause();
          a.removeAttribute("src");
        }
        settle.current?.();
      },
      // Neither the voice nor its retry was heard: counted (RB-57 `silent`), on the admin's kiosk-error page with
      // its cause, and the line keeps a "Dinle" (her mouth never moved: nothing sounded).
      onSilent: (item) => {
        lineSilent(item.text, item.clip);
        const { reason, ...line } = item;
        setMissed(byId.current.get(item.id) ?? line);
        reportVoiceFailure(reason === "blocked" ? "audio_blocked" : "audio_silent", item.clip ?? "/api/v1/tts", item.clip ? "GET" : "POST", null);
      },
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
      cancelTouch?.();
      if (player && typeof player.removeEventListener === "function") {
        player.removeEventListener("playing", onPlaying);
        for (const ev of ["pause", "ended", "emptied", "error"]) player.removeEventListener(ev, onQuiet);
      }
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

  return { say, replay, stop, preload, speaking, sounding, missed, level, progress, speakerOf };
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
