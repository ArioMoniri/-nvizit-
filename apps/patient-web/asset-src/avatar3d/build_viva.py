"""
3D Viva demo: turns the generated, auto-rigged figure (viva-src.glb: full body, a humanoid skeleton and four motion
clips, made from the multi-view reference images) into the real-time figure the booth renders (viva.glb, before
meshopt/texture compression).

Run headless:  blender -b --factory-startup --python build_viva.py -- viva-src.glb out.glb [triangle budget]

What it does, in glTF coordinates (Y up, metres, the figure faces +Z, feet at y = 0, 1.62 tall):
  1. keeps the face (brows to chin) at full density and decimates the rest of the body to the triangle budget,
     keeping the skin weights;
  2. cuts the lip seam and rips it open between the corners, so the mouth can open;
  3. adds a mouth cavity, upper and lower teeth and a tongue behind the lips, skinned to the head;
  4. builds shape keys: the 15 Oculus visemes (viseme_*), jawOpen, mouthSmile, mouthFrown, browInnerUp, browDown,
     browUp, eyeSquint, eyeBlinkLeft/Right;
  5. keeps the skeleton and the clips (Idle, Walk, Wave, Talk) and exports GLB with morph targets and animations.
"""
import math
import sys

import bmesh
import bpy
import numpy as np
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
SRC = argv[0] if argv else "viva-src.glb"
OUT = argv[1] if len(argv) > 1 else "viva.glb"
TARGET_TRIS = int(argv[2]) if len(argv) > 2 else 56000

CLIPS = {"Idle": "Idle", "Walking_Woman": "Walk", "Wave_One_Hand": "Wave", "Talk_with_Hands_Open": "Talk"}

Z = dict(o=0, w=0, p=0, f=0, t=0, s=0, fr=0)
SHAPES = {
    "viseme_sil": dict(Z),
    "viseme_PP": dict(Z, p=1),
    "viseme_FF": dict(Z, o=0.12, f=1, w=0.1),
    "viseme_TH": dict(Z, o=0.24, t=1, w=0.1),
    "viseme_DD": dict(Z, o=0.26, t=0.8, w=0.15),
    "viseme_kk": dict(Z, o=0.32, w=0.1),
    "viseme_CH": dict(Z, o=0.22, w=-0.55),
    "viseme_SS": dict(Z, o=0.1, w=0.5),
    "viseme_nn": dict(Z, o=0.18, t=0.7),
    "viseme_RR": dict(Z, o=0.24, w=-0.3, t=0.45),
    "viseme_aa": dict(Z, o=1, w=0.1),
    "viseme_E": dict(Z, o=0.5, w=0.55),
    "viseme_I": dict(Z, o=0.28, w=0.75),
    "viseme_O": dict(Z, o=0.62, w=-0.75),
    "viseme_U": dict(Z, o=0.3, w=-1),
    "jawOpen": dict(Z, o=1),
    "mouthSmile": dict(Z, s=1),
    "mouthFrown": dict(Z, fr=1),
}


def gl(v):
    """Blender (Z up) to glTF (Y up)."""
    return np.array([v[0], v[2], -v[1]])


def bl(p):
    return Vector((p[0], -p[2], p[1]))


def smooth(a, b, x):
    t = np.clip((x - a) / (b - a), 0.0, 1.0)
    return t * t * (3 - 2 * t)


# ---------------------------------------------------------------- import
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=SRC, merge_vertices=True)
body = next(o for o in bpy.context.scene.objects if o.type == "MESH")
arm = next(o for o in bpy.context.scene.objects if o.type == "ARMATURE")
body.name = "Viva"
for a in bpy.data.actions:
    for k, v in CLIPS.items():
        if k in a.name:
            a.name = v
            a.use_fake_user = True
print("actions", [a.name for a in bpy.data.actions])
arm.animation_data_clear()
# the rest pose, not a frame of a clip, is what the mesh is built on
for pb in arm.pose.bones:
    pb.location = (0, 0, 0)
    pb.rotation_quaternion = (1, 0, 0, 0)
    pb.rotation_euler = (0, 0, 0)
    pb.scale = (1, 1, 1)
bpy.context.view_layer.update()

me = body.data
MW = body.matrix_world.copy()


def world_gl(co):
    return gl(MW @ co)


P = np.array([world_gl(v.co) for v in me.vertices])
# Landmarks measured on the generated mesh, then scaled as the rigging scaled it (to 1.62 m: ×1.3657, x re-centred).
# The rigging rescaled the figure and re-centred it on x: follow its actual bounds, not a fixed number.
S_RIG = (P[:, 1].max() - P[:, 1].min()) / 1.18619
X_MID = (P[:, 0].max() + P[:, 0].min()) / 2
Y0 = P[:, 1].min()
def rig(x, y):
    return (X_MID + (x + 0.00067) * S_RIG, Y0 + y * S_RIG)
# Measured on a render of the rigged figure: the line between the lips at y 1.357, the lips 56 mm wide.
MOUTH_X, MOUTH_Y = rig(0.0005, 0.99363)
MOUTH_HW = 0.0205 * S_RIG
EYES = {"eyeBlinkRight": rig(-0.0355, 1.045), "eyeBlinkLeft": rig(0.034, 1.045)}  # her right is −x
EYE_RX, EYE_RY = 0.0148 * S_RIG, 0.0102 * S_RIG
BROW_Y = Y0 + 1.077 * S_RIG
BROW_IN, BROW_OUT = 0.016 * S_RIG, 0.058 * S_RIG
CHIN_Y = Y0 + 0.961 * S_RIG
# Every offset below was tuned on a face whose eyes sit 0.107 apart: scale them to this face.
K = (EYES["eyeBlinkLeft"][0] - EYES["eyeBlinkRight"][0]) / 0.107

print("bounds (glTF, world)", P.min(0).round(3), P.max(0).round(3), "verts", len(P), "faces", len(me.polygons))
print("mouth", round(MOUTH_X, 4), round(MOUTH_Y, 4), "eyes", {k: (round(a, 4), round(b, 4)) for k, (a, b) in EYES.items()}, "K", round(K, 3))


def front_z(x, y, r=0.005):
    m = (np.abs(P[:, 0] - x) < r) & (np.abs(P[:, 1] - y) < r)
    return float(P[m, 2].max())


ZM = front_z(MOUTH_X, MOUTH_Y)
EYE_Z = {k: front_z(x, y, 0.007) for k, (x, y) in EYES.items()}
print("mouth front z", round(ZM, 4), "eyes", {k: round(v, 4) for k, v in EYE_Z.items()})

# ---------------------------------------------------------------- decimate the body, keep the face
bpy.context.view_layer.objects.active = body
bpy.ops.object.select_all(action="DESELECT")
body.select_set(True)
bm = bmesh.new()
bm.from_mesh(me)


def in_face(c):
    return abs(c[0] - MOUTH_X) < 0.13 * K and CHIN_Y - 0.03 * K < c[1] < BROW_Y + 0.03 * K and c[2] > ZM - 0.085 * K


for f in bm.faces:
    f.select_set(False)
keep = 0
for f in bm.faces:
    if in_face(world_gl(f.calc_center_median())):
        keep += 1
    else:
        f.select_set(True)
body_faces = len(bm.faces) - keep
ratio = max(0.05, min(1.0, (TARGET_TRIS - keep - 3000) / max(1, body_faces)))
print("face kept", keep, "body", body_faces, "ratio", round(ratio, 3))
bm.to_mesh(me)
bm.free()
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.select_mode(type="FACE")
bpy.ops.mesh.decimate(ratio=ratio)
bpy.ops.mesh.select_all(action="SELECT")
bpy.ops.mesh.quads_convert_to_tris()
bpy.ops.object.mode_set(mode="OBJECT")
print("after decimate", len(me.polygons), "faces")

# ---------------------------------------------------------------- cut and rip the lip seam
MWi = MW.inverted()
bm = bmesh.new()
bm.from_mesh(me)
box = [
    f
    for f in bm.faces
    if (lambda c: abs(c[0] - MOUTH_X) < MOUTH_HW + 0.006 * K and abs(c[1] - MOUTH_Y) < 0.006 * K and c[2] > ZM - 0.014 * K)(
        world_gl(f.calc_center_median())
    )
]
geom = list({e for f in box for e in f.edges}) + box + list({v for f in box for v in f.verts})
plane_co = MWi @ bl((0, MOUTH_Y, 0))
plane_no = (MWi.to_3x3() @ Vector((0, 0, 1))).normalized()
res = bmesh.ops.bisect_plane(bm, geom=geom, plane_co=plane_co, plane_no=plane_no, dist=1e-7)
cut = [e for e in res["geom_cut"] if isinstance(e, bmesh.types.BMEdge)]
seam = []
for e in cut:
    a, b = world_gl(e.verts[0].co), world_gl(e.verts[1].co)
    mid = (a + b) / 2
    if abs(mid[0] - MOUTH_X) < MOUTH_HW * 0.9 and mid[2] > ZM - 0.012 * K and abs(mid[1] - MOUTH_Y) < 2e-4:
        seam.append(e)
print("seam edges", len(seam))
bmesh.ops.split_edges(bm, edges=seam)
bm.to_mesh(me)
bm.free()

acc = np.zeros(len(me.vertices))
cnt = np.zeros(len(me.vertices))
for poly in me.polygons:
    cy = world_gl(poly.center)[1]
    for vi in poly.vertices:
        acc[vi] += cy
        cnt[vi] += 1
P = np.array([world_gl(v.co) for v in me.vertices])
side_lower = np.where(cnt > 0, acc / np.maximum(cnt, 1), P[:, 1]) < MOUTH_Y
side_lower |= P[:, 1] < MOUTH_Y - 2e-4
side_lower &= ~(P[:, 1] > MOUTH_Y + 2e-4)
n_body = len(me.vertices)

# ---------------------------------------------------------------- mouth parts (skinned to the head)
def material(name, rgb, rough, cull=False):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    bsdf = m.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (*rgb, 1)
    bsdf.inputs["Roughness"].default_value = rough
    m.use_backface_culling = cull  # the cavity is seen from inside only: its near wall must not hide the teeth
    return m


mat_cavity = material("Mouth", (0.32, 0.07, 0.09), 0.8, cull=True)
mat_teeth = material("Teeth", (0.93, 0.91, 0.86), 0.35)
mat_tongue = material("Tongue", (0.75, 0.32, 0.34), 0.6)


def finish(o, mat):
    o.matrix_world = MW.copy()
    o.data.transform(MWi)  # built in world space: keep the geometry where it is under the body's transform
    o.data.materials.append(mat)
    return o


def ellipsoid(name, c, r, mat, inward=False, seg=24, rings=14):
    bm2 = bmesh.new()
    bmesh.ops.create_uvsphere(bm2, u_segments=seg, v_segments=rings, radius=1.0)
    for v in bm2.verts:
        p = gl(v.co)
        v.co = bl(np.array(c) + p * np.array(r))
    if inward:
        bmesh.ops.reverse_faces(bm2, faces=bm2.faces)
    m = bpy.data.meshes.new(name)
    bm2.to_mesh(m)
    bm2.free()
    o = bpy.data.objects.new(name, m)
    bpy.context.scene.collection.objects.link(o)
    return finish(o, mat)


def teeth(name, y0, y1, depth):
    bm2 = bmesh.new()
    n = 14
    rows = []
    # Narrower than the lips, curving back behind the corners (so no tooth shows through the cheek).
    for x in np.linspace(-0.0185, 0.0185, n) * K:
        z = depth - 30.0 / K * x * x
        ring = [(MOUTH_X + x, y0, z), (MOUTH_X + x, y1, z), (MOUTH_X + x, y1, z - 0.003 * K), (MOUTH_X + x, y0, z - 0.003 * K)]
        rows.append([bm2.verts.new(bl(p)) for p in ring])
    for i in range(n - 1):
        for k in range(4):
            bm2.faces.new((rows[i][k], rows[i][(k + 1) % 4], rows[i + 1][(k + 1) % 4], rows[i + 1][k]))
    bm2.faces.new(rows[0][::-1])
    bm2.faces.new(rows[-1])
    bmesh.ops.recalc_face_normals(bm2, faces=bm2.faces)
    m = bpy.data.meshes.new(name)
    bm2.to_mesh(m)
    bm2.free()
    o = bpy.data.objects.new(name, m)
    bpy.context.scene.collection.objects.link(o)
    return finish(o, mat_teeth)


cavity = ellipsoid("Cavity", (MOUTH_X, MOUTH_Y - 0.003 * K, ZM - 0.027 * K), np.array((0.031, 0.021, 0.021)) * K, mat_cavity, inward=True)
upper = teeth("TeethUpper", MOUTH_Y + 0.0006 * K, MOUTH_Y + 0.0062 * K, ZM - 0.0065 * K)
lower = teeth("TeethLower", MOUTH_Y - 0.0064 * K, MOUTH_Y - 0.0010 * K, ZM - 0.0075 * K)
tongue = ellipsoid("Tongue", (MOUTH_X, MOUTH_Y - 0.012 * K, ZM - 0.024 * K), np.array((0.018, 0.0055, 0.016)) * K, mat_tongue, seg=16, rings=10)

for o in (cavity, upper, lower, tongue):
    g = o.vertex_groups.new(name="Head")
    g.add(list(range(len(o.data.vertices))), 1.0, "REPLACE")

part_of = {}
start = n_body
for o, tag_ in ((cavity, "cavity"), (upper, "upper"), (lower, "lower"), (tongue, "tongue")):
    part_of[tag_] = (start, start + len(o.data.vertices))
    start += len(o.data.vertices)
bpy.ops.object.select_all(action="DESELECT")
for o in (body, cavity, upper, lower, tongue):
    o.select_set(True)
bpy.context.view_layer.objects.active = body
bpy.ops.object.join()
me = body.data
P = np.array([world_gl(v.co) for v in me.vertices])
N = len(P)
side = np.zeros(N, bool)
side[:n_body] = side_lower
tag = np.array(["body"] * N, dtype=object)
for k_, (a, b) in part_of.items():
    tag[a:b] = k_
print("joined", N, "verts", len(me.polygons), "faces")

# ---------------------------------------------------------------- shape keys (offsets in glTF world space)
x, y, z = P[:, 0], P[:, 1], P[:, 2]
u = (x - MOUTH_X) / MOUTH_HW
v = (y - MOUTH_Y) / K
depth = (ZM - z) / K
is_body = tag == "body"
front = smooth(0.09, 0.05, depth)
jaw = is_body * side * smooth(0.085, 0.055, np.abs(x - MOUTH_X) / K) * smooth(CHIN_Y - 0.035 * K, CHIN_Y - 0.005 * K, y) * front
jaw = np.where(np.isin(tag, ["lower", "tongue"]), 1.0, jaw)
jaw = np.where(tag == "cavity", np.clip((MOUTH_Y - y) / (0.02 * K), 0, 1) * 0.85, jaw)
band = is_body * np.exp(-((np.maximum(np.abs(u) - 1, 0) / 0.45) ** 2)) * np.exp(-((v / 0.011) ** 2)) * smooth(0.03, 0.012, depth)
lips = is_body * smooth(0.006, 0.001, np.abs(v)) * smooth(1.05, 0.8, np.abs(u)) * smooth(0.02, 0.008, depth)
wide_band = is_body * np.exp(-((np.maximum(np.abs(u) - 1, 0) / 0.8) ** 2)) * np.exp(-((v / 0.02) ** 2)) * smooth(0.04, 0.015, depth)
HINGE = np.array([0, MOUTH_Y + 0.03 * K, ZM - 0.075 * K])


def jaw_offset(angle):
    c, s_ = math.cos(angle), math.sin(angle)
    dy, dz = y - HINGE[1], z - HINGE[2]
    off = np.zeros_like(P)
    off[:, 1] = HINGE[1] + c * dy - s_ * dz - y
    off[:, 2] = HINGE[2] + s_ * dy + c * dz - z
    return off


def mouth(sh):
    o, w, p, f, t, s, fr = (sh[k] for k in ("o", "w", "p", "f", "t", "s", "fr"))
    d = jaw_offset(-0.24 * o) * jaw[:, None]
    e = np.zeros_like(P)  # offsets in the unscaled face's millimetres, scaled by K at the end
    upper_lip = is_body * ~side
    e[:, 1] += o * 0.0022 * band * upper_lip
    e[:, 2] -= o * 0.0025 * lips
    uc = np.clip(u, -1.3, 1.3)
    if w > 0:
        e[:, 0] += w * 0.0065 * uc * band
        e[:, 2] -= w * 0.0015 * band * np.abs(np.clip(u, -1, 1))
    elif w < 0:
        e[:, 0] += w * 0.011 * uc * band
        e[:, 2] -= w * 0.0055 * band * (1 - 0.5 * np.abs(np.clip(u, -1, 1)))
    if p:
        e[:, 1] += p * np.where(side, 0.0011, -0.0007) * lips
        e[:, 2] -= p * 0.0014 * lips
    if f:
        low = lips * side
        e[:, 1] += f * 0.0024 * low
        e[:, 2] -= f * 0.0042 * low
    if t:
        tip = (tag == "tongue") * smooth(ZM - 0.03 * K, ZM - 0.012 * K, z)
        e[:, 1] += t * 0.0075 * tip
        e[:, 2] += t * 0.004 * tip
    if s:
        e[:, 0] += s * 0.0042 * np.clip(u, -1.4, 1.4) * wide_band
        e[:, 1] += s * 0.0034 * np.clip(u * u, 0, 1.4) * wide_band
    if fr:
        e[:, 0] -= fr * 0.0012 * np.clip(u, -1.4, 1.4) * wide_band
        e[:, 1] -= fr * 0.0032 * np.clip(u * u, 0, 1.4) * wide_band
    return d + e * K


def eye_region(ex, ey, ez):
    return smooth(EYE_RX * 2.2, EYE_RX * 1.6, np.abs(x - ex)) * smooth(0.035 * K, 0.015 * K, ez - z) * is_body


def blink(ex, ey, ez):
    lo = ey - EYE_RY * 1.25
    top = ey + EYE_RY * 1.05  # the upper lid's edge: it comes down to the lower lid
    fade_top = ey + EYE_RY * 2.8  # above it, the skin follows less and less, up to the brow
    h = eye_region(ex, ey, ez)
    inside = (y > lo) & (y < fade_top)
    squash = np.where(y < top, 0.07, 0.07 + 0.93 * smooth(top, fade_top, y))
    d = np.zeros_like(P)
    d[:, 1] = np.where(inside, (lo + (y - lo) * squash - y) * h, 0)
    d[:, 2] = np.where(inside, 0.0012 * K * h * smooth(lo, ey, y), 0)
    return d


def squint():
    d = np.zeros_like(P)
    for name, (ex, ey) in EYES.items():
        lo = ey - EYE_RY * 1.25
        h = eye_region(ex, ey, EYE_Z[name]) * smooth(lo - EYE_RY * 1.2, lo, y) * smooth(ey, lo, y)
        d[:, 1] += 0.0028 * K * h
    return d


def brows(kind):
    ax = np.abs(x - MOUTH_X)
    along = smooth(BROW_IN * 0.4, BROW_IN, ax) * smooth(BROW_OUT * 1.35, BROW_OUT, ax)
    inner = smooth(BROW_OUT, BROW_IN, ax)
    vert = np.exp(-(((y - BROW_Y) / (0.016 * K)) ** 2)) * (y > EYES["eyeBlinkLeft"][1] + EYE_RY * 1.2)
    ez = max(EYE_Z.values())
    w = along * vert * is_body * smooth(0.045 * K, 0.02 * K, ez - z)
    d = np.zeros_like(P)
    if kind == "up":
        d[:, 1] = 0.0048 * K * w
    elif kind == "innerUp":
        d[:, 1] = 0.0045 * K * w * inner
        d[:, 0] = -0.0006 * K * w * inner * np.sign(x - MOUTH_X)
    elif kind == "down":
        d[:, 1] = -0.0030 * K * w * (0.5 + 0.5 * inner)
        d[:, 0] = -0.0014 * K * w * inner * np.sign(x - MOUTH_X)
        d[:, 2] = 0.0008 * K * w * inner
    return d


keys = {name: mouth(sh) for name, sh in SHAPES.items()}
for name, (ex, ey) in EYES.items():
    keys[name] = blink(ex, ey, EYE_Z[name])
keys["eyeSquint"] = squint()
keys["browUp"] = brows("up")
keys["browInnerUp"] = brows("innerUp")
keys["browDown"] = brows("down")

body.shape_key_add(name="Basis")
R = MWi.to_3x3()
Rm = np.array(R)
for name, d in keys.items():
    k = body.shape_key_add(name=name, from_mix=False)
    co = np.array([vv.co for vv in me.vertices])
    dw = np.stack([d[:, 0], -d[:, 2], d[:, 1]], 1)  # glTF offset to Blender world
    k.data.foreach_set("co", (co + dw @ Rm.T).ravel())
    print(f"key {name:14s} max {np.abs(d).max() * 1000:.1f} mm, moved {(np.abs(d).max(1) > 1e-5).sum()}")

# ---------------------------------------------------------------- clips as NLA tracks, export
arm.animation_data_create()
for a in bpy.data.actions:
    if a.name in CLIPS.values():
        tr = arm.animation_data.nla_tracks.new()
        tr.name = a.name
        tr.strips.new(a.name, int(a.frame_range[0]), a)
tris = sum(len(p.vertices) - 2 for p in me.polygons)
print("final", N, "verts", tris, "triangles", len(body.data.shape_keys.key_blocks) - 1, "shape keys")
bpy.ops.object.select_all(action="SELECT")
bpy.ops.export_scene.gltf(
    filepath=OUT,
    export_format="GLB",
    export_yup=True,
    export_apply=False,
    export_skins=True,
    export_morph=True,
    export_morph_normal=False,
    export_animations=True,
    export_animation_mode="ACTIONS",
    export_force_sampling=True,
    export_texcoords=True,
    export_normals=True,
    export_materials="EXPORT",
    export_image_format="AUTO",
)
print("wrote", OUT)
