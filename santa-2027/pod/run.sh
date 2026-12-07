#!/bin/bash
# Runs on the Runpod pod: render all frames on the GPU, build the MP4, serve it
# on port 8000. Stops the pod itself on any failure and at a hard time cap.
set -u
mkdir -p /workspace/frames /workspace/out
exec > >(tee -a /workspace/render.log) 2>&1
echo "run.sh start $(date -u)"
stop_pod() {
  echo "STOPPING POD ($1) $(date -u)"
  runpodctl stop pod "$RUNPOD_POD_ID" 2>&1 || runpodctl pod stop "$RUNPOD_POD_ID" 2>&1
}
CAP=${CAP_SECONDS:-10800}
( sleep "$CAP"; stop_pod "time cap ${CAP}s" ) &
if [ -f /workspace/out/santa-2027.mp4 ]; then echo "MP4 already built"; else
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -qq && apt-get install -y -qq ffmpeg libxrender1 libxi6 libxkbcommon0 libsm6 libgl1 libxxf86vm1 libxfixes3 libegl1 >/dev/null
  PY=$(command -v python3.11 || command -v python3)
  $PY -m pip install -q bpy==5.0.1 || { stop_pod "pip install failed"; exit 1; }
  nvidia-smi --query-gpu=name,driver_version,memory.total --format=csv
  cd "$(dirname "$0")/../blender"
  $PY render_hd.py; rc=$?
  if [ $rc -ne 0 ]; then echo "RENDER FAILED rc=$rc"; stop_pod "render failed rc=$rc"; exit $rc; fi
  ffmpeg -y -loglevel error -framerate 30 -i /workspace/frames/f_%04d.png -c:v libx264 -preset slow -crf 18 \
    -pix_fmt yuv420p -movflags +faststart /workspace/out/santa-2027.mp4 || { stop_pod "ffmpeg failed"; exit 1; }
  ls -la /workspace/out
  echo "MP4 DONE $(date -u)"
fi
cd /workspace/out && exec python3 -m http.server 8000
