#!/usr/bin/env bash
# Archive the Beta build (QA backend, no debug code) and upload it to TestFlight. `--prod` archives the Release configuration against the production backend instead (see below).
# Needs the App Store Connect API key variables in the repo's .env (gitignored) and an app record for com.videomk.app in App Store Connect.
#   mobile/ios/scripts/testflight.sh            upload
#   mobile/ios/scripts/testflight.sh --local    only build a signed .ipa (no upload, no app record needed)
# The provider sign-in buttons follow the environment (project.yml keeps them off by default):
#   VMK_AUTH_GOOGLE=YES VMK_AUTH_APPLE=YES mobile/ios/scripts/testflight.sh
set -euo pipefail
root="$(cd "$(dirname "$0")/../../.." && pwd)"
get() { grep -E "^$1=" "$root/.env" | head -1 | cut -d= -f2- | sed -E "s/^['\"]//; s/['\"]$//; s/[[:space:]]+$//"; }
KID=$(get APP_STORE_CONNECT_API_KEY_KEY_ID); ISS=$(get APP_STORE_CONNECT_API_KEY_ISSUER_ID); KP=$(get APP_STORE_CONNECT_API_KEY_KEY_FILEPATH)
case "$KP" in /*) ;; *) KP="$root/$KP";; esac
[ -n "$KID" ] && [ -n "$ISS" ] && [ -f "$KP" ] || { echo "App Store Connect key variables or key file missing in .env" >&2; exit 1; }

out="${TMPDIR:-/tmp}/videomk-testflight"; rm -rf "$out"; mkdir -p "$out"
dest=upload; extra="<key>manageAppVersionAndBuildNumber</key><true/>"
config=Beta; prod=()
for a in "$@"; do
  case "$a" in
    --local) dest=export; extra="" ;;
    # R265: the PRODUCTION backend (stage prod, docs/PRODUCTION_STAGE_PLAN_2026-11-30.md section 6): the Release configuration with the three addresses from the environment
    # (output ApiHost / AuthDomain / UserPoolClientId of the prod stack; none is a secret) and both social buttons on. Same code as Beta: no debug hooks either way.
    --prod) config=Release
            : "${VMK_API_BASE:?set VMK_API_BASE (https://backend.videomk.com)}" "${VMK_AUTH_DOMAIN:?set VMK_AUTH_DOMAIN (https://login.videomk.com)}" "${VMK_CLIENT_ID:?set VMK_CLIENT_ID (the MobileClientId output of videomk-prod)}"
            prod=("VMK_API_BASE=$VMK_API_BASE" "VMK_AUTH_DOMAIN=$VMK_AUTH_DOMAIN" "VMK_CLIENT_ID=$VMK_CLIENT_ID" "VMK_AUTH_GOOGLE=${VMK_AUTH_GOOGLE:-YES}" "VMK_AUTH_APPLE=${VMK_AUTH_APPLE:-YES}" "VMK_SHARE_API_BASE=${VMK_SHARE_API_BASE:-}") ;;
  esac
done
cat > "$out/ExportOptions.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>method</key><string>app-store-connect</string><key>destination</key><string>$dest</string>
  <key>teamID</key><string>39ANXJNUTL</string><key>signingStyle</key><string>automatic</string>
  <key>uploadSymbols</key><true/>$extra
</dict></plist>
PLIST

cd "$root/mobile/ios"
xcodegen generate >/dev/null
# Archive unsigned (a development profile would need a registered test device); the export step signs for distribution.
switches=()
[ -n "${VMK_AUTH_GOOGLE:-}" ] && switches+=("VMK_AUTH_GOOGLE=$VMK_AUTH_GOOGLE")
[ -n "${VMK_AUTH_APPLE:-}" ] && switches+=("VMK_AUTH_APPLE=$VMK_AUTH_APPLE")
echo "sign-in switches: ${switches[*]:-none (email only)}"
xcodebuild archive -project VideoMK.xcodeproj -scheme VideoMK-TestFlight -configuration "$config" -destination 'generic/platform=iOS' \
  -archivePath "$out/VideoMK.xcarchive" CODE_SIGNING_ALLOWED=NO CODE_SIGN_IDENTITY="" ${prod[@]+"${prod[@]}"} ${switches[@]+"${switches[@]}"} | tail -1
/usr/libexec/PlistBuddy -c "Print :VMKAuthGoogle" -c "Print :VMKAuthApple" "$out/VideoMK.xcarchive/Products/Applications/VideoMK.app/Info.plist" | paste -sd' ' - | sed 's/^/in the archive (Google Apple): /'
xcodebuild -exportArchive -archivePath "$out/VideoMK.xcarchive" -exportPath "$out/export" -exportOptionsPlist "$out/ExportOptions.plist" \
  -allowProvisioningUpdates -authenticationKeyPath "$KP" -authenticationKeyID "$KID" -authenticationKeyIssuerID "$ISS" 2>&1 | grep -E "error|EXPORT|Upload" || true
echo "output in $out"
