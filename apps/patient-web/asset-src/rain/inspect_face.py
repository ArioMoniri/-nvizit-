"""Second look at the Rain rig (CI only): the animator's face controls (bones with a control shape) and which
face actions each drives (Action constraints: control, channel, range), so the mouth shapes can be posed."""
import bpy
arm = bpy.data.objects["RIG-rain"]
head_words = ("lip", "mouth", "jaw", "eye", "lid", "brow", "cheek", "teeth", "tongue", "nose", "face", "head", "chin", "sneer", "smile", "neck")
print("== CONTROLS")
for pb in arm.pose.bones:
    if pb.custom_shape is None:
        continue
    n = pb.name
    if not any(w in n.lower() for w in head_words):
        continue
    b = pb.bone
    locks = "".join("L" if x else "-" for x in pb.lock_location) + "/" + "".join("R" if x else "-" for x in pb.lock_rotation)
    print(f"CTL {n!r} shape={pb.custom_shape.name} parent={b.parent.name if b.parent else None} locks={locks} rotmode={pb.rotation_mode} len={b.length:.4f} head={tuple(round(v,4) for v in b.head_local)} layers={[c.name for c in b.collections]}")
print("== ACTION CONSTRAINTS (by action)")
seen = {}
for pb in arm.pose.bones:
    for c in pb.constraints:
        if c.type == "ACTION" and c.action:
            k = (c.action.name, c.subtarget, c.transform_channel, round(c.min, 4), round(c.max, 4), c.frame_start, c.frame_end)
            seen[k] = seen.get(k, 0) + 1
for k, n in sorted(seen.items()):
    print("ACTC", k, "bones", n)
print("== FACE PROPS", {k: arm.pose.bones["Properties_Face"][k] for k in arm.pose.bones["Properties_Face"].keys() if not k.startswith("_") and k != "rigify_parameters"})
print("== DRIVERS on head mesh shape keys")
me = bpy.data.objects["GEO-rain_head"].data
if me.shape_keys and me.shape_keys.animation_data:
    for d in me.shape_keys.animation_data.drivers:
        v = d.driver.variables
        print("DRV", d.data_path, d.driver.type, repr(d.driver.expression)[:80], [(x.name, x.targets[0].bone_target, x.targets[0].transform_type) for x in v][:4])
