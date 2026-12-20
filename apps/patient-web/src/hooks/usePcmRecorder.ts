"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { openMic } from "./audioLevel";
import { WAV_RATE, wavBlob } from "@/lib/wav";

export type PcmTake = { blob: Blob; durationMs: number };
export type PcmStatus = "idle" | "recording" | "denied" | "error";

/**
 * The pod's research recorder (RB-37): the microphone as 16 kHz mono 16-bit WAV, with a live level for
 * the orb. The audio graph asks for 16 kHz itself; where the browser keeps its own rate the samples are
 * converted when the take ends. Nothing is sent from here: the caller decides what happens to a take.
 */
export function usePcmRecorder() {
  const [status, setStatus] = useState<PcmStatus>("idle");
  const [level, setLevel] = useState(0);
  const stopRef = useRef<(() => PcmTake) | null>(null);

  const start = useCallback(async () => {
    if (stopRef.current) return;
    let stream: MediaStream;
    try {
      stream = await openMic();
    } catch {
      setStatus("denied");
      return;
    }
    let ctx: AudioContext;
    try {
      ctx = new AudioContext({ sampleRate: WAV_RATE });
    } catch {
      try {
        ctx = new AudioContext();
      } catch {
        stream.getTracks().forEach((t) => t.stop());
        setStatus("error");
        return;
      }
    }
    const source = ctx.createMediaStreamSource(stream);
    const node = ctx.createScriptProcessor(4096, 1, 1);
    const parts: Float32Array[] = [];
    node.onaudioprocess = (e) => {
      const input = e.inputBuffer.getChannelData(0);
      parts.push(new Float32Array(input));
      let sum = 0;
      for (const v of input) sum += v * v;
      setLevel(Math.min(1, Math.sqrt(sum / input.length) * 3));
    };
    source.connect(node);
    node.connect(ctx.destination);
    const startedAt = performance.now();
    setStatus("recording");
    stopRef.current = () => {
      node.onaudioprocess = null;
      source.disconnect();
      node.disconnect();
      stream.getTracks().forEach((t) => t.stop());
      void ctx.close();
      setLevel(0);
      setStatus("idle");
      const samples = new Float32Array(parts.reduce((n, p) => n + p.length, 0));
      let at = 0;
      for (const p of parts) {
        samples.set(p, at);
        at += p.length;
      }
      return { blob: wavBlob(samples, ctx.sampleRate), durationMs: performance.now() - startedAt };
    };
  }, []);

  /** Ends the take; null when nothing was recording. */
  const stop = useCallback((): PcmTake | null => {
    const fn = stopRef.current;
    stopRef.current = null;
    return fn ? fn() : null;
  }, []);

  useEffect(() => () => void stopRef.current?.(), []);

  return { status, level, start, stop };
}
