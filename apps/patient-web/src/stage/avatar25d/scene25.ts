/**
 * 2.5D Viva demo (`presentation.mascot.renderer: "2.5d"`, off by default): her own still, split into layers
 * (asset-src/avatar25d/split_viva.py) and moved on the GPU with the three.js the app already ships. No new
 * runtime, no WebAssembly, nothing fetched but her two pictures and their landmarks, so it runs offline under
 * the app's CSP.
 *
 * Two draw calls:
 * - body: her picture without the head (neck continued up under the chin), breathing;
 * - head: hair, face, ears and bun, warped as one surface for small turns and tilts. Its shader draws her blinks
 *   (the lid comes down the eye's own top-to-bottom curve, in the skin just above it) and her mouth, a shaped
 *   mouth in her lip colours (upper and lower lip, the opening, upper teeth, tongue). The 15 viseme weights of
 *   the line's timeline (the same timeline as the 3D demo, on the voice's clock) set its shape.
 *
 * The mouth drawn here is part of the 2.5D figure only; nothing is drawn over her video host.
 */
import * as THREE from "three";
import { voiceLevel } from "@/lib/voiceClock";
import { clipEnvelope, gpuInfo, type AvatarLine, type AvatarScene, type AvatarState, type AvatarStats, type Emotion, type Gesture } from "../avatar3d/scene";
import { timeline, VISEMES, weightsAt, type Segment, type Viseme } from "../avatar3d/visemes";

interface EyeRig {
  x0: number;
  x1: number;
  top: number[];
  bottom: number[];
}
interface Rig25 {
  size: [number, number];
  headBox: [number, number, number, number];
  pivot: [number, number];
  eyes: { right: EyeRig; left: EyeRig };
  mouth: { center: [number, number]; halfWidth: number };
  colors: { lipLower: number[]; lipUpper: number[]; line: number[]; skin: number[] };
}

/** The mouth's shape: opening, width, rounding, upper teeth shown, tongue shown, lips pressed. */
interface Mouth {
  open: number;
  wide: number;
  round: number;
  teeth: number;
  tongue: number;
  press: number;
}
const M = (open: number, wide: number, round: number, teeth: number, tongue: number, press = 0): Mouth => ({ open, wide, round, teeth, tongue, press });
/** Each viseme's mouth (Oculus set). Closed at rest; her picture's smile is kept by `smile`. */
const SHAPES: Record<Viseme, Mouth> = {
  sil: M(0, 1, 0, 0, 0),
  PP: M(0, 0.94, 0.1, 0, 0, 1),
  FF: M(0.1, 1.0, 0, 1, 0, 0.35),
  TH: M(0.17, 1.0, 0, 0.8, 0.9),
  DD: M(0.24, 1.0, 0, 0.75, 0.35),
  kk: M(0.3, 0.98, 0, 0.6, 0.2),
  CH: M(0.2, 0.86, 0.6, 1, 0),
  SS: M(0.11, 1.05, 0, 1, 0),
  nn: M(0.18, 0.98, 0, 0.55, 0.5),
  RR: M(0.24, 0.9, 0.45, 0.5, 0.25),
  aa: M(0.82, 1.0, 0.05, 0.55, 0.3),
  E: M(0.5, 1.08, 0, 0.7, 0.15),
  I: M(0.32, 1.1, 0, 0.85, 0.1),
  O: M(0.58, 0.8, 0.85, 0.25, 0.1),
  U: M(0.3, 0.72, 1, 0.1, 0),
};

const RIG_URL = "/stage/avatar25d/rig.json";
const noise = (t: number, seed: number) => Math.sin(t * 0.91 + seed) * 0.6 + Math.sin(t * 2.13 + seed * 2.7) * 0.3 + Math.sin(t * 4.7 + seed * 5.1) * 0.1;
const follow = (cur: number, aim: number, dt: number, tau: number) => cur + (aim - cur) * Math.min(1, dt / tau);

const VERT = /* glsl */ `
uniform vec2 uSize;        // the picture's size in pixels (720, 720)
uniform vec2 uPivot;       // the head's pivot (top of the neck), pixels
uniform vec2 uFace;        // the face's centre, pixels
uniform float uFaceR;      // the face's radius, pixels
uniform vec3 uTurn;        // yaw, pitch (pixels the face centre moves), roll (radians)
uniform vec2 uShift;       // a shift of the whole layer (breathing), pixels
uniform float uBreath;     // body only: how far the shoulders rise, pixels
uniform float uIsHead;
varying vec2 vPx;          // the picture's pixel this vertex shows (before the warp)
varying vec2 vUv;
void main() {
  vUv = uv;
  vec2 p = position.xy;           // pixels, y down
  vPx = p;
  if (uIsHead > 0.5) {
    // A turn: the middle of the face moves more than its outline (a surface on a ball).
    float d = length((p - uFace) / uFaceR);
    float k = clamp(1.0 - d * d, 0.0, 1.0);
    p += uTurn.xy * k;
    // A tilt about the neck.
    vec2 q = p - uPivot;
    float c = cos(uTurn.z), s = sin(uTurn.z);
    p = uPivot + vec2(c * q.x - s * q.y, s * q.x + c * q.y);
  } else {
    // Breathing: the shoulders and chest rise a little, the bottom of the picture stays.
    float rise = smoothstep(uSize.y, 330.0, p.y);
    p.y -= uBreath * rise;
  }
  p += uShift;
  gl_Position = projectionMatrix * modelViewMatrix * vec4(p.x, -p.y, 0.0, 1.0);
}`;

const FRAG = /* glsl */ `
precision highp float;
uniform sampler2D uMap;
uniform vec4 uBox;          // the layer's box in the picture: x0, y0, x1, y1 (pixels)
uniform float uIsHead;
// Eyes: columns x0..x1, the eye's top and bottom per column (24 samples), and how closed the lid is.
uniform vec2 uEyeX[2];
uniform float uEyeTop[48];
uniform float uEyeBot[48];
uniform float uBlink[2];
// Mouth: centre and half width (pixels), shape, smile (corners up), and colours.
uniform vec2 uMouthC;
uniform float uMouthHW;
uniform vec3 uShapeA;       // open, wide, round
uniform vec3 uShapeB;       // teeth, tongue, press
uniform float uSmile;
uniform vec3 uLipLo;
uniform vec3 uLipUp;
uniform vec3 uLine;
varying vec2 vPx;
varying vec2 vUv;

vec4 tex(vec2 px) {
  vec2 uv = (px - uBox.xy) / (uBox.zw - uBox.xy);
  return texture2D(uMap, vec2(uv.x, 1.0 - uv.y));
}
float curveAt(int e, float u, bool top) {
  float f = clamp(u, 0.0, 1.0) * 23.0;
  int i = int(floor(f));
  int j = min(i + 1, 23);
  float a = top ? uEyeTop[e * 24 + i] : uEyeBot[e * 24 + i];
  float b = top ? uEyeTop[e * 24 + j] : uEyeBot[e * 24 + j];
  return mix(a, b, fract(f));
}
// Smooth coverage of "v above edge" with about one screen pixel of softness.
float cover(float v, float aa) { return smoothstep(-aa, aa, v); }

void main() {
  vec4 col = tex(vPx);
  if (uIsHead > 0.5) {
    float aa = max(fwidth(vPx.y), 0.6);
    // ── blinks ──
    for (int e = 0; e < 2; e++) {
      float b = uBlink[e];
      vec2 ex = uEyeX[e];
      if (b > 0.01 && vPx.x > ex.x - 1.0 && vPx.x < ex.y + 1.0) {
        float u = (vPx.x - ex.x) / (ex.y - ex.x);
        float top = curveAt(e, u, true);
        float bot = curveAt(e, u, false);
        float lash = 2.6;
        float edge = mix(top + lash, bot - 0.6, b);
        // The lid: skin taken from just above the eye, a little darker toward its edge.
        float inLid = cover(vPx.y - (top - 1.2), aa) * cover(edge - vPx.y, aa);
        float sideFade = smoothstep(0.0, 0.06, u) * smoothstep(1.0, 0.94, u);
        vec3 skin = tex(vec2(vPx.x, top - 5.0)).rgb * mix(1.0, 0.9, clamp((vPx.y - top) / max(edge - top, 1.0), 0.0, 1.0));
        // The lashes ride on the lid's edge.
        float inLash = cover(vPx.y - (edge - lash), aa) * cover(edge + 0.4 - vPx.y, aa);
        vec3 lid = mix(skin, vec3(0.16, 0.11, 0.1), inLash);
        col.rgb = mix(col.rgb, lid, clamp(inLid + inLash, 0.0, 1.0) * mix(0.0, 1.0, sideFade + (1.0 - sideFade) * step(0.5, b)));
      }
    }
    // ── mouth ── (y up inside the mouth's frame, units of its half width)
    vec2 m = (vPx - uMouthC) / uMouthHW;
    m.y = -m.y;
    if (abs(m.x) < 1.4 && abs(m.y) < 1.0) {
      float open = uShapeA.x, wide = uShapeA.y, rnd = uShapeA.z;
      float teeth = uShapeB.x, tongue = uShapeB.y, press = uShapeB.z;
      float X = m.x / wide;
      float ax = abs(X);
      float ex = sqrt(max(0.0, 1.0 - X * X));
      float px = 1.0 / uMouthHW;          // one picture pixel, in mouth units
      float a2 = max(fwidth(m.y), px * 0.7);
      // The line between the lips: her smile (corners up), less when the mouth rounds.
      float c = uSmile * (1.0 - rnd * 0.7) * X * X - 0.01;
      // The opening: rounder when the lips round (pucker), the jaw drops more than the upper lip lifts.
      float h = open * 0.46 * pow(ex, mix(0.75, 0.35, rnd));
      float top = c + h * 0.38;
      float bot = c - h * 0.62;
      // Lip thickness: a thin upper lip with a small dip in the middle (cupid's bow), a fuller lower lip.
      float lu = (0.1 + 0.05 * rnd + 0.03 * press) * pow(ex, 0.55) * (1.0 - 0.22 * exp(-X * X * 45.0));
      float ll = (0.16 + 0.06 * rnd + 0.03 * press - 0.05 * open) * pow(ex, 0.5);
      float ut = top + lu;
      float lb = bot - ll;
      float inside = 1.0 - smoothstep(0.97, 1.04, ax);
      float inUpper = cover(m.y - top, a2) * cover(ut - m.y, a2);
      float inLower = cover(m.y - lb, a2) * cover(bot - m.y, a2);
      float inGap = cover(m.y - bot, a2) * cover(top - m.y, a2) * step(0.004, h);
      vec3 upper = mix(uLipUp * 0.92, uLipUp, smoothstep(top, ut, m.y));
      // The lower lip: a soft highlight on its upper middle.
      float hl = exp(-pow((m.y - (bot - ll * 0.35)) / max(ll * 0.35, 0.01), 2.0)) * exp(-X * X * 3.0);
      vec3 lower = mix(uLipLo * 0.88, uLipLo * 1.08, hl * 0.6 + 0.4 * smoothstep(lb, bot, m.y));
      // The opening: a dark mouth, upper teeth under the upper lip, the tongue at the bottom.
      float tH = teeth * min(h, 0.11) * pow(ex, 0.6);
      float gy = (m.y - bot) / max(top - bot, 0.001);
      vec3 cav = mix(vec3(0.24, 0.05, 0.07), vec3(0.42, 0.1, 0.11), gy);
      vec3 inner = cav;
      float inTeeth = cover(m.y - (top - tH), a2);
      inner = mix(inner, vec3(0.96, 0.94, 0.92) * mix(0.86, 1.0, smoothstep(top - tH, top - tH * 0.3, m.y)), inTeeth * step(0.003, tH));
      float tgH = tongue * h * 0.55 * pow(ex, 1.2);
      float inTongue = cover(bot + tgH - m.y, a2) * (1.0 - inTeeth);
      inner = mix(inner, vec3(0.78, 0.36, 0.36), inTongue * step(0.003, tgH));
      vec3 mouth = col.rgb;
      // Closed lips meet in a soft dark line.
      float line = exp(-pow((m.y - c) / (0.022 + 0.01 * (1.0 - press)), 2.0)) * (1.0 - smoothstep(0.0, 0.05, h)) * smoothstep(1.02, 0.6, ax);
      // A soft shadow under the lower lip, on the skin.
      float under = exp(-pow((m.y - (lb - 0.06)) / 0.06, 2.0)) * smoothstep(1.0, 0.3, ax) * 0.18;
      mouth = mix(mouth, mouth * 0.82, under * inside);
      float lipA = clamp(inUpper + inLower, 0.0, 1.0) * inside;
      mouth = mix(mouth, upper, inUpper * inside);
      mouth = mix(mouth, lower, inLower * inside);
      mouth = mix(mouth, inner, inGap * inside);
      mouth = mix(mouth, uLine, line * 0.85 * lipA);
      // The corners: a little shade where the lips meet the cheek.
      float corner = exp(-pow((ax - 1.0) / 0.06, 2.0)) * exp(-pow((m.y - c) / 0.07, 2.0)) * (0.35 + 0.4 * uSmile);
      mouth = mix(mouth, uLine * 0.9, corner * 0.5);
      col.rgb = mouth;
    }
  }
  gl_FragColor = vec4(col.rgb * col.a, col.a);
}`;

/** A loaded picture's size, for the checks. */
const dims = (t: THREE.Texture) => {
  const i = t.image as { width?: number; height?: number } | undefined;
  return `${i?.width ?? 0}x${i?.height ?? 0}`;
};

function loadTexture(url: string): Promise<THREE.Texture> {
  return new Promise((ok, fail) => {
    new THREE.TextureLoader().load(
      url,
      (t) => {
        t.colorSpace = THREE.NoColorSpace;
        t.generateMipmaps = true;
        t.minFilter = THREE.LinearMipmapLinearFilter;
        t.magFilter = THREE.LinearFilter;
        t.premultiplyAlpha = false;
        ok(t);
      },
      undefined,
      () => fail(new Error(`texture ${url}`)),
    );
  });
}

export async function createAvatarScene25(canvas: HTMLCanvasElement, opts: { reducedMotion?: boolean; onSlow?: (fps: number) => void; background?: string | null } = {}): Promise<AvatarScene> {
  const res = await fetch(RIG_URL);
  if (!res.ok) throw new Error(`rig ${res.status}`);
  const rig = (await res.json()) as Rig25;
  const [headTex, bodyTex] = await Promise.all([loadTexture("/stage/avatar25d/head.webp"), loadTexture("/stage/avatar25d/body.webp")]);

  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true, premultipliedAlpha: true, powerPreference: "low-power" });
  if (opts.background) renderer.setClearColor(opts.background, 1);
  else renderer.setClearColor(0x000000, 0);
  let pixelRatio = Math.min(window.devicePixelRatio || 1, 2);
  renderer.setPixelRatio(pixelRatio);
  const { gpu, software } = gpuInfo(renderer.getContext());

  const [W, H] = rig.size;
  const scene = new THREE.Scene();
  // Picture pixels: x right, y down (the vertex shader flips y); the slot is square, like her clips.
  const camera = new THREE.OrthographicCamera(0, W, 0, -H, -10, 10);

  const [hx0, hy0, hx1, hy1] = rig.headBox;
  const face = new THREE.Vector2(362, 232);
  const eyeX = [new THREE.Vector2(rig.eyes.right.x0, rig.eyes.right.x1), new THREE.Vector2(rig.eyes.left.x0, rig.eyes.left.x1)];
  const eyeTop = [...rig.eyes.right.top, ...rig.eyes.left.top];
  const eyeBot = [...rig.eyes.right.bottom, ...rig.eyes.left.bottom];
  const v3 = (c: number[]) => new THREE.Vector3(c[0], c[1], c[2]);

  const common = () => ({
    uSize: { value: new THREE.Vector2(W, H) },
    uPivot: { value: new THREE.Vector2(rig.pivot[0], rig.pivot[1]) },
    uFace: { value: face },
    uFaceR: { value: 150 },
    uTurn: { value: new THREE.Vector3() },
    uShift: { value: new THREE.Vector2() },
    uBreath: { value: 0 },
  });
  const bodyU = { ...common(), uIsHead: { value: 0 }, uMap: { value: bodyTex }, uBox: { value: new THREE.Vector4(0, 0, W, H) } };
  const headU = {
    ...common(),
    uIsHead: { value: 1 },
    uMap: { value: headTex },
    uBox: { value: new THREE.Vector4(hx0, hy0, hx1, hy1) },
    uEyeX: { value: eyeX },
    uEyeTop: { value: eyeTop },
    uEyeBot: { value: eyeBot },
    uBlink: { value: [0, 0] },
    uMouthC: { value: new THREE.Vector2(rig.mouth.center[0], rig.mouth.center[1]) },
    uMouthHW: { value: rig.mouth.halfWidth },
    uShapeA: { value: new THREE.Vector3(0, 1, 0) },
    uShapeB: { value: new THREE.Vector3(0, 0, 0) },
    uSmile: { value: 0.3 },
    uLipLo: { value: v3(rig.colors.lipLower) },
    uLipUp: { value: v3(rig.colors.lipUpper) },
    uLine: { value: v3(rig.colors.line) },
  };
  const material = (u: Record<string, THREE.IUniform>) =>
    new THREE.ShaderMaterial({ uniforms: u, vertexShader: VERT, fragmentShader: FRAG, transparent: true, depthTest: false, depthWrite: false, premultipliedAlpha: true, blending: THREE.CustomBlending, blendSrc: THREE.OneFactor, blendDst: THREE.OneMinusSrcAlphaFactor });
  /** A plane over a box of the picture, in picture pixels, with enough rows and columns to bend smoothly. */
  const plane = (x0: number, y0: number, x1: number, y1: number, nx: number, ny: number) => {
    const g = new THREE.PlaneGeometry(x1 - x0, y1 - y0, nx, ny);
    const p = g.attributes.position as THREE.BufferAttribute;
    for (let i = 0; i < p.count; i++) p.setXY(i, p.getX(i) + (x0 + x1) / 2, -(p.getY(i)) + (y0 + y1) / 2);
    return g;
  };
  const body = new THREE.Mesh(plane(0, 0, W, H, 1, 24), material(bodyU));
  const head = new THREE.Mesh(plane(hx0, hy0, hx1, hy1, 40, 46), material(headU));
  body.frustumCulled = head.frustumCulled = false;
  body.renderOrder = 0;
  head.renderOrder = 1;
  scene.add(body, head);
  const triangles = 2 * (1 * 24) + 2 * (40 * 46);

  const resize = () => {
    const w = canvas.clientWidth || 1;
    const h = canvas.clientHeight || 1;
    renderer.setSize(w, h, false);
    // Square like her clips; a non-square slot shows the middle (as `object-fit: cover`).
    const a = w / h;
    if (a >= 1) {
      camera.left = 0;
      camera.right = W;
      camera.top = -(H - H / a) / 2;
      camera.bottom = camera.top - H / a;
    } else {
      camera.left = (W - W * a) / 2;
      camera.right = camera.left + W * a;
      camera.top = 0;
      camera.bottom = -H;
    }
    camera.updateProjectionMatrix();
  };
  resize();
  const ro = typeof ResizeObserver === "function" ? new ResizeObserver(resize) : null;
  ro?.observe(canvas);

  let state: AvatarState = "idle";
  let emotion: Emotion = "neutral";
  let line: AvatarLine | null = null;
  let segs: Segment[] = [];
  let segsFor = "";
  let listenLevel: (() => number) | null = null;
  let doing: { g: Gesture; t0: number; len: number } | null = null;
  const weights = new Map<Viseme, number>();
  let shown = { v: "sil", w: 1 };
  const shape: Mouth = { ...SHAPES.sil };
  let smile = 0.32;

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

  let nextBlink = performance.now() + 1500;
  let blinkStart = -1;
  let doubleBlink = false;
  let frames = 0;
  let fps = 0;
  const fpsWindow: number[] = [];
  let lowSince = -1;
  let raf = 0;
  let last = performance.now();
  let disposed = false;
  const t0 = performance.now();
  let clock = 0;
  const s = { yaw: 0, pitch: 0, roll: 0, nod: 0 };

  const tick = (now: number) => {
    if (disposed) return;
    raf = requestAnimationFrame(tick);
    if (document.hidden) return;
    const dt = Math.min(0.1, (now - last) / 1000);
    last = now;
    clock += dt;
    frames++;
    fpsWindow.push(now);
    while (fpsWindow.length > 0 && now - fpsWindow[0]! > 1000) fpsWindow.shift();
    fps = fpsWindow.length;
    const t = (now - t0) / 1000;
    const calm = opts.reducedMotion ? 0.25 : 1;

    // ── mouth: the line's visemes on the voice's clock ──
    const want: Partial<Record<Viseme, number>> = {};
    let talking = 0;
    if (line && state === "speaking") {
      const a = line.audio;
      plan(line);
      if (!a.paused && !a.ended && segs.length > 0) {
        Object.assign(want, weightsAt(segs, a.currentTime));
        const lv = voiceLevel();
        const amp = lv > 0 ? Math.min(1.2, 0.7 + lv * 1.3) : 1;
        for (const k of Object.keys(want) as Viseme[]) if (k !== "sil") want[k] = Math.min(1, want[k]! * amp);
        talking = 1 - (want.sil ?? 0);
      }
    }
    let best = { v: "sil", w: 0 };
    const mix: Mouth = { open: 0, wide: 0, round: 0, teeth: 0, tongue: 0, press: 0 };
    let total = 0;
    for (const v of VISEMES) {
      if (v === "sil") continue;
      const cur = weights.get(v) ?? 0;
      const next = cur + ((want[v] ?? 0) - cur) * Math.min(1, dt / 0.035);
      const w = next < 0.002 ? 0 : next;
      weights.set(v, w);
      if (w > best.w) best = { v, w };
      if (w > 0) {
        total += w;
        const sh = SHAPES[v];
        for (const k of Object.keys(mix) as (keyof Mouth)[]) mix[k] += sh[k] * w;
      }
    }
    shown = best.w > 0.05 ? best : { v: "sil", w: 1 };
    const rest = Math.max(0, 1 - total);
    for (const k of Object.keys(mix) as (keyof Mouth)[]) shape[k] = (mix[k] + SHAPES.sil[k] * rest) / Math.max(1, total);
    // Emotions shape the resting mouth: a wider smile when happy, corners down when sad.
    const smileAim = (emotion === "happy" ? 0.55 : emotion === "sad" ? -0.25 : emotion === "concerned" ? 0.05 : emotion === "surprised" ? 0.1 : 0.32) * (1 - 0.35 * talking);
    smile = follow(smile, smileAim, dt, 0.25);
    const surprise = emotion === "surprised" ? 0.28 : 0;
    headU.uShapeA.value.set(Math.max(shape.open, surprise), shape.wide, Math.max(shape.round, surprise * 0.8));
    headU.uShapeB.value.set(shape.teeth, shape.tongue, shape.press);
    headU.uSmile.value = smile;

    // ── blinks: every 2.5–6 s, sometimes twice ──
    if (blinkStart < 0 && now >= nextBlink && !opts.reducedMotion) {
      blinkStart = now;
      doubleBlink = Math.random() < 0.2;
    }
    let blink = 0;
    if (blinkStart >= 0) {
      const k = (now - blinkStart) / 150;
      blink = k < 0.45 ? k / 0.45 : Math.max(0, 1 - (k - 0.45) / 0.55);
      if (k >= 1) {
        if (doubleBlink) {
          doubleBlink = false;
          blinkStart = now + 70;
        } else {
          blinkStart = -1;
          nextBlink = now + 2500 + Math.random() * 3500;
        }
      }
    }
    const squint = emotion === "happy" ? 0.12 : 0;
    headU.uBlink.value[0] = headU.uBlink.value[1] = Math.min(1, Math.max(blink, squint));

    // ── head and breathing ──
    const lv = state === "listening" && listenLevel ? listenLevel() : 0;
    let yawAim = noise(t * 0.35, 1.3) * 3.2 * calm;
    let pitchAim = noise(t * 0.3, 4.1) * 1.6 * calm;
    let rollAim = noise(t * 0.28, 2.2) * 0.012 * calm;
    if (state === "listening") {
      rollAim += 0.045;
      pitchAim += 1.2 + lv * 2.5;
    }
    if (state === "thinking") {
      pitchAim -= 3.5;
      yawAim += 3;
    }
    if (state === "away") yawAim -= 9;
    if (state === "speaking") {
      pitchAim += talking * Math.sin(t * 9.0) * 1.1;
      yawAim += noise(t * 0.9, 7.7) * 2.2;
    }
    if (emotion === "sad") {
      pitchAim += 2.5;
      rollAim -= 0.02;
    }
    if (emotion === "surprised") pitchAim -= 1.5;
    // Gestures this figure makes: a nod and a head shake.
    let extraPitch = 0;
    let extraYaw = 0;
    if (doing) {
      const k = (clock - doing.t0) / doing.len;
      if (k >= 1) doing = null;
      else if (doing.g === "nod") extraPitch = Math.sin(k * Math.PI * 4) * Math.sin(k * Math.PI) * 6;
      else if (doing.g === "shake") extraYaw = Math.sin(k * Math.PI * 4) * Math.sin(k * Math.PI) * 9;
    }
    s.yaw = follow(s.yaw, yawAim, dt, 0.45);
    s.pitch = follow(s.pitch, pitchAim, dt, 0.3);
    s.roll = follow(s.roll, rollAim, dt, 0.6);
    const breath = (Math.sin((t / 4.6) * Math.PI * 2) * 0.5 + 0.5) * 2.2 * calm;
    headU.uTurn.value.set(s.yaw + extraYaw, s.pitch + extraPitch, s.roll);
    headU.uShift.value.set(0, -breath * 0.9);
    bodyU.uBreath.value = breath;

    renderer.render(scene, camera);

    if (frames > 90 && fps > 0 && fps < 26) {
      if (lowSince < 0) lowSince = now;
      if (now - lowSince > 2500) {
        if (pixelRatio > 0.75) {
          pixelRatio = Math.max(0.75, pixelRatio - 0.25);
          renderer.setPixelRatio(pixelRatio);
          resize();
        } else opts.onSlow?.(fps);
        lowSince = -1;
      }
    } else lowSince = -1;
  };
  raf = requestAnimationFrame(tick);

  return {
    setState: (x) => {
      state = x;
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
    setEmotion: (e) => {
      emotion = e;
    },
    setFraming: () => undefined,
    gesture: (g) => {
      const len = g === "nod" ? 1.1 : g === "shake" ? 1.3 : 0;
      if (len > 0) doing = { g, t0: clock, len };
      return len;
    },
    stats: (): AvatarStats => ({
      fps,
      frames,
      triangles,
      drawCalls: renderer.info.render.calls,
      gpu,
      software,
      state,
      viseme: shown.v,
      weight: Math.round(shown.w * 100) / 100,
      pixelRatio,
      asset: "2.5d",
      assetError: "",
      textures: `head:${dims(headTex)} body:${dims(bodyTex)}`,
      emotion,
      gesture: doing?.g ?? "",
      clips: [],
    }),
    dispose: () => {
      disposed = true;
      cancelAnimationFrame(raf);
      ro?.disconnect();
      headTex.dispose();
      bodyTex.dispose();
      body.geometry.dispose();
      head.geometry.dispose();
      (body.material as THREE.Material).dispose();
      (head.material as THREE.Material).dispose();
      renderer.dispose();
    },
  };
}
