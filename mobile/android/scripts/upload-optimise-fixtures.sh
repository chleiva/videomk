#!/usr/bin/env bash
# R435: generates the clips of UploadOptimiseDeviceTest with ffmpeg (nothing is committed: they are large) and pushes them to /data/local/tmp/vuopt on the running emulator/device (the test copies what it needs into its own cache through the shell, so a reinstall of the app does not matter).
#   h264_4k30_60mbps_<N>s    4K 30 fps H.264, about 60 Mbit/s (noise keeps the bitrate honest), a 440 Hz sine in AAC   (the owner's kind of recording; a FACTS fixture: a 3 GB emulator cannot encode 4K, a phone can)
#   h264_1080p30_40mbps_10s  1080p 30 fps H.264 at about 40 Mbit/s with noise and a sine                             (the clip the emulator really encodes: size ratio, length, shape, sound byte for byte)
#   h264_1080p30_17mbps_16s  1080p 30 fps H.264 at 17 Mbit/s with a sine                                              (a normal phone clip, to 720p)
#   hevc10_4k_hdr_5s         4K HEVC 10-bit with HDR10 colour tags (must be SKIPPED by the optimiser; facts only)
#   meta_rot90_gps_1080p_8s  1080p H.264 stored 1920x1080 with display rotation 90 (a portrait recording), creation_time and a GPS location, a sine (the copy must keep the orientation, take the original's time, lose the place)
# These are made on the Mac and measured on an emulator or a phone: the emulator's codecs are software, so encode TIMES there are not what a phone does (sizes, shapes, sound, metadata are).
# Usage: scripts/upload-optimise-fixtures.sh [outdir] [seconds-of-the-big-clip, default 20]. Then run the class with adb (a connectedAndroidTest run would uninstall the app) or ./gradlew :app:connectedDebugAndroidTest.
set -euo pipefail
out="${1:-/tmp/vuopt_clips}"; secs="${2:-20}"; mkdir -p "$out"; cd "$out"
ff() { ffmpeg -hide_banner -loglevel error -y "$@"; }
big="h264_4k30_60mbps_${secs}s.mp4"
[ -f "$big" ] || ff -f lavfi -i "testsrc2=size=3840x2160:rate=30,noise=alls=12:allf=t" -f lavfi -i sine=frequency=440 -t "$secs" -c:v libx264 -preset veryfast -b:v 60M -maxrate 70M -bufsize 60M -g 60 -pix_fmt yuv420p -c:a aac -b:a 128k -shortest "$big"
[ -f h264_1080p30_40mbps_10s.mp4 ] || ff -f lavfi -i "testsrc2=size=1920x1080:rate=30,noise=alls=16:allf=t" -f lavfi -i sine=frequency=330 -t 10 -c:v libx264 -preset veryfast -b:v 40M -maxrate 46M -bufsize 40M -g 60 -pix_fmt yuv420p -c:a aac -b:a 128k -shortest h264_1080p30_40mbps_10s.mp4
[ -f h264_1080p30_17mbps_16s.mp4 ] || ff -f lavfi -i "testsrc2=size=1920x1080:rate=30,noise=alls=10:allf=t" -f lavfi -i sine=frequency=220 -t 16 -c:v libx264 -preset veryfast -b:v 17M -maxrate 20M -bufsize 20M -g 60 -pix_fmt yuv420p -c:a aac -shortest h264_1080p30_17mbps_16s.mp4
[ -f hevc10_4k_hdr_5s.mp4 ] || ff -f lavfi -i testsrc2=size=3840x2160:rate=30 -f lavfi -i sine=frequency=440 -t 5 -c:v libx265 -preset ultrafast -b:v 50M -pix_fmt yuv420p10le -tag:v hvc1 \
  -x265-params "log-level=error:colorprim=bt2020:transfer=smpte2084:colormatrix=bt2020nc" -c:a aac -shortest hevc10_4k_hdr_5s.mp4
if [ ! -f meta_rot90_gps_1080p_8s.mp4 ]; then
  ff -f lavfi -i "testsrc2=size=1920x1080:rate=30,noise=alls=12:allf=t" -f lavfi -i sine=frequency=330 -t 8 -c:v libx264 -preset veryfast -b:v 30M -maxrate 36M -bufsize 30M -g 60 -pix_fmt yuv420p -c:a aac -shortest _flat.mp4
  ff -display_rotation 90 -i _flat.mp4 -c copy -metadata creation_time=2026-11-18T11:06:40Z -metadata location=+41.9028+012.4964/ meta_rot90_gps_1080p_8s.mp4; rm -f _flat.mp4
fi
dest="/data/local/tmp/vuopt"
adb shell mkdir -p "$dest"
for f in "$big" h264_1080p30_40mbps_10s.mp4 h264_1080p30_17mbps_16s.mp4 hevc10_4k_hdr_5s.mp4 meta_rot90_gps_1080p_8s.mp4; do adb push "$f" "$dest/$f" >/dev/null; done
ls -l "$out" | awk '{print $5, $9}'
echo "pushed to $dest"
