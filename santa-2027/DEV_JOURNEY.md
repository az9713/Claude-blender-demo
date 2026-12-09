# Santa 2027: how the greeting video was made

A development journey for a 29-second Christmas and New Year greeting: Santa's
sleigh lifts off a snowy village roof, climbs past a rising moon, traces "2027"
across the night sky in festive smoke, gets comically dizzy, laughs "Ho ho ho!"
and flies off as "Merry Christmas & Happy New Year !" fades in.

The goal of this document is to take the magic out of it. Every tool, library
and service is named, with what it did and why it was picked.

**The finished file:** 1920x1080, 30 fps, 871 frames, 29.03 s, H.264 video with
48 kHz stereo AAC audio, about 24 MB. A 1280x720 copy (about 8.4 MB) was made
for phones.

---

## 1. The pipeline at a glance

```
 idea + beat sheet
        |
        v
 [1] three.js prototype (browser)  -- core.js: every frame = f(time)
        |   Node scripts dump the scene and 871 frames of motion
        v
 [2] export: scene.json + anim.json + data.bin + groups_*.bin  (~20 MB)
        |
        v
 [3] Blender 5.0 via the `bpy` Python module
        |   santa_bl.py rebuilds the scene, characters.py adds new characters,
        |   style.py applies the soft animated-film look
        v
 [4] Runpod cloud GPU pod (RTX 3090 Ti, Cycles + OptiX)
        |   871 PNG frames -> ffmpeg -> plain MP4 (no text, no sound)
        v
 [5] finishing (CPU only)
        |   greeting + speech bubble composited per frame (Pillow + numpy)
        |   soundtrack synthesized (numpy) + text-to-speech "Ho ho ho" (Kokoro)
        v
 ffmpeg mux -> final MP4 (1080p) and phone copy (720p)
```

The central design decision: **the animation is a pure function of time.**
`core.js` takes a time `t` in seconds and puts every object, camera and particle
exactly where it belongs at that moment, with no hidden state. That is why the
same motion could be shown live in a browser, exported frame by frame, rebuilt
in Blender and rendered in a different order on a remote GPU, and still match
frame for frame.

---

## 2. Stage 1: a three.js prototype for timing

### Why start in the browser

Getting the timing right is the hard part of a short animation, and the
cheapest place to iterate on it is a web page. A three.js scene reloads in a
second, can be scrubbed with a slider, and needs no render farm. Style, models
and the final look were deliberately left for later.

### What was built

| File | Role |
|---|---|
| `src/core.js` (~83 KB) | The whole world: village, flight path, timeline, characters, particles, camera. Exports `createWorld(THREE)`, `DURATION`, `BEATS`. |
| `src/page.html` | The review page: player, scrub bar, a "beat strip" of the six beats, a look menu, free-camera orbit. |
| `build.mjs` | Inlines `core.js` into the page to make one self-contained `dist/index.html`. |
| `test/check.mjs`, `test/ui.mjs`, `test/ride.mjs` | Node checks: geometry sanity, UI wiring, and ride smoothness numbers. |

**Libraries:** three.js 0.170.0 (MIT), loaded from the jsDelivr CDN through an
ES-module import map, with its `OrbitControls` and `GLTFLoader` add-ons. Page
fonts: Mountains of Christmas and Nunito Sans from Google Fonts.

### How the scene works

- **Timeline.** Six beats over 29 s: Takeoff 0 to 4, Climb 4 to 7,
  Trace "2027" 7 to 18, Dizzy 18 to 23, Ho ho ho 23 to 27, Exit 27 to 29.
  The trace was stretched from 9 s to 11 s late in the process. A `warp(t)`
  function maps real time onto the original 27 s script clock, so stretching
  one beat shifted everything after it without rewriting it.
- **Flight path.** The digits 2, 0, 2, 7 are drawn as point lists in a unit
  box with true circular fillets at the corners, joined by swoops between
  digits, then smoothed into a 3D curve. The sleigh's speed along it comes from
  a cubic Hermite timeline that slows into tight curves (speed roughly
  inversely proportional to curvature), with acceleration limits and Gaussian
  smoothing. A small test measured the result: peak braking fell from 157 to
  22 units/s², sideways pull from 400 to 165.
- **Smoke numerals.** Each digit is a trail of GPU particles (a custom GLSL
  `ShaderMaterial` on `THREE.Points`). Particles carry their birth time,
  velocity, size and colour as attributes, so the vertex shader computes their
  state from `uTime` alone. Each numeral has its own look: candy cane, holly
  wreath with berries, frost with snowflakes, and a garland of blinking lights,
  each ending in a matching firework, with a multicolour star finale.
- **Village.** Houses, snowmen, pines and a big town tree, all procedural,
  scattered by a seeded random number generator so the layout never changes
  between runs. The string lights are particles too, with six
  animation modes in the shader (twinkle, chase, colour roll, breathe, waves up
  the tree, star pulse).
- **Depth and parallax.** A far ridge of pines, a farther blue mountain range,
  six drifting cloud banks and big near snowflakes. The camera drifts sideways
  while it keeps looking at the numerals, so the layers slide past each other.
- **Moon.** A procedurally painted texture (maria, a bright crater, darkened
  rim). A second render pass draws the team as a black silhouette while it
  crosses the moon during the climb.
- **Comic peak.** In the dizzy beat a crash zoom lands on Santa's face: star
  eyes pop out, the head lolls in a figure 8 with the tongue out, the eyes cross
  straight down the lens, then one hard head shake and a blink.
- **Characters.** Built from simple primitives (spheres, cylinders, boxes)
  with named parts (Head, Hat, ArmR, EyeStarL, LegFL and so on), so that better
  models could later hang on the same motion.
- **Greeting text.** Drawn on an HTML canvas at runtime: red and green letters
  with a dark outline and gold rim, snow piled on every flat letter top (found
  by scanning the canvas pixels), a holly sprig, twinkles and a soft dark band
  behind it for contrast. An optional third line can hold recipients' names,
  set from a text box or a `?to=` URL parameter. With no name, it falls back to
  two lines: "Merry Christmas &" and "Happy New Year !".

### How it was checked without a screen

The work ran in a cloud container with no display. Three layers of checks:

1. **Node unit checks** load `core.js` with a tiny three.js shim and assert
   positions, speeds and visibility at chosen times.
2. **jsdom** (a browser DOM emulated in Node) exercises the page's UI wiring.
3. **A real browser engine**: WebKitGTK with Mesa's software WebGL2, run under
   xvfb (a virtual X display) and driven by a Python script that screenshots
   any time `t`. Frames every 0.5 s were tiled into contact sheets for review.
   (A cache-busting `?v=<timestamp>` on the URL turned out to be essential,
   because WebKit kept serving an old build.)

---

## 3. Stage 2: exporting the motion out of the browser

Blender cannot run JavaScript, so the motion had to be baked into data.

- **`blender/export.mjs`** (Node) builds the world with the real three.js,
  then walks every mesh, point cloud and material. It writes:
  - `scene.json`: objects, materials, textures and geometry descriptions;
  - `anim.json`: per-object and per-material track descriptions for every
    frame at 30 fps (871 frames), plus the camera (position, quaternion, field
    of view);
  - `data.bin` (~18 MB): all the raw arrays (vertices, particle attributes,
    per-frame matrices), 4-byte aligned, referenced by offset from the JSON.
- **`blender/export_groups.mjs`** writes world-matrix and visibility tracks for
  the character rig groups (sleigh, Santa's torso, head, hat, arms; each
  reindeer's body, head and four legs) to `groups.json`, `groups_m.bin`,
  `groups_v.bin`. This is what lets brand-new characters ride the exact
  approved motion.

three.js is Y-up and Blender is Z-up, so every matrix is converted with a fixed
axis-swap matrix on the way in.

---

## 4. Stage 3: rebuilding the scene in Blender

### Blender as a Python library

Instead of the Blender app, the render used **`bpy` 5.0.1**, Blender packaged
as a pip-installable Python module. Everything is driven by script, with no
interface and no `.blend` file to manage. One catch: `bpy` 5.0.1 requires
**Python 3.11 exactly**, so the pod builds a 3.11 virtual environment with
**uv** (a fast Python package and environment manager).

### The scripts

| Script | What it does |
|---|---|
| `santa_bl.py` | Rebuilds the prototype from the exported data: meshes, materials, point clouds for smoke and lights, the camera, the world. `apply_frame(f)` sets everything to frame `f`. |
| `characters.py` | New, properly modelled Santa, sleigh and four reindeer. |
| `style.py` | The soft animated-film look on everything else. |
| `render_test.py`, `preview.py`, `lookdev.py` | Single frames, a low-res whole-film preview, and close-up "lookdev" shots of the characters. |
| `render_hd.py` | The full HD GPU render used on the pod. |

### Matching the browser's look

Several browser behaviours had to be imitated in Cycles shader nodes:

- **Fog:** three.js uses exponential-squared fog. A node chain reads the
  camera's view depth, computes `1 - exp(-(density * depth)^2)` and mixes
  toward the fog colour.
- **Colour space:** the prototype's custom shaders write colours that the
  browser shows as sRGB values, so they are converted to linear on import, and
  alpha blending is adjusted with tunable gamma knobs to emulate the browser's
  sRGB-space blending (separate knobs for clouds, numerals and additive
  sparkles).
- **Particles:** the smoke, lights and snow become point-cloud objects whose
  per-frame state is computed in Python with numpy, mirroring the GLSL.

### New characters (`characters.py`)

The prototype's characters were deliberately crude. For each moving rig part,
an empty object follows the exported matrix track, and new geometry is
parented to it:

- **Metaballs** (blobby implicit surfaces) unioned and converted to meshes for
  organic forms: Santa's body, beard, hair, mittens, boots; the reindeer's body
  and head.
- **Swept tubes** along Catmull-Rom curves for limbs, the hat, moustache,
  eyebrows, antlers, sleigh runners and scrollwork.
- **Bands** copied from a slice of a body mesh for the belt, coat hem, collars
  and harness, with three gold bells on each collar.
- **Materials:** velvet for the suit, fur with noise displacement and bump,
  skin with subsurface scattering, metallic gold, glossy lacquer for the
  sleigh, an emissive red nose for the lead reindeer.

Kept from the prototype: googly eyes, star eyes, tongue, the halo of dizzy
stars and the gift pile.

### Soft look (`style.py`)

Other meshes are welded, bevelled and subdivided so edges read as soft and
rounded, shaded smooth, and given cloth-like sheen, with a little subsurface on
skin and snow. Village houses get a smaller bevel to stay crisp. Close-ups get
a shallow depth of field focused on Santa's head.

### Render settings

Cycles path tracer, 1920x1080, 32 samples with adaptive sampling (threshold
0.03), Intel **Open Image Denoise**, bounces capped (4 total, 2 diffuse,
1 glossy), caustics off, "Standard" view transform to stay close to the
browser's colours. **Persistent data** (keep the scene in memory between
frames) cut per-frame overhead from about 9.4 s to 1.7 s on CPU, with
identical output.

### Why a cloud GPU

On the 4-core cloud container, one full HD frame took 100 to 300 seconds on
CPU. 871 frames would have taken 40 to 50 hours. A rented GPU does it in a few
hours for about a dollar.

---

## 5. Stage 4: rendering on Runpod

[Runpod](https://www.runpod.io) rents GPU machines ("pods") by the second.
The pod was created and controlled through Runpod's MCP connector, so an AI
assistant could check stock, quote prices and read status directly.

### Pod setup

| Setting | Value |
|---|---|
| GPU | NVIDIA RTX 3090 Ti, community cloud, $0.27/h |
| Image | `runpod/pytorch:1.0.2-cu1281-torch280-ubuntu2404` (Ubuntu 24.04, CUDA 12.8) |
| Container disk | 20 GB (wiped whenever the pod stops) |
| Volume | 10 GB mounted at `/workspace` (kept while the pod is stopped) |
| Exposed port | 8000/http, for downloading the result |
| Start command | `cd /workspace && ( [ -d repo ] \|\| git clone --depth 1 -b santa-2027-render <public repo> repo ) && bash repo/santa-2027/pod/run.sh; sleep infinity` |

The first attempt hit sold-out stock for most cards (3090, A4000, A40, 4000
Ada), so a queued request was placed; a community RTX 3090 Ti came free and
was cheaper than the secure-cloud 3090 originally quoted ($0.50/h).

### Getting code and data onto the pod

The scene scripts and the ~20 MB of exported data were pushed to a branch of a
public GitHub repository. The pod's start command simply `git clone`s it. A
public repo avoided putting any access token on the pod. Nothing personal is in
that data.

### `pod/run.sh`

1. Starts a background timer that stops the pod after a hard cap (3 hours) no
   matter what, using `runpodctl stop pod`.
2. Installs ffmpeg and the X/GL runtime libraries that `bpy` needs, with
   `apt-get`.
3. Installs uv, creates a Python 3.11 venv and installs `bpy==5.0.1`.
4. Runs `render_hd.py`, which switches Cycles to the GPU (OptiX first, CUDA as
   fallback) and **refuses to render on the CPU**: it exits if no GPU is found
   or if the first frames take over 25 s each. Every failure path stops the
   pod, so a broken run cannot quietly burn credit.
5. Skips frames that already exist, so a restart resumes instead of starting
   over.
6. Encodes the frames with ffmpeg:
   `ffmpeg -framerate 30 -i f_%04d.png -c:v libx264 -preset slow -crf 18
   -pix_fmt yuv420p -movflags +faststart santa-2027.mp4`
   (`crf 18` is near visually lossless, `yuv420p` plays everywhere,
   `faststart` lets it start playing before it fully downloads).
7. Serves the output folder with `python3 -m http.server 8000`, reachable at
   the pod's `https://<pod-id>-8000.proxy.runpod.net/` address.

In practice the frames were split across **four parallel Blender processes**,
so the GPU stayed busy while each process did its per-frame CPU work (scene
update, particle maths, writing PNGs). All 871 frames finished about four
hours after the pod started, including setup.

### Quality checks

Every 15th frame was checked for blank or broken images (0 bad of 59), frame
counts and durations were confirmed with `ffprobe`, and audio levels were
measured around the voice (no clipping).

---

## 6. Stage 5: finishing (text, sound, encodes)

All finishing ran on the CPU. The plain render has no text and no sound, which
keeps every later change cheap: new wording, a new font or new names cost about
a minute, not a re-render.

### Greeting and speech bubble

- **Drawing the text:** a small Node script runs the page's own `makeTitle`
  function against **node-canvas** (a Cairo-backed canvas for Node) and writes
  `title.png` (2048x768) and `bubble.png` (the "Ho ho ho!" speech bubble). The
  first version used the Mountains of Christmas font; the final uses the
  **Great Vibes** calligraphic script, downloaded from Google Fonts.
- **Placing it in 3D:** `overlay.py` (Python, **numpy** and **Pillow**) reads
  the same exported data. For each frame it takes the Title plane's 3D corners,
  transforms them with that frame's object matrix and camera pose, projects
  them to pixel coordinates with a pinhole model, solves the 8-parameter
  perspective transform, and warps the PNG onto the frame with the frame's
  fade-in opacity. The text therefore moves with the camera exactly as it did
  in the browser. Only frames 701 to 870 (23.4 s to the end) are touched.
- The edited frames are re-encoded with the same ffmpeg settings.

### Soundtrack (`music.py`)

No samples or stock music. The whole score is synthesized with **numpy**:

- **"Jingle Bells"** (James Lord Pierpont, 1857, public domain) arranged for
  music box: each note is a decaying sine with inharmonic partials, plus a
  sparkly octave, a bass line and soft off-beat chord plinks. The tempo is set
  so 64 beats fill exactly 29 s.
- **Sleigh bells:** filtered noise bursts plus high ringing tones on every
  eighth note.
- **Sound effects timed to the beats:** a takeoff whoosh and a climb whoosh
  (noise through a sweeping low-pass filter), magic sparkles while 2027 is
  traced, a slide whistle for the dizzy beat, a bell flourish under "Ho ho
  ho", a chime as the greeting appears.
- **Master:** short fade-in, 0.9 s fade-out, soft `tanh` limiting, 48 kHz
  16-bit stereo WAV.

### Santa's voice

"Ho, ho, ho!" is text-to-speech from **Kokoro**, an open 82-million-parameter
TTS model (Apache-2.0), using its deepest male voice (`am_onyx`). ffmpeg audio
filters then lowered the pitch a little, added bass and a light echo, and
normalised loudness. `music.py` drops the voice in at 23.35 s and ducks the
music to 45% under it with 0.15 s ramps. (Three jollier laughing takes were
tried later, built with `kokoro-onnx`, the ONNX Runtime port; the original
deep voice won.)

### Final assembly and phone copies

ffmpeg muxes the overlaid video with the mixed audio (AAC, 48 kHz stereo).
The phone copies are 1280x720, `libx264 -crf 23 -preset fast`, AAC 128 kbps,
`+faststart`, about 8.4 MB each, small enough for messaging apps.

---

## 7. What it cost

| Item | Cost |
|---|---|
| GPU time (render plus idle until the safety stop) | $1.43 |
| Pod disk (container and volume, through Dec 9) | $0.11 |
| **Runpod total so far** | **about $1.54** |
| Software, fonts, music, voice | $0 (all free or open source) |

Later finishing sessions ran the same pod without a GPU, which Runpod billed
only as disk. A stopped pod keeps its 10 GB volume for roughly $2 a month.

---

## 8. Every tool, library and dependency

| Tool | Used for | License |
|---|---|---|
| three.js 0.170.0 (+ OrbitControls, GLTFLoader) | Prototype scene, export | MIT |
| jsDelivr CDN | Serving three.js to the page | (service) |
| Node.js | Build script, tests, data export, title rendering | MIT |
| node-canvas (Cairo) | Drawing the greeting PNG outside a browser | MIT |
| jsdom | Testing the page UI in Node | MIT |
| WebKitGTK + Mesa (software WebGL2) + xvfb | Real-browser screenshots in a headless container | LGPL / MIT |
| Blender 5.0.1 as `bpy` | Scene rebuild, modelling, rendering | GPL |
| Cycles (with OptiX / CUDA) | Path-traced rendering on the GPU | Apache-2.0 (Cycles) |
| Intel Open Image Denoise | Denoising each frame | Apache-2.0 |
| Python 3.11 / 3.12 | Blender scripts, overlay, music | PSF |
| uv | Python 3.11 venv and `bpy` install on the pod | MIT / Apache-2.0 |
| numpy | Particle maths, projection, audio synthesis | BSD-3-Clause |
| Pillow | Perspective warp and compositing of the text | MIT-CMU (HPND) |
| ffmpeg + libx264 + AAC | Encoding, muxing, voice filters, phone copies | LGPL/GPL |
| Kokoro-82M TTS (`kokoro`, `kokoro-onnx`) | Santa's voice | Apache-2.0 / MIT |
| Great Vibes font | Final greeting lettering | SIL OFL 1.1 |
| Mountains of Christmas font | First greeting, prototype page | Apache-2.0 |
| Nunito Sans font | Prototype page text | SIL OFL 1.1 |
| "Jingle Bells" (1857) | Melody | Public domain |
| Runpod (pod, `runpodctl`, MCP connector) | Rented GPU, control | (service) |
| GitHub (public repo) | Shipping code and data to the pod | (service) |
| Claude (with Claude Code tools) | Wrote and ran all the code above, from plain-language direction | (service) |

---

## 9. Choices worth stealing

- **Make every frame a pure function of time.** It makes previews, exports,
  parallel rendering and resuming after a crash all trivial.
- **Prototype motion in a browser first.** Timing was revised a dozen times in
  minutes per round; none of that touched the expensive render.
- **Render once, finish many times.** Keep text, names and sound out of the 3D
  render. Changing the font after the render took about a minute.
- **Give a rented machine a dead man's switch.** A hard time cap, a refusal to
  fall back to CPU and a stop on every error kept the bill at a dollar and a
  half.
- **Ship code to the pod with git.** A public repo and a one-line start
  command beat uploading files by hand.
- **Check with pictures, not hope.** Contact sheets every half second, at every
  stage, caught a speckled face, a wrapped mountain range and a ghost "!" that
  numbers alone would have missed.

---

## 10. Re-running it

In this repository branch you will find `blender/`, `pod/` and `finish/`
(`overlay.py`, `music.py`). The prototype source (`src/`, `build.mjs`,
`test/`) and the greeting-text script (`gen_script.mjs`) are not included, so
the first and last blocks below show the shape of those steps.

```bash
# prototype
node build.mjs                      # -> dist/index.html
node test/check.mjs && node test/ui.mjs

# export for Blender (only if core.js timing changed)
node blender/export.mjs
node blender/export_groups.mjs

# quick Blender checks (needs a Python 3.11 venv with bpy==5.0.1)
python blender/render_test.py 8,16,24      # stills at those seconds
python blender/preview.py                   # low-res whole film

# full render on a GPU pod: start command clones the repo and runs
bash santa-2027/pod/run.sh

# finishing
node gen_script.mjs "" title.png GreatVibes.ttf          # "" = no name line
python overlay.py blender/data title.png frames frames_txt 701 870 bubble.png
cp frames_txt/* frames/                                  # text frames replace plain ones
python music.py soundtrack.wav
ffmpeg -framerate 30 -i frames/f_%04d.png -i soundtrack.wav \
  -c:v libx264 -preset slow -crf 18 -pix_fmt yuv420p \
  -c:a aac -b:a 192k -movflags +faststart -shortest greeting.mp4
```
