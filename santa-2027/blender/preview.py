# Low-res preview of the whole animation: renders every Nth frame with persistent data, then ffmpeg.
import sys, os, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import santa_bl as SB, bpy, characters as CH, style
W, H, SPP, STEP = int(os.environ.get('W', 480)), int(os.environ.get('H', 270)), int(os.environ.get('SPP', 6)), int(os.environ.get('STEP', 2))
OUT = os.environ.get('OUTDIR', '/tmp/blr/prev'); os.makedirs(OUT, exist_ok=True)
F0, F1 = int(os.environ.get('F0', 0)), int(os.environ.get('F1', SB.NF - 1))
SB.build(); CH.build(); style.apply(); SB.setup_render(W, H, SPP)
sc = bpy.context.scene; sc.render.use_persistent_data = True
for f in range(F0, F1 + 1, STEP):
    p = f'{OUT}/f_{f:04d}.png'
    if os.path.exists(p): continue
    t0 = time.time(); SB.apply_frame(f); CH.apply_frame(f); style.focus(sc)
    sc.render.filepath = p; bpy.ops.render.render(write_still=True)
    print(f'frame {f} {time.time()-t0:.1f}s', flush=True)
