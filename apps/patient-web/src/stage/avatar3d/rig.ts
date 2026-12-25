/**
 * 3D Viva demo: what the renderer needs of a figure. The stand-in (standin.ts) and a rigged GLB both give it:
 * named weights (`viseme_*` for the 15 Oculus visemes, `jawOpen`, `mouthSmile`, `eyeBlinkLeft/Right`, any ARKit
 * name the asset has), the head to turn, the eyes to move.
 */
import * as THREE from "three";

export interface Rig {
  root: THREE.Object3D;
  /** The head (turned for idle motion, listening tilt, nods). */
  head: THREE.Object3D;
  /** Turns the head by these angles (radians, about the figure's own x, y, z) from its rest pose. */
  turnHead(x: number, y: number, z: number): void;
  /** The eyeballs (turned for glances), when the asset has them as their own objects. */
  eyes: THREE.Object3D[];
  /** The weights this figure answers to. */
  names: string[];
  triangles: number;
  set(name: string, w: number): void;
  dispose(): void;
}

/**
 * A rigged GLB (meshopt geometry, KTX2 textures): morph targets by name on every mesh that has them, the head
 * and eyes by node name (`Head`, `EyeLeft`, `EyeRight`, the usual names of rigged half-body avatars). The KTX2
 * transcoder is served with the app (`/stage/avatar3d/basis/`), never from the internet: the booth is offline.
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
    const g = m.geometry;
    triangles += (g.index ? g.index.count : g.getAttribute("position").count) / 3;
    if (m.morphTargetDictionary) {
      morphed.push(m);
      for (const n of Object.keys(m.morphTargetDictionary)) names.add(n);
    }
  });
  const head = root.getObjectByName("Head") ?? root;
  // A skinned head is a bone with a rest rotation of its own: the turn is applied in the figure's frame, on top of it.
  root.updateMatrixWorld(true);
  const rest = head.quaternion.clone();
  const parentRest = new THREE.Quaternion();
  head.parent?.getWorldQuaternion(parentRest);
  const rootInv = new THREE.Quaternion();
  root.getWorldQuaternion(rootInv).invert();
  parentRest.premultiply(rootInv);
  const parentInv = parentRest.clone().invert();
  const turn = new THREE.Quaternion();
  const euler = new THREE.Euler();
  const eyes = ["EyeLeft", "EyeRight"].map((n) => root.getObjectByName(n)).filter((o): o is THREE.Object3D => !!o);
  return {
    root,
    head,
    turnHead: (x, y, z) => {
      turn.setFromEuler(euler.set(x, y, z));
      head.quaternion.copy(parentInv).multiply(turn).multiply(parentRest).multiply(rest);
    },
    eyes,
    names: [...names],
    triangles: Math.round(triangles),
    set: (name, w) => {
      for (const m of morphed) {
        const i = m.morphTargetDictionary![name];
        if (i !== undefined) m.morphTargetInfluences![i] = w;
      }
    },
    dispose: () =>
      root.traverse((o) => {
        const m = o as THREE.Mesh;
        m.geometry?.dispose();
        const mats = Array.isArray(m.material) ? m.material : m.material ? [m.material] : [];
        for (const mat of mats) mat.dispose();
      }),
  };
}
