"use client";
import { useEffect, useRef, useState, type CSSProperties } from "react";
import { setVoiceElement } from "@/lib/voiceClock";
import { Avatar3D, type Avatar3DStatus } from "@/stage/avatar3d/Avatar3D";
import type { AvatarState, Emotion, Framing, Gesture } from "@/stage/avatar3d/scene";

/** One of her own intro lines (settings registry default, `host.intro_lines[1]`): no new wording. */
const LINE = "Doktorunuz sizi çağırana kadar birlikte biraz sohbet edelim. Siz anlatın, ben not alayım; doktorunuz her şeyi baştan sormak zorunda kalmasın.";
/** The demo line's voice: made in CI from the text (an open speech synthesiser), served with the demo build. */
const AUDIO = "/stage/avatar3d/demo-line.wav";
/** Demo only: one Russian line (its voice made in CI), for lip sync in a second language. */
const LINE_RU = "Пока доктор вас не вызвал, давайте немного поговорим. Расскажите, что вас беспокоит, а я запишу.";
const AUDIO_RU = "/stage/avatar3d/demo-line-ru.wav";

const BG = "#f1ece6";

declare global {
  interface Window {
    /** The demo line's recording (`record=1`): the 3D canvas and the voice, as "<mime>|<base64>" (or "error:…"). */
    __avatarRecording?: Promise<string>;
  }
}

/**
 * The figure's canvas and the voice, recorded together in the page (so sound and lips are in step in the file).
 * Returns the stop. Where the browser cannot record a canvas, nothing is recorded.
 */
function record(a: HTMLAudioElement): (() => void) | null {
  const canvas = document.querySelector<HTMLCanvasElement>("main canvas");
  if (!canvas || typeof canvas.captureStream !== "function" || typeof MediaRecorder !== "function") return null;
  const stream = canvas.captureStream(30);
  try {
    // The voice through Web Audio: to the speakers as before, and as a track that exists before recording starts
    // (a track added to a running recorder stops it).
    const ctx = new AudioContext();
    const src = ctx.createMediaElementSource(a);
    const out = ctx.createMediaStreamDestination();
    src.connect(ctx.destination);
    src.connect(out);
    void ctx.resume().catch(() => undefined);
    for (const t of out.stream.getAudioTracks()) stream.addTrack(t);
  } catch {
    // video only
  }
  const type = ["video/webm;codecs=vp9,opus", "video/webm;codecs=vp8,opus", "video/webm", "video/mp4"].find((t) => MediaRecorder.isTypeSupported(t));
  const rec = new MediaRecorder(stream, type ? { mimeType: type, videoBitsPerSecond: 4_000_000 } : undefined);
  const parts: Blob[] = [];
  rec.ondataavailable = (e) => e.data.size > 0 && parts.push(e.data);
  window.__avatarRecording = new Promise((ok) => {
    rec.onerror = (e) => ok(`error:${String((e as Event & { error?: unknown }).error ?? "recorder")}`);
    rec.onstop = () => {
      const r = new FileReader();
      // "<mime>|<base64>"
      r.onload = () => ok(`${rec.mimeType}|${String(r.result).split(",")[1] ?? ""}`);
      r.readAsDataURL(new Blob(parts, { type: rec.mimeType }));
    };
  });
  rec.start(250);
  return () => rec.state !== "inactive" && rec.stop();
}

/**
 * The demo: her stage slot (same size rules and feathered edges as in the booth), the 3D figure in it, and a
 * tour through her states: idle (with a wave), listening (with a nod), speaking the line with lip sync, then her
 * gestures and emotions (pointing to the screen and to parts of her body, a head shake, surprised, sad, happy, a
 * few steps to the side and back), idle again. Query: `state=` holds one state instead of the tour, `force=1` runs
 * even on a software renderer (CI has no GPU), `glb=` another rigged asset, `glb=standin` the procedural stand-in,
 * `framing=full` her whole figure, `renderer=2.5d` the 2.5D figure (her own picture in layers) instead of the 3D one.
 * `line=ru` says one Russian line instead, `lips=live` takes the mouth from the voice's sound (as for live speech), `fps=12` caps the frame rate.
 * By default she is the built figure (`/stage/avatar3d/viva.glb`).
 */
const VIVA_GLB = "/stage/avatar3d/viva.glb";

export function AvatarDemo() {
  const audio = useRef<HTMLAudioElement>(null);
  const [touring, setState] = useState<AvatarState>("idle");
  const [status, setStatus] = useState<Avatar3DStatus>("loading");
  const [why, setWhy] = useState("");
  const [tour, setTour] = useState("waiting");
  const [emotion, setEmotion] = useState<Emotion>("neutral");
  const [gesture, setGesture] = useState<{ name: Gesture; n: number } | null>(null);
  const [step, setStep] = useState("");
  const [opts] = useState(() => {
    const q = typeof window === "undefined" ? new URLSearchParams() : new URLSearchParams(window.location.search);
    return { hold: q.get("state") as AvatarState | null, force: q.get("force") === "1", glb: q.get("glb") === "standin" ? null : (q.get("glb") ?? VIVA_GLB), record: q.get("record") === "1", kind: (q.get("renderer") === "2.5d" ? "2.5d" : "3d") as "3d" | "2.5d", framing: (q.get("framing") === "full" ? "full" : "bust") as Framing, ru: q.get("line") === "ru", lips: (q.get("lips") === "live" ? "live" : "text") as "text" | "live", fps: Number(q.get("fps")) || undefined };
  });
  const listen = useRef(0);
  const state: AvatarState = opts.hold ?? touring;

  useEffect(() => {
    const a = audio.current;
    if (!a) return;
    setVoiceElement(a);
    return () => setVoiceElement(null);
  }, []);

  useEffect(() => {
    if (status !== "ready") return;
    const a = audio.current!;
    if (opts.hold) {
      if (opts.hold === "speaking") {
        a.loop = true;
        void a.play().catch(() => {
          a.muted = true;
          void a.play();
        });
      }
      return;
    }
    let off = false;
    const wait = (ms: number) => new Promise((ok) => setTimeout(ok, ms));
    let n = 0;
    const act = (name: Gesture) => {
      setStep(name);
      setGesture({ name, n: ++n });
    };
    (async () => {
      await wait(0);
      if (off) return;
      setTour("idle");
      setState("idle");
      // A greeting: a smile and a wave.
      setEmotion("happy");
      await wait(600);
      act("wave");
      await wait(3400);
      setEmotion("neutral");
      setStep("");
      if (off) return;
      setTour("listening");
      setState("listening");
      const t0 = performance.now();
      const id = window.setInterval(() => (listen.current = 0.3 + 0.3 * Math.sin((performance.now() - t0) / 180)), 50);
      await wait(1500);
      act("nod");
      await wait(2500);
      setStep("");
      window.clearInterval(id);
      listen.current = 0;
      if (off) return;
      const rec = opts.record ? record(a) : null;
      setTour("speaking");
      setState("speaking");
      a.currentTime = 0;
      // Autoplay with sound may be refused before a touch: the line then plays muted, the mouth on its clock all the same.
      await a.play().catch(async () => {
        a.muted = true;
        await a.play().catch(() => undefined);
      });
      await new Promise((ok) => (a.ended ? ok(null) : a.addEventListener("ended", ok, { once: true })));
      if (off) return;
      setState("idle");
      if (rec) await wait(700).then(rec);
      // Her gestures and emotions, one after another.
      setTour("gestures");
      for (const [g, ms] of [["point-left", 2600], ["point-chest", 2600], ["point-knee", 2600], ["shake", 1500]] as const) {
        if (off) return;
        act(g);
        await wait(ms);
      }
      for (const e of ["surprised", "sad", "happy"] as const) {
        if (off) return;
        setStep(e);
        setEmotion(e);
        await wait(1400);
      }
      setEmotion("neutral");
      if (off) return;
      act("walk");
      await wait(5200);
      setStep("");
      setTour("done");
    })();
    return () => {
      off = true;
    };
  }, [status, opts.hold, opts.record]);

  const slot = { "--as": "min(86vh, 92vw)", "--ax": "50%", "--ay": "4vh" } as CSSProperties;
  return (
    <main
      data-demo="avatar3d"
      data-tour={tour}
      data-status={status}
      data-why={why}
      data-step={step}
      data-kind={opts.kind}
      style={{ position: "fixed", inset: 0, background: "radial-gradient(120% 90% at 50% 20%, #fbf8f4 0%, #f1ece6 60%, #e9e3dc 100%)", overflow: "hidden", ...slot }}
    >
      <Avatar3D
        className="sg-viva"
        state={state}
        text={state === "speaking" ? (opts.ru ? LINE_RU : LINE) : null}
        lips={opts.lips}
        maxFps={opts.fps}
        force={opts.force}
        background={opts.record ? BG : null}
        glb={opts.glb}
        emotion={emotion}
        gesture={gesture}
        framing={opts.framing}
        kind={opts.kind}
        listenLevel={() => listen.current}
        onStatus={(s, w) => {
          setStatus(s);
          setWhy(w ?? "");
        }}
        // eslint-disable-next-line @next/next/no-img-element -- her bundled still, as the video host's rest pose
        fallback={<div className="sg-actor sg-viva" aria-hidden="true"><img className="is-on" src="/stage/viva.jpg" alt="" /></div>}
      />
      <audio ref={audio} src={opts.ru ? AUDIO_RU : AUDIO} preload="auto" />
    </main>
  );
}
