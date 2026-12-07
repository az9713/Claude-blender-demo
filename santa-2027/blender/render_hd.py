# Full HD render of every frame on a GPU pod. Exits non-zero if no GPU is
# found or the first frames are too slow to be on the GPU, so the pod can stop
# itself instead of falling back to the CPU.
import sys, os, time, statistics
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy
import santa_bl as SB, characters as CH, style

W, H = int(os.environ.get('W', 1920)), int(os.environ.get('H', 1080))
SPP = int(os.environ.get('SPP', 32))
OUT = os.environ.get('OUTDIR', '/workspace/frames'); os.makedirs(OUT, exist_ok=True)
F0, F1 = int(os.environ.get('F0', 0)), int(os.environ.get('F1', SB.NF - 1))
MAX_SLOW = float(os.environ.get('MAX_SLOW', 25))  # s/frame that means "not on the GPU"


def enable_gpu():
    prefs = bpy.context.preferences.addons['cycles'].preferences
    for kind in ('OPTIX', 'CUDA'):
        try:
            prefs.compute_device_type = kind
        except TypeError:
            continue
        prefs.refresh_devices()
        devs = [d for d in prefs.devices if d.type == kind]
        if devs:
            for d in prefs.devices:
                d.use = d.type == kind
            return kind, [d.name for d in devs]
    return None, []


SB.build(); CH.build(); style.apply(); SB.setup_render(W, H, SPP)
sc = bpy.context.scene
kind, names = enable_gpu()
print(f'GPU backend {kind} devices {names}', flush=True)
if not kind:
    print('NO GPU FOUND, refusing to render on the CPU', flush=True)
    sys.exit(3)
sc.cycles.device = 'GPU'
sc.render.use_persistent_data = True

todo = [f for f in range(F0, F1 + 1) if not os.path.exists(f'{OUT}/f_{f:04d}.png')]
print(f'{len(todo)} frames to render of {F1 - F0 + 1}', flush=True)
times, t_start = [], time.time()
for i, f in enumerate(todo):
    t0 = time.time()
    SB.apply_frame(f); CH.apply_frame(f); style.focus(sc)
    sc.render.filepath = f'{OUT}/f_{f:04d}.png'
    bpy.ops.render.render(write_still=True)
    dt = time.time() - t0; times.append(dt)
    left = len(todo) - i - 1
    eta = statistics.median(times[-20:]) * left / 60
    print(f'frame {f} {dt:.1f}s done {i + 1}/{len(todo)} eta {eta:.0f} min', flush=True)
    if i == 3 and statistics.median(times[1:4]) > MAX_SLOW:
        print(f'TOO SLOW for a GPU ({statistics.median(times[1:4]):.1f}s/frame), stopping', flush=True)
        sys.exit(4)
print(f'ALL FRAMES DONE in {(time.time() - t_start) / 60:.1f} min', flush=True)
