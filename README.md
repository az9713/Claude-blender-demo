# Santa 2027 greeting: Blender scene for a GPU render

Scene code and baked animation data for a 29-second Christmas/New Year greeting
(Santa, sleigh and four reindeer over a night village), exported from a three.js
prototype and rebuilt in Blender 5.0 (Cycles).

- `santa-2027/blender/`: `santa_bl.py` builds the scene from `data/`,
  `characters.py` adds the hand-built Santa, sleigh and reindeer,
  `style.py` applies the look, `render_hd.py` renders 1920x1080 frames on a GPU.
- `santa-2027/pod/run.sh`: runs on a Runpod GPU pod: installs `bpy`, renders all
  871 frames, builds `santa-2027.mp4` with ffmpeg and serves it on port 8000.

How the whole video was made, step by step and tool by tool:
[santa-2027/DEV_JOURNEY.md](santa-2027/DEV_JOURNEY.md). Project overview:
[santa-2027/README.md](santa-2027/README.md).
