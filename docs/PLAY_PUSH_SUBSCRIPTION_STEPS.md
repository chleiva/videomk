# Play real-time notifications: what the owner types (4 Dec 2026)

Google Cloud project id: `videomk-515921` (the older docs say `videomk-billing`; use this one). Topic: `projects/videomk-515921/topics/play-rtdn`.
No secrets in this file. Both pay stacks are deployed (purchase switches off) and their secrets `videomk/qa/pay/google` and `videomk/prod/pay/google` exist
(service account key, package `com.videomk.app`, audience, push email, a different link key per stage; link keys never change after launch).

## 1. Token creator grant (A7g), once
Cloud Console > IAM and Admin > Service Accounts > `videomk-pubsub-push@videomk-515921.iam.gserviceaccount.com` > Permissions (or Principals with access) > Grant access:
principal `service-<project number of videomk-515921>@gcp-sa-pubsub.iam.gserviceaccount.com`, role **Service Account Token Creator**.
(Project number: Cloud Console home, "Project info".)

## 2. Two push subscriptions on the topic `play-rtdn` (A7h)
Pub/Sub > Subscriptions > Create subscription. Delivery type **Push**, **Enable authentication** on, service account
`videomk-pubsub-push@videomk-515921.iam.gserviceaccount.com`. Audience must be exactly the same text as the endpoint. Leave other settings at defaults.

| Subscription ID | Endpoint URL | Audience |
|---|---|---|
| `play-rtdn-qa` | `https://c32rxz4cne.execute-api.eu-west-1.amazonaws.com/purchases/webhooks/google` | same URL |
| `play-rtdn-prod` | `https://e6yd238je9.execute-api.eu-west-1.amazonaws.com/purchases/webhooks/google` | same URL |

## 3. Play Console (A9)
Monetize > Monetization setup > Real-time developer notifications: topic name `projects/videomk-515921/topics/play-rtdn`,
content **Subscriptions and all voided purchases**, then **Send test message**. Both subscriptions receive it; each stack answers 200 (counts `GoogleTestMessage`).

## 4. Still open for the owner (in this order)
Google Payments merchant account, subscription products `videomk_pro` and `videomk_max` (base plans `monthly`, `yearly`; grace on, hold on, pause off), licence testers,
then QA test run (PAYMENTS_SLICE2 section 8), then the switch: `plans_admin.py config set purchases_google_on true --stage qa` (QA first), later `--stage prod`.
`pay_api_base` is already set on both stages (harmless alone); `purchases_google_on` is off on both.

## 5. State checked 4 Dec 2026
QA PayApiUrl `https://c32rxz4cne.execute-api.eu-west-1.amazonaws.com`, prod PayApiUrl `https://e6yd238je9.execute-api.eu-west-1.amazonaws.com`.
An unsigned POST to each webhook answers 401, and the verify route without a login answers 401.
