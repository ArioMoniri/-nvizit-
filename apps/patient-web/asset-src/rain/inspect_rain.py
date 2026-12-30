"""Lists what is in the Rain rig file (run headless in CI): objects, meshes, shape keys, armature bones and
custom properties, actions and pose assets, materials and images, so the bake can be written against it."""
import bpy, sys

def tri_count(ob):
    me = ob.evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh()
    n = sum(len(p.vertices) - 2 for p in me.polygons)
    ob.evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh_clear()
    return n

print("== FILE", bpy.data.filepath, bpy.app.version_string)
print("== SCENES", [s.name for s in bpy.data.scenes])
print("== COLLECTIONS", [(c.name, len(c.objects)) for c in bpy.data.collections][:80])
for ob in sorted(bpy.data.objects, key=lambda o: o.type):
    extra = ""
    if ob.type == "MESH":
        sk = ob.data.shape_keys.key_blocks if ob.data.shape_keys else []
        extra = f" verts={len(ob.data.vertices)} tris={tri_count(ob) if ob.visible_get() or True else '-'} mods={[m.type for m in ob.modifiers]} shapekeys={len(sk)} mats={[m.name for m in ob.data.materials if m]} hidden={ob.hide_render}"
        if len(sk): extra += " SK:" + ",".join(k.name for k in sk)[:600]
    if ob.type == "ARMATURE":
        extra = f" bones={len(ob.data.bones)} props={list(ob.keys())[:40]}"
    print(f"OB {ob.type:9s} {ob.name!r} parent={ob.parent.name if ob.parent else None}{extra}")
for arm in [o for o in bpy.data.objects if o.type == "ARMATURE"]:
    names = [b.name for b in arm.pose.bones]
    face = [n for n in names if any(k in n.lower() for k in ("lip", "mouth", "jaw", "eye", "lid", "brow", "cheek", "teeth", "tongue", "nose", "face"))]
    print(f"== ARM {arm.name} face-ish bones ({len(face)}):", face[:400])
    for pb in arm.pose.bones:
        ks = [k for k in pb.keys() if not k.startswith("_")]
        if ks: print("  PB-PROPS", pb.name, ks[:20])
print("== ACTIONS", len(bpy.data.actions))
for a in bpy.data.actions:
    print("  ACT", repr(a.name), "asset" if a.asset_data else "", "frames", tuple(a.frame_range), "curves", len(getattr(a, "fcurves", []) or []))
print("== IMAGES", [(i.name, tuple(i.size), i.filepath) for i in bpy.data.images][:80])
print("== MATERIALS", [m.name for m in bpy.data.materials][:80])
print("== TEXTS", [t.name for t in bpy.data.texts])
for t in bpy.data.texts:
    if any(k in t.name.lower() for k in ("readme", "license", "info", "credit")):
        print("---- TEXT", t.name); print(t.as_string()[:3000])
