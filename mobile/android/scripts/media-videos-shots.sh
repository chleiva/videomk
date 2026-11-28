#!/bin/sh
# Captures of Videos in My media on the debug build's fakes (no account, no network): scripts/media-videos-shots.sh <out dir> [light dark es large]
# Needs ONE running emulator with the debug app and its test APK installed. Each mode of the fakes runs in its own app process (the fakes are chosen at start).
set -e
OUT="${1:?where to put the captures}"; shift || true
LOOKS="${*:-light dark es large}"
PKG=com.videomk.app
RUNNER=$PKG.test/androidx.test.runner.AndroidJUnitRunner
reset() {
  adb shell cmd uimode night no >/dev/null; adb shell settings put system font_scale 1.0
  adb shell cmd locale set-app-locales $PKG --locales en >/dev/null 2>&1 || true
}
run() {  # look, vmode, test method
  adb shell am force-stop $PKG
  adb shell am instrument -w -e class "$PKG.MediaVideosUiTest#$3" -e vmode "$2" -e shots "$1/$2" $RUNNER | tail -3
}
for look in $LOOKS; do
  reset
  case "$look" in dark) adb shell cmd uimode night yes >/dev/null ;; es) adb shell cmd locale set-app-locales $PKG --locales es >/dev/null ;; large) adb shell settings put system font_scale 1.5 ;; esac
  adb shell rm -rf /sdcard/Android/data/$PKG/files/looks/$look
  run $look mixed mixed
  if [ "$look" = light ]; then
    run $look none none; run $look paused paused; run $look full full; run $look off off
    run $look adding adding; run $look adding-fail addingFail; run $look adding-sound addingSound; run $look adding-full addingFull
  fi
  mkdir -p "$OUT"; rm -rf "$OUT/$look"; adb pull /sdcard/Android/data/$PKG/files/looks/$look "$OUT/$look" >/dev/null
done
reset
