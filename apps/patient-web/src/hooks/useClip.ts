"use client";
import { useCallback, useEffect, useRef, useState } from "react";

/** Plays `queue` in order on `a`, reporting playing state. Unplayable clips are skipped. */
function runQueue(a: HTMLAudioElement, queue: string[], setPlaying: (v: boolean) => void): void {
  const next = queue.shift();
  if (!next) {
    setPlaying(false);
    return;
  }
  a.onended = () => runQueue(a, queue, setPlaying);
  a.onerror = () => runQueue(a, queue, setPlaying);
  a.src = next;
  setPlaying(true);
  a.play().catch(() => setPlaying(false));
}

/**
 * Plays server TTS clips (immutable, HTTP-cached). One shared <audio> element per hook.
 * Clips are fetched lazily, only when played.
 */
export function useClip() {
  const audio = useRef<HTMLAudioElement | null>(null);
  const queue = useRef<string[]>([]);
  const [playing, setPlaying] = useState(false);

  const stop = useCallback(() => {
    queue.current = [];
    const a = audio.current;
    if (a) {
      a.onended = null;
      a.onerror = null;
      a.pause();
      a.removeAttribute("src");
    }
    setPlaying(false);
  }, []);

  /** Play one clip or a sequence of clips (e.g. "Bana okuyun" over summary sections). */
  const play = useCallback(
    (urls: string | (string | null | undefined)[]) => {
      stop();
      audio.current ??= new Audio();
      queue.current = (Array.isArray(urls) ? urls : [urls]).filter((u): u is string => !!u);
      runQueue(audio.current, queue.current, setPlaying);
    },
    [stop],
  );

  useEffect(() => () => stop(), [stop]);

  return { play, stop, playing };
}
