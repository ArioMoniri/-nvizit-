"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { openMic, readLevel } from "./audioLevel";

export type RecorderStatus = "idle" | "recording" | "done" | "denied" | "error";

/** MediaRecorder (webm/opus) with a live level for the VoiceOrb. */
export function useRecorder() {
  const [status, setStatus] = useState<RecorderStatus>("idle");
  const [level, setLevel] = useState(0);
  const [result, setResult] = useState<{ blob: Blob; durationMs: number } | null>(null);
  const stopRef = useRef<(() => void) | null>(null);

  const start = useCallback(async () => {
    if (stopRef.current) return;
    setResult(null);
    let stream: MediaStream;
    try {
      stream = await openMic();
    } catch {
      setStatus("denied");
      return;
    }
    const mime = MediaRecorder.isTypeSupported("audio/webm;codecs=opus") ? "audio/webm;codecs=opus" : "audio/webm";
    let rec: MediaRecorder;
    try {
      rec = new MediaRecorder(stream, { mimeType: mime });
    } catch {
      stream.getTracks().forEach((t) => t.stop());
      setStatus("error");
      return;
    }
    const ctx = new AudioContext();
    const analyser = ctx.createAnalyser();
    analyser.fftSize = 512;
    ctx.createMediaStreamSource(stream).connect(analyser);
    const buf = new Uint8Array(analyser.frequencyBinCount);
    let raf = 0;
    let last = 0;
    const tick = (t: number) => {
      if (t - last > 60) {
        last = t;
        setLevel(readLevel(analyser, buf));
      }
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);

    const chunks: Blob[] = [];
    const startedAt = performance.now();
    rec.ondataavailable = (e) => {
      if (e.data.size > 0) chunks.push(e.data);
    };
    rec.onstop = () => {
      cancelAnimationFrame(raf);
      stream.getTracks().forEach((t) => t.stop());
      void ctx.close();
      setLevel(0);
      setResult({ blob: new Blob(chunks, { type: "audio/webm" }), durationMs: performance.now() - startedAt });
      setStatus("done");
    };
    rec.start(1000);
    setStatus("recording");
    stopRef.current = () => {
      if (rec.state !== "inactive") rec.stop();
    };
  }, []);

  const stop = useCallback(() => {
    stopRef.current?.();
    stopRef.current = null;
  }, []);

  const discard = useCallback(() => {
    setResult(null);
    setStatus("idle");
  }, []);

  useEffect(() => () => stopRef.current?.(), []);

  return { status, level, result, start, stop, discard };
}
