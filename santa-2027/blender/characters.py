"""New, properly modelled Santa, sleigh and reindeer for the Blender version.

The prototype's characters are a handful of spheres, boxes and 7-sided cylinders. Here each
moving part of the rig (Santa's torso, head, hat and arms; the sleigh; each reindeer's body,
head and four legs) gets new geometry built in that part's own local frame (three.js axes:
forward +X, up +Y, right +Z, 1 unit ~ 0.5 m), hung on an empty that follows the part's exported
world-matrix track, so the motion and timing are exactly the approved ones.

Organic shapes (body, beard, reindeer barrel and head) are metaball unions converted to meshes;
limbs, hat, antlers and runners are swept tubes; fur gets a noise displacement and bump.
The googly eyes, star eyes, tongue, halo stars and gifts are the prototype's own and are kept.
"""
import os, math, json, bmesh, bpy
import numpy as np
from mathutils import Vector, Matrix, Quaternion, Euler

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data')
C = Matrix(((1, 0, 0, 0), (0, 0, -1, 0), (0, 1, 0, 0), (0, 0, 0, 1)))
G = json.load(open(os.path.join(DATA, 'groups.json')))
GM = np.fromfile(os.path.join(DATA, 'groups_m.bin'), np.float32).reshape(G['nf'], len(G['groups']), 16)
GV = np.fromfile(os.path.join(DATA, 'groups_v.bin'), np.uint8).reshape(G['nf'], len(G['groups']))
EMPTIES = {}   # group index -> empty
PARTS = []     # (object, group index)
MB_RES = float(os.environ.get('SANTA_MBRES', '0.022'))

# ---------------------------------------------------------------- materials
MAT = {}
def _bsdf(name, base, rough=0.5, metal=0.0, sheen=0.0, sheen_tint=(1, 1, 1), sss=0.0, sss_r=(1, .4, .25), sss_s=0.05,
          coat=0.0, coat_r=0.1, bump=0.0, bump_scale=60.0, emit=None, emit_s=0.0):
    m = bpy.data.materials.new('CH_' + name); m['char'] = 1
    nt = m.node_tree; N = nt.nodes; b = N.get('Principled BSDF')
    b.inputs['Base Color'].default_value = (*base, 1); b.inputs['Roughness'].default_value = rough
    b.inputs['Metallic'].default_value = metal
    b.inputs['Sheen Weight'].default_value = sheen; b.inputs['Sheen Roughness'].default_value = 0.35
    b.inputs['Sheen Tint'].default_value = (*sheen_tint, 1)
    b.inputs['Subsurface Weight'].default_value = sss; b.inputs['Subsurface Radius'].default_value = sss_r
    b.inputs['Subsurface Scale'].default_value = sss_s
    b.inputs['Coat Weight'].default_value = coat; b.inputs['Coat Roughness'].default_value = coat_r
    if emit is not None:
        b.inputs['Emission Color'].default_value = (*emit, 1); b.inputs['Emission Strength'].default_value = emit_s
    if bump > 0:
        nz = N.new('ShaderNodeTexNoise'); nz.inputs['Scale'].default_value = bump_scale; nz.inputs['Detail'].default_value = 6
        bp = N.new('ShaderNodeBump'); bp.inputs['Strength'].default_value = bump; bp.inputs['Distance'].default_value = 0.02
        nt.links.new(nz.outputs['Fac'], bp.inputs['Height']); nt.links.new(bp.outputs['Normal'], b.inputs['Normal'])
    MAT[name] = m; return m

def materials():
    _bsdf('velvet', (0.50, 0.018, 0.024), rough=0.62, sheen=1.0, sheen_tint=(1.0, 0.55, 0.55), bump=0.08, bump_scale=140)
    _bsdf('fur', (0.90, 0.88, 0.83), rough=0.85, sheen=0.8, sss=0.25, sss_r=(0.6, 0.8, 1.0), bump=0.45, bump_scale=55)
    _bsdf('skin', (0.86, 0.55, 0.38), rough=0.5, sss=0.35, sss_s=0.04)
    _bsdf('rosy', (0.80, 0.30, 0.24), rough=0.42, sss=0.35, sss_s=0.04)
    _bsdf('leather', (0.012, 0.009, 0.009), rough=0.42, coat=0.15, coat_r=0.2)
    _bsdf('gold', (0.90, 0.62, 0.22), rough=0.28, metal=1.0)
    _bsdf('mitten', (0.03, 0.16, 0.06), rough=0.8, sheen=0.7, sheen_tint=(0.7, 1, 0.7), bump=0.25, bump_scale=120)
    _bsdf('lacquer', (0.56, 0.02, 0.03), rough=0.3, coat=1.0, coat_r=0.04)
    _bsdf('cushion', (0.24, 0.011, 0.016), rough=0.65, sheen=1.0, sheen_tint=(1, 0.6, 0.6))
    _bsdf('deer', (0.20, 0.095, 0.04), rough=0.75, sheen=0.7, sheen_tint=(1.0, 0.8, 0.6), bump=0.3, bump_scale=70)
    _bsdf('cream', (0.62, 0.47, 0.30), rough=0.8, sheen=0.8, bump=0.35, bump_scale=60)
    _bsdf('antler', (0.70, 0.57, 0.38), rough=0.55, bump=0.15, bump_scale=30)
    _bsdf('hoof', (0.03, 0.024, 0.02), rough=0.4, coat=0.3)
    _bsdf('eye', (0.004, 0.004, 0.005), rough=0.15, coat=1.0, coat_r=0.02)
    _bsdf('harness', (0.42, 0.02, 0.02), rough=0.4, coat=0.3)
    _bsdf('rednose', (0.9, 0.05, 0.03), rough=0.3, coat=1.0, emit=(1.0, 0.06, 0.03), emit_s=6.0)
    _bsdf('pinkear', (0.55, 0.30, 0.22), rough=0.7)

# ---------------------------------------------------------------- geometry helpers
def _new_mesh(name, V, F):
    me = bpy.data.meshes.new(name); me.from_pydata([tuple(v) for v in V], [], [tuple(f) for f in F]); me.update(); return me

def blob(name, elems, res=None):
    """elems: (center, radii(3) or r, rot_euler or None, negative?) -> smooth union mesh."""
    mb = bpy.data.metaballs.new('MB' + name); mb.resolution = mb.render_resolution = res or MB_RES; mb.threshold = 0.6
    ob = bpy.data.objects.new('MB' + name, mb); bpy.context.scene.collection.objects.link(ob)
    k = 1 / math.sqrt(1 - (0.6 / 2.0) ** (1 / 3))  # field radius for a surface at the given extent (stiffness 2)
    for e in elems:
        c, R = e[0], e[1]; rot = e[2] if len(e) > 2 else None; neg = e[3] if len(e) > 3 else False
        R = (R, R, R) if isinstance(R, (int, float)) else R
        m = max(R); el = mb.elements.new(type='ELLIPSOID'); el.co = c; el.radius = m * k; el.stiffness = 2.0
        el.size_x, el.size_y, el.size_z = R[0] / m, R[1] / m, R[2] / m; el.use_negative = neg
        if rot: el.rotation = Euler(rot).to_quaternion()
    dg = bpy.context.evaluated_depsgraph_get(); me = bpy.data.meshes.new_from_object(ob.evaluated_get(dg))
    me.name = name; bpy.data.objects.remove(ob); bpy.data.metaballs.remove(mb)
    return me

def _catmull(P, per=8, closed=False):
    P = [np.array(p, float) for p in P]
    if len(P) < 3: return [P[0] + (P[1] - P[0]) * t for t in np.linspace(0, 1, per + 1)] if len(P) == 2 else P
    out = []; n = len(P); segs = n if closed else n - 1
    for i in range(segs):
        p0 = P[(i - 1) % n] if closed else P[max(i - 1, 0)]; p1 = P[i % n]; p2 = P[(i + 1) % n]
        p3 = P[(i + 2) % n] if closed else P[min(i + 2, n - 1)]
        if not closed and i == 0: p0 = 2 * p1 - p2
        if not closed and i == n - 2: p3 = 2 * p2 - p1
        for t in np.linspace(0, 1, per, endpoint=False):
            t2, t3 = t * t, t * t * t
            out.append(0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t2 + (-p0 + 3 * p1 - 3 * p2 + p3) * t3))
    if not closed: out.append(P[-1])
    return out

def tube(name, pts, radii, sides=14, per=8, cap=True, closed=False, flat=1.0):
    """Swept tube along a Catmull-Rom curve through pts; radii interpolated along the length."""
    Q = _catmull(pts, per, closed); n = len(Q)
    L = np.concatenate([[0], np.cumsum([np.linalg.norm(Q[i + 1] - Q[i]) for i in range(n - 1)])]); L = L / L[-1]
    rk = np.linspace(0, 1, len(radii)); R = np.interp(L, rk, radii)
    T = [Q[min(i + 1, n - 1)] - Q[max(i - 1, 0)] for i in range(n)]; T = [t / np.linalg.norm(t) for t in T]
    a = np.array([0, 0, 1.0]) if abs(T[0][2]) < 0.9 else np.array([1.0, 0, 0])
    Nn = np.cross(T[0], a); Nn /= np.linalg.norm(Nn); V, F = [], []
    for i in range(n):
        if i: Nn = Nn - T[i] * np.dot(Nn, T[i]); Nn /= np.linalg.norm(Nn)
        B = np.cross(T[i], Nn)
        for s in range(sides):
            th = 2 * math.pi * s / sides; V.append(Q[i] + R[i] * (math.cos(th) * Nn + flat * math.sin(th) * B))
    rings = n if not closed else n
    for i in range(rings - 1 + (1 if closed else 0)):
        j = (i + 1) % n
        for s in range(sides): F.append((i * sides + s, i * sides + (s + 1) % sides, j * sides + (s + 1) % sides, j * sides + s))
    if cap and not closed:
        c0 = len(V); V.append(Q[0] - T[0] * R[0] * 0.3); c1 = len(V); V.append(Q[-1] + T[-1] * R[-1] * 0.3)
        for s in range(sides):
            F.append((c0, (s + 1) % sides, s)); F.append((c1, (n - 1) * sides + s, (n - 1) * sides + (s + 1) % sides))
    return _new_mesh(name, V, F)

def torus(name, center, axis, R, r, seg=32, sides=12):
    axis = Vector(axis).normalized(); q = Vector((0, 0, 1)).rotation_difference(axis)
    V, F = [], []
    for i in range(seg):
        a = 2 * math.pi * i / seg
        for j in range(sides):
            b = 2 * math.pi * j / sides
            p = Vector(((R + r * math.cos(b)) * math.cos(a), (R + r * math.cos(b)) * math.sin(a), r * math.sin(b)))
            V.append(q @ p + Vector(center))
    for i in range(seg):
        for j in range(sides):
            F.append((i * sides + j, i * sides + (j + 1) % sides, ((i + 1) % seg) * sides + (j + 1) % sides, ((i + 1) % seg) * sides + j))
    return _new_mesh(name, V, F)

def ellipsoid(name, center, R, rot=None, seg=24, rings=16):
    R = (R, R, R) if isinstance(R, (int, float)) else R
    V, F = [], []; M = Euler(rot).to_matrix() if rot else Matrix.Identity(3)
    V.append(M @ Vector((0, -R[1], 0)) + Vector(center))
    for i in range(1, rings):
        ph = -math.pi / 2 + math.pi * i / rings
        for j in range(seg):
            th = 2 * math.pi * j / seg
            V.append(M @ Vector((R[0] * math.cos(ph) * math.cos(th), R[1] * math.sin(ph), R[2] * math.cos(ph) * math.sin(th))) + Vector(center))
    V.append(M @ Vector((0, R[1], 0)) + Vector(center)); top = len(V) - 1
    for j in range(seg): F.append((0, 1 + (j + 1) % seg, 1 + j))
    for i in range(rings - 2):
        for j in range(seg):
            a = 1 + i * seg; b = a + seg
            F.append((a + j, a + (j + 1) % seg, b + (j + 1) % seg, b + j))
    a = 1 + (rings - 2) * seg
    for j in range(seg): F.append((top, a + j, a + (j + 1) % seg))
    return _new_mesh(name, V, F)

def rbox(name, center, size):
    sx, sy, sz = [s / 2 for s in size]; cx, cy, cz = center
    V = [(cx + x * sx, cy + y * sy, cz + z * sz) for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)]
    F = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    return _new_mesh(name, V, F)

def join(name, meshes):
    bm = bmesh.new()
    for me in meshes: bm.from_mesh(me); bpy.data.meshes.remove(me)
    out = bpy.data.meshes.new(name); bm.to_mesh(out); bm.free(); return out

def band(name, src, keep, push=0.0):
    """Copy of the faces of src whose centre passes keep(c), pushed out along the normals."""
    bm = bmesh.new(); bm.from_mesh(src); bm.normal_update()
    bmesh.ops.delete(bm, geom=[f for f in bm.faces if not keep(f.calc_center_median())], context='FACES')
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context='VERTS')
    for v in bm.verts: v.co += v.normal * push
    out = bpy.data.meshes.new(name); bm.to_mesh(out); bm.free(); return out

_TEX = {}
def _tex(kind, scale):
    k = (kind, scale)
    if k not in _TEX:
        t = bpy.data.textures.new(f'CH_{kind}_{scale}', kind); t.noise_scale = scale
        if kind == 'CLOUDS': t.noise_depth = 2
        _TEX[k] = t
    return _TEX[k]

def part(name, me, mat, gi, subsurf=1, fur=0.0, fur_scale=0.06, solid=0.0, bevel=0.0, smooth=True):
    ob = bpy.data.objects.new('CH/' + name, me); bpy.data.collections['world'].objects.link(ob)
    me.materials.append(MAT[mat])
    if smooth: me.shade_smooth()
    if bevel:
        b = ob.modifiers.new('bevel', 'BEVEL'); b.width = bevel; b.segments = 4; b.limit_method = 'ANGLE'
        b.angle_limit = math.radians(30); b.use_clamp_overlap = True
    if solid:
        s = ob.modifiers.new('solid', 'SOLIDIFY'); s.thickness = solid; s.offset = 1.0; s.use_rim = True
    if subsurf:
        s = ob.modifiers.new('sub', 'SUBSURF'); s.levels = min(subsurf, 1); s.render_levels = subsurf
    if fur:
        d = ob.modifiers.new('fur', 'DISPLACE'); d.texture = _tex('CLOUDS', fur_scale); d.strength = fur
        d.mid_level = 0.5; d.texture_coords = 'LOCAL'
    ob.parent = EMPTIES[gi]; ob['char'] = 1; PARTS.append((ob, gi)); return ob

def gidx(path, inst=0):
    for i, g in enumerate(G['groups']):
        if g['path'] == path and g['inst'] == inst: return i
    raise KeyError(path)

# ---------------------------------------------------------------- Santa
def build_santa():
    P = 'SleighRig/Group/Santa/Torso'
    T, H, HAT = gidx(P), gidx(P + '/Head'), gidx(P + '/Head/Hat')
    # suit body: belly, chest, shoulders, seat
    body = blob('santa_body', [((0.07, 0.40, 0), (0.56, 0.48, 0.56)), ((0.0, 0.80, 0), (0.43, 0.34, 0.48)),
                               ((-0.03, 0.84, 0.36), 0.16), ((-0.03, 0.84, -0.36), 0.16), ((-0.08, 0.10, 0), (0.48, 0.22, 0.50)),
                               ((0.0, 1.02, 0), (0.22, 0.12, 0.24))])
    part('santa_belt', band('belt', body, lambda c: 0.22 < c.y < 0.38, 0.01), 'leather', T, solid=0.03)
    part('santa_hem', band('hem', body, lambda c: -0.04 < c.y < 0.09, 0.012), 'fur', T, solid=0.07, fur=0.035)
    part('santa_placket', band('placket', body, lambda c: c.x > 0.25 and abs(c.z) < 0.085 and 0.38 < c.y < 0.95, 0.01), 'fur', T, solid=0.06, fur=0.03)
    # buckle on the belt front
    bx = max(v.co.x for v in body.vertices if abs(v.co.y - 0.3) < 0.03 and abs(v.co.z) < 0.04) + 0.045
    rr = [(bx, 0.3 + 0.08 * math.sin(a), 0.11 * math.cos(a)) for a in np.linspace(0, 2 * math.pi, 9)[:-1]]
    part('santa_buckle', tube('buckle', [(bx, 0.38, -0.09), (bx, 0.38, 0.09), (bx, 0.22, 0.09), (bx, 0.22, -0.09)], [0.022], sides=8, per=4, closed=True), 'gold', T, subsurf=1)
    part('santa_body', body, 'velvet', T, subsurf=0)
    part('santa_collar', torus('collar', (-0.02, 1.08, 0), (0, 1, 0.15), 0.24, 0.075), 'fur', T, fur=0.03)
    for z in (0.22, -0.22):
        s = 'R' if z > 0 else 'L'
        part('santa_leg' + s, tube('leg', [(-0.05, 0.12, z), (0.3, 0.14, z * 1.02), (0.56, 0.1, z * 1.05), (0.64, -0.05, z * 1.05)], [0.22, 0.2, 0.18, 0.15]), 'velvet', T)
        boot = blob('boot' + s, [((0.66, -0.06, z * 1.05), (0.15, 0.16, 0.135)), ((0.8, -0.18, z * 1.05), (0.2, 0.09, 0.13)),
                                 ((0.93, -0.13, z * 1.05), (0.07, 0.07, 0.1))], res=0.018)
        part('santa_boot' + s, boot, 'leather', T, subsurf=0)
        part('santa_bootcuff' + s, torus('cuff', (0.65, 0.07, z * 1.05), (0.25, 1, 0), 0.155, 0.055), 'fur', T, fur=0.03)
    # arms: sleeve, fur cuff, mitten
    for s in ('R', 'L'):
        A = gidx(P + '/Arm' + s)
        part('santa_shoulder' + s, ellipsoid('sh', (0, 0, 0), 0.165), 'velvet', A)
        part('santa_sleeve' + s, tube('sleeve', [(0, 0.06, 0), (0.0, -0.25, 0), (0.0, -0.56, 0)], [0.16, 0.14, 0.125], sides=18), 'velvet', A, subsurf=2)
        part('santa_cuff' + s, torus('cuff', (0, -0.57, 0), (0, 1, 0), 0.125, 0.055), 'fur', A, fur=0.03)
        mit = blob('mitten' + s, [((0.0, -0.70, 0), (0.105, 0.13, 0.085)), ((0.075, -0.64, 0), (0.04, 0.075, 0.042), (0, 0, 0.5)),
                                   ((0.0, -0.6, 0), (0.1, 0.05, 0.08))], res=0.012)
        part('santa_mitten' + s, mit, 'mitten', A, subsurf=0)
    # head: face, ears, nose, cheeks, brows, beard, moustache, hair
    face = blob('face', [((0.0, 0.29, 0), (0.33, 0.33, 0.31)), ((0.12, 0.22, 0), (0.22, 0.17, 0.25))], res=0.014)
    part('santa_face', face, 'skin', H, subsurf=0)
    for z in (1, -1):
        part('santa_ear%d' % z, ellipsoid('ear', (-0.01, 0.28, z * 0.3), (0.05, 0.08, 0.035), (0, z * 0.3, 0)), 'skin', H)
        part('santa_cheek%d' % z, ellipsoid('cheek', (0.25, 0.27, z * 0.17), (0.07, 0.065, 0.075)), 'rosy', H)
        part('santa_brow%d' % z, tube('brow', [(0.28, 0.45, z * 0.05), (0.31, 0.485, z * 0.12), (0.285, 0.47, z * 0.2)], [0.028, 0.04, 0.022], sides=10), 'fur', H, fur=0.012, fur_scale=0.03)
        part('santa_moustache%d' % z, tube('mous', [(0.38, 0.22, 0.0), (0.39, 0.205, z * 0.08), (0.36, 0.175, z * 0.16), (0.31, 0.19, z * 0.225), (0.29, 0.245, z * 0.25)],
                                                [0.045, 0.06, 0.05, 0.035, 0.018], sides=12), 'fur', H, fur=0.018, fur_scale=0.03)
    part('santa_nose', ellipsoid('nose', (0.345, 0.29, 0), (0.075, 0.068, 0.078)), 'rosy', H)
    beard = blob('beard', [((0.12, 0.04, 0), (0.25, 0.30, 0.32)), ((0.13, 0.19, 0.25), 0.12), ((0.13, 0.19, -0.25), 0.12),
                           ((0.04, 0.25, 0.29), 0.09), ((0.04, 0.25, -0.29), 0.09), ((0.2, -0.16, 0.12), 0.14), ((0.2, -0.16, -0.12), 0.14),
                           ((0.19, -0.27, 0), (0.12, 0.13, 0.12)), ((0.22, 0.1, 0.16), 0.13), ((0.22, 0.1, -0.16), 0.13)], res=0.018)
    part('santa_beard', beard, 'fur', H, subsurf=0, fur=0.05, fur_scale=0.07)
    hair = blob('hair', [((-0.13, 0.26, 0.24), 0.12), ((-0.13, 0.26, -0.24), 0.12), ((-0.22, 0.22, 0), (0.15, 0.14, 0.2)),
                         ((-0.2, 0.32, 0.14), 0.11), ((-0.2, 0.32, -0.14), 0.11)], res=0.018)
    part('santa_hair', hair, 'fur', H, subsurf=0, fur=0.04, fur_scale=0.06)
    # hat: floppy cone drooping back, fur brim, fluffy pompom
    part('santa_hat', tube('hat', [(0, 0.0, 0), (0, 0.28, 0), (-0.08, 0.5, 0.0), (-0.24, 0.6, 0.05), (-0.37, 0.52, 0.08), (-0.42, 0.38, 0.08)],
                           [0.30, 0.235, 0.15, 0.09, 0.055, 0.035], sides=18, per=10), 'velvet', HAT)
    part('santa_brim', torus('brim', (0, 0.04, 0), (0, 1, 0), 0.31, 0.085, seg=40, sides=14), 'fur', HAT, fur=0.045, fur_scale=0.05)
    part('santa_pompom', ellipsoid('pom', (-0.43, 0.32, 0.08), 0.1), 'fur', HAT, subsurf=2, fur=0.05, fur_scale=0.035)
    hide_old(['SleighRig/Group/Santa/Torso/Mesh', 'SleighRig/Group/Santa/Torso/Head/Mesh', 'SleighRig/Group/Santa/Torso/Head/Hat/Mesh',
              'SleighRig/Group/Santa/Torso/ArmR/Mesh', 'SleighRig/Group/Santa/Torso/ArmL/Mesh'])

# ---------------------------------------------------------------- sleigh
PROFILE = [(-1.3, 0.42), (0.0, 0.40), (0.95, 0.43), (1.5, 0.56), (1.78, 0.95), (1.76, 1.36), (1.6, 1.6), (1.38, 1.62),
           (1.29, 1.45), (1.12, 1.06), (0.2, 0.99), (-0.82, 1.0), (-1.02, 1.45), (-1.1, 1.92), (-1.28, 2.12), (-1.5, 2.02),
           (-1.56, 1.8), (-1.48, 1.2), (-1.38, 0.62)]
def build_sleigh():
    S = gidx('SleighRig/Group/Sleigh')
    prof = [p for p in _catmull([(x, y, 0) for x, y in PROFILE], per=6, closed=True)]
    bm = bmesh.new(); vs = [bm.verts.new((p[0], p[1], -0.65)) for p in prof]
    f = bm.faces.new(vs); bm.normal_update()
    if f.normal.z > 0: f.normal_flip()
    ex = bmesh.ops.extrude_face_region(bm, geom=[f]); top = [v for v in ex['geom'] if isinstance(v, bmesh.types.BMVert)]
    for v in top: v.co.z = 0.65
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces); me = bpy.data.meshes.new('sleigh_body'); bm.to_mesh(me); bm.free()
    ob = part('sleigh_body', me, 'lacquer', S, subsurf=0, bevel=0.07)
    me.set_sharp_from_angle(angle=math.radians(30))
    # gold trim along the rim, both sides, plus a flourish of scrolls on each side panel
    rim = [p for p in prof if p[1] > 0.95]
    for z in (0.68, -0.68):
        part('sleigh_rimtrim', tube('rim', [(1.2, 1.1, z), (0.2, 1.02, z), (-0.8, 1.03, z)], [0.03], sides=8), 'gold', S)
        part('sleigh_line', tube('line', [(-1.36, 0.78, z), (0.0, 0.76, z), (0.95, 0.78, z), (1.45, 0.86, z)], [0.028], sides=8), 'gold', S)
        for cx, cy, sgn in ((0.35, 0.62, 1), (-0.35, 0.62, -1)):
            sp = [(cx + sgn * 0.17 * (1 - t) * math.cos(4.4 * t * math.pi), cy + 0.12 * (1 - t) * math.sin(4.4 * t * math.pi), z) for t in np.linspace(0, 0.85, 22)]
            part('sleigh_scroll', tube('scroll', sp, [0.024, 0.012], sides=8, per=2), 'gold', S)
        fc = [(1.55 - 0.16 * (1 - t) * math.cos(3.5 * t * math.pi), 1.35 + 0.16 * (1 - t) * math.sin(3.5 * t * math.pi), z) for t in np.linspace(0, 0.8, 20)]
        part('sleigh_frontscroll', tube('fs', fc, [0.026, 0.013], sides=8, per=2), 'gold', S)
        bc = [(-1.32 + 0.14 * (1 - t) * math.cos(3.5 * t * math.pi), 1.85 + 0.14 * (1 - t) * math.sin(3.5 * t * math.pi), z) for t in np.linspace(0, 0.8, 20)]
        part('sleigh_backscroll', tube('bs', bc, [0.026, 0.013], sides=8, per=2), 'gold', S)
        # runner with a curled front, struts up to the body
        zr = 0.62 * (1 if z > 0 else -1)
        part('sleigh_runner', tube('runner', [(-1.82, 0.2, zr), (-1.68, 0.06, zr), (-1.0, 0.045, zr), (0.9, 0.045, zr), (1.55, 0.14, zr), (1.92, 0.48, zr),
                                              (1.9, 0.82, zr), (1.68, 0.92, zr), (1.56, 0.8, zr), (1.64, 0.68, zr), (1.74, 0.74, zr)],
                                   [0.055, 0.055, 0.055, 0.05, 0.035], sides=10, per=10), 'gold', S)
        for x in (-1.0, 0.0, 0.85):
            part('sleigh_strut', tube('strut', [(x, 0.05, zr), (x + 0.04, 0.25, zr * 0.98), (x, 0.44, zr * 0.95)], [0.035, 0.028, 0.035], sides=8), 'gold', S)
    part('sleigh_seat', rbox('seat', (-0.45, 1.07, 0), (0.98, 0.2, 1.22)), 'cushion', S, subsurf=2, bevel=0.06)
    hide_old(['SleighRig/Group/Sleigh/Mesh'])

# ---------------------------------------------------------------- reindeer
def build_reindeer(inst):
    R = gidx('Group/Reindeer', inst); HD = gidx('Group/Reindeer/Group', inst); lead = inst == 3
    body = blob('deer_body%d' % inst, [((0.0, 0.0, 0), (0.6, 0.29, 0.27)), ((0.36, 0.05, 0), (0.3, 0.32, 0.27)), ((-0.4, 0.06, 0), (0.31, 0.3, 0.27)),
                                       ((0.56, 0.27, 0), 0.19), ((0.69, 0.43, 0), 0.155), ((0.81, 0.58, 0), 0.13),
                                       ((0.42, -0.08, 0.15), 0.15), ((0.42, -0.08, -0.15), 0.15), ((-0.42, -0.04, 0.15), 0.17), ((-0.42, -0.04, -0.15), 0.17)], res=0.024)
    part('deer_body', body, 'deer', R, subsurf=0, fur=0.02, fur_scale=0.05)
    part('deer_bib', ellipsoid('bib', (0.62, 0.22, 0), (0.13, 0.22, 0.15), (0, 0, -0.6)), 'cream', R, fur=0.025, fur_scale=0.04)
    part('deer_belly', ellipsoid('belly', (0.0, -0.18, 0), (0.48, 0.12, 0.2)), 'cream', R, fur=0.015)
    part('deer_tail', ellipsoid('tail', (-0.74, 0.18, 0), (0.07, 0.11, 0.07), (0, 0, 0.7)), 'fur', R, fur=0.02, fur_scale=0.03)
    n = Vector((0.6, 0.8, 0)).normalized(); p0 = Vector((0.63, 0.32, 0))
    def neckband(c):
        d = c - p0; a = d.dot(n); return abs(a) < 0.035 and (d - a * n).length < 0.3
    part('deer_collar', band('collar', body, neckband, 0.012), 'harness', R, solid=0.03)
    part('deer_girth', band('girth', body, lambda c: 0.12 < c.x < 0.2, 0.012), 'harness', R, solid=0.03)
    front = Vector((0.8, -0.6, 0)).normalized()  # down the front of the neck
    for zz in (-0.09, 0.0, 0.09):
        pts = [v.co for v in body.vertices if abs((v.co - p0).dot(n)) < 0.02 and abs(v.co.z - zz) < 0.02 and (v.co - p0).dot(front) > 0]
        if pts:
            q = max(pts, key=lambda v: (v - p0).dot(front)); bp = q + front * 0.055
            part('deer_bell', ellipsoid('bell', tuple(bp), 0.042), 'gold', R)
    # head (rotates on its own)
    head = blob('deer_head%d' % inst, [((0.0, 0.03, 0), (0.17, 0.16, 0.15)), ((0.17, -0.02, 0), (0.15, 0.1, 0.1)), ((0.25, -0.035, 0), (0.08, 0.08, 0.085)),
                                       ((0.03, -0.03, 0.08), 0.09), ((0.03, -0.03, -0.08), 0.09)], res=0.014)
    part('deer_head', head, 'deer', HD, subsurf=0, fur=0.008, fur_scale=0.04)
    part('deer_nose', ellipsoid('nose', (0.315, -0.03, 0), (0.06, 0.055, 0.065)), 'rednose' if lead else 'eye', HD)
    for z in (1, -1):
        part('deer_eye', ellipsoid('eye', (0.1, 0.08, z * 0.115), 0.035), 'eye', HD)
        part('deer_ear', ellipsoid('ear', (-0.06, 0.15, z * 0.17), (0.035, 0.11, 0.05), (z * 0.9, 0, -0.3)), 'deer', HD)
        part('deer_earin', ellipsoid('earin', (-0.05, 0.155, z * 0.18), (0.02, 0.08, 0.034), (z * 0.9, 0, -0.3)), 'pinkear', HD)
        b0 = (-0.04, 0.13, z * 0.07); b1 = (-0.1, 0.3, z * 0.15); b2 = (-0.2, 0.48, z * 0.2)
        part('deer_antler', tube('ant', [b0, b1, b2, (-0.24, 0.62, z * 0.22), (-0.18, 0.74, z * 0.24)], [0.034, 0.028, 0.022, 0.016, 0.01], sides=10), 'antler', HD)
        part('deer_tine', tube('tine', [b1, (0.02, 0.42, z * 0.17), (0.07, 0.53, z * 0.17)], [0.022, 0.014, 0.008], sides=8), 'antler', HD)
        part('deer_tine', tube('tine', [b2, (-0.34, 0.58, z * 0.25), (-0.42, 0.7, z * 0.26)], [0.018, 0.012, 0.007], sides=8), 'antler', HD)
        part('deer_tine', tube('tine', [(-0.23, 0.58, z * 0.21), (-0.1, 0.66, z * 0.21), (-0.06, 0.74, z * 0.21)], [0.014, 0.01, 0.006], sides=8), 'antler', HD)
    for n in ('FR', 'FL', 'BR', 'BL'):
        L = gidx('Group/Reindeer/Leg' + n, inst); back = n[0] == 'B'; k = -0.05 if back else 0.03
        part('deer_leg', tube('leg', [(0, 0.06, 0), (0.0, -0.22, 0), (k, -0.42, 0), (0.0, -0.6, 0), (0.0, -0.7, 0)], [0.105, 0.075, 0.048, 0.04, 0.045], sides=12), 'deer', L)
        part('deer_fetlock', ellipsoid('fet', (0.0, -0.68, 0), (0.055, 0.04, 0.055)), 'cream', L, fur=0.01)
        part('deer_hoof', tube('hoof', [(0.0, -0.71, 0), (0.01, -0.83, 0)], [0.05, 0.068], sides=12, per=2), 'hoof', L)
    hide_old(['Group/Reindeer/Mesh', 'Group/Reindeer/Group/Mesh', 'Group/Reindeer/LegFR/Mesh', 'Group/Reindeer/LegFL/Mesh',
              'Group/Reindeer/LegBR/Mesh', 'Group/Reindeer/LegBL/Mesh'])

REPLACED = []
def hide_old(paths):
    for ob in bpy.data.objects:
        base = ob.name.split('.')[0] if ob.name.count('.') and ob.name.rsplit('.', 1)[1].isdigit() else ob.name
        if base in paths and ob not in REPLACED: REPLACED.append(ob); ob['replaced'] = 1

# ---------------------------------------------------------------- build + per-frame
def build():
    materials()
    for i, g in enumerate(G['groups']):
        e = bpy.data.objects.new(f"CHG/{g['path']}#{g['inst']}", None); bpy.data.collections['world'].objects.link(e)
        e.empty_display_size = 0.2; EMPTIES[i] = e
    build_santa(); build_sleigh()
    for k in range(4): build_reindeer(k)
    print(f'characters: {len(PARTS)} parts, {sum(len(o.data.vertices) for o, _ in PARTS)} base verts, hiding {len(REPLACED)} old meshes')

def apply_frame(f):
    f = min(f, G['nf'] - 1)
    for i, e in EMPTIES.items(): e.matrix_world = C @ Matrix(GM[f, i].reshape(4, 4).T.tolist())
    for ob, gi in PARTS:
        hide = not GV[f, gi]
        if ob.hide_render != hide: ob.hide_render = hide
    for ob in REPLACED:
        if not ob.hide_render: ob.hide_render = True
