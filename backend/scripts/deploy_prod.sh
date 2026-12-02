#!/usr/bin/env bash
# R265: the stacks of the `prod` stage, in order, one step at a time (docs/PRODUCTION_STAGE_PLAN_2026-11-30.md section 7).
#   scripts/deploy_prod.sh <step> [diff|deploy]          default mode is `diff` (cdk diff --no-change-set: reads, changes nothing); `deploy` is explicit
# steps, in this order:  main  vidup  share  main2  lv  lvd  tracer  clips  admin  admin2  guard
# values that are not in stages.json come from the environment (none of them is a secret):
#   API_CERT_ARN   ISSUED ACM certificate for backend.videomk.com in eu-west-1        (main, main2)
#   AUTH_CERT_ARN  ISSUED ACM certificate for login.videomk.com in us-east-1           (main, main2; leave unset to start on the default Cognito domain)
#   SHARE_CERT_ARN / SHARE_HOST   ISSUED us-east-1 certificate and its host (share.videomk.com)   (share; optional)
#   ADMIN_HOST     the console's CloudFront name from the first admin deploy              (admin2)
#   SMOKE_AUTH=1   main: also switch on the admin password flow of the mobile client for scripts/prod_smoke.py (main2 without it switches it off; preflight --mode post fails while it is on)
# main2 = the main stack again with the vidup / share addresses that only exist after those stacks: it reads them from their outputs, so nothing is typed. Every later deploy of the main
#         stack (the login.videomk.com switch with AUTH_CERT_ARN, a code release) must use main2, never main: `main` alone would drop those two addresses from the functions.
# Everything runs with the stage's profile (qa) and refuses any other account. No step creates DNS records: the plan lists them for the zone's owner.
set -euo pipefail
cd "$(dirname "$0")/.."
step="${1:?step: main vidup main2 share lv lvd tracer clips admin admin2 guard}"; mode="${2:-diff}"
export AWS_PROFILE=qa AWS_REGION=eu-west-1 AWS_DEFAULT_REGION=eu-west-1 BUILDX_NO_DEFAULT_ATTESTATIONS=1
[ "$(aws sts get-caller-identity --query Account --output text)" = "552357225438" ] || { echo "Refusing: not the QA/prod account" >&2; exit 1; }
case "$mode" in diff) verb=(diff --no-change-set) ;; deploy) verb=(deploy --require-approval never) ;; *) echo "mode: diff|deploy" >&2; exit 2 ;; esac
cdk() { npx --yes aws-cdk@latest "${verb[@]}" --no-version-reporting "$@"; }
out() { aws cloudformation describe-stacks --stack-name "$1" --query "Stacks[0].Outputs[?OutputKey=='$2'].OutputValue" --output text; }
main_args=(videomk-prod -c stage=prod -c "apiCertArn=${API_CERT_ARN:?API_CERT_ARN}")
[ -n "${AUTH_CERT_ARN:-}" ] && main_args+=(-c authDomain=login.videomk.com -c "authCertArn=$AUTH_CERT_ARN")
[ "${SMOKE_AUTH:-}" = 1 ] && main_args+=(-c adminPasswordAuth=1)   # ONLY for the cut-over smoke test (scripts/prod_smoke.py); the next `main2` deploy without it switches it off again
case "$step" in
  main)   cdk "${main_args[@]}" ;;
  vidup)  cdk videomk-prod-vidup -c stage=prod -c vidupStack=1 ;;
  main2)  cdk "${main_args[@]}" -c "vidupApiUrl=$(out videomk-prod-vidup VidupApiUrl)" \
              $( [ -n "$(out videomk-prod-share ShareBucketName 2>/dev/null || true)" ] && echo "-c shareBucket=$(out videomk-prod-share ShareBucketName) -c shareDistributionId=$(out videomk-prod-share ShareDistributionId)" ) ;;
  share)  pool="$(out videomk-prod UserPoolId)"; clients="$(out videomk-prod UserPoolClientId),$(out videomk-prod MobileClientId)"
          table="$(aws lambda get-function-configuration --function-name videomk-prod-VideoGenerationSFLauncher --query 'Environment.Variables.VIDEOS_TABLE' --output text)"
          fbt="$(aws cloudformation describe-stacks --stack-name videomk-prod --query "Stacks[0].Outputs[?contains(OutputKey,'FeedbackTableName')].OutputValue | [0]" --output text)"   # R389/R269: turns on "Report this video" (store rule); never leave it out
          [ -n "$fbt" ] && [ "$fbt" != None ] || { echo "no FeedbackTableName output on videomk-prod" >&2; exit 1; }
          extra=(-c "shareFeedbackTable=$fbt"); [ -n "${SHARE_CERT_ARN:-}" ] && extra+=(-c "shareHost=${SHARE_HOST:?SHARE_HOST}" -c "shareCertArn=$SHARE_CERT_ARN")
          cdk videomk-prod-share -c stage=prod -c share=1 -c "sharePoolId=$pool" -c "shareClientIds=$clients" -c "shareVideosTable=$table" ${extra[@]+"${extra[@]}"} ;;
  lv)     cdk videomk-prod-lv -c stage=prod -c longVideo=1 ;;
  lvd)    cdk videomk-prod-lvd -c stage=prod -c lvDigest=1 ;;
  tracer) cdk videomk-prod-wb-tracer -c stage=prod -c objectTracer=1 ;;
  clips)  cdk videomk-prod-clips-obs -c stage=prod -c clipsAlarms=1 ;;
  admin)  cdk videomk-admin-prod -c stage=prod -c admin=1 -c "adminAlertEmail=ssm:/videomk/prod/alert_email" ;;
  admin2) cdk videomk-admin-prod -c stage=prod -c admin=1 -c "adminAlertEmail=ssm:/videomk/prod/alert_email" -c "adminHost=${ADMIN_HOST:?ADMIN_HOST (output ConsoleHost of the first admin deploy)}" ;;
  guard)  cdk videomk-prod-guard -c stage=prod -c guard=1 ;;
  *) echo "unknown step $step" >&2; exit 2 ;;
esac
