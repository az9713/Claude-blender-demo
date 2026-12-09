# Composite the greeting title onto rendered frames, matching the three.js Title plane.
import json, sys, os, numpy as np
from PIL import Image
D = sys.argv[1]  # blender/data dir
S = json.load(open(f'{D}/scene.json')); A = json.load(open(f'{D}/anim.json'))
BIN = open(f'{D}/data.bin', 'rb').read()
def arr(off, n, dt=np.float32): return np.frombuffer(BIN, dt, n, off)
def track(e, n, f, dt=np.float32):
    if 'const' in e: return np.array(e['const'] if isinstance(e['const'], list) else [e['const']], np.float64)
    return arr(e['off'] + f * n * np.dtype(dt).itemsize, n, dt).astype(np.float64)
i = [k for k, o in enumerate(S['objs']) if o['path'] == 'Title'][0]
o, e = S['objs'][i], A['objs'][i]
g = o['geo']; P = arr(g['position']['off'], 12).reshape(4, 3).astype(np.float64); UV = arr(g['uv']['off'], 8).reshape(4, 2).astype(np.float64)
me = A['mats'][o['mat']]
def title_state(f, W, H):
    vis = int(track(e['v'], 1, f, np.uint8)[0]); op = track(me, 7, f)[0] if me else 1.0
    if not vis or op <= 0.002: return None
    M = track(e['m'], 16, f).reshape(4, 4).T
    c = track(A['cam'], 8, f); pos = c[:3]; qx, qy, qz, qw = c[3:7]; fov = np.radians(c[7])
    R = np.array([[1-2*(qy*qy+qz*qz), 2*(qx*qy-qz*qw), 2*(qx*qz+qy*qw)],
                  [2*(qx*qy+qz*qw), 1-2*(qx*qx+qz*qz), 2*(qy*qz-qx*qw)],
                  [2*(qx*qz-qy*qw), 2*(qy*qz+qx*qw), 1-2*(qx*qx+qy*qy)]])
    wp = (M @ np.c_[P, np.ones(4)].T).T[:, :3]
    cp = (wp - pos) @ R  # camera space, camera looks down -Z
    if (cp[:, 2] >= -1e-3).any(): return None
    fpx = (H / 2) / np.tan(fov / 2)
    sx = W / 2 + fpx * cp[:, 0] / -cp[:, 2]; sy = H / 2 - fpx * cp[:, 1] / -cp[:, 2]
    return np.c_[sx, sy], op
bi = [k for k, o in enumerate(S['objs']) if o['path'] == 'Bubble'][0]
bo, be = S['objs'][bi], A['objs'][bi]; bm = A['mats'][bo['mat']]
def cam_of(f, H):
    c = track(A['cam'], 8, f); pos = c[:3]; qx, qy, qz, qw = c[3:7]; fov = np.radians(c[7])
    R = np.array([[1-2*(qy*qy+qz*qz), 2*(qx*qy-qz*qw), 2*(qx*qz+qy*qw)],
                  [2*(qx*qy+qz*qw), 1-2*(qx*qx+qz*qz), 2*(qy*qz-qx*qw)],
                  [2*(qx*qz-qy*qw), 2*(qy*qz+qx*qw), 1-2*(qx*qx+qy*qy)]])
    return pos, R, (H / 2) / np.tan(fov / 2)
def bubble_state(f, W, H):
    vis = int(track(be['v'], 1, f, np.uint8)[0]); op = track(bm, 7, f)[0]
    if not vis or op <= 0.002: return None
    M = track(be['m'], 16, f).reshape(4, 4).T; pos, R, fpx = cam_of(f, H)
    cp = (M[:3, 3] - pos) @ R
    if cp[2] >= -1e-3: return None
    sx, sy = np.linalg.norm(M[:3, 0]), np.linalg.norm(M[:3, 1]); d = -cp[2]
    cx = W / 2 + fpx * cp[0] / d; cy = H / 2 - fpx * cp[1] / d; hw = sx * fpx / d / 2; hh = sy * fpx / d / 2
    return np.array([[cx - hw, cy - hh], [cx + hw, cy - hh], [cx - hw, cy + hh], [cx + hw, cy + hh]]), op
def coeffs(src, dst):  # PIL perspective: maps output (dst) -> input (src)
    A_, b = [], []
    for (x, y), (u, v) in zip(dst, src):
        A_.append([x, y, 1, 0, 0, 0, -u*x, -u*y]); b.append(u)
        A_.append([0, 0, 0, x, y, 1, -v*x, -v*y]); b.append(v)
    return np.linalg.solve(np.array(A_, float), np.array(b, float))
def paste(out, img, src, scr, op):
    W, H = out.size; cf = coeffs(src, [tuple(p) for p in scr])
    layer = img.transform((W, H), Image.PERSPECTIVE, tuple(cf), Image.BICUBIC)
    if op < 1:
        a = np.asarray(layer.getchannel('A'), np.float32) * op; layer.putalpha(Image.fromarray(a.astype(np.uint8)))
    out.alpha_composite(layer)
def composite(frame_img, f, title, bubble=None):
    W, H = frame_img.size; st = title_state(f, W, H); sb = bubble_state(f, W, H) if bubble is not None else None
    if st is None and sb is None: return frame_img, False
    out = frame_img.convert('RGBA')
    if sb is not None:  # the bubble is drawn before the title (title renderOrder is later)
        bw, bh = bubble.size; paste(out, bubble, [(0, 0), (bw, 0), (0, bh), (bw, bh)], *sb)
    if st is not None:
        tw, th = title.size; paste(out, title, [(u * tw, (1 - v) * th) for u, v in UV], *st)  # flipY: v=1 is the image top
    return out.convert('RGB'), True
if __name__ == '__main__':
    title = Image.open(sys.argv[2]).convert('RGBA'); bubble = Image.open(sys.argv[7]).convert('RGBA') if len(sys.argv) > 7 else None; frames = sys.argv[3]; outdir = sys.argv[4]; os.makedirs(outdir, exist_ok=True)
    f0, f1 = int(sys.argv[5]), int(sys.argv[6])
    n = 0
    for f in range(f0, f1 + 1):
        p = f'{frames}/f_{f:04d}.png'
        if not os.path.exists(p): continue
        im = Image.open(p)
        out, hit = composite(im, f, title, bubble)
        if hit: out.save(f'{outdir}/f_{f:04d}.png'); n += 1
    print('title frames written', n)
