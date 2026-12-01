#!/usr/bin/env bash
# Publish the web app (app.videomk.com) built for the QA back end. `site.sh app` alone defaults to the OLD production values and would repoint the live app, so always publish through this
# wrapper (the values are public build-time settings, not secrets; see docs/WEB_LIVE_2026-12-01.md). Needs the repo-root .venv on PATH (backend/.venv has an old aws-cdk-lib).
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="$(cd ../ && pwd)/.venv/bin:$PATH"
export PUBLIC_API_BASE=https://rj1uhfqld0.execute-api.eu-west-1.amazonaws.com/prod
export PUBLIC_AUTH_DOMAIN=https://videomk-qa-225438.auth.eu-west-1.amazoncognito.com
export PUBLIC_COGNITO_CLIENT_ID=7g62dmqrbs2prbvffqihi39b25
export PUBLIC_SHARE_API_BASE=https://xolfxgozc3.execute-api.eu-west-1.amazonaws.com
export PUBLIC_AUTH_GOOGLE=1
exec scripts/site.sh app
