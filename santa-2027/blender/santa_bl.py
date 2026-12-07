# Santa 2027 in Blender: builds the scene from the prototype's export
# (blender/data/*) and applies any frame's state (transforms, visibility,
# material fades, particles, camera). Run with the bpy module (Blender 5.0).
import json, math, os, sys
import numpy as np
import bpy
from mathutils import Matrix, Quaternion, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.environ.get('SANTA_DATA', os.path.join(HERE, 'data'))
C = Matrix(((1, 0, 0, 0), (0, 0, -1, 0), (0, 1, 0, 0), (0, 0, 0, 1)))  # three (Y up) -> Blender (Z up)

S = json.load(open(os.path.join(DATA, 'scene.json')))
A = json.load(open(os.path.join(DATA, 'anim.json')))
BIN = np.fromfile(os.path.join(DATA, 'data.bin'), dtype=np.uint8)
def arr(off, n, dt=np.float32): return np.frombuffer(BIN, dtype=dt, count=n, offset=off)
NF, FPS = A['nf'], A['fps']
FOG = S['fog']

def s2l(c):
    # ShaderMaterials in the prototype write their colours without the sRGB
    # output conversion, so the browser shows those numbers as sRGB values.
    c = np.asarray(c, np.float64); return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)

# ---------- materials ----------
def node_tree(mat):
    mat.use_nodes = True; nt = mat.node_tree
    for n in list(nt.nodes): nt.nodes.remove(n)
    return nt, nt.nodes, nt.links

def fog_mix(nt, N, L, shader_out, fog_on=True):
    """Exp2 fog like three.js: mix toward the fog colour by view depth."""
    out = N.new('ShaderNodeOutputMaterial')
    if not fog_on: L.new(shader_out, out.inputs['Surface']); return out
    cam = N.new('ShaderNodeCameraData')
    m1 = N.new('ShaderNodeMath'); m1.operation = 'MULTIPLY'; m1.inputs[1].default_value = FOG['density']
    L.new(cam.outputs['View Z Depth'], m1.inputs[0])
    m2 = N.new('ShaderNodeMath'); m2.operation = 'POWER'; m2.inputs[1].default_value = 2.0; L.new(m1.outputs[0], m2.inputs[0])
    m3 = N.new('ShaderNodeMath'); m3.operation = 'MULTIPLY'; m3.inputs[1].default_value = -1.0; L.new(m2.outputs[0], m3.inputs[0])
    m4 = N.new('ShaderNodeMath'); m4.operation = 'EXPONENT'; L.new(m3.outputs[0], m4.inputs[0])
    m5 = N.new('ShaderNodeMath'); m5.operation = 'SUBTRACT'; m5.inputs[0].default_value = 1.0; L.new(m4.outputs[0], m5.inputs[1])
    em = N.new('ShaderNodeEmission'); em.inputs['Color'].default_value = (*FOG['color'], 1)
    mix = N.new('ShaderNodeMixShader'); L.new(m5.outputs[0], mix.inputs[0]); L.new(shader_out, mix.inputs[1]); L.new(em.outputs[0], mix.inputs[2])
    L.new(mix.outputs[0], out.inputs['Surface']); return out

def fog_color(N, L, col_socket):
    """three.js applies fog to the colour only, so transparent things stay transparent."""
    cam = N.new('ShaderNodeCameraData')
    m1 = N.new('ShaderNodeMath'); m1.operation = 'MULTIPLY'; m1.inputs[1].default_value = FOG['density']; L.new(cam.outputs['View Z Depth'], m1.inputs[0])
    m2 = N.new('ShaderNodeMath'); m2.operation = 'POWER'; m2.inputs[1].default_value = 2.0; L.new(m1.outputs[0], m2.inputs[0])
    m3 = N.new('ShaderNodeMath'); m3.operation = 'MULTIPLY'; m3.inputs[1].default_value = -1.0; L.new(m2.outputs[0], m3.inputs[0])
    m4 = N.new('ShaderNodeMath'); m4.operation = 'EXPONENT'; L.new(m3.outputs[0], m4.inputs[0])
    m5 = N.new('ShaderNodeMath'); m5.operation = 'SUBTRACT'; m5.inputs[0].default_value = 1.0; L.new(m4.outputs[0], m5.inputs[1])
    mx = N.new('ShaderNodeMix'); mx.data_type = 'RGBA'; L.new(m5.outputs[0], mx.inputs[0]); L.new(col_socket, mx.inputs[6]); mx.inputs[7].default_value = (*FOG['color'], 1)
    return mx.outputs[2]

GAMMA = float(os.environ.get('SANTA_GAMMA', '2.2'))
CLOUD_GAMMA = float(os.environ.get('SANTA_CGAMMA', '1.2'))
NUM_GAMMA = float(os.environ.get('SANTA_NGAMMA', '2.2'))
NUM_GAIN = float(os.environ.get('SANTA_NGAIN', '1.6'))
ADD_GAMMA = float(os.environ.get('SANTA_AGAMMA', '1.5'))
def srgb_blend(N, L, alpha_socket, emission_shader, additive=False, gamma_socket=None):
    """The browser blends in sRGB space; approximate it in linear light:
    emission weighted by a^g, background passed through (1-a)^g."""
    # additive glows pile up many soft layers; in sRGB they sum before the curve, which
    # linear light matches better with no exponent
    e = N.new('ShaderNodeMath'); e.operation = 'POWER'; e.inputs[1].default_value = GAMMA; L.new(alpha_socket, e.inputs[0])
    if gamma_socket is not None: L.new(gamma_socket, e.inputs[1])
    L.new(e.outputs[0], emission_shader.inputs['Strength'])
    tr = N.new('ShaderNodeBsdfTransparent')
    if not additive:  # complementary, so thick stacks still converge to the colour
        om = N.new('ShaderNodeMath'); om.operation = 'SUBTRACT'; om.inputs[0].default_value = 1.0; L.new(e.outputs[0], om.inputs[1])
        cc = N.new('ShaderNodeCombineColor'); [L.new(om.outputs[0], cc.inputs[i]) for i in range(3)]
        L.new(cc.outputs[0], tr.inputs['Color'])
    add = N.new('ShaderNodeAddShader'); L.new(tr.outputs[0], add.inputs[0]); L.new(emission_shader.outputs[0], add.inputs[1])
    return add.outputs[0]

def vcol_node(N): a = N.new('ShaderNodeAttribute'); a.attribute_name = 'Col'; return a

IMAGES = {}
def image_for(tid):
    if tid in IMAGES: return IMAGES[tid]
    t = S['texs'][tid]; w, h = t['w'], t['h']
    im = bpy.data.images.new(f'tex{tid}', w, h, alpha=True)
    px = arr(t['off'], t['n'], np.uint8).astype(np.float32) / 255.0
    if t.get('flipY'): px = px.reshape(h, w, 4)[::-1].ravel()
    im.colorspace_settings.name = 'sRGB' if t['srgb'] else 'Non-Color'
    im.pixels.foreach_set(px); im.update(); im.pack(); IMAGES[tid] = im; return im

MATS = {}
def make_material(m):
    mat = bpy.data.materials.new(f"m{m['id']}_{m['type']}")
    nt, N, L = node_tree(mat); ty = m['type']; col = m.get('color') or [1, 1, 1]
    fog_on = m.get('fog', True) is not False
    if ty == 'MeshStandardMaterial':
        b = N.new('ShaderNodeBsdfPrincipled')
        b.inputs['Base Color'].default_value = (*col, 1)
        if m.get('vertexColors'):
            mul = N.new('ShaderNodeMix'); mul.data_type = 'RGBA'; mul.blend_type = 'MULTIPLY'; mul.inputs[0].default_value = 1
            mul.inputs[6].default_value = (*col, 1); L.new(vcol_node(N).outputs['Color'], mul.inputs[7]); L.new(mul.outputs[2], b.inputs['Base Color'])
        b.inputs['Roughness'].default_value = m.get('roughness', 0.8) or 0.0
        b.inputs['Metallic'].default_value = m.get('metalness', 0) or 0.0
        e = m.get('emissive') or [0, 0, 0]
        if max(e) > 0: b.inputs['Emission Color'].default_value = (*e, 1); b.inputs['Emission Strength'].default_value = m.get('emissiveIntensity', 1)
        mat['col_socket'] = 'Base Color'; sh = b.outputs[0]
    elif ty in ('MeshBasicMaterial', 'LineBasicMaterial', 'SpriteMaterial'):
        em = N.new('ShaderNodeEmission'); em.inputs['Color'].default_value = (*col, 1); src = em
        if m.get('map') is not None:
            tx = N.new('ShaderNodeTexImage'); tx.image = image_for(m['map'])
            mul = N.new('ShaderNodeMix'); mul.data_type = 'RGBA'; mul.blend_type = 'MULTIPLY'; mul.inputs[0].default_value = 1
            mul.inputs[6].default_value = (*col, 1); L.new(tx.outputs['Color'], mul.inputs[7]); L.new(mul.outputs[2], em.inputs['Color']); mat['tex_alpha'] = 1
        if m.get('vertexColors'):
            mul = N.new('ShaderNodeMix'); mul.data_type = 'RGBA'; mul.blend_type = 'MULTIPLY'; mul.inputs[0].default_value = 1
            mul.inputs[6].default_value = (*col, 1); L.new(vcol_node(N).outputs['Color'], mul.inputs[7]); L.new(mul.outputs[2], em.inputs['Color'])
        if fog_on:  # fog the colour, not the coverage
            if em.inputs['Color'].links: src_c = em.inputs['Color'].links[0].from_socket
            else:
                rgb = N.new('ShaderNodeRGB'); rgb.outputs[0].default_value = (*col, 1); src_c = rgb.outputs[0]
            L.new(fog_color(N, L, src_c), em.inputs['Color']); fog_on = False
        sh = em.outputs[0]
        if m.get('transparent') or (m.get('opacity', 1) < 1) or m.get('map') is not None:
            op = N.new('ShaderNodeValue'); op.name = 'opacity'; op.outputs[0].default_value = m.get('opacity', 1)
            if m.get('map') is not None:
                mm = N.new('ShaderNodeMath'); mm.operation = 'MULTIPLY'; L.new(op.outputs[0], mm.inputs[0]); L.new(tx.outputs['Alpha'], mm.inputs[1]); fac = mm.outputs[0]
            else: fac = op.outputs[0]
            sh = srgb_blend(N, L, fac, em)
        mat['col_socket'] = 'Color'
    else:  # sky dome
        u = m.get('uniforms') or {}
        geo = N.new('ShaderNodeNewGeometry'); sep = N.new('ShaderNodeSeparateXYZ')
        tc = N.new('ShaderNodeTexCoord'); nrm = N.new('ShaderNodeVectorMath'); nrm.operation = 'NORMALIZE'
        L.new(tc.outputs['Object'], nrm.inputs[0]); L.new(nrm.outputs[0], sep.inputs[0])
        mr = N.new('ShaderNodeMapRange'); mr.inputs['From Min'].default_value = -0.02; mr.inputs['From Max'].default_value = 0.55; mr.interpolation_type = 'SMOOTHSTEP'
        L.new(sep.outputs['Z'], mr.inputs['Value'])
        mix = N.new('ShaderNodeMix'); mix.data_type = 'RGBA'; mix.inputs[6].default_value = (*(u.get('uHor') or [0, 0, 0]), 1); mix.inputs[7].default_value = (*(u.get('uTop') or [0, 0, 0]), 1)
        L.new(mr.outputs[0], mix.inputs[0]); em = N.new('ShaderNodeEmission'); L.new(mix.outputs[2], em.inputs['Color']); sh = em.outputs[0]; fog_on = False
    fog_mix(nt, N, L, sh, fog_on)
    if m.get('side') == 0 and ty == 'MeshStandardMaterial': mat.use_backface_culling = False
    mat['three_id'] = m['id']; MATS[m['id']] = mat; return mat

# ---------- particles ----------
PART = {}  # obj id -> dict of static attributes
def part_material(name, additive, core, stars=False):
    mat = bpy.data.materials.new(name); nt, N, L = node_tree(mat)
    ca = N.new('ShaderNodeAttribute'); ca.attribute_type = 'GEOMETRY'; ca.attribute_name = 'pcol'
    aa = N.new('ShaderNodeAttribute'); aa.attribute_type = 'GEOMETRY'; aa.attribute_name = 'palpha'
    # d = distance from the disc centre (0..1) = sin of the angle between normal and view
    geo = N.new('ShaderNodeNewGeometry'); dot = N.new('ShaderNodeVectorMath'); dot.operation = 'DOT_PRODUCT'
    L.new(geo.outputs['Normal'], dot.inputs[0]); L.new(geo.outputs['Incoming'], dot.inputs[1])
    c2 = N.new('ShaderNodeMath'); c2.operation = 'MULTIPLY'; L.new(dot.outputs['Value'], c2.inputs[0]); L.new(dot.outputs['Value'], c2.inputs[1])
    s2 = N.new('ShaderNodeMath'); s2.operation = 'SUBTRACT'; s2.inputs[0].default_value = 1.0; L.new(c2.outputs[0], s2.inputs[1])
    dd = N.new('ShaderNodeMath'); dd.operation = 'SQRT'; L.new(s2.outputs[0], dd.inputs[0])
    inv = N.new('ShaderNodeMath'); inv.operation = 'SUBTRACT'; inv.inputs[0].default_value = 1.0; inv.use_clamp = True; L.new(dd.outputs[0], inv.inputs[1])
    pw = N.new('ShaderNodeMath'); pw.operation = 'POWER'; pw.inputs[1].default_value = 1.6 if not stars else 1.0; L.new(inv.outputs[0], pw.inputs[0])
    a = N.new('ShaderNodeMath'); a.operation = 'MULTIPLY'; L.new(pw.outputs[0], a.inputs[0]); L.new(aa.outputs['Fac'], a.inputs[1])
    a.use_clamp = True
    colv = ca.outputs['Color']
    if core > 0:  # white-hot core
        p3 = N.new('ShaderNodeMath'); p3.operation = 'POWER'; p3.inputs[1].default_value = 3.0; L.new(inv.outputs[0], p3.inputs[0])
        k = N.new('ShaderNodeMath'); k.operation = 'MULTIPLY'; k.inputs[1].default_value = core; L.new(p3.outputs[0], k.inputs[0])
        mx = N.new('ShaderNodeMix'); mx.data_type = 'RGBA'; mx.inputs[7].default_value = (1, 1, 1, 1); L.new(k.outputs[0], mx.inputs[0]); L.new(colv, mx.inputs[6]); colv = mx.outputs[2]
    # the browser's particle shader has no fog, so none here either
    em = N.new('ShaderNodeEmission'); L.new(colv, em.inputs['Color'])
    tr = N.new('ShaderNodeBsdfTransparent')
    ga = N.new('ShaderNodeAttribute'); ga.attribute_type = 'GEOMETRY'; ga.attribute_name = 'pgam'
    sh = srgb_blend(N, L, a.outputs[0], em, additive, ga.outputs['Fac'])
    bf = N.new('ShaderNodeMixShader'); tr2 = N.new('ShaderNodeBsdfTransparent')
    L.new(geo.outputs['Backfacing'], bf.inputs[0]); L.new(sh, bf.inputs[1]); L.new(tr2.outputs[0], bf.inputs[2]); sh = bf.outputs[0]
    fog_mix(nt, N, L, sh, False)
    return mat

def points_object(o, mat):
    me = bpy.data.meshes.new(o['path']); n = o['geo']['position']['n']
    me.vertices.add(n); me.vertices.foreach_set('co', arr(o['geo']['position']['off'], n * 3))
    for nm, ty in (('prad', 'FLOAT'), ('palpha', 'FLOAT'), ('pgam', 'FLOAT'), ('pcol', 'FLOAT_COLOR')): me.attributes.new(nm, ty, 'POINT')
    ob = bpy.data.objects.new(o['path'], me); bpy.context.scene.collection.objects.link(ob)
    gn = bpy.data.node_groups.new(o['path'] + '_pts', 'GeometryNodeTree')
    gn.interface.new_socket('Geometry', in_out='INPUT', socket_type='NodeSocketGeometry'); gn.interface.new_socket('Geometry', in_out='OUTPUT', socket_type='NodeSocketGeometry')
    gi = gn.nodes.new('NodeGroupInput'); go = gn.nodes.new('NodeGroupOutput')
    m2p = gn.nodes.new('GeometryNodeMeshToPoints'); rad = gn.nodes.new('GeometryNodeInputNamedAttribute'); rad.data_type = 'FLOAT'; rad.inputs['Name'].default_value = 'prad'
    sm = gn.nodes.new('GeometryNodeSetMaterial'); sm.inputs['Material'].default_value = mat
    gn.links.new(gi.outputs[0], m2p.inputs['Mesh']); gn.links.new(rad.outputs['Attribute'], m2p.inputs['Radius'])
    gn.links.new(m2p.outputs[0], sm.inputs['Geometry']); gn.links.new(sm.outputs[0], go.inputs[0])
    md = ob.modifiers.new('pts', 'NODES'); md.node_group = gn
    st = {k: arr(v['off'], v['n'] * v['size']).reshape(v['n'], v['size']) if v['size'] > 1 else arr(v['off'], v['n']) for k, v in o['geo'].items()}
    PART[o['id']] = dict(ob=ob, me=me, st=st, kind=o['path'])
    return ob

def hue_rot(c, h):
    k = np.full(3, 0.57735, np.float32); ca, sa = np.cos(h)[:, None], np.sin(h)[:, None]
    return c * ca + np.cross(k, c) * sa + k * (c @ k)[:, None] * (1 - ca)

def particle_state(st, u):
    """numpy port of PARTICLE_VS: returns position, alpha, size (diameter), colour."""
    uTime, uCloud, uExit, uSweep = u
    P = st['position'].copy(); V = st['aVel']; B = st['aBirth']; Lf = st['aLife']; Al = st['aAlpha'].copy(); Z = st['aSize']; SD = st['aSeed']; Cc = st['aColor'].copy(); TW = st['aTw']
    age = uTime - B; a = Al.copy(); sz = Z[:, 0].copy(); vc = Cc.copy(); n = len(B)
    hidden = np.zeros(n, bool)
    snow = Lf < 0
    P[snow, 1] = 0.5 + np.mod(st['position'][snow, 1] - uTime * V[snow, 1], 34.0)
    P[snow, 0] += np.sin(uTime * 0.6 + SD[snow] * 6.283) * 0.7
    dead = ~snow & ((age < 0) | ((Lf > 0) & (age > Lf))); hidden |= dead
    burst = ~snow & ~dead & (Lf > 0)
    if burst.any():
        ag = age[burst]; k = ag / Lf[burst]; dr = TW[burst, 2]
        disp = np.where((dr > 0.001)[:, None], V[burst] * ((1 - np.exp(-dr * ag)) / np.maximum(dr, 1e-6))[:, None], V[burst] * ag[:, None])
        P[burst] += disp + np.outer(ag * ag, [0, -1.6, 0])
        a[burst] *= (1 - k) * np.clip(ag / 0.06, 0, 1) ** 2 * (3 - 2 * np.clip(ag / 0.06, 0, 1))
        sz[burst] = Z[burst, 0] + (Z[burst, 1] - Z[burst, 0]) * k
    hold = ~snow & ~dead & (Lf == 0)
    if hold.any():
        ag = age[hold]; g = 1 - np.exp(-ag * 1.3); cl = np.where(TW[hold, 2] < -0.5, 0.0, uCloud)
        P[hold] += V[hold] * np.minimum(ag, 8.0)[:, None] + V[hold] * (cl * 3.0)[:, None]
        sz[hold] = (Z[hold, 0] + (Z[hold, 1] - Z[hold, 0]) * g) * (1 + 0.3 * cl)
        s = np.clip(ag / 0.1, 0, 1); a[hold] *= s * s * (3 - 2 * s)
        if uExit > 0:
            ex = hold.copy(); ex[hold] = TW[hold, 2] > -0.5
            p0 = st['position'][ex]
            P[ex, 1] += np.sin(uTime * 2.4 - p0[:, 0] * 0.32 + p0[:, 1] * 0.1) * 0.18 * uExit
            P[ex, 0] += np.cos(uTime * 1.7 - p0[:, 1] * 0.4) * 0.06 * uExit
            band = np.exp(-((p0[:, 0] - uSweep) / 2.4) ** 2) * uExit
            a[ex] *= 1 + 0.6 * band; sz[ex] *= 1 + 0.12 * band; vc[ex] = vc[ex] * (1 - 0.35 * band[:, None]) + 0.35 * band[:, None]
    lt = TW[:, 2] < -0.5
    if lt.any():
        md = -TW[lt, 2]; ph = SD[lt] * 6.283; ty, tx = TW[lt, 1], TW[lt, 0]; k = np.ones(lt.sum(), np.float32); s_l = sz[lt]; c_l = vc[lt]; p_l = P[lt]; y0 = st['position'][lt, 1]
        m = md < 1.5
        s = 0.5 + 0.5 * np.sin(uTime * ty + ph); sp = np.maximum(0, np.sin(uTime * ty * 0.37 + ph * 3.1)) ** 24
        k = np.where(m, 1 - tx * (1 - s * s) + 1.1 * sp, k); s_l = np.where(m, s_l * (1 + 0.45 * sp), s_l)
        m = (md >= 1.5) & (md < 2.5); f = np.mod(uTime * ty * 0.25 - SD[lt], 1.0)
        sm = lambda e0, e1, x: (lambda t: t * t * (3 - 2 * t))(np.clip((x - e0) / (e1 - e0), 0, 1))
        k = np.where(m, (1 - tx) + (1.15 - (1 - tx)) * (sm(0, 0.06, f) * (1 - sm(0.46, 0.52, f))), k)
        m = (md >= 2.5) & (md < 3.5)
        if m.any(): c_l[m] = np.clip(hue_rot(c_l[m], (uTime * ty + ph)[m]), 0, 1); k = np.where(m, 0.9 + 0.1 * np.sin(uTime * 2.7 + ph), k)
        m = (md >= 3.5) & (md < 4.5); k = np.where(m, 1 - tx * (0.5 + 0.5 * np.sin(uTime * ty + ph)), k)
        m = (md >= 4.5) & (md < 5.5); wv = 0.5 + 0.5 * np.sin(uTime * ty - y0 * 0.9)
        k = np.where(m, 0.3 + 0.9 * wv * wv, k); s_l = np.where(m, s_l * (0.85 + 0.35 * wv), s_l)
        c_l = np.where(m[:, None], c_l * (1 - 0.25 * (wv ** 3))[:, None] + (0.25 * wv ** 3)[:, None], c_l)
        m = (md >= 5.5) & (md < 6.5); pu = 0.5 + 0.5 * np.sin(uTime * ty + ph)
        k = np.where(m, 1 - tx * (1 - pu), k); s_l = np.where(m, s_l * (1 + 0.3 * pu), s_l)
        m = md >= 6.5
        p_l[m, 0] += ty[m] * uTime; p_l[m, 1] += np.sin(uTime * 0.13 + ph[m]) * 0.6; k = np.where(m, 0.85 + 0.15 * np.sin(uTime * 0.21 + ph), k)
        a[lt] *= k; sz[lt] = s_l; vc[lt] = c_l; P[lt] = p_l
    tw = ~lt & (TW[:, 0] > 0)
    a[tw] *= 1 - TW[tw, 0] * 0.5 * (1 + np.sin(uTime * TW[tw, 1] + SD[tw] * 6.283))
    a[hidden] = 0; sz[hidden] = 0
    return P, a, sz, vc

def star_state(st, uTime, px_world):
    ph = st['aPhase']; vT = 0.65 + 0.35 * np.sin(uTime * (1.3 + np.mod(ph, 1) * 2.0) + ph)
    return st['position'], vT, st['aSize'] * (0.8 + 0.4 * vT) * px_world, np.tile([1.0, 0.97, 0.9], (len(ph), 1)).astype(np.float64)

# ---------- build ----------
OBJ = {}
def build():
    sc = bpy.context.scene
    for ob in list(bpy.data.objects): bpy.data.objects.remove(ob)
    for m in S['mats']:
        if m['type'] in ('ShaderMaterial',) and m.get('uniforms') and 'uTop' not in m['uniforms']: continue
        make_material(m)
    for o in S['objs']:
        if o['kind'] == 'points':
            nm = o['path']
            if nm == 'Stars': mat = part_material('pStars', True, 0.0, stars=True)
            elif nm == 'Smoke': mat = part_material('pSmoke', False, 0.0)
            else: mat = part_material('pSparkle', True, 0.55)
            OBJ[o['id']] = points_object(o, mat); continue
        g = o['geo']; n = g['position']['n']; P = arr(g['position']['off'], n * 3).reshape(n, 3)
        if o['kind'] == 'sprite':
            P = np.array([[-0.5, -0.5, 0], [0.5, -0.5, 0], [0.5, 0.5, 0], [-0.5, 0.5, 0]], np.float32); idx = np.array([0, 1, 2, 0, 2, 3])
        elif o['kind'] == 'line':
            idx = None
        else:
            idx = arr(g['index']['off'], g['index']['n'], np.uint32) if 'index' in g else np.arange(n, dtype=np.uint32)
        me = bpy.data.meshes.new(o['path'])
        if o['kind'] == 'line':
            me.from_pydata([tuple(p) for p in P], [(i, i + 1) for i in range(0, n - 1, 2)], [])
        else:
            tris = idx.reshape(-1, 3)
            me.vertices.add(len(P)); me.vertices.foreach_set('co', np.ascontiguousarray(P, np.float32).ravel())
            me.loops.add(len(tris) * 3); me.loops.foreach_set('vertex_index', tris.ravel().astype(np.int32))
            me.polygons.add(len(tris)); me.polygons.foreach_set('loop_start', np.arange(0, len(tris) * 3, 3, dtype=np.int32))
            me.update(); me.validate(clean_customdata=False)
            if o['kind'] == 'sprite' or 'uv' in g:
                uv = np.array([[0, 0], [1, 0], [1, 1], [0, 1]], np.float32) if o['kind'] == 'sprite' else arr(g['uv']['off'], n * 2).reshape(n, 2)
                vi = np.zeros(len(me.loops), np.int32); me.loops.foreach_get('vertex_index', vi)
                ul = me.uv_layers.new(name='UVMap'); ul.data.foreach_set('uv', np.ascontiguousarray(uv[vi], np.float32).ravel())
            if 'color' in g:
                cs = g['color']['size']; cc = arr(g['color']['off'], n * cs).reshape(n, cs)
                if cs == 3: cc = np.hstack([cc, np.ones((n, 1), np.float32)])
                # per corner, so welding the flat-shaded copies later keeps each face's colour
                vi = np.zeros(len(me.loops), np.int32); me.loops.foreach_get('vertex_index', vi)
                ca = me.color_attributes.new('Col', 'FLOAT_COLOR', 'CORNER'); ca.data.foreach_set('color', np.ascontiguousarray(cc[vi], np.float32).ravel())
        mid = o['mat'] if not isinstance(o['mat'], list) else o['mat'][0]
        if mid in MATS: me.materials.append(MATS[mid])
        ob = bpy.data.objects.new(o['path'], me); sc.collection.objects.link(ob)
        ob['three_id'] = o['id']; ob['kind'] = o['kind']; OBJ[o['id']] = ob
        if o['path'] in ('Title', 'Bubble', 'Sky'): ob['overlay'] = 1
        if o['kind'] == 'line': ob.data.materials.clear()
    # lights
    LIGHTS.clear()
    for i, l in enumerate(A['lights']):
        if l['type'] == 'HemisphereLight': LIGHTS.append(('hemi', None, l)); continue
        ld = bpy.data.lights.new(f"L{i}", 'SUN' if l['type'] == 'DirectionalLight' else 'POINT')
        lo = bpy.data.objects.new(f"L{i}", ld); sc.collection.objects.link(lo); LIGHTS.append(('lamp', lo, l))
        if ld.type == 'POINT': ld.shadow_soft_size = 0.2
    # camera
    cd = bpy.data.cameras.new('Cam'); cd.clip_start = 0.1; cd.clip_end = 2600; cd.sensor_fit = 'VERTICAL'
    cam = bpy.data.objects.new('Cam', cd); sc.collection.objects.link(cam); sc.camera = cam
    world_setup(sc)
    layers_setup(sc)

def layers_setup(sc):
    """Additive glows (Sparkle) are drawn after the smoke in the prototype, so smoke never
    dims them. Render them on their own layer, with the solid scene as a holdout, and add."""
    cols = {k: bpy.data.collections.new(k) for k in ('world', 'smoke', 'glow')}
    for c in cols.values(): sc.collection.children.link(c)
    for ob in list(sc.collection.objects):
        k = 'glow' if ob.name == 'Sparkle' else 'smoke' if ob.name == 'Smoke' else 'world'
        cols[k].objects.link(ob); sc.collection.objects.unlink(ob)
    main = sc.view_layers[0]; main.name = 'main'
    main.layer_collection.children['glow'].exclude = True
    glow = sc.view_layers.new('glow'); glow.use_sky = False
    glow.layer_collection.children['smoke'].exclude = True
    glow.layer_collection.children['world'].holdout = True
    ng = bpy.data.node_groups.new('Comp', 'CompositorNodeTree'); sc.compositing_node_group = ng
    ng.interface.new_socket('Image', in_out='OUTPUT', socket_type='NodeSocketColor')
    a = ng.nodes.new('CompositorNodeRLayers'); a.layer = 'main'
    b = ng.nodes.new('CompositorNodeRLayers'); b.layer = 'glow'
    mx = ng.nodes.new('ShaderNodeMix'); mx.data_type = 'RGBA'; mx.blend_type = 'ADD'; mx.inputs[0].default_value = 1.0
    ng.links.new(a.outputs['Image'], mx.inputs[6]); ng.links.new(b.outputs['Image'], mx.inputs[7])
    go = ng.nodes.new('NodeGroupOutput'); ng.links.new(mx.outputs[2], go.inputs[0])

LIGHTS = []
def world_setup(sc):
    w = bpy.data.worlds.new('W'); sc.world = w; w.use_nodes = True; N = w.node_tree.nodes; L = w.node_tree.links
    for n in list(N): N.remove(n)
    hemi = next((l for k, _, l in LIGHTS if k == 'hemi'), None)
    tr = hemi['track']['const'] if hemi and 'const' in hemi['track'] else [0, 0, 0, 1.1, 0.27, 0.38, 0.75, 1]
    top = tr[4:7]; gnd = hemi['ground'] if hemi else [0.02, 0.03, 0.06]; I = tr[3]
    # hemisphere ambient: gradient by direction, seen only by diffuse/glossy rays (camera sees the sky dome mesh)
    tc = N.new('ShaderNodeTexCoord'); sep = N.new('ShaderNodeSeparateXYZ'); L.new(tc.outputs['Generated'], sep.inputs[0])
    mr = N.new('ShaderNodeMapRange'); mr.inputs['From Min'].default_value = -1; mr.inputs['From Max'].default_value = 1; L.new(sep.outputs['Z'], mr.inputs['Value'])
    mix = N.new('ShaderNodeMix'); mix.data_type = 'RGBA'; mix.inputs[6].default_value = (*gnd, 1); mix.inputs[7].default_value = (*top, 1); L.new(mr.outputs[0], mix.inputs[0])
    bg = N.new('ShaderNodeBackground'); bg.inputs['Strength'].default_value = I / math.pi; L.new(mix.outputs[2], bg.inputs['Color'])
    # what the camera sees: the prototype's sky gradient (uHor -> uTop)
    sky = next(m for m in S['mats'] if m.get('uniforms') and 'uTop' in m['uniforms'])['uniforms']
    srange = N.new('ShaderNodeMapRange'); srange.inputs['From Min'].default_value = -0.02; srange.inputs['From Max'].default_value = 0.55; srange.interpolation_type = 'SMOOTHSTEP'
    L.new(sep.outputs['Z'], srange.inputs['Value'])
    smix = N.new('ShaderNodeMix'); smix.data_type = 'RGBA'; smix.inputs[6].default_value = (*s2l(sky['uHor']), 1); smix.inputs[7].default_value = (*s2l(sky['uTop']), 1); L.new(srange.outputs[0], smix.inputs[0])
    sbg = N.new('ShaderNodeBackground'); L.new(smix.outputs[2], sbg.inputs['Color'])
    lp = N.new('ShaderNodeLightPath'); ms = N.new('ShaderNodeMixShader'); L.new(lp.outputs['Is Camera Ray'], ms.inputs[0]); L.new(bg.outputs[0], ms.inputs[1]); L.new(sbg.outputs[0], ms.inputs[2])
    out = N.new('ShaderNodeOutputWorld'); L.new(ms.outputs[0], out.inputs['Surface'])

# ---------- per-frame state ----------
def track(e, n, f, dt=np.float32):
    if 'const' in e: return np.array(e['const'] if isinstance(e['const'], list) else [e['const']], np.float64)
    return arr(e['off'] + f * n * np.dtype(dt).itemsize, n, dt).astype(np.float64)

POINT_SCALE = float(os.environ.get('SANTA_PT', '1.0'))  # sun lamp / point lamp calibration
def apply_frame(f):
    sc = bpy.context.scene
    camtr = track(A['cam'], 8, f); pos = Vector(camtr[:3]); q = Quaternion((camtr[6], camtr[3], camtr[4], camtr[5]))
    cam = sc.camera; cam.matrix_world = C @ (Matrix.Translation(pos) @ q.to_matrix().to_4x4())
    fov = math.radians(camtr[7]); cam.data.sensor_fit = 'VERTICAL'; cam.data.angle_y = fov
    H = sc.render.resolution_y; px_world = 2 * math.tan(fov / 2) / H  # world size of 1 px at distance 1
    for o, e in zip(S['objs'], A['objs']):
        ob = OBJ[o['id']]; vis = int(track(e['v'], 1, f, np.uint8)[0])
        M = track(e['m'], 16, f).reshape(4, 4).T  # three is column-major
        ob.matrix_world = C @ Matrix(M.tolist())
        if o['kind'] == 'sprite':  # face the camera, keep its world scale
            loc, _, sca = ob.matrix_world.decompose(); rot = cam.matrix_world.to_quaternion()
            ob.matrix_world = Matrix.LocRotScale(loc, rot, sca)
        hide = (not vis) or ('overlay' in ob)
        if ob.hide_render != hide: ob.hide_render = hide
        if o['kind'] == 'points' and vis:
            p = PART[o['id']]; st = p['st']
            if o['path'] == 'Stars':
                ut = track(e.get('u', {'const': [f / FPS, 0, 0, 0]}), 4, f)[0] if 'u' in e else f / FPS
                P, a, sz, vc = star_state(st, f / FPS, 330 * px_world * (H / 663.0))
            else:
                u = track(e['u'], 4, f); P, a, sz, vc = particle_state(st, u)
            if o['path'] == 'Smoke':
                # The numerals' smoke is drawn in birth order with no depth test between
                # puffs; flatten it onto its plane and nudge later puffs toward the camera
                # so Cycles stacks them the same way.
                st = p['st']; num = (st['aLife'] == 0) & (st['aTw'][:, 2] > -0.5)
                if num.any():
                    P = P.copy(); P[num, 2] = 0.0
                    order = np.cumsum(num)[num] / max(1, num.sum())
                    k = (1.0 - 0.012 * order)[:, None]; camp = np.array(camtr[:3])
                    P[num] = camp + (P[num] - camp) * k; sz = sz.copy(); sz[num] *= k[:, 0]
            vc = s2l(np.clip(vc, 0, None))
            me = p['me']; n = len(P)
            me.vertices.foreach_set('co', np.ascontiguousarray(P, np.float32).ravel())
            me.attributes['prad'].data.foreach_set('value', np.ascontiguousarray(sz * 0.5, np.float32))
            me.attributes['palpha'].data.foreach_set('value', np.ascontiguousarray(np.clip(a, 0, 4), np.float32))
            # thin cloud puffs pile up in sRGB, which lifts a stack far more than linear
            # light does; a gentler exponent per puff gives the same bank brightness
            gm = np.full(n, ADD_GAMMA if o['path'] == 'Sparkle' else GAMMA, np.float32)
            if 'aTw' in p['st']:
                tw = p['st']['aTw'][:, 2]; gm[tw <= -6.5] = CLOUD_GAMMA
                if o['path'] == 'Smoke':
                    nm = (p['st']['aLife'] == 0) & (tw > -0.5); gm[nm] = NUM_GAMMA
                    # each puff covers more in sRGB blending than its linear alpha suggests
                    a = a.copy(); a[nm] *= NUM_GAIN
                    me.attributes['palpha'].data.foreach_set('value', np.ascontiguousarray(np.clip(a, 0, 4), np.float32))
            me.attributes['pgam'].data.foreach_set('value', gm)
            me.attributes['pcol'].data.foreach_set('color', np.ascontiguousarray(np.hstack([vc, np.ones((n, 1))]), np.float32).ravel())
            me.update()
    for m, e in zip(S['mats'], A['mats']):
        if m['id'] not in MATS: continue
        v = track(e, 7, f); mat = MATS[m['id']]
        op = mat.node_tree.nodes.get('opacity')
        if op: op.outputs[0].default_value = float(v[0])
    for k, lo, l in LIGHTS:
        if k != 'lamp': continue
        v = track(l['track'], 8, f); ld = lo.data
        lo.location = C @ Vector(v[:3]); ld.color = v[4:7]
        if ld.type == 'SUN':
            d = (C @ Vector(v[:3])).normalized(); lo.rotation_euler = d.to_track_quat('Z', 'Y').to_euler()
            ld.energy = v[3]
        else:
            ld.energy = v[3] * 4 * math.pi * POINT_SCALE  # candela -> W (calibrated)
        lo.hide_render = not v[7]
    sc.frame_current = f

def setup_render(w=1280, h=720, samples=32, engine='CYCLES'):
    sc = bpy.context.scene; r = sc.render
    r.engine = engine; r.resolution_x, r.resolution_y = w, h; r.resolution_percentage = 100; r.fps = FPS
    r.film_transparent = False
    sc.view_settings.view_transform = os.environ.get('SANTA_VT', 'Standard'); sc.view_settings.look = 'None'
    if engine == 'CYCLES':
        cy = sc.cycles; cy.device = 'CPU'; cy.samples = samples; cy.use_denoising = True; cy.denoiser = 'OPENIMAGEDENOISE'
        cy.max_bounces = 4; cy.diffuse_bounces = 2; cy.glossy_bounces = 1; cy.transmission_bounces = 0; cy.volume_bounces = 0
        cy.transparent_max_bounces = 64; cy.use_adaptive_sampling = True; cy.adaptive_threshold = 0.03
        cy.caustics_reflective = cy.caustics_refractive = False; cy.blur_glossy = 1.0
        r.threads_mode = 'AUTO'
