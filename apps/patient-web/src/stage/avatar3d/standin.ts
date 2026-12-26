/**
 * 3D Viva demo: a stand-in figure built in code (no asset file, nothing generated or bought), in her design's
 * colours: dark hair in a low bun, brown eyes, navy blazer, white shirt, coral neckerchief. It carries the same
 * morph targets a rigged Viva GLB will (the 15 `viseme_*`, `jawOpen`, `mouthSmile`), so the renderer and the
 * lip sync do not change when the real asset replaces it.
 *
 * The head is one watertight mesh whose grid is dense around the mouth (about 0.6 mm between rows at the lips)
 * and coarse elsewhere; the lips part along a seam, and behind them are a mouth cavity, teeth and a tongue.
 * The body is a few low-poly pieces.
 */
import * as THREE from "three";
import { VISEMES, type Viseme } from "./visemes";
import type { Rig } from "./rig";

const SKIN = new THREE.Color("#f6d3c2");
const BLUSH = new THREE.Color("#f2a99a");
const LIP = new THREE.Color("#d9787a");
const LIP_IN = new THREE.Color("#a4474f");
const HAIR = "#1d1a1f";
const NAVY = "#1f2a44";
const SHIRT = "#f4f1ec";
const CORAL = "#ee7b62";
const IRIS = new THREE.Color("#5b3420");

/** Head radii (metres), and where the mouth is on it. */
const RX = 0.104;
const RY = 0.122;
const RZ = 0.106;
const NT = 112;
const NP = 144;
/** Lid turn (radians about the eye's x axis): open shows the eye below about 29°, shut covers it. */
const LID_OPEN = -0.5;
const LID_SHUT = 1.5;

/** The mouth's shape parameters per viseme: open, wide (−1 round … 1 wide), press, lower lip tucked (f), tongue up, smile. */
type Shape = { o: number; w: number; p: number; f: number; t: number; s: number };
const Z: Shape = { o: 0, w: 0, p: 0, f: 0, t: 0, s: 0 };
const SHAPES: Record<Viseme, Shape> = {
  sil: Z,
  PP: { ...Z, p: 1 },
  FF: { ...Z, o: 0.12, f: 1, w: 0.1 },
  TH: { ...Z, o: 0.24, t: 1, w: 0.1 },
  DD: { ...Z, o: 0.26, t: 0.8, w: 0.15 },
  kk: { ...Z, o: 0.32, w: 0.1 },
  CH: { ...Z, o: 0.22, w: -0.55 },
  SS: { ...Z, o: 0.1, w: 0.5 },
  nn: { ...Z, o: 0.18, t: 0.7 },
  RR: { ...Z, o: 0.24, w: -0.3, t: 0.45 },
  aa: { ...Z, o: 1, w: 0.1 },
  E: { ...Z, o: 0.5, w: 0.55 },
  I: { ...Z, o: 0.28, w: 0.75 },
  O: { ...Z, o: 0.62, w: -0.75 },
  U: { ...Z, o: 0.3, w: -1 },
};
const EXTRA: Record<string, Shape> = { jawOpen: { ...Z, o: 1 }, mouthSmile: { ...Z, s: 1 } };

const smooth = (a: number, b: number, x: number) => {
  const t = Math.min(1, Math.max(0, (x - a) / (b - a)));
  return t * t * (3 - 2 * t);
};

/** Grid warp: dense around `c` (in 0..1), never less than a quarter of the plain spacing. */
function warp(t: number, c: number): number {
  const side = t < c ? c : 1 - c;
  const s = (t - c) / side;
  const a = Math.abs(s);
  return c + side * Math.sign(s) * (0.25 * a + 0.75 * a ** 1.8);
}

/** Mouth parameters. */
const IM = Math.round(0.69 * NT);
const THETA_M = (Math.PI * IM) / NT;
const W0 = 0.025;

/** A point on the head for polar angle `th` (from the top) and azimuth `ph` (0 = facing the viewer). */
function surface(th: number, ph: number): THREE.Vector3 {
  const st = Math.sin(th);
  let x = st * Math.sin(ph);
  const y = Math.cos(th);
  let z = st * Math.cos(ph);
  // Narrower jaw and chin, a slightly flatter face, rounder cheeks.
  const jaw = smooth(-0.15, -0.95, y);
  x *= 1 - 0.32 * jaw;
  z *= 1 - 0.12 * jaw + 0.05 * smooth(0.2, 0.9, z) * (1 - jaw);
  const p = new THREE.Vector3(x * RX, y * RY, z * RZ);
  // The nose: a small soft bump above the mouth.
  const nu = st * ph;
  const nv = th - (THETA_M - 0.28);
  p.z += 0.011 * Math.exp(-(nu * nu) / 0.0035 - (nv * nv) / 0.006) * Math.max(0, Math.cos(ph));
  // The chin, a little forward.
  const cv = th - (THETA_M + 0.36);
  p.z += 0.006 * Math.exp(-(nu * nu) / 0.03 - (cv * cv) / 0.02) * Math.max(0, Math.cos(ph));
  return p;
}

/** Local mouth coordinates (metres) of grid angles: u across, v up from the lip seam. */
const mouthUV = (th: number, ph: number) => ({ u: RX * Math.sin(th) * ph, v: -RY * (th - THETA_M) });

/**
 * How a point of the face moves for a mouth shape. `lower`: it belongs to the jaw side of the seam. Returns the
 * displacement in head space.
 */
function displace(u: number, v: number, lower: boolean, s: Shape, out: THREE.Vector3): THREE.Vector3 {
  out.set(0, 0, 0);
  const wm = W0 * (1 + 0.28 * s.w + 0.12 * s.s);
  const sx = Math.sqrt(Math.max(0, 1 - (u / wm) ** 2));
  const near = Math.exp(-(v * v) / (0.011 * 0.011));
  const across = smooth(wm * 1.9, wm * 0.4, Math.abs(u));
  const lipBand = near * across;
  if (lower) {
    // The jaw: near the seam it opens in the mouth's ellipse, further down the whole chin drops.
    const jawX = smooth(0.078, 0.03, Math.abs(u));
    const g = THREE.MathUtils.lerp(sx, jawX, smooth(0.004, 0.022, -v)) * smooth(-0.15, -0.1, v);
    const drop = 0.024 * s.o * g;
    out.y -= drop;
    out.z -= 0.35 * drop;
    // FF: the lower lip tucks up and back under the upper teeth.
    out.y += 0.0035 * s.f * lipBand;
    out.z -= 0.006 * s.f * lipBand;
  } else {
    const up = (0.0045 * s.o + 0.0025 * s.f) * sx * Math.exp(-Math.max(0, v) / 0.012);
    out.y += up;
  }
  // Wide or round: the lips stretch or gather (and push forward when round).
  out.x += u * 0.3 * s.w * lipBand;
  if (s.w < 0) out.z += 0.009 * -s.w * lipBand * sx;
  // Pressed lips (P, B, M): rolled in a little.
  out.z -= 0.0025 * s.p * lipBand;
  out.y += (lower ? 0.0012 : -0.0012) * s.p * lipBand;
  // Smile: corners up and out.
  const corner = Math.exp(-((Math.abs(u) - wm) ** 2) / 0.0002 - (v * v) / 0.0003);
  out.y += 0.005 * s.s * corner;
  out.x += 0.004 * s.s * corner * Math.sign(u);
  return out;
}

interface Built {
  geo: THREE.BufferGeometry;
  tris: number;
}

/** The head: a warped spherical grid, the lip seam split, lips and blush in vertex colours, morph targets. */
function head(): Built {
  const pos: number[] = [];
  const col: number[] = [];
  const angles: [number, number][] = [];
  const idx: number[] = [];
  const at = (i: number, j: number) => i * (NP + 1) + j;
  for (let i = 0; i <= NT; i++) {
    const th = Math.PI * warp(i / NT, IM / NT);
    for (let j = 0; j <= NP; j++) {
      const ph = Math.PI * 2 * (warp(j / NP, 0.5) - 0.5);
      angles.push([th, ph]);
    }
  }
  // The lip seam: the mouth's row is doubled where the lips can part; triangles below it use the copies.
  const dup = new Map<number, number>();
  for (let j = 0; j <= NP; j++) {
    const [th, ph] = angles[at(IM, j)]!;
    if (Math.abs(mouthUV(th, ph).u) < W0 * 1.4 && Math.abs(ph) < 1) {
      dup.set(j, angles.length);
      angles.push([th, ph]);
    }
  }
  const lowerSet = new Set<number>([...dup.values()]);
  const tmp = new THREE.Vector3();
  angles.forEach(([th, ph]) => {
    const p = surface(th, ph);
    const { u, v } = mouthUV(th, ph);
    // Full lips: a little volume along the seam.
    const front = Math.max(0, Math.cos(ph));
    const lw = Math.sqrt(Math.max(0, 1 - (u / (W0 * 1.05)) ** 2));
    const thick = v >= 0 ? 0.0075 : 0.0095;
    const band = lw > 0 ? smooth(thick * lw ** 0.5, thick * lw ** 0.5 * 0.55, Math.abs(v)) : 0;
    tmp.set(p.x / RX ** 2, p.y / RY ** 2, p.z / RZ ** 2).normalize();
    p.addScaledVector(tmp, 0.0022 * band * front);
    pos.push(p.x, p.y, p.z);
    // Colours: skin, blush on the cheeks, lips darker towards the seam.
    const c = SKIN.clone();
    const cheek = Math.exp(-((Math.abs(u) - 0.05) ** 2) / 0.0004 - ((v - 0.03) ** 2) / 0.0004) * front;
    c.lerp(BLUSH, 0.45 * cheek);
    if (band > 0 && front > 0.5) c.lerp(LIP, band).lerp(LIP_IN, band * smooth(0.0035, 0, Math.abs(v)) * 0.8);
    col.push(c.r, c.g, c.b);
  });
  for (let i = 0; i < NT; i++) {
    for (let j = 0; j < NP; j++) {
      const top = i === IM;
      const a = top && dup.has(j) ? dup.get(j)! : at(i, j);
      const b = top && dup.has(j + 1) ? dup.get(j + 1)! : at(i, j + 1);
      const c = at(i + 1, j);
      const d = at(i + 1, j + 1);
      if (i !== 0) idx.push(a, c, b);
      if (i !== NT - 1) idx.push(b, c, d);
    }
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
  geo.setAttribute("color", new THREE.Float32BufferAttribute(col, 3));
  geo.setIndex(idx);
  geo.computeVertexNormals();
  const d = new THREE.Vector3();
  const targets = (shape: Shape, name: string) => {
    const arr = new Float32Array(angles.length * 3);
    angles.forEach(([th, ph], k) => {
      if (Math.cos(ph) < 0.2) return;
      const { u, v } = mouthUV(th, ph);
      if (Math.abs(u) > 0.09 || v > 0.04 || v < -0.16) return;
      displace(u, v, lowerSet.has(k) || v < -1e-6, shape, d);
      arr[k * 3] = d.x;
      arr[k * 3 + 1] = d.y;
      arr[k * 3 + 2] = d.z;
    });
    const attr = new THREE.BufferAttribute(arr, 3);
    attr.name = name;
    return attr;
  };
  geo.morphAttributes.position = [...VISEMES.map((v) => targets(SHAPES[v], `viseme_${v}`)), ...Object.entries(EXTRA).map(([n, s]) => targets(s, n))];
  geo.morphTargetsRelative = true;
  return { geo, tris: idx.length / 3 };
}

/** Mouth centre on the face (head space), and a mesh whose vertices follow the jaw (or not) per morph target. */
const MOUTH = surface(THETA_M, 0);

function mouthPart(geo: THREE.BufferGeometry, follows: (p: THREE.Vector3, s: Shape, out: THREE.Vector3) => void): Built {
  const p = geo.getAttribute("position") as THREE.BufferAttribute;
  const d = new THREE.Vector3();
  const v = new THREE.Vector3();
  const make = (shape: Shape, name: string) => {
    const arr = new Float32Array(p.count * 3);
    for (let k = 0; k < p.count; k++) {
      v.fromBufferAttribute(p, k);
      follows(v, shape, d);
      arr.set([d.x, d.y, d.z], k * 3);
    }
    const a = new THREE.BufferAttribute(arr, 3);
    a.name = name;
    return a;
  };
  geo.morphAttributes.position = [...VISEMES.map((n) => make(SHAPES[n], `viseme_${n}`)), ...Object.entries(EXTRA).map(([n, s]) => make(s, n))];
  geo.morphTargetsRelative = true;
  return { geo, tris: (geo.index ? geo.index.count : p.count) / 3 };
}

/** The jaw's drop for a shape (lower teeth, tongue, the floor of the mouth). */
const jaw = (s: Shape, out: THREE.Vector3, k = 1) => out.set(0, -0.024 * s.o * 0.92 * k, -0.35 * 0.024 * s.o * 0.92 * k);

/** An arc of teeth (a strip of a cylinder) behind the lips. */
function teeth(top: number, bottom: number): THREE.BufferGeometry {
  const g = new THREE.CylinderGeometry(0.03, 0.03, top - bottom, 24, 1, true, -0.95, 1.9);
  // The arc's front at the origin (the cylinder's axis is 3 cm behind it).
  g.translate(0, (top + bottom) / 2, -0.03);
  return g;
}

export interface StandIn extends Rig {
  head: THREE.Object3D;
}

export function buildStandIn(): StandIn {
  const root = new THREE.Group();
  const skinMat = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.62, metalness: 0 });
  const meshes: THREE.Mesh[] = [];
  let tris = 0;
  const add = (parent: THREE.Object3D, m: THREE.Mesh) => {
    parent.add(m);
    const g = m.geometry;
    tris += (g.index ? g.index.count : (g.getAttribute("position") as THREE.BufferAttribute).count) / 3;
    return m;
  };
  const headGroup = new THREE.Group();
  headGroup.position.set(0, 1.505, 0.005);
  headGroup.scale.setScalar(1.12);
  root.add(headGroup);
  const face = head();
  const faceMesh = add(headGroup, new THREE.Mesh(face.geo, skinMat));
  faceMesh.updateMorphTargets();
  meshes.push(faceMesh);

  // Inside the mouth: the cavity (seen from within), upper teeth fixed to the skull, lower teeth and tongue on the jaw.
  const mouth = new THREE.Group();
  mouth.position.copy(MOUTH).add(new THREE.Vector3(0, 0, -0.021));
  headGroup.add(mouth);
  const cavityGeo = new THREE.SphereGeometry(1, 28, 20);
  cavityGeo.scale(0.027, 0.021, 0.019);
  const cavity = mouthPart(cavityGeo, (p, s, out) => (p.y < 0 ? jaw(s, out, smooth(0, -0.02, p.y)) : out.set(0, 0.0045 * s.o * smooth(0, 0.02, p.y), 0)));
  const cavityMesh = add(mouth, new THREE.Mesh(cavity.geo, new THREE.MeshStandardMaterial({ color: "#5a1d24", roughness: 0.9, side: THREE.BackSide })));
  cavityMesh.updateMorphTargets();
  meshes.push(cavityMesh);
  const toothMat = new THREE.MeshStandardMaterial({ color: "#fbfaf6", roughness: 0.35 });
  const upper = new THREE.Mesh(teeth(0.0065, -0.0005), toothMat);
  upper.position.set(0, 0, 0.0145);
  add(mouth, upper);
  const lowerGeo = teeth(-0.0008, -0.0075);
  const lower = mouthPart(lowerGeo, (_p, s, out) => jaw(s, out));
  const lowerMesh = add(mouth, new THREE.Mesh(lower.geo, toothMat));
  lowerMesh.position.set(0, 0, 0.0135);
  lowerMesh.updateMorphTargets();
  meshes.push(lowerMesh);
  const tongueGeo = new THREE.SphereGeometry(1, 20, 14);
  tongueGeo.scale(0.018, 0.006, 0.017);
  tongueGeo.translate(0, -0.008, -0.002);
  const tongue = mouthPart(tongueGeo, (p, s, out) => {
    jaw(s, out);
    // Tip up behind the teeth (D, T, N, L, R) or between them (TH).
    const tip = smooth(-0.01, 0.016, p.z);
    out.y += (0.009 * s.t + 0.024 * s.o * 0.92 * 0.6 * s.t) * tip;
    out.z += 0.004 * s.t * tip;
  });
  const tongueMesh = add(mouth, new THREE.Mesh(tongue.geo, new THREE.MeshStandardMaterial({ color: "#c9606a", roughness: 0.55 })));
  tongueMesh.updateMorphTargets();
  meshes.push(tongueMesh);

  // Eyes: big and brown, with lids that close for a blink.
  const eyeGeo = new THREE.SphereGeometry(0.021, 32, 24);
  const ec: number[] = [];
  const ep = eyeGeo.getAttribute("position") as THREE.BufferAttribute;
  const v = new THREE.Vector3();
  for (let k = 0; k < ep.count; k++) {
    v.fromBufferAttribute(ep, k).normalize();
    const a = Math.acos(Math.min(1, v.z));
    const c = a < 0.27 ? new THREE.Color("#120b08") : a < 0.64 ? IRIS.clone().lerp(new THREE.Color("#2e180d"), (0.64 - a) / 0.37) : new THREE.Color("#fbf8f5");
    ec.push(c.r, c.g, c.b);
  }
  eyeGeo.setAttribute("color", new THREE.Float32BufferAttribute(ec, 3));
  const eyeMat = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.18 });
  const lidMat = new THREE.MeshStandardMaterial({ color: SKIN, roughness: 0.6 });
  const lashMat = new THREE.MeshStandardMaterial({ color: HAIR, roughness: 0.8 });
  const lids: THREE.Object3D[] = [];
  const eyes: THREE.Object3D[] = [];
  for (const side of [-1, 1]) {
    const eyeAt = surface(Math.PI / 2 + 0.08, side * 0.36);
    const holder = new THREE.Group();
    holder.position.copy(eyeAt).add(new THREE.Vector3(0, 0, -0.012));
    headGroup.add(holder);
    const eye = add(holder, new THREE.Mesh(eyeGeo, eyeMat));
    eyes.push(eye);
    // The lid: a shell over the top of the eye, turned down for a blink.
    const lidGeo = new THREE.SphereGeometry(0.0222, 24, 10, 0, Math.PI * 2, 0, Math.PI / 2);
    const lid = new THREE.Group();
    add(lid, new THREE.Mesh(lidGeo, lidMat));
    const lash = new THREE.TorusGeometry(0.0222, 0.0011, 4, 24, Math.PI);
    lash.rotateX(Math.PI / 2);
    add(lid, new THREE.Mesh(lash, lashMat));
    lid.rotation.x = LID_OPEN;
    holder.add(lid);
    lids.push(lid);
    // The brow: a dark arc.
    const brow = new THREE.TorusGeometry(0.026, 0.0016, 5, 20, 1.1);
    brow.rotateZ(Math.PI / 2 - 0.55);
    const b = add(holder, new THREE.Mesh(brow, lashMat));
    b.position.set(0, 0.006, 0.013);
    b.name = "brow";
  }

  // Ears.
  for (const side of [-1, 1]) {
    const ear = new THREE.SphereGeometry(1, 12, 10);
    ear.scale(0.009, 0.019, 0.013);
    const m = add(headGroup, new THREE.Mesh(ear, lidMat));
    m.position.set(side * RX * 0.98, -0.01, -0.005);
  }

  // Hair: a cap over the head, open over the face, a side parting fringe, and the low bun.
  const hairMat = new THREE.MeshStandardMaterial({ color: HAIR, roughness: 0.45, metalness: 0.05 });
  const capGeo = new THREE.SphereGeometry(1, 64, 40, 0, Math.PI * 2, 0, Math.PI * 0.62);
  const cp = capGeo.getAttribute("position") as THREE.BufferAttribute;
  for (let k = 0; k < cp.count; k++) {
    v.fromBufferAttribute(cp, k);
    // Over the forehead the hair line sweeps up from the temples (a parting on her right): points below it are
    // moved up onto it along the head, never out of it.
    const front = smooth(0.35, 0.95, v.z);
    const line = -0.37 + front * (0.85 + 0.06 * v.x);
    if (v.y < line) {
      const h = Math.hypot(v.x, v.z) || 1;
      const r0 = Math.sqrt(Math.max(0, 1 - line * line));
      v.set((v.x / h) * r0, line, (v.z / h) * r0);
    }
    const r = 1.06 + 0.04 * smooth(0.6, 1, v.y);
    const y = v.y;
    cp.setXYZ(k, v.x * RX * r, y * RY * 1.04, v.z * RZ * r - 0.004);
  }
  capGeo.computeVertexNormals();
  add(headGroup, new THREE.Mesh(capGeo, hairMat));
  const bun = new THREE.SphereGeometry(0.045, 24, 18);
  const bm = add(headGroup, new THREE.Mesh(bun, hairMat));
  bm.position.set(0.035, -0.055, -0.1);

  // Neck, torso (blazer), shirt, neckerchief.
  const neck = new THREE.CylinderGeometry(0.034, 0.04, 0.08, 20, 1, true);
  const nm = add(root, new THREE.Mesh(neck, lidMat));
  nm.position.set(0, 1.385, -0.012);
  const torsoProfile = [
    [0.0, 0.0], [0.17, 0.0], [0.185, 0.2], [0.19, 0.38], [0.175, 0.5], [0.12, 0.56], [0.06, 0.585], [0.0, 0.59],
  ].map(([x, y]) => new THREE.Vector2(x!, y!));
  const torso = new THREE.LatheGeometry(torsoProfile, 40);
  torso.scale(1.25, 1, 0.62);
  const tm = add(root, new THREE.Mesh(torso, new THREE.MeshStandardMaterial({ color: NAVY, roughness: 0.7 })));
  tm.position.set(0, 0.78, 0);
  const shirt = new THREE.ConeGeometry(0.07, 0.2, 3, 1);
  shirt.rotateZ(Math.PI);
  shirt.scale(1, 1, 0.3);
  const sm = add(root, new THREE.Mesh(shirt, new THREE.MeshStandardMaterial({ color: SHIRT, roughness: 0.8 })));
  sm.position.set(0, 1.27, 0.098);
  const coral = new THREE.MeshStandardMaterial({ color: CORAL, roughness: 0.65 });
  // Her coral neckerchief, tied in front below the chin (the shape of her design, simplified).
  const collar = new THREE.TorusGeometry(0.058, 0.013, 8, 32);
  collar.rotateX(Math.PI / 2 + 0.35);
  const cm = add(root, new THREE.Mesh(collar, coral));
  cm.position.set(0, 1.325, 0.02);
  for (const side of [-1, 1]) {
    const wing = new THREE.ConeGeometry(0.02, 0.055, 6);
    wing.scale(1, 1, 0.5);
    const wm = add(root, new THREE.Mesh(wing, coral));
    wm.position.set(side * 0.024, 1.268, 0.098);
    wm.rotation.z = side * 2.55;
  }
  const knot = add(root, new THREE.Mesh(new THREE.SphereGeometry(0.012, 10, 8), coral));
  knot.position.set(0, 1.292, 0.095);
  // Arms down at her sides (cropped by the frame).
  for (const side of [-1, 1]) {
    const arm = new THREE.CapsuleGeometry(0.045, 0.32, 6, 14);
    const am = add(root, new THREE.Mesh(arm, new THREE.MeshStandardMaterial({ color: NAVY, roughness: 0.7 })));
    am.position.set(side * 0.218, 1.03, -0.01);
    am.rotation.z = side * 0.06;
  }

  const set = (name: string, w: number) => {
    if (name === "eyeBlinkLeft" || name === "eyeBlinkRight") {
      const lid = lids[name === "eyeBlinkLeft" ? 1 : 0]!;
      lid.rotation.x = THREE.MathUtils.lerp(LID_OPEN, LID_SHUT, w);
      return;
    }
    for (const m of meshes) {
      const i = m.morphTargetDictionary?.[name];
      if (i !== undefined && m.morphTargetInfluences) m.morphTargetInfluences[i] = w;
    }
  };
  return {
    root,
    head: headGroup,
    turnHead: (x, y, z) => headGroup.rotation.set(x, y, z),
    eyes,
    names: [...VISEMES.map((n) => `viseme_${n}`), "jawOpen", "mouthSmile", "eyeBlinkLeft", "eyeBlinkRight"],
    triangles: Math.round(tris),
    // Framed as before the full-body figure: the camera aims a little below her eyes.
    height: 1.72,
    eyeY: 1.42,
    set,
    clips: [],
    action: () => null,
    update: () => undefined,
    aim: () => undefined,
    canPoint: false,
    parts: {},
    textures: "",
    dispose: () =>
      root.traverse((o) => {
        const m = o as THREE.Mesh;
        m.geometry?.dispose();
        const mat = m.material as THREE.Material | undefined;
        mat?.dispose?.();
      }),
  };
}
