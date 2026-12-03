#!/usr/bin/env bash
# R435: generates the clips of UploadOptimiseDeviceTest with ffmpeg (nothing is committed: they are large) and pushes them to the app's external files folder on the running emulator/device.
#   h264_4k30_60mbps_<N>s   4K 30 fps H.264, about 60 Mbit/s (noise keeps the bitrate honest), a 440 Hz sine in AAC          (the owner's kind of recording)
#   h264_1080p30_17mbps_10s 1080p 30 fps H.264 at 17 Mbit/s with a sine                                                         (a normal phone clip)
#   hevc10_4k_hdr_5s        4K HEVC 10-bit with HDR10 colour tags (must be SKIPPED by the optimiser)
#   meta_rot90_gps_4k_6s    4K H.264 stored 3840x2160 with display rotation 90 (a portrait recording), creation_time and a GPS location, a sine (copy must keep the orientation, take the original's time, lose the place)
# These are made on the Mac and measured on an emulator or a phone: the emulator's codecs are software, so encode TIMES there are not what a phone does (sizes, shapes, sound, metadata are).
# Usage: scripts/upload-optimise-fixtures.sh [outdir] [seconds-of-the-big-clip, default 20]. The app (debug) must be installed: ./gradlew installDebug.
set -euo pipefail
out="${1:-/tmp/vuopt_clips}"; secs="${2:-20}"; mkdir -p "$out"; cd "$out"
ff() { ffmpeg -hide_banner -loglevel error -y "$@"; }
big="h264_4k30_60mbps_${secs}s.mp4"
[ -f "$big" ] || ff -f lavfi -i "testsrc2=size=3840x2160:rate=30,noise=alls=12:allf=t" -f lavfi -i sine=frequency=440 -t "$secs" -c:v libx264 -preset veryfast -b:v 60M -maxrate 70M -bufsize 60M -g 60 -pix_fmt yuv420p -c:a aac -b:a 128k -shortest "$big"
[ -f h264_1080p30_17mbps_10s.mp4 ] || ff -f lavfi -i "testsrc2=size=1920x1080:rate=30,noise=alls=10:allf=t" -f lavfi -i sine=frequency=220 -t 10 -c:v libx264 -preset veryfast -b:v 17M -maxrate 20M -bufsize 20M -g 60 -pix_fmt yuv420p -c:a aac -shortest h264_1080p30_17mbps_10s.mp4
[ -f hevc10_4k_hdr_5s.mp4 ] || ff -f lavfi -i testsrc2=size=3840x2160:rate=30 -f lavfi -i sine=frequency=440 -t 5 -c:v libx265 -preset ultrafast -b:v 50M -pix_fmt yuv420p10le -tag:v hvc1 \
  -x265-params "log-level=error:colorprim=bt2020:transfer=smpte2084:colormatrix=bt2020nc" -c:a aac -shortest hevc10_4k_hdr_5s.mp4
if [ ! -f meta_rot90_gps_4k_6s.mp4 ]; then
  ff -f lavfi -i "testsrc2=size=3840x2160:rate=30,noise=alls=12:allf=t" -f lavfi -i sine=frequency=330 -t 6 -c:v libx264 -preset veryfast -b:v 60M -maxrate 70M -bufsize 60M -g 60 -pix_fmt yuv420p -c:a aac -shortest _flat.mp4
  ff -display_rotation 90 -i _flat.mp4 -c copy -metadata creation_time=2026-11-18T11:06:40Z -metadata location=+41.9028+012.4964/ meta_rot90_gps_4k_6s.mp4; rm -f _flat.mp4
fi
pkg="${PKG:-com.videomk.app}"; dest="/sdcard/Android/data/$pkg/files/vuopt"
adb shell mkdir -p "$dest"
for f in "$big" h264_1080p30_17mbps_10s.mp4 hevc10_4k_hdr_5s.mp4 meta_rot90_gps_4k_6s.mp4; do adb push "$f" "$dest/$f" >/dev/null; done
ls -l "$out" | awk '{print $5, $9}'
echo "pushed to $dest"
