"""
Rain-based host figure (demo, CI only): turns the Blender Studio "Rain" rig (CC BY 4.0, Rain Rig © Blender Foundation)
into the real-time figure the booth's 3D scene loads (rain-raw.glb, before texture and geometry compression).

Run headless (scripts allowed, so the rig's own drivers run):
  blender -b -y rain_rig.blend --python build_rain.py -- out.glb renders/

What it does:
  1. evaluates every rendered mesh of the character with the rig at rest, subdivision off (the cage);
  2. poses the rig's OWN face controls (jaw, lip corners, lip rolls, eyelids, brows) for each mouth shape and stores
     the difference as a morph target: the 15 Oculus visemes (viseme_*), jawOpen, mouthSmile, mouthFrown, browUp,
     browInnerUp, eyeSquint, eyeBlinkLeft/Right. The mouth is her own rigged face, never a painted overlay;
  3. bakes each mesh's colour (the rig's layered materials) into one texture per mesh;
  4. builds a small web skeleton (Hips, Spine, Spine02, Neck, Head, EyeLeft/Right, arms, legs) with the rig's deform
     weights folded onto it, and lowers the arms to her sides as the rest pose;
  5. renders check stills of the result and exports GLB (skins, morph targets, no clips: the scene moves her).
"""
import json
import re
import math
import os
import sys

import bpy
import numpy as np
from mathutils import Euler, Matrix, Vector

argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
OUT = argv[0] if argv else "/tmp/rain-raw.glb"
REN = argv[1] if len(argv) > 1 else "/tmp/rain-renders"
os.makedirs(REN, exist_ok=True)
TEXDIR = os.path.join(os.path.dirname(os.path.abspath(OUT)), "rain-tex")
os.makedirs(TEXDIR, exist_ok=True)

scene = bpy.context.scene
vl = bpy.context.view_layer
arm = bpy.data.objects["RIG-rain"]
if arm.animation_data:
    arm.animation_data.action = None
report = {}

# ── 1. the parts: every mesh that renders, subdivision off ──
SKIP = ("cornea", "nomask", "eye_dots", "eyes_viewport")
for c in bpy.data.collections:
    if not c.hide_render:
        c.hide_viewport = False


def unexclude(lc):
    for ch in lc.children:
        if not ch.collection.hide_render:
            ch.exclude = False
            ch.hide_viewport = False
        unexclude(ch)


unexclude(vl.layer_collection)
parts = []
for o in scene.objects:
    if o.type != "MESH" or o.hide_render or not o.name.startswith("GEO-") or any(s in o.name.lower() for s in SKIP):
        continue
    if o.name not in vl.objects:
        continue
    o.hide_viewport = False
    o.hide_set(False)
    for m in o.modifiers:
        if m.type == "SUBSURF":
            m.levels = 0
    parts.append(o)
print("PARTS", [(o.name, [m.type for m in o.modifiers]) for o in parts])
HEAD = bpy.data.objects["GEO-rain_head"]

snap = {pb.name: (pb.location.copy(), pb.rotation_quaternion.copy(), pb.rotation_euler.copy(), pb.scale.copy()) for pb in arm.pose.bones}


def restore():
    for pb in arm.pose.bones:
        l, q, e, s = snap[pb.name]
        pb.location, pb.rotation_quaternion, pb.rotation_euler, pb.scale = l, q, e, s


def world_coords():
    vl.update()
    dg = bpy.context.evaluated_depsgraph_get()
    out = {}
    for o in parts:
        e = o.evaluated_get(dg)
        me = e.data
        a = np.empty(len(me.vertices) * 3, "f4")
        me.vertices.foreach_get("co", a)
        a = a.reshape(-1, 3)
        M = np.array(o.matrix_world, "f4")
        out[o.name] = a @ M[:3, :3].T + M[:3, 3]
    return out


def setp(bone, kind, axis, val):
    pb = arm.pose.bones.get(bone)
    if pb is None:
        print("MISSING control", bone)
        return
    if kind == "loc":
        l = pb.location.copy()
        l[axis] += val
        pb.location = l
    elif kind == "rot":
        e = [0.0, 0.0, 0.0]
        e[axis] = val
        if pb.rotation_mode == "QUATERNION":
            pb.rotation_quaternion = pb.rotation_quaternion @ Euler(e).to_quaternion()
        elif pb.rotation_mode != "AXIS_ANGLE":
            r = pb.rotation_euler.copy()
            r[axis] += val
            pb.rotation_euler = r


restore()
N0 = world_coords()

# ── 2. landmarks on her face, read from where the rig's own controls sit ──
H0 = N0[HEAD.name]


def bone_pos(n):
    b = arm.data.bones[n]
    return np.array(arm.matrix_world @ b.head_local, "f4")


def nearest(p):
    return int(np.argmin(((H0 - p) ** 2).sum(1)))


LM = {
    "cornerL": nearest(bone_pos("ACT-Lips_Corner.L")),
    "cornerR": nearest(bone_pos("ACT-Lips_Corner.R")),
    "upperIn": nearest(bone_pos("BB-Lip_Top_Bot.M")),
    "lowerIn": nearest(bone_pos("BB-Lip_Bot_Top.M")),
    "upperOut": nearest(bone_pos("BB-Lip_Top_Top.M")),
    "lowerOut": nearest(bone_pos("BB-Lip_Bot_Bot.M")),
    "lidUpL": nearest(bone_pos("ACT-Eyelid_Upper.L")),
    "lidLoL": nearest(bone_pos("ACT-Eyelid_Lower.L")),
    "lidUpR": nearest(bone_pos("ACT-Eyelid_Upper.R")),
    "lidLoR": nearest(bone_pos("ACT-Eyelid_Lower.R")),
    "browL": nearest(bone_pos("MSTR-Eyebrow.L")),
}


def metrics(H):
    g = lambda k: H[LM[k]]
    return {
        "width": float(np.linalg.norm(g("cornerL") - g("cornerR"))),
        "cornerZ": float((g("cornerL")[2] + g("cornerR")[2]) / 2),
        "open": float(g("upperOut")[2] - g("lowerOut")[2]),
        "upperY": float(g("upperOut")[1]),
        "lowerY": float(g("lowerOut")[1]),
        "lidL": float(g("lidUpL")[2] - g("lidLoL")[2]),
        "lidR": float(g("lidUpR")[2] - g("lidLoR")[2]),
        "lidLoZ": float((g("lidLoL")[2] + g("lidLoR")[2]) / 2),
        "browZ": float(g("browL")[2]),
    }


M0 = metrics(H0)
report["neutral"] = M0

# Atoms: one face control each (both sides where there are two), with the sign that moves her face the named way.
ATOMS = {
    "J": dict(ctl=[("MSTR-Jaw", "rot", 0, 1)], amp=0.30, metric="open", want=+1),
    "W": dict(ctl=[("ACT-Lips_Corner.L", "loc", 2, 1), ("ACT-Lips_Corner.R", "loc", 2, 1)], amp=0.012, metric="width", want=+1),
    "S": dict(ctl=[("ACT-Lips_Corner.L", "loc", 1, 1), ("ACT-Lips_Corner.R", "loc", 1, 1)], amp=0.012, metric="cornerZ", want=+1),
    "P": dict(ctl=[("ACT-Lips_Corner.L", "loc", 0, 1), ("ACT-Lips_Corner.R", "loc", 0, -1)], amp=0.025, metric="width", want=-1),
    "RL": dict(ctl=[("ACT-Lip_Roll_Lower", "rot", 0, 1)], amp=0.6, metric="lowerY", want=+1),
    "RU": dict(ctl=[("ACT-Lip_Roll_Upper", "rot", 0, 1)], amp=0.6, metric="upperY", want=+1),
    "BL": dict(ctl=[("ACT-Eyelid_Upper.L", "loc", 1, 1)], amp=0.02, metric="lidL", want=-1),
    "BR": dict(ctl=[("ACT-Eyelid_Upper.R", "loc", 1, 1)], amp=0.02, metric="lidR", want=-1),
    "SQ": dict(ctl=[("ACT-Eyelid_Lower.L", "loc", 1, 1), ("ACT-Eyelid_Lower.R", "loc", 1, 1)], amp=0.006, metric="lidLoZ", want=+1),
    "BU": dict(ctl=[("MSTR-Eyebrow.L", "loc", 1, 1), ("MSTR-Eyebrow.R", "loc", 1, 1)], amp=0.01, metric="browZ", want=+1),
}


def pose_atoms(weights):
    restore()
    for k, w in weights.items():
        a = ATOMS[k]
        for bone, kind, axis, mirror in a["ctl"]:
            setp(bone, kind, axis, a["sign"] * a["amp"] * w * mirror)


for k, a in ATOMS.items():
    if k == "J":
        a["sign"] = 1.0  # the test renders: +x rotation opens the jaw
    a.setdefault("sign", 1.0)
    pose_atoms({k: 1.0})
    d = metrics(world_coords()[HEAD.name])[a["metric"]] - M0[a["metric"]]
    if k != "J" and d * a["want"] < 0:
        a["sign"] = -1.0
        d = -d
    a["effect"] = round(d, 5)
# Blinks: scale so the upper lid meets the lower one.
for k, lid in (("BL", "lidL"), ("BR", "lidR")):
    a = ATOMS[k]
    drop = -a["effect"]
    if drop > 1e-5:
        a["amp"] = min(0.04, a["amp"] * (M0[lid] * 0.92) / drop)
    pose_atoms({k: 1.0})
    a["closed_gap"] = round(metrics(world_coords()[HEAD.name])[lid], 5)
report["atoms"] = {k: {kk: v for kk, v in a.items() if kk != "ctl"} for k, a in ATOMS.items()}
print("ATOMS", json.dumps(report["atoms"]))

TARGETS = {
    "viseme_sil": {},
    "viseme_PP": {"RL": 0.3, "RU": 0.3, "P": 0.2},
    "viseme_FF": {"J": 0.12, "RL": 0.85, "W": 0.1},
    "viseme_TH": {"J": 0.25, "W": 0.2},
    "viseme_DD": {"J": 0.3, "W": 0.25},
    "viseme_kk": {"J": 0.4, "W": 0.2},
    "viseme_CH": {"J": 0.22, "P": 0.6, "RU": -0.25, "RL": -0.2},
    "viseme_SS": {"J": 0.1, "W": 0.5, "S": 0.15},
    "viseme_nn": {"J": 0.2, "W": 0.2},
    "viseme_RR": {"J": 0.25, "P": 0.5},
    "viseme_aa": {"J": 1.0, "W": 0.1},
    "viseme_E": {"J": 0.45, "W": 0.7, "S": 0.2},
    "viseme_I": {"J": 0.3, "W": 0.9, "S": 0.25},
    "viseme_O": {"J": 0.6, "P": 0.8},
    "viseme_U": {"J": 0.3, "P": 1.0, "RU": -0.15, "RL": -0.15},
    "jawOpen": {"J": 1.0},
    "mouthSmile": {"S": 1.0, "W": 0.45},
    "mouthFrown": {"S": -0.8, "W": -0.1},
    "browUp": {"BU": 1.0},
    "browInnerUp": {"BU": 0.6, "SQ": -0.2},
    "eyeSquint": {"SQ": 1.0},
    "eyeBlinkLeft": {"BL": 1.0},
    "eyeBlinkRight": {"BR": 1.0},
}
DELTAS = {o.name: {} for o in parts}
for t, w in TARGETS.items():
    pose_atoms(w)
    C = world_coords()
    for o in parts:
        if C[o.name].shape != N0[o.name].shape:
            print("TOPOLOGY CHANGED", o.name, t)
            continue
        d = C[o.name] - N0[o.name]
        d[np.abs(d).max(1) < 2e-5] = 0
        if d.size and (np.abs(d).max() > 0 or t == "viseme_sil"):
            DELTAS[o.name][t] = d
    report.setdefault("target_metrics", {})[t] = {k: round(v - M0[k], 5) for k, v in metrics(C[HEAD.name]).items()}
restore()
vl.update()

# ── 3. bake each part's colour into its own texture (in its own UVs) ──
scene.render.engine = "CYCLES"
scene.cycles.device = "CPU"
scene.cycles.samples = 4
scene.render.bake.margin = 8
SIZE = lambda n: 1024 if any(k in n for k in ("head", "body", "hair_main", "top", "jeans")) else 512
# The colour pass leaves out subsurface scattering: her skin (all subsurface) would bake black. Off for the bake.
for tree in [m.node_tree for m in bpy.data.materials if m.use_nodes] + list(bpy.data.node_groups):
    if not hasattr(tree, "nodes"):
        continue
    for nd in tree.nodes:
        if nd.type == "BSDF_PRINCIPLED" and "Subsurface Weight" in nd.inputs:
            for l in list(nd.inputs["Subsurface Weight"].links):
                tree.links.remove(l)
            nd.inputs["Subsurface Weight"].default_value = 0.0
TEX = {}
for o in parts:
    n = o.name.lower()
    if not o.data.uv_layers:
        print("NO UVS", o.name)
        continue
    # Her textures are UDIM tiles (UVs past 0..1): a copy of the UVs with each face moved back into the first tile
    # is the bake target, while her materials keep reading their own UVs.
    me0 = o.data
    src = next((uv for uv in me0.uv_layers if uv.active_render), me0.uv_layers[0])
    bk = me0.uv_layers.get("BAKEUV") or me0.uv_layers.new(name="BAKEUV", do_init=False)
    src = next((uv for uv in me0.uv_layers if uv.active_render and uv.name != "BAKEUV"), me0.uv_layers[0])
    uv = np.empty(len(me0.loops) * 2, "f4")
    src.data.foreach_get("uv", uv)
    uv = uv.reshape(-1, 2)
    ls = np.empty(len(me0.polygons), "i4")
    lt = np.empty(len(me0.polygons), "i4")
    me0.polygons.foreach_get("loop_start", ls)
    me0.polygons.foreach_get("loop_total", lt)
    poly = np.repeat(np.arange(len(ls)), lt)
    cen = np.zeros((len(ls), 2), "f4")
    np.add.at(cen, poly, uv)
    tile = np.floor(cen / lt[:, None])
    # Several tiles: side by side in the one texture (a tile's faces never overlap another's).
    keys = sorted({(int(x), int(y)) for x, y in tile})
    slot = np.array([keys.index((int(x), int(y))) for x, y in tile], "f4")
    uv = uv - tile[poly]
    if len(keys) > 1:
        uv[:, 0] = (uv[:, 0] + slot[poly]) / len(keys)
    bk.data.foreach_set("uv", uv.ravel())
    me0.uv_layers.active = bk
    src.active_render = True
    me0.update()
    if np.abs(tile).max() > 0:
        print("UDIM", o.name, sorted({(int(x), int(y)) for x, y in tile}))
    side = SIZE(n) * (2 if len(keys) > 1 else 1)
    img = bpy.data.images.new("TEX_" + o.name, side, SIZE(n), alpha=False)
    img.colorspace_settings.name = "sRGB"
    for slot in o.material_slots:
        m = slot.material
        if not m or not m.use_nodes:
            continue
        node = m.node_tree.nodes.get("BAKE_TARGET") or m.node_tree.nodes.new("ShaderNodeTexImage")
        node.name = "BAKE_TARGET"
        node.image = img
        m.node_tree.nodes.active = node
    for x in vl.objects:
        x.select_set(False)
    o.select_set(True)
    vl.objects.active = o
    try:
        bpy.ops.object.bake(type="DIFFUSE", pass_filter={"COLOR"}, use_clear=True, margin=8)
    except Exception as e:  # noqa: BLE001
        print("BAKE FAILED", o.name, e)
        continue
    if "jeans" in n:
        # Hospital host: the jeans become navy trousers (the weave kept as light and shade).
        px = np.array(img.pixels[:], "f4").reshape(-1, 4)
        lum = px[:, :3] @ np.array([0.3, 0.59, 0.11], "f4")
        navy = np.array([0.11, 0.15, 0.27], "f4")
        px[:, :3] = np.clip(navy[None] * (0.55 + 1.1 * lum[:, None]), 0, 1)
        img.pixels = px.ravel().tolist()
    mean = np.array(img.pixels[:], "f4").reshape(-1, 4)[:, :3].mean(0)
    if mean.max() < 0.06:
        print("DARK BAKE", o.name, mean.round(3).tolist(), [(sl.material.name, sorted({nd.bl_idname for nd in sl.material.node_tree.nodes})) for sl in o.material_slots if sl.material and sl.material.use_nodes])
    path = os.path.join(TEXDIR, o.name + ".png")
    img.filepath_raw = path
    img.file_format = "PNG"
    img.save()
    TEX[o.name] = img
    print("BAKED", o.name, SIZE(n))

# ── 4. the web figure: one mesh per part, skinned to a small skeleton ──
for o in parts:
    o.data.update()
    o.update_tag(refresh={"DATA"})
vl.update()
dg = bpy.context.evaluated_depsgraph_get()
dg.update()
col = bpy.data.collections.new("WEB")
scene.collection.children.link(col)
defb = [b for b in arm.data.bones if b.use_deform]
print("DEFORM BONES", len(defb), [b.name for b in defb][:400])


def bw(b, tail=False):
    return Vector(arm.matrix_world @ (b.tail_local if tail else b.head_local))


def find(keys, side=None, tail=False, lowest=True):
    c = [b for b in defb if all(k in b.name.lower() for k in keys) and (side is None or b.name.endswith(side))]
    if not c:
        return None
    c.sort(key=lambda b: b.name)
    return bw(c[0] if lowest else c[-1], tail)


hz = float(H0[:, 2].max())
P = {}
def exact(n):
    b = arm.data.bones.get(n)
    return bw(b) if b else None


P["neck"] = exact("DEF-Neck") or find(["neck"]) or Vector((0, -0.02, hz * 0.80))
P["head"] = exact("DEF-Head") or Vector((0, P["neck"].y, P["neck"].z + 0.11))
if not (P["neck"].z + 0.04 < P["head"].z < hz - 0.12):
    print("HEAD PIVOT GUESSED, the rig's was", tuple(P["head"]))
    P["head"] = Vector((0, P["neck"].y, P["neck"].z + 0.11))
P["top"] = Vector((P["head"].x, P["head"].y, hz))
for side, s in ((".L", "Left"), (".R", "Right")):
    sg = 1 if side == ".L" else -1
    P[s + "Arm"] = find(["upperarm"], side) or find(["upper_arm"], side) or find(["arm"], side) or Vector((0.16 * sg, 0, hz * 0.79))
    P[s + "ForeArm"] = find(["forearm"], side) or (P[s + "Arm"] + Vector((0.25 * sg, 0, 0)))
    P[s + "Hand"] = find(["hand"], side) or (P[s + "ForeArm"] + Vector((0.23 * sg, 0, 0)))
    ht = find(["hand"], side, tail=True)
    P[s + "HandTip"] = ht if ht and (ht - P[s + "Hand"]).length > 0.03 else P[s + "Hand"] + (P[s + "Hand"] - P[s + "ForeArm"]).normalized() * 0.09
    P[s + "UpLeg"] = find(["thigh"], side) or find(["upperleg"], side) or Vector((0.09 * sg, 0, hz * 0.52))
    P[s + "Leg"] = find(["shin"], side) or find(["calf"], side) or find(["lowerleg"], side) or Vector((0.09 * sg, 0, hz * 0.28))
    P[s + "Foot"] = find(["foot"], side) or Vector((0.09 * sg, 0, hz * 0.05))
    P[s + "Toe"] = find(["toe"], side) or (P[s + "Foot"] + Vector((0, -0.1, -0.03)))
    eyes = N0.get("GEO-rain_eyes")
    if eyes is not None:
        m = eyes[:, 0] * sg > 0
        P["Eye" + s] = Vector(eyes[m].mean(0)) if m.any() else P["head"] + Vector((0.035 * sg, -0.08, 0.05))
    else:
        P["Eye" + s] = P["head"] + Vector((0.035 * sg, -0.08, 0.05))
hipz = (P["LeftUpLeg"].z + P["RightUpLeg"].z) / 2
P["hips"] = Vector((0, P["neck"].y, hipz + 0.03))
P["spine"] = P["hips"].lerp(P["neck"], 0.35)
P["chest"] = P["hips"].lerp(P["neck"], 0.68)
report["skeleton"] = {k: [round(c, 4) for c in v] for k, v in P.items()}
print("SKELETON", json.dumps(report["skeleton"]))

ad = bpy.data.armatures.new("Armature")
ao = bpy.data.objects.new("Armature", ad)
col.objects.link(ao)
vl.objects.active = ao
for x in vl.objects:
    x.select_set(False)
ao.select_set(True)
bpy.ops.object.mode_set(mode="EDIT")
SPEC = [
    ("Hips", "hips", "spine", None),
    ("Spine", "spine", "chest", "Hips"),
    ("Spine02", "chest", "neck", "Spine"),
    ("Neck", "neck", "head", "Spine02"),
    ("Head", "head", "top", "Neck"),
]
for s in ("Left", "Right"):
    SPEC += [
        (s + "Arm", s + "Arm", s + "ForeArm", "Spine02"),
        (s + "ForeArm", s + "ForeArm", s + "Hand", s + "Arm"),
        (s + "Hand", s + "Hand", s + "HandTip", s + "ForeArm"),
        (s + "UpLeg", s + "UpLeg", s + "Leg", "Hips"),
        (s + "Leg", s + "Leg", s + "Foot", s + "UpLeg"),
        (s + "Foot", s + "Foot", s + "Toe", s + "Leg"),
    ]
for name, h, t, par in SPEC:
    eb = ad.edit_bones.new(name)
    eb.head, eb.tail = P[h], P[t]
    if par:
        eb.parent = ad.edit_bones[par]
for s, side in (("Left", ".L"), ("Right", ".R")):
    eb = ad.edit_bones.new("Eye" + s)
    eb.head = P["Eye" + s]
    # Same direction and roll as the head bone: no rest rotation of its own, so the scene's gaze (rotation x/y on
    # the eye node) turns it about the head's own axes.
    hb = ad.edit_bones["Head"]
    eb.tail = P["Eye" + s] + (hb.tail - hb.head).normalized() * 0.03
    eb.roll = hb.roll
    eb.parent = hb
bpy.ops.object.mode_set(mode="OBJECT")
NEW = [b.name for b in ad.bones]
SEG = {b.name: (np.array(b.head_local), np.array(b.tail_local)) for b in ad.bones}
FACE = ("head", "face", "lip", "jaw", "teeth", "tooth", "tongue", "cheek", "brow", "lid", "nose", "laugh", "nostril", "chin", "mouth", "sneer", "eyering", "lash", "hair", "skull", "pony", "strand", "temple", "forehead", "jowl", "gum")


def seg_nearest(p, allowed=None):
    best, bd = "Hips", 1e9
    for n, (a, b) in SEG.items():
        if allowed and n not in allowed:
            continue
        ab = b - a
        t = np.clip(np.dot(p - a, ab) / max(np.dot(ab, ab), 1e-9), 0, 1)
        d = np.linalg.norm(a + t * ab - p)
        if d < bd:
            best, bd = n, d
    return best


def target_of(b):
    n = b.name.lower()
    side = "Left" if b.name.endswith(".L") else "Right" if b.name.endswith(".R") else None
    mid = (np.array(bw(b)) + np.array(bw(b, True))) / 2
    if "eye" in n and not any(k in n for k in ("lid", "brow", "ring", "lash", "socket")):
        return "Eye" + side if side else "Head"
    if any(k in n for k in FACE) or re.search(r"(^|[-_.])ear", n):
        return "Head"
    if "neck" in n:
        return "Neck"
    if any(k in n for k in ("shoulder", "clavicle", "scapula")):
        return "Spine02"
    if side:
        if "forearm" in n:
            return side + "ForeArm"
        if any(k in n for k in ("upperarm", "upper_arm", "arm")):
            return side + "Arm"
        if any(k in n for k in ("hand", "finger", "thumb", "index", "middle", "pinky", "palm", "wrist", "ring")):
            return side + "Hand"
        if any(k in n for k in ("thigh", "upperleg", "upleg")):
            return side + "UpLeg"
        if any(k in n for k in ("shin", "calf", "knee", "lowerleg")):
            return side + "Leg"
        if any(k in n for k in ("foot", "toe", "heel", "ankle")):
            return side + "Foot"
    return seg_nearest(mid, {"Hips", "Spine", "Spine02", "Neck", "Head", "LeftUpLeg", "RightUpLeg", "LeftArm", "RightArm"})


MAP = {b.name: target_of(b) for b in defb}
report["weight_map_sample"] = dict(list(MAP.items())[:60])

WEB = []
for o in parts:
    e = o.evaluated_get(dg)
    me = bpy.data.meshes.new_from_object(e, preserve_all_data_layers=True, depsgraph=dg)
    me.name = "WEB_" + o.name
    me.transform(o.matrix_world)
    for p in me.polygons:
        p.use_smooth = True
    w = bpy.data.objects.new(me.name, me)
    col.objects.link(w)
    names = [g.name for g in w.vertex_groups]
    nv = len(me.vertices)
    acc = np.zeros((nv, len(NEW)), "f4")
    idx = {n: i for i, n in enumerate(NEW)}
    gi = {i: MAP.get(n) for i, n in enumerate(names)}
    for v in me.vertices:
        for g in v.groups:
            t = gi.get(g.group)
            if t and g.weight > 0:
                acc[v.index, idx[t]] += g.weight
    none = acc.sum(1) <= 1e-6
    if none.any():
        fixed = None
        if o.parent_type == "BONE" and o.parent_bone in MAP:
            fixed = MAP[o.parent_bone]
        cos = np.empty(nv * 3, "f4")
        me.vertices.foreach_get("co", cos)
        cos = cos.reshape(-1, 3)
        for i in np.nonzero(none)[0]:
            acc[i, idx[fixed or seg_nearest(cos[i])]] = 1.0
        print("UNWEIGHTED", o.name, int(none.sum()), "->", fixed or "nearest")
    for g in list(w.vertex_groups):
        w.vertex_groups.remove(g)
    acc /= acc.sum(1, keepdims=True)
    for j, n in enumerate(NEW):
        sel = np.nonzero(acc[:, j] > 1e-3)[0]
        if len(sel) == 0:
            continue
        vg = w.vertex_groups.new(name=n)
        for i in sel:
            vg.add([int(i)], float(acc[i, j]), "REPLACE")
    # Only the baked UV map, so the texture's coordinates are TEXCOORD_0.
    keep = "BAKEUV" if "BAKEUV" in me.uv_layers else next((uv.name for uv in o.data.uv_layers if uv.active_render), o.data.uv_layers[0].name if o.data.uv_layers else None)
    print("UVKEEP", o.name, keep, [uv.name for uv in me.uv_layers])
    for nm in [uv.name for uv in me.uv_layers]:
        if nm != keep and nm in me.uv_layers:
            me.uv_layers.remove(me.uv_layers[nm])
    for nm in [a.name for a in me.attributes]:
        a = me.attributes.get(nm)
        if a is None or nm.startswith(".") or nm in ("position", "sharp_face", "material_index", keep):
            continue
        try:
            me.attributes.remove(a)
        except Exception:  # noqa: BLE001
            pass
    print("ATTRS", o.name, [a.name for a in me.attributes if not a.name.startswith(".")])
    me.materials.clear()
    mat = bpy.data.materials.new("MAT_" + o.name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes["Principled BSDF"]
    n = o.name.lower()
    bsdf.inputs["Roughness"].default_value = 0.15 if n.endswith("eyes") else 0.45 if "hair" in n else 0.55 if any(k in n for k in ("head", "body", "gums", "tongue")) else 0.8
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.5 if n.endswith("eyes") else 0.3
    if o.name in TEX:
        tn = mat.node_tree.nodes.new("ShaderNodeTexImage")
        tn.image = TEX[o.name]
        mat.node_tree.links.new(tn.outputs["Color"], bsdf.inputs["Base Color"])
    me.materials.append(mat)
    w.parent = ao
    mod = w.modifiers.new("Armature", "ARMATURE")
    mod.object = ao
    WEB.append((o, w))

# Arms down to her sides: the pose becomes the rest pose (and the meshes follow it).
for s, sg in (("Left", 1), ("Right", -1)):
    pb = ao.pose.bones[s + "Arm"]
    a = P[s + "Arm"]
    cur = (P[s + "Hand"] - a).normalized()
    want = Vector((0.2 * sg, -0.05, -1)).normalized()
    qw = cur.rotation_difference(want)
    R = ao.data.bones[s + "Arm"].matrix_local.to_3x3()
    pb.rotation_mode = "QUATERNION"
    pb.rotation_quaternion = (R.inverted() @ qw.to_matrix() @ R).to_quaternion()
vl.update()
dg = bpy.context.evaluated_depsgraph_get()
for o, w in WEB:
    e = w.evaluated_get(dg)
    a = np.empty(len(e.data.vertices) * 3, "f4")
    e.data.vertices.foreach_get("co", a)
    w.data.vertices.foreach_set("co", a)
    w.data.update()
posed = {pb.name: pb.matrix.copy() for pb in ao.pose.bones}
for x in vl.objects:
    x.select_set(False)
vl.objects.active = ao
ao.select_set(True)
bpy.ops.object.mode_set(mode="EDIT")
for eb in ad.edit_bones:
    eb.matrix = posed[eb.name]
bpy.ops.object.mode_set(mode="OBJECT")
for pb in ao.pose.bones:
    pb.rotation_quaternion = (1, 0, 0, 0)
    pb.location = (0, 0, 0)

# Morph targets on top of the new rest.
morphs = {}
for o, w in WEB:
    D = DELTAS[o.name]
    if len(D) <= 1:
        continue
    base = np.empty(len(w.data.vertices) * 3, "f4")
    w.data.vertices.foreach_get("co", base)
    w.shape_key_add(name="Basis", from_mix=False)
    for t in TARGETS:
        if t not in D:
            continue
        k = w.shape_key_add(name=t, from_mix=False)
        k.data.foreach_set("co", (base.reshape(-1, 3) + D[t]).ravel())
    morphs[w.name] = [t for t in TARGETS if t in D]
report["morphs"] = morphs

for o in parts:
    o.hide_render = True
    o.hide_set(True)
for o in scene.objects:
    if o.type == "MESH" and o.name not in [w.name for _, w in WEB]:
        o.hide_render = True
tris = {w.name: sum(len(p.vertices) - 2 for p in w.data.polygons) for _, w in WEB}
report["triangles"] = tris
report["triangles_total"] = sum(tris.values())
print("TRIANGLES", report["triangles_total"], json.dumps(tris))

# ── 5. check stills (Cycles on the CPU) and the export ──
scene.cycles.samples = 24
scene.render.resolution_x, scene.render.resolution_y = 480, 480
scene.render.film_transparent = False
cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
scene.collection.objects.link(cam)
scene.camera = cam
sun = bpy.data.objects.new("key", bpy.data.lights.new("key", "SUN"))
sun.data.energy = 3.5
sun.rotation_euler = (math.radians(50), 0, math.radians(-20))
scene.collection.objects.link(sun)
if scene.world is None:
    scene.world = bpy.data.worlds.new("w")
scene.world.use_nodes = False
scene.world.color = (0.55, 0.57, 0.6)
headp = P["head"]


def keys(vals):
    for _, w in WEB:
        if w.data.shape_keys:
            for kb in w.data.shape_keys.key_blocks[1:]:
                kb.value = vals.get(kb.name, 0.0)


def shot(name, full=False):
    if full:
        cam.data.lens = 50
        cam.location = (0, -4.2, hz * 0.52)
        scene.render.resolution_x, scene.render.resolution_y = 360, 640
    else:
        cam.data.lens = 85
        cam.location = (0, -0.95, headp.z + 0.06)
        scene.render.resolution_x, scene.render.resolution_y = 400, 400
    cam.rotation_euler = (math.radians(90), 0, 0)
    scene.render.filepath = os.path.join(REN, name + ".png")
    bpy.ops.render.render(write_still=True)


keys({})
shot("00_full", full=True)
for t in ["viseme_sil", "viseme_aa", "viseme_E", "viseme_I", "viseme_O", "viseme_U", "viseme_PP", "viseme_FF", "viseme_TH", "viseme_SS", "viseme_CH", "mouthSmile", "eyeBlinkLeft", "browUp"]:
    v = {t: 1.0}
    if t == "eyeBlinkLeft":
        v["eyeBlinkRight"] = 1.0
    keys(v)
    shot("face_" + t)
keys({})

for x in vl.objects:
    x.select_set(False)
ao.select_set(True)
for _, w in WEB:
    w.select_set(True)
bpy.ops.export_scene.gltf(
    filepath=OUT,
    export_format="GLB",
    use_selection=True,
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
with open(os.path.join(REN, "report.json"), "w") as f:
    json.dump(report, f, indent=1)
print("WROTE", OUT, os.path.getsize(OUT))
