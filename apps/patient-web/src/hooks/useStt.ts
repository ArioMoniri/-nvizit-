"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import { SttMessage } from "@/lib/schemas";
import { openMic, readLevel, toPcm16 } from "./audioLevel";

export type SttStatus = "idle" | "connecting" | "listening" | "denied" | "error";

export interface SttResult {
  text: string;
  sttRunId: string | null;
  /** This listening segment's audio when recording was on; null otherwise or on failure. */
  audio: Promise<Blob | null>;
}

const NO_AUDIO: Promise<Blob | null> = Promise.resolve(null);

/**
 * Best-effort MediaRecorder on the STT microphone stream (intake recording). Never throws:
 * without MediaRecorder or on any error the interview just runs without audio.
 */
function recordStream(stream: MediaStream): { stop: () => Promise<Blob | null> } | null {
  if (typeof MediaRecorder === "undefined") return null;
  try {
    const mime = ["audio/webm;codecs=opus", "audio/webm", "audio/ogg;codecs=opus"].find((m) => MediaRecorder.isTypeSupported(m));
    const rec = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined);
    const chunks: Blob[] = [];
    rec.ondataavailable = (e) => {
      if (e.data.size > 0) chunks.push(e.data);
    };
    const done = new Promise<Blob | null>((resolve) => {
      rec.onstop = () => resolve(chunks.length ? new Blob(chunks, { type: rec.mimeType || mime || "audio/webm" }) : null);
      rec.onerror = () => resolve(null);
    });
    rec.start();
    return {
      stop: () => {
        try {
          if (rec.state !== "inactive") rec.stop();
        } catch {
          return NO_AUDIO;
        }
        return done;
      },
    };
  } catch {
    return null;
  }
}

/**
 * Live speech-to-text over `WS /sessions/{id}/stt`: 16 kHz PCM16 mono frames out,
 * partial/final transcripts in. Exposes a 0..1 input level for the VoiceOrb.
 * With `record` (voice_recording consent only) each start→stop segment is also recorded.
 */
export function useStt(sessionId: string, opts: { record?: boolean } = {}) {
  const record = !!opts.record;
  const [status, setStatus] = useState<SttStatus>("idle");
  const [finalText, setFinalText] = useState("");
  const [partial, setPartial] = useState("");
  const [level, setLevel] = useState(0);
  const runId = useRef<string | null>(null);
  const finals = useRef("");
  const teardown = useRef<(() => void) | null>(null);
  const recorder = useRef<{ stop: () => Promise<Blob | null> } | null>(null);

  const stop = useCallback((): SttResult => {
    // Stop the recorder before teardown releases the microphone tracks.
    const audio = recorder.current?.stop() ?? NO_AUDIO;
    recorder.current = null;
    teardown.current?.();
    teardown.current = null;
    setLevel(0);
    setStatus((s) => (s === "listening" || s === "connecting" ? "idle" : s));
    const pending = partial.trim();
    const text = [finals.current, pending].filter(Boolean).join(" ").trim();
    finals.current = text;
    setFinalText(text);
    setPartial("");
    return { text, sttRunId: runId.current, audio };
  }, [partial]);

  const reset = useCallback((text = "") => {
    finals.current = text;
    setFinalText(text);
    setPartial("");
  }, []);

  const start = useCallback(async () => {
    if (teardown.current) return;
    setStatus("connecting");
    let stream: MediaStream;
    try {
      stream = await openMic();
    } catch {
      setStatus("denied");
      return;
    }
    if (record) recorder.current = recordStream(stream);
    const AudioCtx = window.AudioContext;
    let ctx: AudioContext;
    try {
      ctx = new AudioCtx({ sampleRate: 16000 });
    } catch {
      ctx = new AudioCtx();
    }
    const source = ctx.createMediaStreamSource(stream);
    const analyser = ctx.createAnalyser();
    analyser.fftSize = 512;
    source.connect(analyser);
    const processor = ctx.createScriptProcessor(4096, 1, 1);
    const sink = ctx.createGain();
    sink.gain.value = 0;
    source.connect(processor);
    processor.connect(sink);
    sink.connect(ctx.destination);

    const ws = new WebSocket(api.sttUrl(sessionId, window.location.origin));
    ws.binaryType = "arraybuffer";
    processor.onaudioprocess = (e) => {
      if (ws.readyState === WebSocket.OPEN) ws.send(toPcm16(e.inputBuffer.getChannelData(0), ctx.sampleRate));
    };
    ws.onopen = () => setStatus("listening");
    ws.onerror = () => setStatus("error");
    ws.onclose = (ev) => {
      if (!ev.wasClean && teardown.current) setStatus("error");
    };
    ws.onmessage = (ev) => {
      if (typeof ev.data !== "string") return;
      let raw: unknown;
      try {
        raw = JSON.parse(ev.data);
      } catch {
        return;
      }
      const msg = SttMessage.safeParse(raw);
      if (!msg.success) return;
      runId.current = msg.data.stt_run_id;
      if (msg.data.type === "final") {
        finals.current = [finals.current, msg.data.text.trim()].filter(Boolean).join(" ");
        setFinalText(finals.current);
        setPartial("");
      } else {
        setPartial(msg.data.text);
      }
    };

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

    teardown.current = () => {
      cancelAnimationFrame(raf);
      processor.onaudioprocess = null;
      try {
        if (ws.readyState === WebSocket.OPEN) ws.close(1000);
        else ws.close();
      } catch {
        // socket already closed
      }
      stream.getTracks().forEach((tr) => tr.stop());
      void ctx.close();
    };
  }, [sessionId, record]);

  // Unmount: release the mic; a segment never submitted is dropped, not uploaded.
  useEffect(
    () => () => {
      void recorder.current?.stop();
      recorder.current = null;
      teardown.current?.();
    },
    [],
  );

  const text = [finalText, partial].filter(Boolean).join(" ");
  return { status, text, finalText, partial, level, start, stop, reset, sttRunId: runId };
}
