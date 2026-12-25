/**
 * 3D Viva demo: the WebGL scene. Loaded only when the 3D renderer is switched on (a dynamic import), so the
 * booth's bundle and behaviour are unchanged while it is off.
 *
 * States: idle (breathing, small head motion, glances), listening (a slight tilt and lean, small nods with the
 * patient's voice), speaking (visemes on the voice's clock, head motion with the syllables), thinking (a glance up
 * at her notes), away (turned toward her colleague). Blinks every few seconds in every state.
 */
import * as THREE from "three";
import { voiceLevel } from "@/lib/voiceClock";
import { loadGlb, type Rig } from "./rig";
import { buildStandIn } from "./standin";
import { envelope, timeline, VISEMES, weightsAt, type Segment, type Viseme } from "./visemes";

export type AvatarState = "idle" | "listening" | "speaking" | "thinking" | "away";

export interface AvatarStats {
  fps: number;
  frames: number;
  triangles: number;
  drawCalls: number;
  gpu: string;
  software: boolean;
  state: AvatarState;
  /** The strongest viseme now, and its weight. */
  viseme: string;
  weight: number;
  pixelRatio: number;
  asset: "standin" | "glb";
}

export interface AvatarLine {
  text: string;
  /** The element that plays the line's voice: its clock drives the mouth. */
  audio: HTMLAudioElement;
}

export interface AvatarScene {
  setState(s: AvatarState): void;
  /** The line now spoken (or null): its visemes follow `audio`'s time while it plays. */
  speak(line: AvatarLine | null): void;
  /** The patient's voice level (0..1) while she listens, for small nods. */
  setListenLevel(f: (() => number) | null): void;
  stats(): AvatarStats;
  dispose(): void;
}

/** Envelopes of clips decoded so far, by address (a line said again is not decoded again). */
const ENVELOPES = new Map<string, Promise<{ data: Float32Array; step: number; duration: number } | null>>();

/** The loudness envelope of a voice clip, decoded from the file itself (no microphone, no live audio graph). */
export function clipEnvelope(url: string): Promise<{ data: Float32Array; step: number; duration: number } | null> {
  let p = ENVELOPES.get(url);
  if (!p) {
    p = (async () => {
      try {
        const res = await fetch(url);
        if (!res.ok) return null;
        const buf = await res.arrayBuffer();
        const Ctx = window.OfflineAudioContext ?? (window as unknown as { webkitOfflineAudioContext?: typeof OfflineAudioContext }).webkitOfflineAudioContext;
        if (!Ctx) return null;
        const ctx = new Ctx(1, 1, 22050);
        const audio = await new Promise<AudioBuffer>((ok, fail) => {
          const r = ctx.decodeAudioData(buf, ok, fail) as Promise<AudioBuffer> | undefined;
          r?.then?.(ok, fail);
        });
        return { data: envelope(audio.getChannelData(0), audio.sampleRate, 0.01), step: 0.01, duration: audio.duration };
      } catch {
        return null;
      }
    })();
    ENVELOPES.set(url, p);
  }
  return p;
}

/** The GPU name the browser reports, and whether it renders in software (no GPU: the video host is better there). */
export function gpuInfo(gl: WebGLRenderingContext | WebGL2RenderingContext): { gpu: string; software: boolean } {
  const ext = gl.getExtension("WEBGL_debug_renderer_info");
  const gpu = String(ext ? gl.getParameter(ext.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER));
  return { gpu, software: /swiftshader|llvmpipe|softpipe|software|basic render/i.test(gpu) };
}

const noise = (t: number, seed: number) => Math.sin(t * 0.91 + seed) * 0.6 + Math.sin(t * 2.13 + seed * 2.7) * 0.3 + Math.sin(t * 4.7 + seed * 5.1) * 0.1;

export async function createAvatarScene(canvas: HTMLCanvasElement, opts: { glb?: string | null; reducedMotion?: boolean; onSlow?: (fps: number) => void; background?: string | null } = {}): Promise<AvatarScene> {
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true, powerPreference: "high-performance", premultipliedAlpha: true });
  // Transparent over the stage; an opaque colour only for the demo's recording (a video has no alpha).
  if (opts.background) renderer.setClearColor(opts.background, 1);
  else renderer.setClearColor(0x000000, 0);
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.05;
  let pixelRatio = Math.min(window.devicePixelRatio || 1, 1.5);
  renderer.setPixelRatio(pixelRatio);
  const { gpu, software } = gpuInfo(renderer.getContext());

  const scene = new THREE.Scene();
  scene.add(new THREE.HemisphereLight(0xffffff, 0xd8c4bb, 1.25));
  const key = new THREE.DirectionalLight(0xfff4ec, 2.3);
  key.position.set(0.7, 2.2, 2.0);
  scene.add(key);
  const fill = new THREE.DirectionalLight(0xe8f0ff, 0.7);
  fill.position.set(-1.4, 1.4, 1.2);
  scene.add(fill);
  const rim = new THREE.DirectionalLight(0xffffff, 1.1);
  rim.position.set(0, 2.0, -1.8);
  scene.add(rim);

  const camera = new THREE.PerspectiveCamera(22, 1, 0.1, 10);
  const target = new THREE.Vector3(0, 1.33, 0);
  camera.position.set(0, 1.36, 2.05);
  camera.lookAt(target);

  let rig: Rig;
  let asset: AvatarStats["asset"] = "standin";
  if (opts.glb) {
    try {
      rig = await loadGlb(opts.glb, renderer);
      asset = "glb";
    } catch {
      rig = buildStandIn();
    }
  } else rig = buildStandIn();
  scene.add(rig.root);
  const has = new Set(rig.names);
  const visemeNames = VISEMES.map((v) => `viseme_${v}`);

  const resize = () => {
    const w = canvas.clientWidth || 1;
    const h = canvas.clientHeight || 1;
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    // A tall slot shows more of her body; a wide one keeps her whole head and shoulders.
    camera.fov = camera.aspect < 1 ? 22 / Math.max(0.62, camera.aspect) : 22;
    camera.updateProjectionMatrix();
  };
  const ro = typeof ResizeObserver === "function" ? new ResizeObserver(resize) : null;
  ro?.observe(canvas);
  resize();

  let state: AvatarState = "idle";
  let line: AvatarLine | null = null;
  let segs: Segment[] = [];
  let segsFor = "";
  let listenLevel: (() => number) | null = null;
  const weights = new Map<string, number>();
  let shown: { v: string; w: number } = { v: "sil", w: 1 };

  /** The line's timeline: from its text over its audio, refined by the clip's envelope once decoded. */
  const plan = (l: AvatarLine) => {
    const src = l.audio.currentSrc || l.audio.src;
    const id = `${src}\u0000${l.text}`;
    if (segsFor === id) return;
    const d = l.audio.duration;
    if (!(d > 0) || !Number.isFinite(d)) return;
    segsFor = id;
    segs = timeline(l.text, d);
    if (src)
      void clipEnvelope(src).then((env) => {
        if (env && segsFor === id) segs = timeline(l.text, env.duration || d, env);
      });
  };

  // Blinks: every 2.5–6 s, sometimes twice.
  let nextBlink = performance.now() + 1800;
  let blinkStart = -1;
  let doubleBlink = false;
  // Glances: small eye moves every 1–3 s.
  let glance = { x: 0, y: 0, until: 0 };

  let frames = 0;
  let fps = 0;
  const fpsWindow: number[] = [];
  let lowSince = -1;
  let raf = 0;
  let last = performance.now();
  let disposed = false;
  const t0 = performance.now();
  let smoothState = { tilt: 0, lean: 0, away: 0, up: 0 };

  const setW = (name: string, w: number) => {
    if (weights.get(name) === w) return;
    weights.set(name, w);
    if (has.has(name)) rig.set(name, w);
  };

  const tick = (now: number) => {
    if (disposed) return;
    raf = requestAnimationFrame(tick);
    if (document.hidden) return;
    const dt = Math.min(0.1, (now - last) / 1000);
    last = now;
    frames++;
    fpsWindow.push(now);
    while (fpsWindow.length > 0 && now - fpsWindow[0]! > 1000) fpsWindow.shift();
    fps = fpsWindow.length;
    const t = (now - t0) / 1000;
    const calm = opts.reducedMotion ? 0.25 : 1;

    // ── mouth ──
    const want: Partial<Record<Viseme, number>> = {};
    let talking = 0;
    if (line && state === "speaking") {
      const a = line.audio;
      plan(line);
      if (!a.paused && !a.ended && segs.length > 0) {
        Object.assign(want, weightsAt(segs, a.currentTime));
        // Where the browser gives the voice's live level (Chromium), it scales the opening a little.
        const lv = voiceLevel();
        const amp = lv > 0 ? Math.min(1.25, 0.65 + lv * 1.4) : 1;
        for (const k of Object.keys(want) as Viseme[]) if (k !== "sil") want[k] = Math.min(1, want[k]! * amp);
        talking = 1 - (want.sil ?? 0);
      }
    }
    let best = { v: "sil", w: 0 };
    for (const v of VISEMES) {
      const name = `viseme_${v}`;
      const aim = v === "sil" ? 0 : (want[v] ?? 0);
      // A short follow (about 35 ms) keeps the shapes from snapping between frames.
      const cur = weights.get(name) ?? 0;
      const next = cur + (aim - cur) * Math.min(1, dt / 0.035);
      setW(name, next < 0.002 ? 0 : next);
      if (next > best.w) best = { v, w: next };
    }
    shown = best.w > 0.05 ? best : { v: "sil", w: 1 };
    if (!visemeNames.some((n) => has.has(n)) && has.has("jawOpen")) setW("jawOpen", talking * 0.6);

    // ── face ──
    const smile = state === "listening" ? 0.4 : state === "speaking" ? 0.22 : state === "thinking" ? 0.1 : 0.3;
    setW("mouthSmile", (weights.get("mouthSmile") ?? 0) + (smile * (1 - talking * 0.6) - (weights.get("mouthSmile") ?? 0)) * Math.min(1, dt * 4));
    if (blinkStart < 0 && now >= nextBlink && !opts.reducedMotion) {
      blinkStart = now;
      doubleBlink = Math.random() < 0.15;
    }
    let blink = 0;
    if (blinkStart >= 0) {
      const k = (now - blinkStart) / 140;
      blink = k < 0.5 ? k * 2 : Math.max(0, 2 - k * 2);
      if (k >= 1) {
        if (doubleBlink) {
          doubleBlink = false;
          blinkStart = now + 60;
        } else {
          blinkStart = -1;
          nextBlink = now + 2500 + Math.random() * 3500;
        }
      }
    }
    setW("eyeBlinkLeft", blink);
    setW("eyeBlinkRight", blink);

    // ── head and body ──
    const ease = Math.min(1, dt * 3);
    const goal = {
      tilt: state === "listening" ? 0.09 : 0,
      lean: state === "listening" ? 0.035 : 0,
      away: state === "away" ? 1 : 0,
      up: state === "thinking" ? 1 : 0,
    };
    smoothState = {
      tilt: smoothState.tilt + (goal.tilt - smoothState.tilt) * ease,
      lean: smoothState.lean + (goal.lean - smoothState.lean) * ease,
      away: smoothState.away + (goal.away - smoothState.away) * ease,
      up: smoothState.up + (goal.up - smoothState.up) * ease,
    };
    const hear = state === "listening" ? (listenLevel?.() ?? 0) : 0;
    const nod = state === "listening" ? Math.sin(t * 2.4) * 0.012 * Math.min(1, hear * 3) : 0;
    const syll = talking * Math.sin(t * 7.5) * 0.012;
    const h = rig.head;
    h.rotation.x = calm * (noise(t * 0.5, 1) * 0.025 + syll + nod) - smoothState.up * 0.12 + smoothState.lean;
    h.rotation.y = calm * noise(t * 0.4, 2) * 0.05 + smoothState.away * 0.55;
    h.rotation.z = calm * noise(t * 0.35, 3) * 0.02 + smoothState.tilt;
    // Breathing: about 15 breaths a minute.
    const breath = Math.sin(t * 1.6) * 0.5 + 0.5;
    rig.root.position.y = calm * breath * 0.0035;
    rig.root.rotation.x = smoothState.lean * 0.35;
    rig.root.rotation.y = smoothState.away * 0.12;
    // Eyes: glances while idle, on the patient while listening or speaking, up while thinking.
    if (now > glance.until) {
      const free = state === "idle";
      glance = { x: free ? (Math.random() - 0.5) * 0.25 : (Math.random() - 0.5) * 0.06, y: free ? (Math.random() - 0.5) * 0.12 : (Math.random() - 0.5) * 0.03, until: now + 900 + Math.random() * 2200 };
    }
    for (const e of rig.eyes) {
      e.rotation.y += (glance.x * calm + smoothState.away * 0.3 - e.rotation.y) * Math.min(1, dt * 12);
      e.rotation.x += (-glance.y * calm - smoothState.up * 0.3 - e.rotation.x) * Math.min(1, dt * 12);
    }

    renderer.render(scene, camera);

    // Too slow here: first fewer pixels, then the caller falls back to the video host.
    if (frames > 90 && fps > 0 && fps < 26) {
      if (lowSince < 0) lowSince = now;
      if (now - lowSince > 2500) {
        if (pixelRatio > 0.75) {
          pixelRatio = Math.max(0.75, pixelRatio - 0.25);
          renderer.setPixelRatio(pixelRatio);
          resize();
          lowSince = -1;
        } else {
          opts.onSlow?.(fps);
          lowSince = -1;
        }
      }
    } else lowSince = -1;
  };
  raf = requestAnimationFrame(tick);

  return {
    setState: (s) => {
      state = s;
    },
    speak: (l) => {
      line = l;
      if (!l) {
        segs = [];
        segsFor = "";
      }
    },
    setListenLevel: (f) => {
      listenLevel = f;
    },
    stats: () => ({
      fps,
      frames,
      triangles: rig.triangles,
      drawCalls: renderer.info.render.calls,
      gpu,
      software,
      state,
      viseme: shown.v,
      weight: Math.round(shown.w * 100) / 100,
      pixelRatio,
      asset,
    }),
    dispose: () => {
      disposed = true;
      cancelAnimationFrame(raf);
      ro?.disconnect();
      rig.dispose();
      renderer.dispose();
    },
  };
}
