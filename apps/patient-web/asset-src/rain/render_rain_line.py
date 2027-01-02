"""
Rain offline line render (demo, CI only; Rain Rig © Blender Foundation, CC BY 4.0): one spoken line rendered at film
quality from the FULL rig (subdivision, her own layered materials with subsurface skin), to measure the offline path
of a "pro 3D host": known lines rendered offline and played as video.

  blender -b -y rain_rig.blend --python render_rain_line.py -- timeline.json out/ CHUNK CHUNKS ENGINE SAMPLES

- Mouth: the line's viseme timeline (line_timeline.mjs) drives the rig's own face controls (jaw, lip corners, lip
  rolls), the same control mixes the web bake uses; keyed on every frame.
- Motion layers, every one a function of time (seconds), never of frame count: breathing, blinks (random 2.5-6 s,
  plus some at phrase starts), eye saccades, a head sway with a small nod and brow lift at each phrase start, a slow
  weight shift, and a lagged spring on the hair controls (secondary motion).
- Look: three-point lighting (warm key, cool fill, rim), a soft backdrop, depth of field on the eyes, motion blur.
- Writes frames CHUNK of CHUNKS (PNG) and timing.json (seconds per frame).
"""
import json
import math
import os
import random
import re
import sys
import time

import bpy
import numpy as np
from mathutils import Euler, Vector

argv = sys.argv[sys.argv.index("--") + 1 :]
TL = json.load(open(argv[0]))
OUT = argv[1]
CHUNK, CHUNKS = int(argv[2]), int(argv[3])
ENGINE = argv[4] if len(argv) > 4 else "CYCLES"
SAMPLES = int(argv[5]) if len(argv) > 5 else 64
FPS = TL["fps"]
os.makedirs(os.path.join(OUT, "frames"), exist_ok=True)

scene = bpy.context.scene
vl = bpy.context.view_layer
arm = bpy.data.objects["RIG-rain"]
if arm.animation_data:
    arm.animation_data.action = None
PB = arm.pose.bones
log = {}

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
HEAD = bpy.data.objects["GEO-rain_head"]
snap = {pb.name: (pb.location.copy(), pb.rotation_quaternion.copy(), pb.rotation_euler.copy()) for pb in PB}


def restore(names=None):
    for pb in PB if names is None else [PB[n] for n in names if n in PB]:
        l, q, e = snap[pb.name]
        pb.location, pb.rotation_quaternion, pb.rotation_euler = l, q, e


def add_loc(bone, axis, val):
    pb = PB.get(bone)
    if pb is not None:
        l = pb.location.copy()
        l[axis] += val
        pb.location = l


def add_rot(bone, axis, val):
    pb = PB.get(bone)
    if pb is None:
        return
    e = [0.0, 0.0, 0.0]
    e[axis] = val
    if pb.rotation_mode == "QUATERNION":
        pb.rotation_quaternion = pb.rotation_quaternion @ Euler(e).to_quaternion()
    elif pb.rotation_mode != "AXIS_ANGLE":
        r = pb.rotation_euler.copy()
        r[axis] += val
        pb.rotation_euler = r


def head_coords():
    vl.update()
    dg = bpy.context.evaluated_depsgraph_get()
    me = HEAD.evaluated_get(dg).data
    a = np.empty(len(me.vertices) * 3, "f4")
    me.vertices.foreach_get("co", a)
    M = np.array(HEAD.matrix_world, "f4")
    return a.reshape(-1, 3) @ M[:3, :3].T + M[:3, 3]


def bone_world(n, tail=False):
    b = arm.data.bones[n]
    return arm.matrix_world @ (b.tail_local if tail else b.head_local)


def pose_world(n):
    vl.update()
    return arm.matrix_world @ PB[n].head


# ── the face controls: same atoms and mixes as build_rain.py, signs measured here the same way ──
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
TARGETS = {
    "PP": {"RL": 0.3, "RU": 0.3, "P": 0.2},
    "FF": {"J": 0.12, "RL": 0.85, "W": 0.1},
    "TH": {"J": 0.25, "W": 0.2},
    "DD": {"J": 0.3, "W": 0.25},
    "kk": {"J": 0.4, "W": 0.2},
    "CH": {"J": 0.22, "P": 0.6, "RU": -0.25, "RL": -0.2},
    "SS": {"J": 0.1, "W": 0.5, "S": 0.15},
    "nn": {"J": 0.2, "W": 0.2},
    "RR": {"J": 0.25, "P": 0.5},
    "aa": {"J": 1.0, "W": 0.1},
    "E": {"J": 0.45, "W": 0.7, "S": 0.2},
    "I": {"J": 0.3, "W": 0.9, "S": 0.25},
    "O": {"J": 0.6, "P": 0.8},
    "U": {"J": 0.3, "P": 1.0, "RU": -0.15, "RL": -0.15},
}
FACE_BONES = sorted({b for a in ATOMS.values() for b, *_ in a["ctl"]})

# Sign calibration on the cage (subdivision off for speed), then the authored levels come back.
levels = {}
for o in scene.objects:
    if o.type == "MESH":
        for m in o.modifiers:
            if m.type == "SUBSURF":
                levels[(o.name, m.name)] = (m.levels, m.render_levels)
for m in HEAD.modifiers:
    if m.type == "SUBSURF":
        m.levels = 0
restore()
H0 = head_coords()
near = lambda p: int(np.argmin(((H0 - np.array(p, "f4")) ** 2).sum(1)))
LM = {k: near(bone_world(b)) for k, b in {
    "cornerL": "ACT-Lips_Corner.L", "cornerR": "ACT-Lips_Corner.R", "upperOut": "BB-Lip_Top_Top.M", "lowerOut": "BB-Lip_Bot_Bot.M",
    "lidUpL": "ACT-Eyelid_Upper.L", "lidLoL": "ACT-Eyelid_Lower.L", "lidUpR": "ACT-Eyelid_Upper.R", "lidLoR": "ACT-Eyelid_Lower.R",
    "browL": "MSTR-Eyebrow.L"}.items()}


def metrics(H):
    g = lambda k: H[LM[k]]
    return {
        "width": float(np.linalg.norm(g("cornerL") - g("cornerR"))), "cornerZ": float((g("cornerL")[2] + g("cornerR")[2]) / 2),
        "open": float(g("upperOut")[2] - g("lowerOut")[2]), "upperY": float(g("upperOut")[1]), "lowerY": float(g("lowerOut")[1]),
        "lidL": float(g("lidUpL")[2] - g("lidLoL")[2]), "lidR": float(g("lidUpR")[2] - g("lidLoR")[2]),
        "lidLoZ": float((g("lidLoL")[2] + g("lidLoR")[2]) / 2), "browZ": float(g("browL")[2]),
    }


def apply_atoms(w):
    for k, v in w.items():
        a = ATOMS[k]
        for bone, kind, axis, mirror in a["ctl"]:
            (add_loc if kind == "loc" else add_rot)(bone, axis, a["sign"] * a["amp"] * v * mirror)


M0 = metrics(H0)
for k, a in ATOMS.items():
    a["sign"] = 1.0
    restore(FACE_BONES)
    apply_atoms({k: 1.0})
    d = metrics(head_coords())[a["metric"]] - M0[a["metric"]]
    if k != "J" and d * a["want"] < 0:
        a["sign"] = -1.0
for k, lid in (("BL", "lidL"), ("BR", "lidR")):
    a = ATOMS[k]
    restore(FACE_BONES)
    apply_atoms({k: 1.0})
    drop = M0[lid] - metrics(head_coords())[lid]
    if drop > 1e-5:
        a["amp"] = min(0.04, a["amp"] * (M0[lid] * 0.95) / drop)
restore()
log["atoms"] = {k: {"sign": a["sign"], "amp": round(a["amp"], 5)} for k, a in ATOMS.items()}
print("ATOMS", json.dumps(log["atoms"]))
for o in scene.objects:
    if o.type == "MESH":
        for m in o.modifiers:
            if (o.name, m.name) in levels:
                m.levels, m.render_levels = levels[(o.name, m.name)]

# ── body controls, found by name ──
names = [pb.name for pb in PB]


def first(cands, rx=None):
    for c in cands:
        if c in PB:
            return c
    if rx:
        for n in names:
            if re.search(rx, n):
                return n
    return None


BONES = {
    "head": first(["FK-Head", "MSTR-Head"], r"^(FK|MSTR|CTR)-Head$"),
    "neck": first(["FK-Neck", "MSTR-Neck"], r"^(FK|MSTR|CTR)-Neck"),
    "chest": first(["FK-Chest", "MSTR-Chest", "FK-Spine3", "FK-Spine_3"], r"^(FK|MSTR|CTR)-(Chest|Spine.?3|Ribcage)"),
    "torso": first(["MSTR-Torso", "TORSO", "MSTR-Hips", "FK-Hips"], r"^(MSTR|CTR|FK)-(Torso|Hips|Pelvis|Body)"),
    "eyes": first(["TGT-Eyes", "MSTR-Eyes"], r"^(TGT|MSTR)-Eyes?$"),
    "armL": first(["FK-Upperarm.L"]),
    "armR": first(["FK-Upperarm.R"]),
}
HAIR = [n for n in names if re.search(r"(?i)(pony|hair|strand)", n) and re.match(r"^(FK|CTR|MSTR|TWK)-", n)][:8]
log["bones"] = BONES
log["hair"] = HAIR
log["body_candidates"] = [n for n in names if re.match(r"^(FK|MSTR|CTR|IK|TGT|ROOT|TORSO|P)-", n) and re.search(r"(?i)(torso|chest|spine|hip|pelvis|neck|root|body|eye|shoulder|clav)", n)][:60]
print("BONES", json.dumps(log["bones"]), "HAIR", HAIR)
print("BODY CANDIDATES", log["body_candidates"])


# Arms down to her sides: find the axis and sign of the upper-arm rotation that lowers each hand most.
def lower_arm(side):
    bone = BONES["arm" + side]
    hand = first(["DEF-Hand." + side, "ORG-Hand." + side], r"^DEF-Hand\." + side)
    if not bone or not hand:
        return None
    z0 = pose_world(hand).z
    best = (0.0, None)
    for axis in (0, 1, 2):
        for sign in (1, -1):
            restore([bone])
            add_rot(bone, axis, sign * 1.0)
            dz = z0 - pose_world(hand).z
            if dz > best[0]:
                best = (dz, (axis, sign))
    restore([bone])
    if best[1] is None or best[0] < 0.1:
        return None
    axis, sign = best[1]
    # Search the angle that brings the hand near hip height (about 1.1 rad for a T pose, less for an A pose).
    lo, hi, tgt = 0.0, 1.6, None
    hip = bone_world(first(["DEF-Thigh1." + side, "DEF-Thigh." + side], r"^DEF-Thigh.*\." + side) or hand).z
    for _ in range(14):
        mid = (lo + hi) / 2
        restore([bone])
        add_rot(bone, axis, sign * mid)
        if pose_world(hand).z > hip - 0.05:
            lo = mid
        else:
            hi = mid
        tgt = mid
    restore([bone])
    return (axis, sign * tgt * 0.92)


ARMS = {s: lower_arm(s) for s in ("L", "R")}
log["arms"] = ARMS
print("ARMS", ARMS)

# ── the motion layers (all functions of time t in seconds) ──
rng = random.Random(7)
DUR = len(TL["frames"]) / FPS
blinks, t = [], 0.6
while t < DUR:
    blinks.append(t)
    t += rng.uniform(2.5, 6.0)
for p in TL["phrases"]:
    if rng.random() < 0.35:
        blinks.append(max(0.0, p - 0.08))
saccades, t = [], 0.0
while t < DUR:
    saccades.append((t, rng.uniform(-1, 1), rng.uniform(-0.6, 0.6)))
    t += rng.uniform(0.7, 2.2)
shifts, t, side = [], 2.0, 1
while t < DUR:
    shifts.append((t, side))
    side = -side
    t += rng.uniform(6.0, 9.0)


def smooth(x):
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def blink_at(t):
    v = 0.0
    for b in blinks:
        d = t - b
        if 0 <= d < 0.06:
            v = max(v, smooth(d / 0.06))
        elif 0.06 <= d < 0.09:
            v = 1.0
        elif 0.09 <= d < 0.21:
            v = max(v, 1 - smooth((d - 0.09) / 0.12))
    return v


def bump(t, starts, rise, fall):
    v = 0.0
    for s in starts:
        d = t - s
        if 0 <= d < rise:
            v = max(v, smooth(d / rise))
        elif rise <= d < rise + fall:
            v = max(v, 1 - smooth((d - rise) / fall))
    return v


def gaze_at(t):
    x = y = 0.0
    for i, (s, gx, gy) in enumerate(saccades):
        if t >= s:
            k = smooth((t - s) / 0.045)  # a saccade takes ~40 ms
            px, py = (saccades[i - 1][1], saccades[i - 1][2]) if i else (0.0, 0.0)
            x, y = px + (gx - px) * k, py + (gy - py) * k
    return x * 0.6, y * 0.6  # mostly at the camera while she talks


def shift_at(t):
    v = 0.0
    for s, sd in shifts:
        v = v + (sd - v) * smooth((t - s) / 1.4)
    return v


eyes_dist = None
if BONES["eyes"]:
    eyes_dist = (bone_world(BONES["eyes"]) - (bone_world("MSTR-Eye.L") + bone_world("MSTR-Eye.R")) / 2).length if "MSTR-Eye.L" in PB else 0.5

touched = set(FACE_BONES) | {b for b in BONES.values() if b} | set(HAIR)
spring = {"x": 0.0, "v": 0.0, "z": 0.0, "vz": 0.0}
prev_head = (0.0, 0.0)
frames = TL["frames"]
N = len(frames)
for f in range(N):
    t = f / FPS
    fr = frames[f]
    restore(list(touched))
    # mouth
    aw = {}
    for v, w in fr["w"].items():
        for k, x in TARGETS.get(v, {}).items():
            aw[k] = aw.get(k, 0.0) + w * x
    talk = sum(fr["w"].values())
    aw["J"] = aw.get("J", 0.0) * (0.85 + 0.3 * fr["loud"])
    # face: a warm baseline smile, brows up at phrase starts, blinks, a little squint with the smile
    ph = bump(t, TL["phrases"], 0.15, 0.6)
    aw["S"] = aw.get("S", 0.0) + 0.18 - 0.08 * talk
    aw["W"] = aw.get("W", 0.0) + 0.06
    aw["BU"] = 0.45 * ph + 0.12 * fr["loud"]
    aw["SQ"] = 0.15
    b = blink_at(t)
    aw["BL"] = aw["BR"] = b
    apply_atoms(aw)
    # head: slow sway (sum of incommensurate sines), a small nod at each phrase start
    hx = 0.018 * math.sin(2 * math.pi * 0.21 * t + 0.4) + 0.008 * math.sin(2 * math.pi * 0.53 * t) - 0.04 * bump(t, [p + 0.05 for p in TL["phrases"]], 0.12, 0.35)
    hz = 0.025 * math.sin(2 * math.pi * 0.13 * t + 1.1) + 0.01 * math.sin(2 * math.pi * 0.37 * t)
    hy = 0.02 * math.sin(2 * math.pi * 0.09 * t + 2.0)
    if BONES["head"]:
        add_rot(BONES["head"], 0, hx)
        add_rot(BONES["head"], 2, hz)
        add_rot(BONES["head"], 1, hy)
    # breathing (~14 breaths a minute) on the chest, a slow weight shift on the torso
    br = math.sin(2 * math.pi * 0.23 * t)
    if BONES["chest"]:
        add_rot(BONES["chest"], 0, 0.012 * br)
    sh = shift_at(t)
    if BONES["torso"]:
        add_loc(BONES["torso"], 0, 0.012 * sh)
        add_rot(BONES["torso"], 1, -0.02 * sh)
    # arms at her sides, breathing a little
    for s in ("L", "R"):
        if ARMS[s]:
            axis, ang = ARMS[s]
            add_rot(BONES["arm" + s], axis, ang + 0.01 * br)
    # eyes: saccades
    if BONES["eyes"] and eyes_dist:
        gx, gy = gaze_at(t)
        add_loc(BONES["eyes"], 0, gx * eyes_dist * math.tan(math.radians(3)))
        add_loc(BONES["eyes"], 2, gy * eyes_dist * math.tan(math.radians(3)))
    # hair: a damped spring driven by the head's angular velocity (secondary motion)
    dx, dz = (hx - prev_head[0]) * FPS, (hz - prev_head[1]) * FPS
    prev_head = (hx, hz)
    dt = 1 / FPS
    for key, vkey, drive in (("x", "v", dx), ("z", "vz", dz)):
        w0 = 2 * math.pi * 1.6
        a = -w0 * w0 * spring[key] - 2 * 0.35 * w0 * spring[vkey] - drive * 6.0
        spring[vkey] += a * dt
        spring[key] += spring[vkey] * dt
    for i, hb in enumerate(HAIR):
        add_rot(hb, 0, 0.5 * spring["x"] * (1 + 0.3 * i))
        add_rot(hb, 2, 0.5 * spring["z"] * (1 + 0.3 * i))
    for n in touched:
        pb = PB.get(n)
        if pb is None:
            continue
        pb.keyframe_insert("location", frame=f + 1)
        pb.keyframe_insert("rotation_quaternion" if pb.rotation_mode == "QUATERNION" else "rotation_euler", frame=f + 1)
scene.frame_start, scene.frame_end = 1, N
scene.render.fps = FPS
print("KEYED", N, "frames", len(touched), "bones")

# ── camera and the three-point lighting ──
scene.frame_set(1)
headw = bone_world(first(["DEF-Head"], r"^DEF-Head") or "FK-Head")
headtop = bone_world(first(["DEF-Head"], r"^DEF-Head") or "FK-Head", tail=True)
eye = (bone_world("MSTR-Eye.L") + bone_world("MSTR-Eye.R")) / 2 if "MSTR-Eye.L" in PB else headw + Vector((0, 0, 0.08))
scene.render.resolution_x, scene.render.resolution_y = 1080, 1920
scene.render.resolution_percentage = 100
cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
scene.collection.objects.link(cam)
scene.camera = cam
cd = cam.data
cd.sensor_fit = "VERTICAL"
cd.sensor_height = 24
cd.lens = 70
H = max(0.9, (headtop.z - eye.z) * 2 + 0.75)  # head to about the waist
fov = 2 * math.atan(12 / cd.lens)
dist = (H / 2) / math.tan(fov / 2)
centre_z = headtop.z + 0.08 - H / 2
cam.location = (eye.x, eye.y - dist, eye.z - 0.03)
cam.rotation_euler = (math.radians(90) + math.atan2(eye.z - 0.03 - centre_z, dist), 0, 0)
cd.dof.use_dof = True
cd.dof.focus_distance = dist
cd.dof.aperture_fstop = 2.8
tgt = bpy.data.objects.new("lookat", None)
tgt.location = headw
scene.collection.objects.link(tgt)


def area(name, loc, energy, size, color):
    L = bpy.data.lights.new(name, "AREA")
    L.energy, L.size, L.color = energy, size, color
    L.shape = "DISK"
    o = bpy.data.objects.new(name, L)
    o.location = headw + Vector(loc)
    c = o.constraints.new("TRACK_TO")
    c.target = tgt
    c.track_axis, c.up_axis = "TRACK_NEGATIVE_Z", "UP_Y"
    scene.collection.objects.link(o)
    return o


area("key", (-1.3, -1.7, 0.7), 420, 1.4, (1.0, 0.93, 0.84))
area("fill", (1.6, -1.4, 0.1), 140, 2.0, (0.88, 0.93, 1.0))
area("rim", (0.9, 1.4, 0.9), 380, 0.8, (1.0, 0.97, 0.92))
area("rim2", (-1.0, 1.3, 0.5), 180, 0.8, (0.95, 0.97, 1.0))
bpy.ops.mesh.primitive_plane_add(size=12, location=(eye.x, eye.y + 2.2, eye.z), rotation=(math.radians(90), 0, 0))
back = bpy.context.active_object
bm = bpy.data.materials.new("backdrop")
bm.use_nodes = True
bsdf = bm.node_tree.nodes.get("Principled BSDF")
bsdf.inputs["Base Color"].default_value = (0.62, 0.55, 0.5, 1)
bsdf.inputs["Roughness"].default_value = 0.9
back.data.materials.append(bm)
if scene.world is None:
    scene.world = bpy.data.worlds.new("w")
scene.world.use_nodes = False
scene.world.color = (0.045, 0.043, 0.04)

# ── render settings ──
vs = scene.view_settings
vs.view_transform = "AgX" if "AgX" in [i.identifier for i in vs.bl_rna.properties["view_transform"].enum_items] else "Filmic"
try:
    vs.look = "AgX - Medium High Contrast" if vs.view_transform == "AgX" else "Medium High Contrast"
except TypeError:
    pass
scene.render.use_motion_blur = True
scene.render.motion_blur_shutter = 0.5
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGB"
if ENGINE == "CYCLES":
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = SAMPLES
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.02
    scene.cycles.use_denoising = True
    scene.cycles.max_bounces = 6
    scene.render.use_persistent_data = True
else:
    scene.render.engine = "BLENDER_EEVEE_NEXT"
    scene.eevee.taa_render_samples = SAMPLES

start = 1 + (N * CHUNK) // CHUNKS
end = (N * (CHUNK + 1)) // CHUNKS
times = []
for f in range(start, end + 1):
    scene.frame_set(f)
    scene.render.filepath = os.path.join(OUT, "frames", f"{f:04d}.png")
    t0 = time.time()
    bpy.ops.render.render(write_still=True)
    times.append(round(time.time() - t0, 2))
    print(f"FRAME {f}/{N} {times[-1]}s", flush=True)
log.update({"engine": ENGINE, "samples": SAMPLES, "frames": [start, end], "total_frames": N, "fps": FPS, "seconds_per_frame": times,
            "threads": scene.render.threads, "cpu_count": os.cpu_count()})
json.dump(log, open(os.path.join(OUT, f"timing-{ENGINE.lower()}-{CHUNK:02d}.json"), "w"), indent=1)
print("TIMING", ENGINE, "mean", round(sum(times) / max(1, len(times)), 2), "s/frame over", len(times))
