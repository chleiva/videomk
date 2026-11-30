#!/bin/sh
# Sends the Google Play store listing (texts, icon, feature graphic, phone screenshots; English and Spanish) through the Play API with fastlane.
#   docs/brand/store/play/publish_listing.sh <service-account-key.json> [check]
# "check" only validates with Google (nothing is saved). Without it the listing is saved; it does not touch any build or track.
# The service account needs the Play Console permission "Manage store presence" on com.videomk.app.
# Optional: PROMO_URL=https://www.youtube.com/watch?v=... adds the promo video link.
set -e
KEY="${1:?path to the service-account key}"; MODE="${2:-save}"
HERE="$(cd "$(dirname "$0")" && pwd)"; T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
for L in en-US es-ES es-419; do
  case "$L" in en-US) TXT=en-US; P=EN ;; *) TXT=es; P=ES ;; esac
  D="$T/android/$L"; mkdir -p "$D/images/phoneScreenshots"
  cp "$HERE/listing/$TXT/"*.txt "$D/"
  [ -n "$PROMO_URL" ] && printf '%s\n' "$PROMO_URL" > "$D/video.txt"
  cp "$HERE/../videomk-play-store-icon-512.png" "$D/images/icon.png"
  cp "$HERE/out/Feature-$P.png" "$D/images/featureGraphic.png"
  i=1; for f in "$HERE/out/$P-"[1-8]-*.png; do cp "$f" "$D/images/phoneScreenshots/${i}_$(basename "$f")"; i=$((i+1)); done
done
EXTRA=""; [ "$MODE" = check ] && EXTRA="--validate_only true"
cd "$T"   # never run fastlane from inside the repo
# --track internal: fastlane wants an existing release to hang the listing on (production has none yet); with changelogs skipped the release is not changed
# shellcheck disable=SC2086
fastlane supply --package_name com.videomk.app --json_key "$KEY" --metadata_path "$T/android" --skip_upload_aab true --skip_upload_apk true --skip_upload_changelogs true --track internal $EXTRA
