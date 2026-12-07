"""Soft animated-film look on top of the prototype's low-poly models.

The prototype builds everything from flat-shaded boxes, cones and spheres. Here each
character mesh is welded, bevelled and subdivided so its edges read as soft, rounded
forms, shaded smooth, and given cloth-like sheen and a little subsurface on skin and
snow. Village houses and trees get a smaller bevel so they stay crisp but not knife-edged.
Close-ups get a shallow depth of field focused on Santa's head.
"""
import os, math, bmesh, bpy
from mathutils import Vector

SOFT = float(os.environ.get('SANTA_SOFT', '1'))

def _weld(me):
    bm = bmesh.new(); bm.from_mesh(me)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-4)
    bm.to_mesh(me); bm.free()

def _min_dim(me):
    if not me.vertices: return 0
    xs = [v.co for v in me.vertices]
    lo = Vector((min(c.x for c in xs), min(c.y for c in xs), min(c.z for c in xs)))
    hi = Vector((max(c.x for c in xs), max(c.y for c in xs), max(c.z for c in xs)))
    d = hi - lo; return min(x for x in d if x > 1e-5) if any(x > 1e-5 for x in d) else 0

def _is_emission(ob):
    m = ob.active_material
    return m is not None and m.node_tree.nodes.get('Principled BSDF') is None

def soften(ob, bevel_frac, subsurf):
    me = ob.data
    if len(me.polygons) == 0 or _is_emission(ob): return
    _weld(me)
    md = _min_dim(me)
    if md <= 0: return
    if subsurf and len(me.vertices) > 8:
        # already a curved primitive (capsule, sphere, cylinder): bevelling its many
        # facets leaves stripes, so just let subdivision round it out
        ss = ob.modifiers.new('round', 'SUBSURF'); ss.levels = 1; ss.render_levels = subsurf
        me.shade_smooth(); return
    bv = ob.modifiers.new('bevel', 'BEVEL'); bv.width = md * bevel_frac * SOFT
    bv.segments = 3 if subsurf else 2; bv.limit_method = 'ANGLE'; bv.angle_limit = math.radians(35)
    bv.harden_normals = False; bv.use_clamp_overlap = True
    if subsurf:
        ss = ob.modifiers.new('round', 'SUBSURF'); ss.levels = 1; ss.render_levels = subsurf
    me.shade_smooth()
    if not subsurf and hasattr(me, 'set_sharp_from_angle'): me.set_sharp_from_angle(angle=math.radians(40))

def _near(c, ref, tol=0.03): return all(abs(a - b) < tol for a, b in zip(c, ref))
SKIN = (0.863, 0.546, 0.371); CHEEK = (0.784, 0.323, 0.238); WHITE = (0.905, 0.880, 0.823); RED = (0.565, 0.023, 0.028)

def materials():
    for m in bpy.data.materials:
        if not m.node_tree or m.get('char'): continue
        b = m.node_tree.nodes.get('Principled BSDF')
        if b is None: continue
        c = tuple(b.inputs['Base Color'].default_value)[:3]
        b.inputs['Roughness'].default_value = max(0.45, min(0.75, b.inputs['Roughness'].default_value))
        b.inputs['Sheen Weight'].default_value = 0.35; b.inputs['Sheen Roughness'].default_value = 0.45
        b.inputs['Sheen Tint'].default_value = (1, 1, 1, 1)
        if _near(c, SKIN) or _near(c, CHEEK):  # warm skin
            b.inputs['Subsurface Weight'].default_value = 0.35; b.inputs['Subsurface Scale'].default_value = 0.04
            b.inputs['Subsurface Radius'].default_value = (1.0, 0.35, 0.2)
        elif _near(c, WHITE):  # fur trim and snow
            b.inputs['Subsurface Weight'].default_value = 0.25; b.inputs['Subsurface Scale'].default_value = 0.05
            b.inputs['Subsurface Radius'].default_value = (0.6, 0.8, 1.0)
        if _near(c, RED):  # velvet suit, sleigh lacquer keeps its own roughness
            b.inputs['Sheen Weight'].default_value = 0.6

def apply():
    for ob in bpy.data.objects:
        if ob.type != 'MESH' or ob.get('kind') != 'mesh' or ob.get('overlay') or ob.get('replaced'): continue
        p = ob.name
        if p.startswith('SleighRig/Gifts'):
            soften(ob, 0.08, 0)  # parcels keep crisp corners, just eased
        elif p.startswith('Group/Reindeer'):
            soften(ob, 0.22, 2)
        elif p.startswith('SleighRig'):
            soften(ob, 0.22, 2)
        elif p.startswith('Village'):
            soften(ob, 0.06, 0)
    materials()
    cam = bpy.context.scene.camera.data; cam.dof.use_dof = False

def focus(sc):
    """Shallow focus on Santa's head when the camera is close to him."""
    head = next((o for o in bpy.data.objects if o.name.endswith('Torso/Head/Mesh')), None)
    cam = sc.camera
    if head is None: return
    d = (head.matrix_world.translation - cam.matrix_world.translation).length
    on = d < float(os.environ.get('SANTA_DOF_D', '9'))
    print(f'focus d={d:.2f} dof={on}')
    cam.data.dof.use_dof = on
    if on: cam.data.dof.focus_distance = d; cam.data.dof.aperture_fstop = float(os.environ.get('SANTA_FSTOP', '1.0'))
