#!/bin/sh
# Captures of the editor's scene pictures and the enlarged view (R260, docs/EDIT_SCENE_PREVIEWS_2026-11-30.md) on the debug build's fake server:
#   scripts/scene-preview-shots.sh <pictures dir> <out dir> [light dark es large]
# <pictures dir>: N_s.jpg / N_l.jpg pairs (the Mac script that makes them from the real renderer is described in the doc); optional fake_video.mp4 next to it.
# Needs ONE running emulator with the debug app and its test APK installed. No account, no network.
set +e
SRC="${1:?directory with the scene pictures}"; OUT="${2:?where to put the captures}"; shift 2 || true
MODES="${*:-light dark es large}"
PKG=com.videomk.app
RUNNER=$PKG.test/androidx.test.runner.AndroidJUnitRunner
adb shell rm -rf /data/local/tmp/fp; adb push "$SRC" /data/local/tmp/fp >/dev/null; adb shell chmod -R a+rX /data/local/tmp/fp
adb shell "run-as $PKG sh -c 'rm -rf files/fake_posters; cp -r /data/local/tmp/fp files/fake_posters'"
[ -f "$SRC/../fake_video.mp4" ] && adb push "$SRC/../fake_video.mp4" /data/local/tmp/fake_video.mp4 >/dev/null && adb shell chmod a+r /data/local/tmp/fake_video.mp4 && adb shell "run-as $PKG cp /data/local/tmp/fake_video.mp4 files/fake_video.mp4"
reset() { adb shell cmd uimode night no >/dev/null; adb shell settings put system font_scale 1.0; adb shell cmd locale set-app-locales $PKG --locales en >/dev/null 2>&1 || true; }
take() {
  adb shell am force-stop $PKG
  adb shell rm -rf /sdcard/Android/data/$PKG/files/looks/"$1"
  adb shell am instrument -w -e class "$PKG.ScenePreviewUiTest" -e shots "$1" $RUNNER | tail -4
  rm -rf "$OUT/$1"; mkdir -p "$OUT"
  adb pull /sdcard/Android/data/$PKG/files/looks/"$1" "$OUT/$1" >/dev/null
}
for m in $MODES; do
  reset
  case "$m" in
    light) take light ;;
    dark) adb shell cmd uimode night yes >/dev/null; take dark ;;
    es) adb shell cmd locale set-app-locales $PKG --locales es >/dev/null; take es ;;
    large) adb shell settings put system font_scale 2.0; take large ;;
    *) echo "unknown mode $m"; exit 1 ;;
  esac
done
reset
