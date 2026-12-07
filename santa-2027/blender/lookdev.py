# Close-up inspection renders of the new characters at a given frame, from extra cameras.
import sys, os, math
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import santa_bl as SB, bpy, characters as CH, style
from mathutils import Vector
SB.build(); CH.build(); style.apply(); SB.setup_render(640, 640, int(os.environ.get('SPP', 24)))
t = float(sys.argv[1]); f = round(t * SB.FPS); SB.apply_frame(f); CH.apply_frame(f)
sc = bpy.context.scene; cam = sc.camera; cam.data.dof.use_dof = False
out = os.environ.get('OUTDIR', '/tmp/blr/ld'); os.makedirs(out, exist_ok=True)
def emp(path, inst=0): return CH.EMPTIES[CH.gidx(path, inst)].matrix_world
def shot(name, target_m, local_target, local_eye, fov=35):
    tgt = target_m @ Vector(local_target); eye = target_m @ Vector(local_eye)
    d = (tgt - eye); cam.location = eye; cam.rotation_euler = d.to_track_quat('-Z', 'Y').to_euler()
    cam.data.sensor_fit = 'VERTICAL'; cam.data.angle_y = math.radians(fov)
    # keep the per-frame camera from overriding: render directly
    sc.render.filepath = f'{out}/{name}_{t:05.2f}.png'; bpy.ops.render.render(write_still=True); print('shot', name, flush=True)
# three local coords of each group (x fwd, y up, z right); C maps to Blender, so use three-local vectors through C
from mathutils import Matrix
Cm = Matrix(((1, 0, 0, 0), (0, 0, -1, 0), (0, 1, 0, 0), (0, 0, 0, 1)))
def tl(v): return v  # empties are already in Blender world; child coords are three-local
torso = emp('SleighRig/Group/Santa/Torso')
for nm, eye in [('santa_front', (3.2, 1.2, 0.9)), ('santa_side', (0.6, 1.0, 3.2)), ('santa_back', (-3.0, 1.6, -1.0))]:
    shot(nm, torso, (0.1, 0.8, 0), eye)
head = emp('SleighRig/Group/Santa/Torso/Head')
shot('santa_face', head, (0.15, 0.25, 0), (1.6, 0.35, 0.6), 30)
sl = emp('SleighRig/Group/Sleigh')
shot('sleigh_side', sl, (0.1, 0.9, 0), (0.6, 1.6, 6.0), 40)
shot('sleigh_34', sl, (0.1, 0.9, 0), (4.5, 2.2, 3.5), 40)
d = emp('Group/Reindeer', 3)
shot('deer_side', d, (0.2, 0.1, 0), (0.6, 0.5, 4.6), 35)
shot('deer_front', d, (0.5, 0.4, 0), (3.0, 0.9, 1.4), 32)
