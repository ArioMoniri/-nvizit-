"""Third look at the Rain rig (CI only): the face's master controls (by control shape), the face actions and the
controls that drive them, and test renders of the face with each master control moved, to read its axes."""
import bpy, math, os, sys
OUT = sys.argv[sys.argv.index("--") + 1] if "--" in sys.argv else "/tmp/rainface"
os.makedirs(OUT, exist_ok=True)
arm = bpy.data.objects["RIG-rain"]
WANT = ("WGT_Jaw", "WGT_Mouth", "WGT_Mouth_Top", "WGT_Mouth_Bottom", "WGT_Eyelid_Upper", "WGT_Eyelid_Lower", "WGT_Eyebrow.L", "WGT_Eyebrow.R",
        "WGT_Eye_Direct", "WGT_Eye_Target", "WGT_Eyes_Target", "WGT_MSTR-Head_Lower", "WGT_MSTR-Head_Upper", "WGT_Nose_Master", "WGT_Head_Target")
masters = []
for pb in arm.pose.bones:
    if pb.custom_shape and pb.custom_shape.name in WANT:
        b = pb.bone
        masters.append(pb.name)
        print(f"MST {pb.name!r} shape={pb.custom_shape.name} parent={b.parent.name if b.parent else None} rotmode={pb.rotation_mode} head={tuple(round(v,4) for v in b.head_local)} hidden={b.hide} cols={[c.name for c in b.collections]}")
for pb in arm.pose.bones:
    n = pb.name
    if any(k in n for k in ("Jaw", "Mouth", "Lips", "Lip_Corner", "Smile", "Tongue")) and not n.startswith(("DEF", "MCH", "ORG", "BB-", "P-", "TAN", "AIM", "STR", "GRP", "P-")):
        print(f"MOUTHCTL {n!r} shape={pb.custom_shape.name if pb.custom_shape else None} rotmode={pb.rotation_mode}")
seen = {}
for pb in arm.pose.bones:
    for c in pb.constraints:
        if c.type == "ACTION" and c.action:
            k = (c.action.name, c.subtarget, c.transform_channel, round(c.min, 4), round(c.max, 4), c.frame_start, c.frame_end, c.target_space)
            seen[k] = seen.get(k, 0) + 1
for k, n in sorted(seen.items()):
    print("ACTC", k, "bones", n)

# ── test renders: front view of the face, Cycles on the CPU, small ──
scene = bpy.context.scene
scene.render.engine = "CYCLES"
scene.cycles.device = "CPU"
scene.cycles.samples = 24
scene.render.resolution_x = scene.render.resolution_y = 360
scene.render.film_transparent = False
for ob in bpy.data.objects:
    if ob.type == "MESH":
        for m in ob.modifiers:
            if m.type == "SUBSURF":
                m.render_levels = 1
cam_data = bpy.data.cameras.new("cam")
cam_data.lens = 85
cam = bpy.data.objects.new("cam", cam_data)
scene.collection.objects.link(cam)
cam.location = (0, -1.25, 1.42)
cam.rotation_euler = (math.radians(90), 0, 0)
scene.camera = cam
light = bpy.data.objects.new("key", bpy.data.lights.new("key", "SUN"))
light.data.energy = 3.5
light.rotation_euler = (math.radians(50), 0, math.radians(-20))
scene.collection.objects.link(light)
if scene.world is None:
    scene.world = bpy.data.worlds.new("w")
scene.world.color = (0.6, 0.6, 0.62)

def shot(name):
    scene.render.filepath = os.path.join(OUT, name + ".png")
    bpy.ops.render.render(write_still=True)

def reset():
    for pb in arm.pose.bones:
        pb.location = (0, 0, 0)
        pb.rotation_quaternion = (1, 0, 0, 0)
        pb.rotation_euler = (0, 0, 0)
        pb.scale = (1, 1, 1)

reset(); shot("00_rest")
tests = []
for n in masters:
    pb = arm.pose.bones[n]
    if pb.custom_shape.name in ("WGT_Jaw", "WGT_Mouth", "WGT_Mouth_Top", "WGT_Mouth_Bottom"):
        tests += [(n, "rx+", ("rot", 0, 0.35)), (n, "rx-", ("rot", 0, -0.35)), (n, "lz+", ("loc", 2, 0.012)), (n, "lz-", ("loc", 2, -0.012)), (n, "ly+", ("loc", 1, 0.012)), (n, "lx+", ("loc", 0, 0.012)), (n, "sx+", ("scale", 0, 1.4))]
for i, (n, tag, (kind, ax, v)) in enumerate(tests[:40]):
    reset()
    pb = arm.pose.bones[n]
    if kind == "rot":
        if pb.rotation_mode == "QUATERNION":
            e = [0, 0, 0]; e[ax] = v
            import mathutils
            pb.rotation_quaternion = mathutils.Euler(e).to_quaternion()
        else:
            r = list(pb.rotation_euler); r[ax] = v; pb.rotation_euler = r
    elif kind == "loc":
        l = list(pb.location); l[ax] = v; pb.location = l
    else:
        s = list(pb.scale); s[ax] = v; pb.scale = s
    shot(f"{i+1:02d}_{n.replace('.', '_')}_{tag}")
print("RENDERS", sorted(os.listdir(OUT)))
