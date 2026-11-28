#!/usr/bin/env bash
# Generates the big-clip fixtures of ClipCutTest with ffmpeg (nothing is committed: they are ~200 MB) and pushes them to the app's external files folder on the running
# emulator/device: 4K HEVC 10-bit (HDR-like colour tags), 4K H.264 60 fps with rotation 90 and noise (large key frames), and a vertical 1080p. The app must be installed first (`./gradlew installDebug`). Usage: scripts/clip-fixtures.sh [outdir]
set -euo pipefail
out="${1:-/tmp/vu4k_clips}"; mkdir -p "$out"; cd "$out"
ff() { ffmpeg -hide_banner -loglevel error -y "$@"; }
[ -f hevc10_4k_7s.mp4 ] || ff -f lavfi -i testsrc2=size=3840x2160:rate=30 -f lavfi -i sine=frequency=440 -t 7 -c:v libx265 -preset ultrafast -b:v 50M -pix_fmt yuv420p10le -tag:v hvc1 \
  -x265-params "log-level=error:colorprim=bt2020:transfer=smpte2084:colormatrix=bt2020nc" -c:a aac -shortest hevc10_4k_7s.mp4
[ -f h264_4k60_rot90_7s.mp4 ] || { ff -f lavfi -i "testsrc2=size=3840x2160:rate=60,noise=alls=20:allf=t" -f lavfi -i sine=frequency=330 -t 7 -c:v libx264 -preset ultrafast -b:v 80M -maxrate 90M -bufsize 40M -g 120 \
  -pix_fmt yuv420p -c:a aac -shortest _flat.mp4; ff -display_rotation 90 -i _flat.mp4 -c copy h264_4k60_rot90_7s.mp4; rm -f _flat.mp4; }
[ -f v1080_8s.mp4 ] || ff -f lavfi -i testsrc2=size=1080x1920:rate=30 -f lavfi -i sine=frequency=220 -t 8 -c:v libx264 -preset ultrafast -b:v 12M -pix_fmt yuv420p -c:a aac -shortest v1080_8s.mp4
pkg="${PKG:-com.videomk.app}"; dest="/sdcard/Android/data/$pkg/files/vu4k"
adb shell mkdir -p "$dest"
for f in hevc10_4k_7s h264_4k60_rot90_7s v1080_8s; do adb push "$f.mp4" "$dest/$f.mp4" >/dev/null; done
echo "pushed to $dest"
