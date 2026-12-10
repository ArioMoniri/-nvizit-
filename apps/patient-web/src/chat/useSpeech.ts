"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import type { Lang } from "@/i18n";
import { api } from "@/lib/api";
import { applySpeechRate } from "@/lib/speechRate";
import { SpeechQueue, type SpeechItem } from "./speech";

/**
 * The assistant's voice: the latest turn's bubbles are spoken in order while `enabled` (scripted
 * questions use their stored clip, other bubbles dynamic TTS in the session language). A newer turn
 * stops the older one and aborts its fetches (latest wins). `hold` pauses it while the patient
 * records; `stop` (the patient answered) and turning it off silence it at once.
 */
export function useSpeech(enabled: boolean, lang: Lang, hold: boolean) {
  const [speaking, setSpeaking] = useState<number | null>(null);
  const audio = useRef<HTMLAudioElement | null>(null);
  const settle = useRef<(() => void) | null>(null);
  const clips = useRef(new Map<string, Promise<string | null>>());
  const langRef = useRef(lang);
  const enabledRef = useRef(enabled);
  const holdRef = useRef(hold);
  const queue = useRef<SpeechQueue | null>(null);
  useEffect(() => {
    langRef.current = lang;
  });

  // Dynamic TTS, fetched as soon as a bubble is queued and cached per text; an aborted fetch (its turn
  // is over) is forgotten so a later turn can ask again.
  const tts = useCallback((text: string, signal?: AbortSignal): Promise<string | null> => {
    const hit = clips.current.get(text);
    if (hit) return hit;
    const p = api.tts(text, langRef.current, signal).then(
      (r) => r.clip_url,
      () => {
        if (signal?.aborted) clips.current.delete(text);
        return null;
      },
    );
    clips.current.set(text, p);
    return p;
  }, []);

  // One queue per mounted page, made after render (it holds the player).
  useEffect(() => {
    const q = new SpeechQueue({
      resolve: (item, signal) => tts(item.text, signal),
      play: (url, current) =>
        new Promise<void>((resolve) => {
          if (typeof Audio === "undefined") return resolve();
          const a = (audio.current ??= new Audio());
          const done = () => {
            a.onended = null;
            a.onerror = null;
            settle.current = null;
            resolve();
          };
          settle.current = done;
          a.onended = done;
          a.onerror = done;
          if (!current()) return done();
          a.src = url;
          applySpeechRate(a);
          try {
            const playing = a.play() as Promise<void> | undefined;
            // A play() that resolves after a newer turn started is silenced at once.
            if (playing && typeof playing.then === "function")
              playing.then(() => {
                if (!current()) {
                  a.pause();
                  done();
                }
              }, done);
            else done();
          } catch {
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
      onSpeaking: setSpeaking,
    });
    q.hold(holdRef.current);
    queue.current = q;
    return () => {
      q.clear();
      queue.current = null;
    };
  }, [tts]);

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
      q.enqueue(item);
      if (!item.clip && q.pending > 0) void tts(item.text, q.signal);
    },
    [tts],
  );

  /** Explicit "Tekrar dinle" / "Bu ne demek?": plays now, even with the speaker off, replacing what was playing. */
  const replay = useCallback(
    (item: SpeechItem | SpeechItem[]) => {
      const q = queue.current;
      if (!q) return;
      q.clear();
      for (const it of Array.isArray(item) ? item : [item]) q.enqueue({ ...it, turn: undefined });
    },
    [],
  );
  const stop = useCallback(() => queue.current?.clear(), []);

  return { say, replay, stop, speaking };
}
