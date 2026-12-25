"""
3D Viva demo: turns the generated mesh (viva-src.glb, made from the multi-view reference images) into the real-time
figure the booth renders (viva.glb, before meshopt/texture compression).

Run headless:  blender -b --factory-startup --python build_viva.py -- viva-src.glb out.glb

What it does, in glTF coordinates (Y up, the figure faces +Z), all measured on the source mesh:
  1. keeps the face (eyes to chin) at full density and decimates the rest of the body to the triangle budget;
  2. cuts the lip seam and rips it open between the corners, so the mouth can open;
  3. adds a mouth cavity, upper and lower teeth and a tongue behind the lips;
  4. builds shape keys: the 15 Oculus visemes (viseme_*), jawOpen, mouthSmile, eyeBlinkLeft/Right;
  5. skins it to a two-bone armature (Spine, Head) so the renderer can turn the head;
  6. lifts it so the top of the head sits where the stand-in's did, and exports GLB with morph targets.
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
TARGET_TRIS = int(argv[2]) if len(argv) > 2 else 52000

# Landmarks on the source mesh (glTF coordinates, metres; the mesh stands 1.116 tall from the hips).
MOUTH_X, MOUTH_Y, MOUTH_HW = -0.002, 0.8085, 0.036
EYES = {"eyeBlinkRight": (-0.059, 0.894), "eyeBlinkLeft": (0.048, 0.894)}  # her right is −x
CHIN_Y = 0.765
LIFT = 0.584  # top of the head to y ≈ 1.70, where the stand-in's was

# The mouth's shape parameters per viseme, as the stand-in's: open, wide (−1 round … 1 wide), press, lower lip
# tucked (f), tongue up, smile.
Z = dict(o=0, w=0, p=0, f=0, t=0, s=0)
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
meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
bpy.ops.object.select_all(action="DESELECT")
for o in meshes:
    o.select_set(True)
bpy.context.view_layer.objects.active = meshes[0]
if len(meshes) > 1:
    bpy.ops.object.join()
body = bpy.context.view_layer.objects.active
body.name = "Viva"
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
for o in list(bpy.context.scene.objects):
    if o.type != "MESH":
        bpy.data.objects.remove(o)
me = body.data
_b = np.array([gl(v.co) for v in me.vertices])
print("bounds (glTF)", _b.min(0).round(3), _b.max(0).round(3))
print("source", len(me.vertices), "verts", len(me.polygons), "faces")

P = np.array([gl(v.co) for v in me.vertices])


def front_z(x, y, r=0.004):
    m = (np.abs(P[:, 0] - x) < r) & (np.abs(P[:, 1] - y) < r)
    return float(P[m, 2].max())


ZM = front_z(MOUTH_X, MOUTH_Y)
EYE_Z = {k: front_z(x, y, 0.006) for k, (x, y) in EYES.items()}
print("mouth front z", ZM, "eyes", EYE_Z)

# ---------------------------------------------------------------- decimate the body, keep the face
bm = bmesh.new()
bm.from_mesh(me)
bm.faces.ensure_lookup_table()


def in_face(c):
    # eyes to chin, in front of the ears
    return abs(c[0] - MOUTH_X) < 0.105 and CHIN_Y - 0.03 < c[1] < 0.95 and c[2] > ZM - 0.085


keep = 0
for f in bm.faces:
    f.select_set(False)
for f in bm.faces:
    if in_face(gl(f.calc_center_median())):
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
bm = bmesh.new()
bm.from_mesh(me)
box = [
    f
    for f in bm.faces
    if (lambda c: abs(c[0] - MOUTH_X) < MOUTH_HW + 0.006 and abs(c[1] - MOUTH_Y) < 0.006 and c[2] > ZM - 0.014)(
        gl(f.calc_center_median())
    )
]
geom = list({e for f in box for e in f.edges}) + box + list({v for f in box for v in f.verts})
res = bmesh.ops.bisect_plane(bm, geom=geom, plane_co=bl((0, MOUTH_Y, 0)), plane_no=Vector((0, 0, 1)), dist=1e-6)
cut = [e for e in res["geom_cut"] if isinstance(e, bmesh.types.BMEdge)]
seam = []
for e in cut:
    a, b = gl(e.verts[0].co), gl(e.verts[1].co)
    mid = (a + b) / 2
    if abs(mid[0] - MOUTH_X) < MOUTH_HW * 0.9 and mid[2] > ZM - 0.012 and abs(mid[1] - MOUTH_Y) < 1e-4:
        seam.append(e)
print("seam edges", len(seam))
bmesh.ops.split_edges(bm, edges=seam)
bm.to_mesh(me)
bm.free()

# which side of the seam each vertex is on (the ripped copies share a position)
side_lower = np.zeros(len(me.vertices), bool)
acc = np.zeros(len(me.vertices))
cnt = np.zeros(len(me.vertices))
for poly in me.polygons:
    cy = gl(poly.center)[1]
    for vi in poly.vertices:
        acc[vi] += cy
        cnt[vi] += 1
P = np.array([gl(v.co) for v in me.vertices])
side_lower = np.where(cnt > 0, acc / np.maximum(cnt, 1), P[:, 1]) < MOUTH_Y
side_lower |= P[:, 1] < MOUTH_Y - 1e-4
side_lower &= ~(P[:, 1] > MOUTH_Y + 1e-4)
n_body = len(me.vertices)

# ---------------------------------------------------------------- mouth parts
mat_cavity = bpy.data.materials.new("Mouth")
mat_cavity.use_nodes = True
mat_cavity.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.32, 0.07, 0.09, 1)
mat_cavity.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 0.8
mat_cavity.use_backface_culling = True  # seen from inside only: the near wall must not hide the teeth and tongue
mat_teeth = bpy.data.materials.new("Teeth")
mat_teeth.use_nodes = True
mat_teeth.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.93, 0.91, 0.86, 1)
mat_teeth.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 0.35
mat_tongue = bpy.data.materials.new("Tongue")
mat_tongue.use_nodes = True
mat_tongue.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.75, 0.32, 0.34, 1)
mat_tongue.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 0.6


def ellipsoid(name, c, r, mat, inward=False, seg=24, rings=14):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=seg, ring_count=rings, radius=1)
    o = bpy.context.active_object
    o.name = name
    o.scale = (r[0], r[2], r[1])
    o.location = bl(c)
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    if inward:
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_all(action="SELECT")
        bpy.ops.mesh.flip_normals()
        bpy.ops.object.mode_set(mode="OBJECT")
    o.data.materials.append(mat)
    return o


def teeth(name, y0, y1, depth):
    """A curved strip of teeth just behind the lips: x across the mouth, curving back toward the corners."""
    bm2 = bmesh.new()
    n = 14
    xs = np.linspace(-0.025, 0.025, n)
    rows = []
    for x in xs:
        z = depth - 14.0 * x * x
        ring = [bl((MOUTH_X + x, y0, z)), bl((MOUTH_X + x, y1, z)), bl((MOUTH_X + x, y1, z - 0.003)), bl((MOUTH_X + x, y0, z - 0.003))]
        rows.append([bm2.verts.new(p) for p in ring])
    for i in range(n - 1):
        for k in range(4):
            a, b = rows[i][k], rows[i][(k + 1) % 4]
            c, d = rows[i + 1][(k + 1) % 4], rows[i + 1][k]
            bm2.faces.new((a, b, c, d))
    bm2.faces.new(rows[0][::-1])
    bm2.faces.new(rows[-1])
    bmesh.ops.recalc_face_normals(bm2, faces=bm2.faces)
    m = bpy.data.meshes.new(name)
    bm2.to_mesh(m)
    bm2.free()
    o = bpy.data.objects.new(name, m)
    bpy.context.scene.collection.objects.link(o)
    m.materials.append(mat_teeth)
    return o


cavity = ellipsoid("Cavity", (MOUTH_X, MOUTH_Y - 0.003, ZM - 0.027), (0.031, 0.021, 0.021), mat_cavity, inward=True)
upper = teeth("TeethUpper", MOUTH_Y + 0.0006, MOUTH_Y + 0.0062, ZM - 0.0065)
lower = teeth("TeethLower", MOUTH_Y - 0.0064, MOUTH_Y - 0.0010, ZM - 0.0075)
tongue = ellipsoid("Tongue", (MOUTH_X, MOUTH_Y - 0.012, ZM - 0.024), (0.018, 0.0055, 0.016), mat_tongue, seg=16, rings=10)

part_of = {}
start = n_body
for o, tag in ((cavity, "cavity"), (upper, "upper"), (lower, "lower"), (tongue, "tongue")):
    part_of[tag] = (start, start + len(o.data.vertices))
    start += len(o.data.vertices)
bpy.ops.object.select_all(action="DESELECT")
for o in (body, cavity, upper, lower, tongue):
    o.select_set(True)
bpy.context.view_layer.objects.active = body
bpy.ops.object.join()
me = body.data
P = np.array([gl(v.co) for v in me.vertices])
N = len(P)
side = np.zeros(N, bool)
side[:n_body] = side_lower
tag = np.array(["body"] * N, dtype=object)
for k, (a, b) in part_of.items():
    tag[a:b] = k
print("joined", N, "verts", len(me.polygons), "faces")

# ---------------------------------------------------------------- shape keys
x, y, z = P[:, 0], P[:, 1], P[:, 2]
u = (x - MOUTH_X) / MOUTH_HW
v = y - MOUTH_Y
depth = ZM - z
is_body = tag == "body"
front = smooth(0.09, 0.05, depth)
# the jaw: everything below the seam, across the chin, fading out toward the ears and down the neck
jaw = (
    is_body
    * side
    * smooth(0.085, 0.055, np.abs(x - MOUTH_X))
    * smooth(CHIN_Y - 0.035, CHIN_Y - 0.005, y)
    * front
)
jaw = np.where(np.isin(tag, ["lower", "tongue"]), 1.0, jaw)
jaw = np.where(tag == "cavity", np.clip((MOUTH_Y - y) / 0.02, 0, 1) * 0.85, jaw)
band = is_body * np.exp(-((np.maximum(np.abs(u) - 1, 0) / 0.45) ** 2)) * np.exp(-((v / 0.011) ** 2)) * smooth(0.03, 0.012, depth)
lips = is_body * smooth(0.006, 0.001, np.abs(v)) * smooth(1.05, 0.8, np.abs(u)) * smooth(0.02, 0.008, depth)
wide_band = is_body * np.exp(-((np.maximum(np.abs(u) - 1, 0) / 0.8) ** 2)) * np.exp(-((v / 0.02) ** 2)) * smooth(0.04, 0.015, depth)
HINGE = np.array([0, MOUTH_Y + 0.03, ZM - 0.075])


def jaw_offset(angle):
    c, s_ = math.cos(angle), math.sin(angle)
    dy, dz = y - HINGE[1], z - HINGE[2]
    ny = HINGE[1] + c * dy - s_ * dz
    nz = HINGE[2] + s_ * dy + c * dz
    off = np.zeros_like(P)
    off[:, 1] = ny - y
    off[:, 2] = nz - z
    return off


def mouth(sh):
    o, w, p, f, t, s = (sh[k] for k in ("o", "w", "p", "f", "t", "s"))
    d = jaw_offset(-0.17 * o) * jaw[:, None]
    upper_lip = is_body * ~side
    d[:, 1] += o * 0.0022 * band * upper_lip
    # lips roll in a little at the opening, so the edge does not read paper-thin
    d[:, 2] -= o * 0.0025 * lips
    if w > 0:
        d[:, 0] += w * 0.0065 * np.clip(u, -1.3, 1.3) * band
        d[:, 2] -= w * 0.0015 * band * np.abs(np.clip(u, -1, 1))
    else:
        d[:, 0] += w * 0.011 * np.clip(u, -1.3, 1.3) * band
        d[:, 2] -= w * 0.0055 * band * (1 - 0.5 * np.abs(np.clip(u, -1, 1)))
    if p:
        d[:, 1] += p * np.where(side, 0.0011, -0.0007) * lips
        d[:, 2] -= p * 0.0014 * lips
    if f:
        low = lips * side
        d[:, 1] += f * 0.0024 * low
        d[:, 2] -= f * 0.0042 * low
    if t:
        tip = (tag == "tongue") * smooth(ZM - 0.03, ZM - 0.012, z)
        d[:, 1] += t * 0.0075 * tip
        d[:, 2] += t * 0.004 * tip
    if s:
        d[:, 0] += s * 0.0042 * np.clip(u, -1.4, 1.4) * wide_band
        d[:, 1] += s * 0.0034 * np.clip(u * u, 0, 1.4) * wide_band
    return d


def blink(ex, ey, ez):
    lo = ey - 0.0125
    top = ey + 0.024
    fade_top = ey + 0.036
    h = smooth(0.034, 0.026, np.abs(x - ex)) * smooth(0.035, 0.015, ez - z) * is_body
    inside = (y > lo) & (y < fade_top)
    squash = np.where(y < top, 0.07, 0.07 + 0.93 * smooth(top, fade_top, y))
    ny = lo + (y - lo) * squash
    d = np.zeros_like(P)
    d[:, 1] = np.where(inside, (ny - y) * h, 0)
    d[:, 2] = np.where(inside, 0.0012 * h * smooth(lo, ey, y), 0)
    return d


basis = body.shape_key_add(name="Basis")
keys = {name: mouth(sh) for name, sh in SHAPES.items()}
for name, (ex, ey) in EYES.items():
    keys[name] = blink(ex, ey, EYE_Z[name])
for name, d in keys.items():
    k = body.shape_key_add(name=name, from_mix=False)
    co = np.array([v.co for v in me.vertices])
    dd = np.stack([d[:, 0], -d[:, 2], d[:, 1]], 1)  # glTF offset to Blender
    k.data.foreach_set("co", (co + dd).ravel())
    print(f"key {name:14s} max {np.abs(d).max() * 1000:.1f} mm, moved {(np.abs(d).max(1) > 1e-5).sum()}")

# ---------------------------------------------------------------- armature: Spine + Head
bpy.ops.object.armature_add(location=(0, 0, 0))
arm = bpy.context.active_object
arm.name = "Armature"
bpy.ops.object.mode_set(mode="EDIT")
eb = arm.data.edit_bones
spine = eb[0]
spine.name = "Spine"
spine.head = bl((0, 0.35, -0.02))
spine.tail = bl((0, 0.74, -0.02))
head = eb.new("Head")
head.head = bl((0, 0.74, -0.02))
head.tail = bl((0, 0.98, -0.02))
head.parent = spine
head.roll = 0
spine.roll = 0
bpy.ops.object.mode_set(mode="OBJECT")
wh = np.where(tag == "body", smooth(0.735, 0.785, y), 1.0)
gh = body.vertex_groups.new(name="Head")
gs = body.vertex_groups.new(name="Spine")
for i in range(N):
    if wh[i] > 0:
        gh.add([i], float(wh[i]), "REPLACE")
    if wh[i] < 1:
        gs.add([i], float(1 - wh[i]), "REPLACE")
mod = body.modifiers.new("Armature", "ARMATURE")
mod.object = arm
body.parent = arm

# ---------------------------------------------------------------- lift into the booth's frame and export
arm.location = bl((0, LIFT, 0))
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
    export_animations=False,
    export_texcoords=True,
    export_normals=True,
    export_materials="EXPORT",
    export_image_format="AUTO",
)
print("wrote", OUT)
