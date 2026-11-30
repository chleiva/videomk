#!/bin/sh
# Visual review captures of the R269 / R272 / R273 / R275 screens on the debug build's fakes (no account, no network): scripts/screen-check-shots.sh <out dir> [light dark es]
# Needs ONE running emulator with the debug app and its test APK installed. Each test method runs in its own app process (the fakes are chosen at start).
set -e
OUT="${1:?where to put the captures}"; shift || true
LOOKS="${*:-light dark es}"
PKG=com.videomk.app
RUNNER=$PKG.test/androidx.test.runner.AndroidJUnitRunner
reset() {
  adb shell cmd uimode night no >/dev/null; adb shell settings put system font_scale 1.0
  adb shell cmd locale set-app-locales $PKG --locales en >/dev/null 2>&1 || true
}
run() {  # look, method
  adb shell am force-stop $PKG
  adb shell am instrument -w -e class "$PKG.ScreenCheckUiTest#$2" -e shots "$1" $RUNNER | tail -3
}
for look in $LOOKS; do
  reset
  case "$look" in dark) adb shell cmd uimode night yes >/dev/null ;; es) adb shell cmd locale set-app-locales $PKG --locales es >/dev/null ;; esac
  adb shell rm -rf /sdcard/Android/data/$PKG/files/looks/$look
  if [ "$look" = es ]; then run $look consentFirstUse
  else for m in consent consentSettings consentSettingsOff report experimental addSheet search; do run $look $m; done; fi
  mkdir -p "$OUT"; rm -rf "$OUT/$look"; adb pull /sdcard/Android/data/$PKG/files/looks/$look "$OUT/$look" >/dev/null
done
reset
