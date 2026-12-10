"use client";
import { useCallback, useEffect, useRef, useState } from "react";

/**
 * Plays server TTS clips (immutable, HTTP-cached). One shared <audio> element per hook.
 * Clips are fetched lazily, only when played.
 */
export function useClip() {
  const audio = useRef<HTMLAudioElement | null>(null);
  const [playing, setPlaying] = useState(false);
  const queue = useRef<string[]>([]);

  const stop = useCallback(() => {
    queue.current = [];
    const a = audio.current;
    if (a) {
      a.pause();
      a.removeAttribute("src");
    }
    setPlaying(false);
  }, []);

  const playNext = useCallback(() => {
    const next = queue.current.shift();
    const a = audio.current ?? (audio.current = new Audio());
    if (!next) {
      setPlaying(false);
      return;
    }
    a.onended = () => playNext();
    a.onerror = () => playNext();
    a.src = next;
    setPlaying(true);
    a.play().catch(() => setPlaying(false));
  }, []);

  /** Play one clip or a sequence of clips (e.g. "Bana okuyun" over summary sections). */
  const play = useCallback(
    (urls: string | (string | null | undefined)[]) => {
      stop();
      queue.current = (Array.isArray(urls) ? urls : [urls]).filter((u): u is string => !!u);
      playNext();
    },
    [playNext, stop],
  );

  useEffect(() => () => stop(), [stop]);

  return { play, stop, playing };
}
