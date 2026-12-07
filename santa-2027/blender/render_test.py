import sys, os, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import santa_bl as SB, bpy
SB.build()
CHARS = os.environ.get('CHARS', '1') == '1'
if CHARS:
    import characters as CH; CH.build()
STYLE = os.environ.get('STYLE', '1') == '1'
if STYLE:
    import style; style.apply()
W, H, SPP = int(os.environ.get('W', 960)), int(os.environ.get('H', 540)), int(os.environ.get('SPP', 16))
SB.setup_render(W, H, SPP)
out = os.environ.get('OUTDIR', '/tmp/blr'); os.makedirs(out, exist_ok=True)
if os.environ.get('SAVE'): bpy.ops.wm.save_as_mainfile(filepath=os.environ['SAVE'])
for t in [float(x) for x in sys.argv[1].split(',')]:
    f = round(t * SB.FPS); t0 = time.time(); SB.apply_frame(f)
    if CHARS: CH.apply_frame(f)
    if STYLE: style.focus(bpy.context.scene)
    bpy.context.scene.render.filepath = f'{out}/b_{t:05.2f}.png'
    bpy.ops.render.render(write_still=True); print(f'frame {t}s rendered in {time.time()-t0:.1f}s', flush=True)
