"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { applySpeechRate } from "@/lib/speechRate";

/**
 * Plays `queue` in order on `a`, reporting playing state. Unplayable clips are skipped. `current()` is
 * false once a newer play() or a stop took over (latest wins): nothing of this queue sounds after that.
 */
function runQueue(a: HTMLAudioElement, queue: string[], setPlaying: (v: boolean) => void, current: () => boolean): void {
  if (!current()) return;
  const next = queue.shift();
  if (!next) {
    setPlaying(false);
    return;
  }
  a.onended = () => runQueue(a, queue, setPlaying, current);
  a.onerror = () => runQueue(a, queue, setPlaying, current);
  a.src = next;
  applySpeechRate(a);
  setPlaying(true);
  a.play().then(
    () => {
      if (!current()) a.pause();
    },
    () => current() && setPlaying(false),
  );
}

interface Meter {
  ctx: AudioContext;
  analyser: AnalyserNode;
  buf: Uint8Array<ArrayBuffer>;
}

/**
 * Routes the clip through an analyser only once the AudioContext is running, so a suspended
 * context (autoplay policy) can never mute playback. Returns null where Web Audio is missing.
 */
function attachMeter(a: HTMLAudioElement, onReady: (m: Meter) => void): void {
  const Ctx = typeof window !== "undefined" ? window.AudioContext : undefined;
  if (!Ctx) return;
  let ctx: AudioContext;
  try {
    ctx = new Ctx();
  } catch {
    return;
  }
  const connect = () => {
    if (ctx.state !== "running") return;
    try {
      const src = ctx.createMediaElementSource(a);
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 256;
      src.connect(analyser);
      analyser.connect(ctx.destination);
      onReady({ ctx, analyser, buf: new Uint8Array(analyser.frequencyBinCount) });
    } catch {
      void ctx.close();
    }
  };
  if (ctx.state === "running") connect();
  else ctx.resume().then(connect, () => undefined);
}

/**
 * Plays server TTS clips (immutable, HTTP-cached). One shared <audio> element per hook.
 * Clips are fetched lazily, only when played. While playing it reports a 0..1 `level`
 * (for the assistant orb) and `progress` through the current clip (for the typewriter sync).
 */
export function useClip() {
  const audio = useRef<HTMLAudioElement | null>(null);
  const meter = useRef<Meter | null>(null);
  const meterTried = useRef(false);
  const queue = useRef<string[]>([]);
  const token = useRef(0);
  const [playing, setPlaying] = useState(false);
  const [level, setLevel] = useState(0);
  const [progress, setProgress] = useState(0);
  const [duration, setDuration] = useState<number | null>(null);

  const stop = useCallback(() => {
    token.current += 1;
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
      if (!audio.current) {
        const a = new Audio();
        a.onloadedmetadata = () => setDuration(Number.isFinite(a.duration) ? a.duration : null);
        audio.current = a;
      }
      if (!meterTried.current) {
        meterTried.current = true;
        attachMeter(audio.current, (m) => (meter.current = m));
      }
      setProgress(0);
      queue.current = (Array.isArray(urls) ? urls : [urls]).filter((u): u is string => !!u);
      const mine = token.current;
      runQueue(audio.current, queue.current, setPlaying, () => mine === token.current);
    },
    [stop],
  );

  // Level + progress loop, ~15 Hz, only while playing.
  useEffect(() => {
    if (!playing) return;
    let raf = 0;
    let last = 0;
    const tick = (t: number) => {
      if (t - last > 66) {
        last = t;
        const a = audio.current;
        const m = meter.current;
        if (m) {
          m.analyser.getByteTimeDomainData(m.buf);
          let sum = 0;
          for (let i = 0; i < m.buf.length; i++) {
            const v = ((m.buf[i] ?? 128) - 128) / 128;
            sum += v * v;
          }
          setLevel(Math.min(1, Math.sqrt(sum / m.buf.length) * 3.2));
        } else {
          // No analyser available: a soft speech-like envelope so the orb still "talks".
          setLevel(0.35 + 0.25 * Math.abs(Math.sin(t / 170) * Math.sin(t / 410)));
        }
        if (a && Number.isFinite(a.duration) && a.duration > 0) setProgress(Math.min(1, a.currentTime / a.duration));
      }
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [playing]);

  useEffect(
    () => () => {
      stop();
      void meter.current?.ctx.close();
    },
    [stop],
  );

  return { play, stop, playing, level: playing ? level : 0, progress, duration };
}
