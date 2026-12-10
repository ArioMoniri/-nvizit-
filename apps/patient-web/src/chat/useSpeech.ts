"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import type { Lang } from "@/i18n";
import { api } from "@/lib/api";
import { applySpeechRate } from "@/lib/speechRate";
import { SpeechQueue, type SpeechItem } from "./speech";

/**
 * The assistant's voice: every bubble is spoken in order while `enabled` (scripted questions use their
 * stored clip, other bubbles dynamic TTS in the session language). `hold` pauses it while the patient
 * records. Turning it off silences it at once.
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

  // One queue per mounted page, made after render (it holds the player).
  useEffect(() => {
    const q = new SpeechQueue({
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
          applySpeechRate(a);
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
      if (!enabledRef.current || !queue.current) return;
      if (!item.clip) void tts(item.text);
      queue.current.enqueue(item);
    },
    [tts],
  );

  /** Explicit "Tekrar dinle" / "Bu ne demek?": plays now, even with the speaker off, replacing what was playing. */
  const replay = useCallback(
    (item: SpeechItem) => {
      const q = queue.current;
      if (!q) return;
      q.clear();
      if (!item.clip) void tts(item.text);
      q.enqueue(item);
    },
    [tts],
  );
  const stop = useCallback(() => queue.current?.clear(), []);

  return { say, replay, stop, speaking };
}
