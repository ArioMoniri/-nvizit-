"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { z } from "../lib/zod";
import { api } from "@/lib/api";
import { SttHearing, SttMessage, SttSound, type SttWord } from "@/lib/schemas";
import { Backchannel, Framer, VAD_DEFAULTS, Vad, type Heard } from "@/lib/vad";
import { openMic, readLevel, toPcm16 } from "./audioLevel";
import { recordTiming } from "@/lib/lineTiming";
import { logBoothEvent } from "@/lib/boothEvents";

export type SttStatus = "idle" | "connecting" | "listening" | "denied" | "error";

/**
 * Why the microphone gives nothing (on-site report, item 2), one state each on the screen:
 * `denied` the browser refused the permission; `no_device` no input device; `busy` the device is held by
 * another program; `consent` the api refused the socket for want of the voice consent (close 4403);
 * `relay` the speech relay is down or closed the socket (an in-band error, 4502, any other close);
 * `no_speech` listening, but no voice for a while (a muted or dead input, or a quiet patient).
 */
export type MicFault = "denied" | "no_device" | "busy" | "consent" | "relay" | "no_speech";
export interface MicFaultInfo {
  fault: MicFault;
  /** The booth event's trace id (lib/boothEvents.ts); never shown. */
  trace: string;
}

/** The fault of a failed `getUserMedia`, by the DOMException's name (a TypeError: no `mediaDevices` at all). */
export function micFaultOf(err: unknown): MicFault {
  const name = err && typeof err === "object" && "name" in err ? String((err as { name: unknown }).name) : "";
  if (name === "NotAllowedError" || name === "SecurityError" || name === "PermissionDeniedError") return "denied";
  if (name === "NotFoundError" || name === "OverconstrainedError" || name === "DevicesNotFoundError" || name === "TypeError") return "no_device";
  if (name === "NotReadableError" || name === "AbortError" || name === "TrackStartError") return "busy";
  return "denied";
}

/** The fault a closed socket means (the api's close codes, services/api stt.py). */
export function closeFault(code: number): MicFault {
  return code === 4403 ? "consent" : "relay";
}

/**
 * Hotfix 1.0.0a (owner: "mic seems not working"; the pod's api opened the STT socket again and again and never
 * got text): when the relay closes the socket while the booth still listens (a clean end after the upstream's
 * final or its idle close, a dropped line, the relay's 4502), the booth no longer goes on "listening" into a
 * closed socket. It dials a fresh socket on the same open microphone after a growing wait, at most
 * STT_RECONNECT_MAX times in a row (a socket that stayed open STT_STABLE_MS, or brought words, starts the count
 * again); then the microphone shows its fault (the visible notice: type instead, or try again). A refusal
 * (4401 not signed in, 4403 no consent) is never dialled again.
 */
export const STT_RECONNECT_MS = [300, 600, 1200, 2400, 4800, 8000] as const;
export const STT_RECONNECT_MAX = STT_RECONNECT_MS.length;
export const STT_STABLE_MS = 5_000;
/** The wait before the fresh socket number `attempt` (0-based), or null when the booth stops dialling. */
export function reconnectDelay(code: number, attempt: number): number | null {
  if (code === 4401 || code === 4403) return null;
  return attempt < STT_RECONNECT_MAX ? STT_RECONNECT_MS[attempt]! : null;
}

/** Listening this long with no voice at all: the patient is told they are not heard (and offered typing). */
export const NO_SPEECH_MS = 15_000;

/** What the voice activity detector decided (lib/vad.ts), published at the level's cadence. */
export interface SttVoice {
  /** The patient is speaking now. */
  speech: boolean;
  /** The microphone's level now and the room's (dBFS). */
  db: number;
  noiseDb: number;
  /** The last stretch of speech as the booth heard it, and when it ended (performance.now()). */
  heard: Heard | null;
  heardAt: number;
  /** Bumped each time she should nod (a pause after a phrase of the patient's own speech). */
  nods: number;
  /**
   * #443: the patient has been speaking for `SUSTAINED_FRAMES` voiced frames in a row (one quiet frame between
   * them allowed): a voice, not a click or a monitor's beep (one or two frames). Only this stops Viva's voice.
   */
  sustained: boolean;
}

/** #443: voiced 20 ms frames in a row that make sustained speech (about 60 ms; a beep is one or two). */
export const SUSTAINED_FRAMES = 3;

const QUIET: SttVoice = { speech: false, db: -100, noiseDb: -65, heard: null, heardAt: 0, nods: 0, sustained: false };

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

// The barge-in signal (`onVoice`) is the voice activity detector's (lib/vad.ts): speech, not loudness.

/** After `stop`, how long the socket stays open for the final of the last words (server waits 3 s). */
export const STT_DRAIN_MS = 3_500;
/** Audio captured before the socket opens is kept (up to this many bytes, ~2 s) and sent on open. */
const PREOPEN_MAX_BYTES = 64_000;

const SttError = z.object({ type: z.literal("error"), code: z.string().optional() });

/**
 * Live speech-to-text over `WS /sessions/{id}/stt`: 16 kHz PCM16 mono frames out,
 * partial/final transcripts in. Exposes a 0..1 input level for the VoiceOrb.
 * With `record` (voice_recording consent only) each start→stop segment is also recorded.
 * `stop` releases the microphone at once and sends `{"type":"end"}`, so the server commits the last
 * words; their final still arrives (and updates `finalText`) while the socket drains.
 */
export function useStt(sessionId: string, opts: { record?: boolean; onVoice?: () => void; hearing?: boolean; sounds?: boolean } = {}) {
  const record = !!opts.record;
  /** Ask the relay for its verdict on each utterance (`{"type": "hearing"}` events). */
  const wantHearing = !!opts.hearing;
  /** Ask the relay to tell sounds that are not speech (`{"type": "sound"}`: a sneeze the speech service heard no words in). */
  const wantSounds = !!opts.sounds;
  // The patient started speaking (first words recognised, or a sustained level): fired once per start.
  const onVoice = useRef(opts.onVoice);
  useEffect(() => {
    onVoice.current = opts.onVoice;
  });
  const [status, setStatus] = useState<SttStatus>("idle");
  const [finalText, setFinalText] = useState("");
  const [partial, setPartial] = useState("");
  const [level, setLevel] = useState(0);
  const [fault, setFaultState] = useState<MicFaultInfo | null>(null);
  const setFault = useCallback((f: MicFault | null, detail?: number | null) => {
    setFaultState((cur) => (f === null ? null : cur?.fault === f ? cur : { fault: f, trace: logBoothEvent("mic", `mic_${f}`, detail) }));
  }, []);
  const [voiceState, setVoice] = useState<SttVoice>(QUIET);
  /** The server's verdict on the last utterance, when asked for. */
  const [hearing, setHearing] = useState<{ verdict: SttHearing; at: number } | null>(null);
  /** When the relay last heard the patient sneeze (`performance.now()`), when asked for; 0: never. */
  const [sneezeAt, setSneezeAt] = useState(0);
  const runId = useRef<string | null>(null);
  /** The live microphone's analyser while listening (a waveform reads it per frame, outside React). */
  const analyserRef = useRef<AnalyserNode | null>(null);
  const finals = useRef("");
  const lastPartial = useRef<number | null>(null);
  /** The final transcripts' words with their probability (relays that send one): a low one asks for a check. */
  const heard = useRef<SttWord[]>([]);
  const teardown = useRef<(() => void) | null>(null);
  const recorder = useRef<{ stop: () => Promise<Blob | null> } | null>(null);
  /** Bumped by stop/unmount: a start still waiting for the microphone must not go live after it. */
  const generation = useRef(0);
  const starting = useRef(false);
  const draining = useRef(new Set<WebSocket>());
  // Partial folded into the text at stop; its drained final replaces it rather than repeating it.
  const provisional = useRef("");
  /**
   * Mic fix (pod, 24 Dec): the live partial for `stop`, read from a ref so `stop` keeps one identity. A caller's
   * effect that lists it (the stage's microphone effect) no longer runs again on every partial.
   */
  const partialRef = useRef("");
  /** A start asked for while another was still opening the microphone (and was then stopped): run after it. */
  const startAgain = useRef(false);
  /** The current `start`, for that deferred start. */
  const startRef = useRef<() => Promise<void>>(async () => undefined);

  const stop = useCallback((): SttResult => {
    generation.current += 1;
    // A start deferred behind the microphone prompt is void once the turn is stopped again (start, stop, start, stop).
    startAgain.current = false;
    // Stop the recorder before teardown releases the microphone tracks.
    const audio = recorder.current?.stop() ?? NO_AUDIO;
    recorder.current = null;
    teardown.current?.();
    teardown.current = null;
    setLevel(0);
    setVoice((v) => (v.speech ? { ...v, speech: false } : v));
    setStatus((s) => (s === "listening" || s === "connecting" ? "idle" : s));
    setFaultState((cur) => (cur?.fault === "no_speech" ? null : cur));
    const pending = partialRef.current.trim();
    const text = [finals.current, pending].filter(Boolean).join(" ").trim();
    finals.current = text;
    provisional.current = pending;
    setFinalText(text);
    partialRef.current = "";
    setPartial("");
    return { text, sttRunId: runId.current, audio };
  }, []);

  const reset = useCallback((text = "") => {
    // #429: a socket still draining after `stop` belongs to words already used or thrown away; its late
    // final must not come back as new words (into the field, or as the answer to the next question).
    // The socket still closes on its own drain timer; only what it says is no longer heard.
    for (const ws of draining.current) ws.onmessage = null;
    finals.current = text;
    heard.current = [];
    provisional.current = "";
    setFinalText(text);
    partialRef.current = "";
    setPartial("");
  }, []);

  const start = useCallback(async () => {
    if (teardown.current) return;
    if (starting.current) {
      // Still opening the microphone: if that start is stopped before it goes live, this one runs after it
      // (otherwise the status is back to idle with no start left, and the booth never listens again).
      startAgain.current = true;
      return;
    }
    starting.current = true;
    startAgain.current = false;
    provisional.current = "";
    const gen = generation.current;
    setStatus("connecting");
    let stream: MediaStream;
    try {
      stream = await openMic();
    } catch (err) {
      starting.current = false;
      startAgain.current = false;
      if (gen === generation.current) {
        setStatus("denied");
        setFault(micFaultOf(err));
      }
      return;
    }
    starting.current = false;
    if (gen !== generation.current) {
      // Stopped (or switched to typed) while the microphone was opening.
      stream.getTracks().forEach((track) => track.stop());
      if (startAgain.current) {
        startAgain.current = false;
        void startRef.current();
      }
      return;
    }
    startAgain.current = false;
    if (record) recorder.current = recordStream(stream);
    const AudioCtx = window.AudioContext;
    let ctx: AudioContext;
    try {
      ctx = new AudioCtx({ sampleRate: 16000 });
    } catch {
      ctx = new AudioCtx();
    }
    // A context made without a recent tap starts suspended and would capture nothing: resume it now,
    // and again on the next tap if the browser still says no.
    const wake = () => {
      if (ctx.state === "suspended") void ctx.resume().catch(() => undefined);
    };
    wake();
    window.addEventListener("pointerdown", wake, true);
    const source = ctx.createMediaStreamSource(stream);
    const analyser = ctx.createAnalyser();
    analyser.fftSize = 512;
    source.connect(analyser);
    analyserRef.current = analyser;
    // #443: 1024 samples (about 21 ms at 48 kHz) a block: the patient's speech reaches the detector, and her
    // voice stops, without waiting for a long block to fill.
    const processor = ctx.createScriptProcessor(1024, 1, 1);
    const sink = ctx.createGain();
    sink.gain.value = 0;
    source.connect(processor);
    processor.connect(sink);
    sink.connect(ctx.destination);

    let voiced = false;
    // No voice at all for a while: say so once (the listening goes on); the first voice clears it.
    let quiet: number | undefined = window.setTimeout(() => setFault("no_speech"), NO_SPEECH_MS);
    const voice = () => {
      window.clearTimeout(quiet);
      quiet = undefined;
      setFaultState((cur) => (cur?.fault === "no_speech" ? null : cur));
      if (voiced) return;
      voiced = true;
      onVoice.current?.();
    };
    // The socket of this listening; replaced by a fresh one when the relay closes it (see reconnectDelay).
    let ws = null as unknown as WebSocket;
    let preopen: ArrayBuffer[] = [];
    let preopenBytes = 0;
    let ended = false;
    let attempt = 0;
    let openedAt = 0;
    let gotWords = false;
    let redial: number | undefined;
    // Voice activity, decided on the samples themselves in 20 ms frames (never on a timer).
    const vad = new Vad(VAD_DEFAULTS, ctx.sampleRate);
    const framer = new Framer(ctx.sampleRate);
    const backchannel = new Backchannel();
    const live = { ...QUIET };
    const buf = new Uint8Array(analyser.frequencyBinCount);
    let shownSpeech = false;
    let shownSustained = false;
    // #443: the run of voiced frames, and the quiet frames since the last voiced one.
    let run = 0;
    let gap = 0;
    processor.onaudioprocess = (e) => {
      const input = e.inputBuffer.getChannelData(0);
      const now = performance.now();
      for (const f of framer.frames(input)) {
        const st = vad.step(f);
        if (st.voiced) {
          run += 1;
          gap = 0;
        } else if (++gap > 1) run = 0;
        live.sustained = st.speech && run >= SUSTAINED_FRAMES;
        live.speech = st.speech;
        live.db = st.db;
        live.noiseDb = st.noiseDb;
        if (st.ended) {
          live.heard = st.ended;
          live.heardAt = now;
        }
        if (backchannel.step(st, now)) live.nods += 1;
      }
      if (live.speech) voice();
      // #443: speech starting (or ending) is passed on at once, not at the next display tick (up to 60 ms
      // later): a barge-in over her voice is decided on it.
      if (live.speech !== shownSpeech || live.sustained !== shownSustained) {
        shownSpeech = live.speech;
        shownSustained = live.sustained;
        setLevel(readLevel(analyser, buf));
        setVoice({ ...live });
      }
      const frame = toPcm16(input, ctx.sampleRate);
      if (ws.readyState === WebSocket.OPEN) ws.send(frame);
      else if (ws.readyState === WebSocket.CONNECTING && preopenBytes + frame.byteLength <= PREOPEN_MAX_BYTES) {
        preopen.push(frame);
        preopenBytes += frame.byteLength;
      }
    };
    const connect = () => {
      const sock = new WebSocket(api.sttUrl(sessionId, window.location.origin));
      sock.binaryType = "arraybuffer";
      ws = sock;
      preopen = [];
      preopenBytes = 0;
      openedAt = performance.now();
      gotWords = false;
      sock.onopen = () => {
        if (wantHearing) sock.send(JSON.stringify({ type: "hearing", on: true }));
        if (wantSounds) sock.send(JSON.stringify({ type: "sounds", on: true }));
        for (const f of preopen.splice(0)) sock.send(f);
        if (teardown.current) setStatus("listening");
      };
      // A failed line is decided on its close (below): dialled again, or the fault shown.
      sock.onerror = () => undefined;
      sock.onclose = (ev) => {
        draining.current.delete(sock);
        if (ended || sock !== ws) return;
        if (gotWords || performance.now() - openedAt >= STT_STABLE_MS) attempt = 0;
        const wait = reconnectDelay(ev.code, attempt);
        if (wait !== null) {
          attempt += 1;
          setStatus("connecting");
          redial = window.setTimeout(() => {
            redial = undefined;
            if (!ended) connect();
          }, wait);
          return;
        }
        window.clearTimeout(quiet);
        setStatus("error");
        setFault(closeFault(ev.code), ev.code);
      };
      sock.onmessage = (ev) => {
        if (typeof ev.data !== "string") return;
        let raw: unknown;
        try {
          raw = JSON.parse(ev.data);
        } catch {
          return;
        }
        // The relay reports an unusable STT lane in-band (e.g. upstream down): say so instead of listening to nothing.
        if (SttError.safeParse(raw).success) {
          if (teardown.current) {
            recorder.current?.stop();
            recorder.current = null;
            teardown.current();
            teardown.current = null;
            setLevel(0);
            setStatus("error");
            setFault("relay");
          }
          return;
        }
        const verdict = SttHearing.safeParse(raw);
        if (verdict.success) {
          setHearing({ verdict: verdict.data, at: performance.now() });
          return;
        }
        if (SttSound.safeParse(raw).success) {
          setSneezeAt(performance.now());
          return;
        }
        const msg = SttMessage.safeParse(raw);
        if (!msg.success) return;
        gotWords = true;
        runId.current = msg.data.stt_run_id;
        if (msg.data.text.trim()) voice();
        if (msg.data.type === "final") {
          // RB-57: a turn's latency, from the last words heard (partial) to their final text.
          if (lastPartial.current !== null) recordTiming({ route: "stt", ms: performance.now() - lastPartial.current });
          lastPartial.current = null;
          let base = finals.current;
          const tail = provisional.current;
          if (tail && base.endsWith(tail)) base = base.slice(0, -tail.length).trim();
          provisional.current = "";
          finals.current = [base, msg.data.text.trim()].filter(Boolean).join(" ");
          heard.current = [...heard.current, ...msg.data.words.flatMap((w) => (typeof w.p === "number" ? [{ w: w.w, p: w.p }] : []))].slice(-400);
          setFinalText(finals.current);
          partialRef.current = "";
          setPartial("");
        } else {
          lastPartial.current = performance.now();
          partialRef.current = msg.data.text;
          setPartial(msg.data.text);
        }
      };
    };
    connect();

    let raf = 0;
    let last = 0;
    const tick = (t: number) => {
      if (t - last > 60) {
        last = t;
        setLevel(readLevel(analyser, buf));
        setVoice((v) => (v.speech === live.speech && v.sustained === live.sustained && v.heardAt === live.heardAt && v.nods === live.nods && Math.abs(v.db - live.db) < 1 && Math.abs(v.noiseDb - live.noiseDb) < 1 ? v : { ...live }));
      }
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);

    teardown.current = () => {
      ended = true;
      window.clearTimeout(redial);
      window.clearTimeout(quiet);
      cancelAnimationFrame(raf);
      analyserRef.current = null;
      window.removeEventListener("pointerdown", wake, true);
      processor.onaudioprocess = null;
      stream.getTracks().forEach((track) => track.stop());
      void ctx.close();
      try {
        if (ws.readyState === WebSocket.OPEN) {
          // Commit the last words; the server closes the socket after their final.
          ws.send(JSON.stringify({ type: "end" }));
          draining.current.add(ws);
          window.setTimeout(() => {
            if (ws.readyState !== WebSocket.CLOSED) ws.close(1000);
          }, STT_DRAIN_MS);
        } else ws.close();
      } catch {
        // socket already closed
      }
    };
  }, [sessionId, record, setFault, wantHearing, wantSounds]);
  useEffect(() => {
    startRef.current = start;
  }, [start]);

  /** After a fault: forget it and let the caller start the microphone again (status back to idle). */
  const retry = useCallback(() => {
    setFaultState(null);
    setStatus((s) => (s === "denied" || s === "error" ? "idle" : s));
  }, []);

  // Unmount: release the mic and any draining socket; a segment never submitted is dropped, not uploaded.
  useEffect(() => {
    const sockets = draining.current;
    return () => {
      generation.current += 1;
      void recorder.current?.stop();
      recorder.current = null;
      teardown.current?.();
      teardown.current = null;
      for (const ws of sockets) {
        ws.onmessage = null;
        ws.close(1000);
      }
      sockets.clear();
    };
  }, []);

  // What was heard so far, final and partial together (the stage view's live caption).
  const text = [finalText, partial].filter(Boolean).join(" ");
  return { status, fault, text, finalText, partial, level, voice: voiceState, hearing, sneezeAt, start, stop, reset, retry, sttRunId: runId, words: heard, analyser: analyserRef };
}
