#!/bin/sh
# R284: makes synthetic test videos (ffmpeg test patterns and tones, no real media) for the upload load scenario.
#   scripts/upload-load-gen.sh <out dir> [count=340]
# Lengths cycle 3 to 90 s, small pictures (about 1 to 3 MB each), 12 exact copies (same-file twins), and three big files
# (110, 130 and 170 MB: the last is above the 150 MiB whole-file hash limit, so it takes the vmkfp1 fingerprint path).
# Total about 0.9 GB. Check free disk first. Delete the folder when done.
#   scripts/upload-load-gen.sh photos <out dir> [count=600]    synthetic 3000x2000 JPEG stills (about 80 to 400 KB each) for the photo path
set -e
if [ "$1" = photos ]; then
  OUT="${2:?output folder}"; COUNT="${3:-600}"; mkdir -p "$OUT"
  i=1
  while [ "$i" -le "$COUNT" ]; do
    n=$(printf "%04d" "$i"); k=$(( i % 4 ))
    case $k in 0) in="testsrc2=s=3000x2000:d=1";; 1) in="gradients=s=3000x2000:d=1:speed=0.0$(( i % 9 + 1 ))";; 2) in="rgbtestsrc=s=3000x2000:d=1";; *) in="smptebars=s=3000x2000:d=1";; esac
    ffmpeg -v error -y -f lavfi -i "$in" -frames:v 1 -vf "hue=h=$(( (i * 29) % 360 )),noise=alls=$(( 4 + i % 9 )):allf=t+u" -q:v 4 -metadata comment="vmk-r284-photo-$n" "$OUT/photo_$n.jpg"
    i=$(( i + 1 ))
  done
  du -sh "$OUT"; exit 0
fi
OUT="${1:?output folder}"; COUNT="${2:-340}"
mkdir -p "$OUT"
free_gb=$(df -g "$OUT" | awk 'NR==2{print $4}'); [ "$free_gb" -ge 8 ] || { echo "free disk under 8 GB, stopping"; exit 1; }
SRC="testsrc testsrc2 smptebars rgbtestsrc gradients life"
i=1
while [ "$i" -le "$COUNT" ]; do
  n=$(printf "%03d" "$i")
  dur=$(( 3 + (i * 37) % 88 ))                  # 3 .. 90 s
  set -- $SRC; k=$(( i % 6 + 1 )); eval "src=\${$k}"
  w=$(( i % 3 == 0 ? 640 : 426 )); h=$(( i % 3 == 0 ? 360 : 240 ))
  hue=$(( (i * 23) % 360 ))
  case "$src" in
    gradients) in="gradients=s=${w}x${h}:d=$dur:speed=0.0$(( i % 9 + 1 ))" ;;
    life) in="life=s=${w}x${h}:mold=10:r=24:ratio=0.$(( i % 8 + 2 )):death_color=#$(printf "%06x" $((i * 8191 % 16777215))),scale=${w}:${h}" ;;
    *) in="$src=s=${w}x${h}:d=$dur:r=24" ;;
  esac
  ffmpeg -v error -y -f lavfi -i "$in" -f lavfi -i "sine=frequency=$(( 200 + i * 5 )):d=$dur" -t "$dur" \
    -vf "hue=h=$hue" -c:v libx264 -preset ultrafast -b:v 500k -pix_fmt yuv420p -c:a aac -b:a 32k \
    -metadata comment="vmk-r284-$n" -movflags +faststart "$OUT/clip_$n.mp4"
  i=$(( i + 1 ))
done
# twins: byte-identical copies under other names (the queue asks the server once for the pair)
for t in 5 17 29 41 53 65 77 89 101 113 125 137; do cp "$OUT/clip_$(printf "%03d" $t).mp4" "$OUT/twin_$(printf "%03d" $t).mp4"; done
# big files (constant bit rate, padded, so the size is the one asked for)
big() { ffmpeg -v error -y -f lavfi -i "testsrc2=s=1280x720:d=$2:r=24" -f lavfi -i "sine=frequency=$3:d=$2" -t "$2" -c:v libx264 -preset ultrafast -b:v "$4" -minrate "$4" -maxrate "$4" -bufsize "$4" -x264-params nal-hrd=cbr:force-cfr=1 -pix_fmt yuv420p -c:a aac -b:a 64k -metadata comment="vmk-r284-big-$1" "$OUT/big_$1.mp4"; }
big a 30 440 29M
big b 35 520 29M
big c 48 610 28M
ls -l "$OUT"/big_*.mp4 | awk '{print $5, $9}'
du -sh "$OUT"
