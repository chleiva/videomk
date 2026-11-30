#!/bin/bash
# R286: smoke test of an ALREADY BUILT release APK (signed, minified) on the connected emulator or phone.
# Signed-out run, no credentials: install, start, wait, then assert the process is alive, the app is in front, and
# `dumpsys activity exit-info` records no crash, ANR, native crash or low-memory kill since the launch.
#   mobile/android/scripts/release-smoke.sh path/to/app-release.apk [seconds_to_wait (default 20)] [--keep-data]
# Needs one device or emulator (set ANDROID_SERIAL when several are attached). Exit 0 = pass, 1 = fail. It never touches a secret.
set -u
APK="${1:?usage: release-smoke.sh <apk> [seconds] [--keep-data]}"; WAIT="${2:-20}"; KEEP="${3:-}"
PKG=com.videomk.app; ACT=$PKG/.MainActivity
fail() { echo "SMOKE FAIL: $*"; exit 1; }
[ -f "$APK" ] || fail "no such file: $APK"
[ "$(adb get-state 2>/dev/null)" = device ] || fail "no single device/emulator attached"
# exit reasons that mean the process died by itself: 4 crash, 5 native crash, 6 ANR, 3 low memory, 7 initialization failure, 13 other
bad_exits() { adb shell dumpsys activity exit-info $PKG | grep -oE "reason=(3|4|5|6|7|13) \([A-Z ()a-z]*\)" | wc -l | tr -d ' '; }
LOG=$(mktemp -t release-smoke.XXXXXX)
adb install -r "$APK" >/dev/null 2>&1 || fail "install failed (a downgrade needs a higher versionCode, or the signature differs: uninstall first)"
[ "$KEEP" = "--keep-data" ] || adb shell pm clear $PKG >/dev/null
adb shell pm grant $PKG android.permission.POST_NOTIFICATIONS >/dev/null 2>&1
BEFORE=$(bad_exits)
adb logcat -c; adb logcat -v threadtime > "$LOG" 2>&1 & LP=$!
adb shell am force-stop $PKG
START=$(adb shell am start -W -a android.intent.action.MAIN -c android.intent.category.LAUNCHER -n $ACT | tr -d '\r')
echo "$START" | grep -q "Status: ok" || { kill $LP; fail "activity did not start: $START"; }
for i in $(seq 1 "$WAIT"); do
  sleep 1
  [ -n "$(adb shell pidof $PKG)" ] || { kill $LP; echo "--- last log lines with FATAL:"; grep -A12 "FATAL EXCEPTION" "$LOG" | cut -c1-200 | head -30; fail "process died after $i s (see exit-info below)"; }
done
kill $LP 2>/dev/null
TOP=$(adb shell dumpsys activity activities | grep -m1 topResumedActivity | grep -o "$PKG/[^ ]*")
[ "$TOP" = "$ACT" ] || fail "app is not in front after ${WAIT}s (top: ${TOP:-none})"
AFTER=$(bad_exits)
[ "$AFTER" = "$BEFORE" ] || fail "exit-info shows $((AFTER-BEFORE)) new crash/ANR/low-memory exit(s)"
grep -q "FATAL EXCEPTION" "$LOG" && fail "FATAL EXCEPTION in logcat"
grep -E "ANR in $PKG" "$LOG" >/dev/null && fail "ANR in logcat"
rm -f "$LOG"
echo "SMOKE PASS: $(echo "$START" | grep TotalTime | tr -d ' ') ms to first frame, alive and in front after ${WAIT}s, no crash/ANR/low-memory exit recorded"
