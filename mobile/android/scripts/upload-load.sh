#!/bin/sh
# R284: the upload load scenario. Hundreds of real (generated) videos or photos are handed to the picker's entry point against the debug build's load fakes
# (no server, no account, USD 0.00) while the Media grid is scrolled and the tabs are switched; the app measures itself (PerfProbe) and writes one json report.
#   scripts/upload-load.sh setup  <media dir> <photos dir>      builds and installs the debug app and the test app, copies the generated files into the app (run-as); ONE emulator only
#   scripts/upload-load.sh run    <label> [videos|photos] [seconds=120] [extra am-instrument args, e.g. -e cfg "rate_mbps=25,latency_ms=120"]
#   scripts/upload-load.sh kill   <label>                       videos: add, kill the process in the middle (after 40 s), cold start timing, then resume and measure 40 s
#   scripts/upload-load.sh show   <label> [<label2> ...]        prints the reports (json pulled to ./upload-load-out/) as a table
# PIN=3 pins the app's threads to the CPUs in that mask (3 = two cores) 14 s in, to stand in for a slower phone. Generate the files with scripts/upload-load-gen.sh.
set -e
PKG=com.videomk.app
RUNNER=$PKG.test/androidx.test.runner.AndroidJUnitRunner
HERE="$(cd "$(dirname "$0")" && pwd)"
OUT="${UPLOAD_LOAD_OUT:-$PWD/upload-load-out}"
cmd="${1:?setup | run | kill | show}"; shift || true
case "$cmd" in
setup)
  MEDIA="${1:?media dir}"; PHOTOS="${2:?photos dir}"
  cd "$HERE/.."
  ./gradlew --offline :app:assembleDebug :app:assembleDebugAndroidTest -q
  adb install -r -t app/build/outputs/apk/debug/app-debug.apk >/dev/null
  adb install -r -t app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk >/dev/null
  adb shell mkdir -p /data/local/tmp/vmk-load
  adb push "$MEDIA" /data/local/tmp/vmk-load/loadmedia >/dev/null
  adb push "$PHOTOS" /data/local/tmp/vmk-load/loadphotos >/dev/null
  adb shell "chmod -R a+rX /data/local/tmp/vmk-load; run-as $PKG sh -c 'rm -rf files/loadmedia files/loadphotos; cp -r /data/local/tmp/vmk-load/loadmedia files/loadmedia; cp -r /data/local/tmp/vmk-load/loadphotos files/loadphotos'; rm -rf /data/local/tmp/vmk-load"
  echo "files are in the app; the first run copies them into the MediaStore (and removes the app's copy)" ;;
run)
  LABEL="${1:?label}"; KIND="${2:-videos}"; SECS="${3:-120}"; shift 3 2>/dev/null || shift $#
  adb logcat -c; mkdir -p "$OUT"
  if [ -n "$PIN" ]; then ( sleep 14; for p in $(adb shell pidof $PKG); do adb shell taskset -ap "$PIN" "$p" >/dev/null 2>&1 || true; done ) & fi
  adb shell am instrument -w -e class "$PKG.UploadLoadTest#$KIND" -e load 1 -e label "$LABEL" -e seconds "$SECS" "$@" $RUNNER | tail -6
  adb pull "/sdcard/Android/data/$PKG/files/perf/$LABEL.json" "$OUT/$LABEL.json" >/dev/null
  adb logcat -d > "$OUT/$LABEL.logcat.txt" || true
  echo "frames skipped (Choreographer): $(grep -c 'Skipped [0-9]* frames' "$OUT/$LABEL.logcat.txt" || true), Davey: $(grep -c 'Davey' "$OUT/$LABEL.logcat.txt" || true), ANR: $(grep -c 'ANR in' "$OUT/$LABEL.logcat.txt" || true)" ;;
kill)
  LABEL="${1:?label}"; mkdir -p "$OUT"; shift
  adb logcat -c
  adb shell am instrument -w -e class "$PKG.UploadLoadTest#addAndLeave" -e load 1 -e label "$LABEL-added" -e seconds 40 "$@" $RUNNER | tail -3
  adb shell am force-stop $PKG
  echo "process killed in the middle of the uploads; cold start with the saved queue:"
  adb shell am start -W -n $PKG/.MainActivity | grep -i "TotalTime\|WaitTime\|ThisTime"
  adb shell am force-stop $PKG
  adb shell am instrument -w -e class "$PKG.UploadLoadTest#resumeAfterKill" -e load 1 -e keepqueue 1 -e label "$LABEL-resumed" -e seconds 40 "$@" $RUNNER | tail -3
  for l in "$LABEL-added" "$LABEL-resumed"; do adb pull "/sdcard/Android/data/$PKG/files/perf/$l.json" "$OUT/$l.json" >/dev/null; done
  adb logcat -d > "$OUT/$LABEL.logcat.txt" || true ;;
show)
  python3 "$HERE/upload-load-show.py" "$OUT" "$@" ;;
esac
