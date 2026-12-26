/**
 * 3D Viva demo: what the renderer needs of a figure. The stand-in (standin.ts) and a rigged GLB both give it:
 * named weights (`viseme_*` for the 15 Oculus visemes, `jawOpen`, `mouthSmile`, `mouthFrown`, `browInnerUp`,
 * `browDown`, `browUp`, `eyeSquint`, `eyeBlinkLeft/Right`, any ARKit name the asset has), the head to turn, the
 * eyes to move, and, for the full-body figure, motion clips (Idle, Walk, Wave, Talk) and arms to point with.
 */
import * as THREE from "three";

export type Side = "left" | "right";

export interface Rig {
  root: THREE.Object3D;
  /** The head (turned for idle motion, listening tilt, nods). */
  head: THREE.Object3D;
  /** Turns the head by these angles (radians, about the figure's own x, y, z) on top of the clip's pose. */
  turnHead(x: number, y: number, z: number): void;
  /** The eyeballs (turned for glances), when the asset has them as their own objects. */
  eyes: THREE.Object3D[];
  /** The weights this figure answers to. */
  names: string[];
  triangles: number;
  /** The figure's height (metres) and where her eyes are, in her own frame: for framing the camera. */
  height: number;
  eyeY: number;
  set(name: string, w: number): void;
  /** The motion clips this figure has, by name. */
  clips: string[];
  /** The clip's action (null if the figure has no such clip). */
  action(name: string): THREE.AnimationAction | null;
  /** Advances the clips (call once a frame, before turnHead and aim). */
  update(dt: number): void;
  /**
   * Reaches one hand toward `target` (in the figure's frame, metres) by `w` (0..1), on top of the clip's pose: a
   * two-bone reach, elbow out and down; out of reach, the arm points straight at it.
   */
  aim(side: Side, target: THREE.Vector3, w: number): void;
  /** Whether the figure has arms to point with. */
  canPoint: boolean;
  /** Her colour textures that loaded (for the demo's checks: a figure drawn without them is white). */
  textures: string;
  /** Where her body parts are at rest, in her own frame (for pointing at them): head, chest, belly, hip, knee. */
  parts: Partial<Record<"head" | "chest" | "belly" | "hip" | "knee", THREE.Vector3>>;
  dispose(): void;
}

const ARM: Record<Side, [string, string, string]> = {
  // Her left arm is on +x (she faces +z).
  left: ["LeftArm", "LeftForeArm", "LeftHand"],
  right: ["RightArm", "RightForeArm", "RightHand"],
};

/**
 * A rigged GLB (meshopt geometry, KTX2 textures): morph targets by name on every mesh that has them, the head
 * and eyes by node name (`Head`, `EyeLeft`, `EyeRight`), the arms by the usual humanoid bone names, and the
 * file's animations as clips. The KTX2 transcoder is served with the app (`/stage/avatar3d/basis/`), never from
 * the internet: the booth is offline.
 */
export async function loadGlb(url: string, renderer: THREE.WebGLRenderer): Promise<Rig> {
  const [{ GLTFLoader }, { KTX2Loader }, { MeshoptDecoder }] = await Promise.all([
    import("three/examples/jsm/loaders/GLTFLoader.js"),
    import("three/examples/jsm/loaders/KTX2Loader.js"),
    import("three/examples/jsm/libs/meshopt_decoder.module.js"),
  ]);
  const ktx2 = new KTX2Loader().setTranscoderPath("/stage/avatar3d/basis/").detectSupport(renderer);
  const gltf = await new GLTFLoader().setKTX2Loader(ktx2).setMeshoptDecoder(MeshoptDecoder).loadAsync(url);
  ktx2.dispose();
  const root = gltf.scene;
  const morphed: THREE.Mesh[] = [];
  const names = new Set<string>();
  let triangles = 0;
  root.traverse((o) => {
    const m = o as THREE.Mesh;
    if (!m.isMesh) return;
    // A skinned figure's bounds move with the clips: never culled by its rest-pose box.
    m.frustumCulled = false;
    const g = m.geometry;
    triangles += (g.index ? g.index.count : g.getAttribute("position").count) / 3;
    if (m.morphTargetDictionary) {
      morphed.push(m);
      for (const n of Object.keys(m.morphTargetDictionary)) names.add(n);
    }
  });
  root.updateMatrixWorld(true);
  const box = new THREE.Box3().setFromObject(root);
  const head = root.getObjectByName("Head") ?? root;

  // Clips: the walk is played in place (the scene moves her), so the hips keep their first x/z.
  const mixer = new THREE.AnimationMixer(root);
  const actions = new Map<string, THREE.AnimationAction>();
  for (const clip of gltf.animations) {
    const name = clip.name.replace(/^.*\|/, "");
    if (/walk/i.test(name)) {
      for (const tr of clip.tracks) {
        if (!/Hips\.position$/.test(tr.name)) continue;
        const v = tr.values;
        for (let i = 3; i < v.length; i += 3) {
          v[i] = v[0]!;
          v[i + 2] = v[2]!;
        }
      }
    }
    actions.set(name, mixer.clipAction(clip));
  }

  // A skinned head is a bone with a rest rotation of its own: the turn is applied in the figure's frame, on top of
  // what the clip gives it this frame (or its rest pose, without clips).
  const rest = head.quaternion.clone();
  const base = rest.clone();
  const parentRest = new THREE.Quaternion();
  head.parent?.getWorldQuaternion(parentRest);
  const rootInv = new THREE.Quaternion();
  root.getWorldQuaternion(rootInv).invert();
  parentRest.premultiply(rootInv);
  const parentInv = parentRest.clone().invert();
  const turn = new THREE.Quaternion();
  const euler = new THREE.Euler();
  const eyes = ["EyeLeft", "EyeRight"].map((n) => root.getObjectByName(n)).filter((o): o is THREE.Object3D => !!o);
  const headPos = new THREE.Vector3();
  head.getWorldPosition(headPos);

  const bones = (side: Side) => ARM[side].map((n) => root.getObjectByName(n));
  const canPoint = (["left", "right"] as Side[]).every((s) => bones(s).every(Boolean));
  const a = new THREE.Vector3();
  const b = new THREE.Vector3();
  const want = new THREE.Vector3();
  const q = new THREE.Quaternion();
  const qw = new THREE.Quaternion();
  const qp = new THREE.Quaternion();
  const ident = new THREE.Quaternion();
  const aimAt = new THREE.Vector3();
  const pole = new THREE.Vector3();
  const elbow = new THREE.Vector3();
  const rootInvM = root.matrixWorld.clone().invert();
  const at = (n: string) => {
    const o = root.getObjectByName(n);
    return o ? o.getWorldPosition(new THREE.Vector3()) : null;
  };
  const lengths = Object.fromEntries(
    (["left", "right"] as Side[]).map((s) => {
      const [p0, p1, p2] = ARM[s].map(at);
      return [s, p0 && p1 && p2 ? [p0.distanceTo(p1), p1.distanceTo(p2)] : [0.28, 0.25]];
    }),
  ) as Record<Side, [number, number]>;
  const parts: Rig["parts"] = {};
  for (const [k, n] of [["head", "Head"], ["chest", "Spine02"], ["belly", "Spine"], ["hip", "RightUpLeg"], ["knee", "RightLeg"]] as const) {
    const p = at(n);
    if (p) parts[k] = p.applyMatrix4(rootInvM);
  }
  /** Turns `bone` (by w) so the line from it to `child` points along `dir` (world). */
  const swing = (bone: THREE.Object3D, child: THREE.Object3D, dir: THREE.Vector3, w: number) => {
    bone.getWorldPosition(a);
    child.getWorldPosition(b);
    q.setFromUnitVectors(b.sub(a).normalize(), dir);
    q.slerp(ident, 1 - w);
    bone.getWorldQuaternion(qw);
    qw.premultiply(q);
    bone.parent!.getWorldQuaternion(qp);
    bone.quaternion.copy(qp.invert().multiply(qw));
    bone.updateMatrixWorld(true);
  };

  return {
    root,
    head,
    turnHead: (x, y, z) => {
      turn.setFromEuler(euler.set(x, y, z));
      head.quaternion.copy(parentInv).multiply(turn).multiply(parentRest).multiply(base);
    },
    eyes,
    names: [...names],
    triangles: Math.round(triangles),
    height: box.max.y - box.min.y,
    // The eyes sit a little above the head bone, about a third of the way to the top of the head.
    eyeY: headPos.y + (box.max.y - headPos.y) * 0.38,
    set: (name, w) => {
      for (const m of morphed) {
        const i = m.morphTargetDictionary![name];
        if (i !== undefined) m.morphTargetInfluences![i] = w;
      }
    },
    clips: [...actions.keys()],
    action: (name) => actions.get(name) ?? null,
    update: (dt) => {
      if (actions.size > 0) {
        mixer.update(dt);
        base.copy(head.quaternion);
      }
    },
    aim: (side, target, w) => {
      if (!canPoint || w <= 0.001) return;
      const [arm, fore, hand] = bones(side) as THREE.Object3D[];
      const [l1, l2] = lengths[side];
      root.updateMatrixWorld(true);
      aimAt.copy(target).applyMatrix4(root.matrixWorld);
      arm!.getWorldPosition(a);
      // Where the elbow goes: on the circle the two lengths allow, toward her side and down.
      const d = Math.min(Math.max(aimAt.distanceTo(a), 1e-3), (l1 + l2) * 0.999);
      const along = (l1 * l1 - l2 * l2 + d * d) / (2 * d);
      const up = Math.sqrt(Math.max(0, l1 * l1 - along * along));
      want.copy(aimAt).sub(a).normalize();
      pole.set(side === "left" ? 1 : -1, -1, -0.4).transformDirection(root.matrixWorld);
      pole.addScaledVector(want, -pole.dot(want)).normalize();
      elbow.copy(a).addScaledVector(want, along).addScaledVector(pole, up);
      swing(arm!, fore!, want.copy(elbow).sub(a).normalize(), w);
      fore!.getWorldPosition(a);
      swing(fore!, hand!, want.copy(aimAt).sub(a).normalize(), w);
    },
    canPoint,
    parts,
    textures: (() => {
      const maps: string[] = [];
      root.traverse((o) => {
        const m = (o as THREE.Mesh).material as THREE.MeshStandardMaterial | undefined;
        const img = m?.map?.image as { width?: number; height?: number } | undefined;
        if (m?.map) maps.push(`${m.name}:${img?.width ?? 0}x${img?.height ?? 0}`);
      });
      return [...new Set(maps)].join(",");
    })(),
    dispose: () => {
      mixer.stopAllAction();
      root.traverse((o) => {
        const m = o as THREE.Mesh;
        m.geometry?.dispose();
        const mats = Array.isArray(m.material) ? m.material : m.material ? [m.material] : [];
        for (const mat of mats) mat.dispose();
      });
    },
  };
}
