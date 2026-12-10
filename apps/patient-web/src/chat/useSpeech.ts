"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import type { Lang } from "@/i18n";
import { api } from "@/lib/api";
import { SpeechQueue, type SpeechItem } from "./speech";

/**
 * The assistant's voice: every bubble is spoken in order while `enabled` (scripted questions use their
 * stored clip, other bubbles dynamic TTS in the session language). `hold` pauses it while the patient
 * records. Turning it off silences it at once.
 */
export function useSpeech(enabled: boolean, lang: Lang, hold: boolean) {
  const audio = useRef<HTMLAudioElement | null>(null);
  const settle = useRef<(() => void) | null>(null);
  const clips = useRef(new Map<string, Promise<string | null>>());
  const [speaking, setSpeaking] = useState<number | null>(null);
  const langRef = useRef(lang);
  useEffect(() => {
    langRef.current = lang;
  });

  // Dynamic TTS, fetched as soon as a bubble is queued and cached per text.
  const tts = useCallback((text: string): Promise<string | null> => {
    const hit = clips.current.get(text);
    if (hit) return hit;
    const p = api.tts(text, langRef.current).then(
      (r) => r.clip_url,
      () => null,
    );
    clips.current.set(text, p);
    return p;
  }, []);
  const [queue] = useState(
    () =>
      new SpeechQueue({
        resolve: (item) => tts(item.text),
        play: (url) =>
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
            a.src = url;
            try {
              const playing = a.play() as Promise<void> | undefined;
              if (playing && typeof playing.then === "function") playing.catch(done);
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
      }),
  );

  const enabledRef = useRef(enabled);
  useEffect(() => {
    enabledRef.current = enabled;
    if (!enabled) queue.clear();
  }, [enabled, queue]);
  useEffect(() => queue.hold(hold), [hold, queue]);
  useEffect(() => () => queue.clear(), [queue]);

  const say = useCallback(
    (item: SpeechItem) => {
      if (!enabledRef.current) return;
      if (!item.clip) void tts(item.text);
      queue.enqueue(item);
    },
    [queue, tts],
  );

  /** Explicit "Tekrar dinle" / "Bu ne demek?": plays now, even with the speaker off, replacing what was playing. */
  const replay = useCallback(
    (item: SpeechItem) => {
      queue.clear();
      if (!item.clip) void tts(item.text);
      queue.enqueue(item);
    },
    [queue, tts],
  );
  const stop = useCallback(() => queue.clear(), [queue]);

  return { say, replay, stop, speaking };
}
