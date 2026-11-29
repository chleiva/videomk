# VideoMK external API: security design for a later "front door" (R200, decision D2, 29 Nov 2026)

**Status: design only. The external gateway is a skeleton and stays OFF.** Owner decision D2 (29 Nov 2026): the service API is **internal only first** (IAM-signed, same AWS account). The external front door is built only if it can be made hyper-secure at near-zero cost. This document is the concrete design, the price, and the go/no-go test. Recommendation at the end: **keep it internal until the pre-launch checklist (section 11) passes.**

Labels: **L** list price read on 29 Nov 2026 on the AWS pricing pages (the pages quote us-east-1; eu-west-1 may differ by a few percent, so all totals are **E**); **E** estimate; **CNV** could not verify. Not legal advice; not a penetration test. Related: `VIDEOMK_SERVICE_API.md` (the contract and the internal gateway), `ARCHITECTURE.md` section 8 (module security), `PRODUCT_REQUIREMENTS.md`.

## 1. Scope and principles

| # | Principle | What it means here |
|---|---|---|
| 1 | **Off by default** | A separate stack `videomk-<stage>-extapi`, deployed only with `-c extapi=1`. With the flag absent there is no public hostname, no DNS record, no WAF, no tokens. The internal service API (`videomk-<stage>-svc`, IAM) is unchanged and never gets a public route. |
| 2 | **Separate blast radius** | The external stack holds no business data. It validates, authenticates, throttles, then calls the same Lambdas/code paths as the internal API through its own narrow IAM role. A compromise of the gateway tier cannot read tables or buckets directly. |
| 3 | **Invite-only private beta** | No self-signup, no public docs portal, no free tier. An admin (owner) creates each customer after a human check. Target: 2 to 10 vetted B2B customers. |
| 4 | **Identity from the credential, never from the body** | `{account}` (workspace account) is looked up server-side from the credential. A request that contains an account id, tenant id or user id in path/body/header for another tenant is rejected. The external path drops `{account}` entirely (`POST /v1/videos`). |
| 5 | **Least privilege, default deny** | Every endpoint needs a scope; a new customer gets the minimum scope set; admin routes (`S01`, `S03`, `S04`, `S05`, `S27`) are not exposed externally at all. |
| 6 | **Money is capped twice** | Per-key credit/USD caps in our code, plus request-rate quotas at the gateway. A leaked key can burn at most one day's cap. |
| 7 | **Kill in seconds** | One feature flag turns the whole door off; one admin action revokes one customer; no deploy needed. |
| 8 | **Boring, managed parts** | WAF managed rules, Cognito, KMS, API Gateway: no home-made crypto, no custom protocol. |

## 2. Reference architecture (all OFF until the checklist passes)

```mermaid
flowchart LR
  C["Customer server (static egress IP)"] -->|"TLS 1.2+, token + API key"| WAF["AWS WAF web ACL (managed rules, rate rule, IP allowlist)"]
  WAF --> GW["API Gateway REST API (custom domain, usage plan, request validation)"]
  GW --> AUTH["Cognito authorizer (client-credentials JWT, scopes)"]
  AUTH --> MAP["Lambda: tenant mapper + spend guard (DynamoDB: key -> account, caps)"]
  MAP --> SVC["Same thin Lambdas as the internal svc API"]
  SVC --> VMK["VideoMK engine (unchanged)"]
  GW -.->|"logs, metrics"| CW["CloudWatch alarms + kill switch (SSM flag)"]
  VMK -->|"signed webhook (HMAC) via SQS"| EGR["Egress Lambda (SSRF-safe, allowlist)"] --> CUST["Customer webhook URL (HTTPS, allowlisted)"]
  C -->|"pre-signed URL, short expiry"| S3["S3 (media/upload prefix, private, no public access)"]
```

Why a **REST API** (API Gateway v1) and not the HTTP API used by the internal gateway: **AWS WAF cannot be attached to an HTTP API** (supported resources: CloudFront, API Gateway *REST* API, ALB, AppSync, Cognito user pool, App Runner, and others: AWS WAF Developer Guide, read 29 Nov 2026). REST APIs also give usage plans, per-key throttle/quota, request validation models, and a resource policy for IP allow-lists, which is exactly the control set needed. REST API costs USD 3.50 per million requests against USD 1.00 for HTTP API (**L**): irrelevant at beta volume. (Alternative: CloudFront in front of an HTTP API with WAF on CloudFront: more moving parts, rejected.)

## 3. Customer onboarding, credentials, rotation, revocation

1. **Invite-only.** Owner approves the company (legal name, contact, contract/terms accepted, intended use). An admin script (`extapi_admin`, run with step-up auth, same pattern as the owner console) creates, in one transaction: a VideoMK workspace account (`S01`), a Cognito **app client** (resource-server scopes), an API Gateway **API key** attached to a **usage plan**, and a DynamoDB `ExtKey` record (see section 4). The scripts never print secrets to logs.
2. **Shown once.** The client secret and API key are displayed once to the admin over an encrypted channel (password manager share or encrypted email, never plain chat or e-mail) and are never retrievable from our UI afterwards. We store only identifiers and a **SHA-256 fingerprint** of the API key (256-bit random; a fast hash is correct for high-entropy keys) for lookup and audit. Honest limit: **Cognito itself stores the app-client secret** (encrypted at rest; `DescribeUserPoolClient` returns it to anyone with that IAM permission). Mitigation: only the onboarding role may call it, CloudTrail alarm on any call, and rotation (below). If the owner requires "hashed only, even inside the identity provider", use the fallback in section 5 (own token endpoint with hashed keys).
3. **Rotation.** Each customer has two credential slots. Rotate every 90 days (reminder from the admin tool) or at once on suspicion: create a new app client + key, customer switches, old pair deleted after confirmation. Deleting a Cognito app client invalidates its client secret immediately; already issued access tokens stay valid until they expire (default **60 min**; Cognito minimum is 5 min; a 15-minute TTL is possible but raises the token cost 4x, section 12).
4. **Instant revocation.** One admin action: (a) set `ExtKey.state = revoked` (checked by the mapper Lambda on every call, so tokens already issued stop working within the request), (b) delete the API key from the usage plan, (c) delete the app client. Effect on live traffic: next request fails 403. Also revoke webhooks and set the workspace account `paused` (`S27`) if abuse is suspected.
5. **Offboarding.** Revoke, delete the account and its data on request (`S05`), keep an audit tombstone.
6. **No shared credentials, no human-style accounts.** One customer = one workspace account = one or two app clients. A customer who wants staging gets a **test** key (`vmk_test_...`, canned responses, zero cost, section 7).

## 4. Tenant identity and authorisation

* Gateway authorizer validates the Cognito JWT (signature, issuer, expiry, `client_id`, scopes). A **mapper Lambda** (behind the authorizer, reused by every route) resolves `client_id -> {account, state, scopes, caps, allowed_ips, webhook_ids}` from a DynamoDB table `extkey` (partition key = `client_id`; no scan). Cached 30 s in memory. The mapped `account` is injected into the internal call; the request body is **never** trusted for account, user, plan or price fields (the request schema forbids unknown properties, `additionalProperties: false`).
* **Object-level authorisation (BOLA):** every `video_id`, `library item id`, `subscription id` in a request is looked up with the mapped account as part of the key; a foreign id returns **404** (not 403, so ids cannot be probed). Ids are random (UUIDv5 over account+key for videos, ULID elsewhere), never sequential.
* **Scopes (least privilege):**

| Scope | Allows (external route) |
|---|---|
| `videomk/read` | `GET /v1/videos`, `GET /v1/videos/{id}`, `GET /v1/videos/{id}/assets`, `GET /v1/capabilities`, `GET /v1/limits`, `GET /v1/health` |
| `videomk/quote` | `POST /v1/videos/quote` (no charge, no model call) |
| `videomk/write` | `POST /v1/videos`, `POST /v1/videos:batch`, cancel, resume, retry, delete |
| `videomk/library` | upload slots and library routes (`S07`, `S08`) |
| `videomk/webhooks` | subscription routes (`S23`, `S24`) |
| `videomk/edit` | plan read and edit operations (`S19`, `S20`); off by default |
Default customer set: `read`, `quote`, `write`. Library/webhooks/edit are granted per customer on request. Never exposed: `S01`, `S03`, `S04`, `S05`, `S27` (accounts, credit grants, usage rollups, deletion, state), internal `S22`.
* **Spend and rate caps per key** (both enforced; the first one that trips wins): usage plan (rate/burst/quota per day or month) at the gateway, plus our **spend guard** in the mapper: `daily_credit_cap`, `daily_usd_cap` (from `S11` `max_cost_usd` sums), `max_videos_in_flight`, `max_batch_items`. Defaults for a new beta customer: 5 requests/s burst 10, 2,000 requests/day, 30 videos/day, 60 credits/day, 5 videos in flight. A cap hit returns `429 quota_exceeded` and raises an alarm. Credits are the customer's own prepaid wallet (a workspace account balance granted by an admin or by Stripe, `PAYMENTS_STRIPE.md`): **no post-paid usage, no credit line**, so there is no unbounded bill.

## 5. Authentication options compared (and the recommendation)

| | A. **OAuth2 client-credentials** (Cognito resource server) | B. **HMAC request signing** (SigV4-style, timestamp + nonce) | C. **mTLS** (client certificates on the custom domain) |
|---|---|---|---|
| How | customer exchanges `client_id`/`secret` for a 60-min JWT, sends `Authorization: Bearer` | each request signed with a per-customer secret over method, path, body hash, timestamp; nonce stored for replay window | gateway checks client certificate against our CA truststore (S3) at the TLS layer |
| Security | good: short-lived, scoped, standard, audited service; **bearer** token stolen from a customer log is usable until expiry (60 min; 15 min if the owner pays for it) | very good: no bearer, a captured request cannot be replayed (timestamp +/- 5 min, nonce) or altered; but the **server must hold the secret** (a database leak exposes all customers), and every customer must implement signing correctly | strongest channel binding; stolen API key alone is useless; cert theft needed; can be combined with A or B |
| Our work | low (managed) | medium: authorizer Lambda, nonce table (DynamoDB TTL), signing spec, SDKs/examples | medium: own small CA (offline root, private key in a safe), cert issuance, expiry reminders, truststore updates; **avoid AWS Private CA (about USD 400/month, L, CNV)**: use a self-managed CA |
| Customer burden | low (every HTTP library does it) | medium to high (clock sync, canonicalisation) | medium (cert handling, rotation, some proxies break mTLS) |
| Price (3 customers) | Cognito M2M **USD 2.25 per 1,000 token requests, no free tier** (**L**): 3 customers x ~730 tokens/month (1 token per hour, always on) = about USD 4.9/month | USD 0 for tokens; authorizer Lambda and DynamoDB nonce rows under USD 1; 1 secret per customer in Secrets Manager USD 0.40 each | custom-domain mTLS itself has no extra fee (CNV: check); CA operations are time, not money |
| Revocation | delete client + `ExtKey.state` | delete secret | revoke by removing/blocking the cert fingerprint in `ExtKey` (no CRL on API Gateway: handle in the mapper) |

**Recommendation (private beta):** **A as the base, plus three cheap hardening layers**: (1) a second factor at the gateway, the **API key** of the usage plan (sent as `x-api-key`; it identifies the plan and is checked before the JWT is even parsed, so floods of unauthenticated calls die at the cheapest layer); (2) a **per-customer IP allow-list** (resource policy or WAF IP set; beta customers are servers with static egress, so this is mandatory for `videomk/write` unless the owner waives it for one customer in writing); (3) **replay protection on mutating calls** through the mandatory `Idempotency-Key` (a replayed create returns the original, never a second charge) and a short-lived token. This closes the main weakness of bearer tokens without building signing SDKs. **C (mTLS) is the optional upgrade** for a customer who asks for the strongest option (enable per customer on a second custom domain; no impact on others). **B is not recommended** for the first external release because it needs reversible secrets at rest and a customer-side implementation burden; revisit only if a customer cannot use static IPs and requires non-bearer auth.
**Fallback if "hashed credentials only" is a hard requirement:** replace Cognito with our own token endpoint: `POST /oauth/token` (Lambda) verifies `client_secret` against a stored hash (SHA-256 of a 256-bit random secret), returns a short-lived (15 to 60 min) JWT signed by a KMS asymmetric key (sign operations USD 0.15 per 10,000, **L**; key USD 1/month), and an authorizer Lambda verifies it. Cost is about USD 1 to 2 per month (cheaper than Cognito) but it is **our own auth code**: needs an independent security review before use. Not recommended unless the requirement forces it.

## 6. Edge protection: WAF, throttles, TLS

* **WAF web ACL** on the REST API stage: AWS managed rule groups **Core rule set (common)**, **Known bad inputs**, **Amazon IP reputation list**; a **rate-based rule** (block an IP exceeding, say, 300 requests per 5 minutes; a second one on the `Authorization`/`x-api-key` header aggregation key); an **IP-allowlist rule** for the beta (allow customer IP sets, block the rest, for all routes except `/health`); body-size rule (reject over 1 MB: the API takes JSON only, media goes by pre-signed URL). Start in **count mode** for a week with logging, then switch to block. WAF logs to CloudWatch (redacted headers: authorization and x-api-key fields are redacted in the WAF logging config), 30-day retention.
* **WAF price (L, 29 Nov 2026):** until **31 Jan 2027**: web ACL USD 5.00/month + USD 1.00 per rule and USD 1.00 per managed rule group per month + USD 0.60 per million requests. **From 1 Feb 2027 AWS replaces the ACL/rule/rule-group charges with USD 0.01 per hour per protected resource (about USD 7.30/month) + USD 0.60 per million requests** (Bot Control targeted, ATP and similar carry a USD 5 per million premium; we do not use them). Our configuration today = 5 + 3 groups x 1 + 2 rules x 1 = **USD 10.00 fixed**, from February about **USD 7.30**.
* **API Gateway:** TLS 1.2 minimum security policy on the custom domain (`TLS_1_2`), default execute-api endpoint **disabled** (`disableExecuteApiEndpoint`) so the only door is the WAF-protected custom domain; stage throttle (account-wide 50 req/s, burst 100 by default; per-method lower for `POST /v1/videos`), request validators on every method (JSON schema, `additionalProperties: false`, max string lengths, enum for options), max request body 10 MB hard limit by the service (we cap lower in the model), response headers: `Strict-Transport-Security`, `Cache-Control: no-store`, `X-Content-Type-Options: nosniff`.
* **DDoS:** AWS Shield Standard is automatic and free; Shield Advanced (USD 3,000/month) is **not** justified for a private beta (**L**, CNV exact price). The cost-runaway risk of volumetric abuse is bounded by WAF rate rules and the fact that billing is per request not per bandwidth for blocked traffic.

## 7. Input validation, size limits, idempotency, test keys

* Strict schema per route (the OpenAPI file is the single source: used to generate the API Gateway request models and the contract tests). Unknown fields rejected. `prompt` 3 to 2,000 chars (the consumer limit), `brief` total 2 KB, `target_minutes` 0.25 to 12 and **lower per customer** (`max_minutes`, default 2), `library_media` at most 60 ids, `items` at most 50 per batch (default 20 externally), `Idempotency-Key` 8 to 64 chars **required** on every POST.
* Unicode normalisation and control-character stripping on text fields; no HTML rendering anywhere; the safety gate (`S09`/inside `S11`) is mandatory and not skippable externally (a safety `blocked` still stops the video, strikes still apply to that customer's account).
* **No direct S3 access for customers.** Uploads: `POST /v1/library/items` returns a **pre-signed POST** (not PUT) with conditions: exact `key` under `w/<account>/uploads/<random>`, `content-length-range` (for example 1 KB to 50 MB photos, 2 GB videos only if the plan allows), `Content-Type` fixed to one declared type, expiry **5 minutes**, `x-amz-server-side-encryption`. After upload, `complete` triggers VideoMK's existing library checks (magic-byte sniff, decode test, safety scan). Downloads: signed CloudFront/S3 URLs, **expiry 15 minutes** (internal 1 h stays internal), `Content-Disposition: attachment`, never public buckets (S3 Block Public Access on, bucket policy denies non-TLS).
* **Test keys** (`vmk_test_`): a separate app client mapped to a fake workspace that returns canned responses and never calls Bedrock/Polly/render: zero cost, lets customers integrate safely.

## 8. Webhooks, SSRF and egress

* Customer webhooks are configured only through the admin or `videomk/webhooks` scope, **HTTPS only, public DNS name only, no IP literals, no non-standard ports, no redirects followed**. At creation and **at every delivery** the egress Lambda resolves the name and refuses private, loopback, link-local (169.254.0.0/16 incl. the metadata address), CGNAT, multicast and IPv6 equivalents (re-resolve after connect to defeat DNS rebinding: pin the resolved IP for the connection; reuse `engine/netsafe.py` logic and its tests). Per-customer **allowlist of webhook hostnames** (the beta default: exact hostnames agreed at onboarding).
* Signed deliveries: `VideoMK-Signature: t=<unix>,v1=<HMAC-SHA256(secret, t + "." + body)>` with a per-subscription secret (Secrets Manager, shown once), 5-minute tolerance, delivery id for dedupe, 8 retries over 24 h through SQS with a DLQ, response body ignored and truncated, timeout 5 s, payload size at most 64 KB, no secrets or signed media URLs inside the payload (events carry ids; the customer fetches assets with its own token).
* Network: the egress Lambda runs **outside the VPC** with an IAM role that has no access to tables or buckets (it only reads the queue and one secret prefix), so even a successful SSRF has no internal data to reach; IMDSv2 is not applicable to Lambda but credentials in the environment are scoped to that role only. If a VPC is ever used, a NAT with an egress firewall allowlist is required.
* Inbound callbacks from platforms (Stripe, OAuth redirects) are a different surface: `PAYMENTS_STRIPE.md` and `PUBLISHING_AND_COMPLIANCE.md`.

## 9. Logging, detection, kill switch, abuse and cost-runaway guards

| Area | Control |
|---|---|
| Logging | API Gateway access logs (request id, client id, route, status, latency, source IP, user-agent, WAF action) to CloudWatch, **no** headers, bodies, prompts, tokens, API keys, narration or PII; 30 to 90 days. CloudTrail (management events) for the admin actions. WAF logs with `authorization`/`x-api-key` redacted. |
| Detection (alarms, SNS to the owner phone/e-mail) | 4xx/5xx rate spike per client; 401/403 burst (credential stuffing); WAF blocked-request spike; first request from a new IP for a client; token requests above the expected baseline (Cognito cost and abuse signal); daily credit cap at 80 %; `quota_exceeded` count; webhook failure rate; any `DescribeUserPoolClient` call; any change to the `extkey` table outside the admin role; root or admin login anomalies. About 12 alarms (counted in the cost). |
| Kill switch | SSM parameter `/videomk/<stage>/extapi/enabled` read by the authorizer/mapper (60 s cache). `false` = every external call returns 503 with `Retry-After`; per-customer `ExtKey.state`. WAF has a pre-built "block all" rule that an admin can flip to enforcing in one console action as a second path. Full removal: `cdk destroy videomk-<stage>-extapi` (no data lives there). |
| Cost-runaway guards | per-key daily caps (section 4); account-level `max_cost_usd` per video (S11); a global external daily USD ceiling and an AWS Budgets alert (the first two budgets are free) at 50/80/100 %; Bedrock and render spend stay under the existing length-aware per-video cap and `stop_all` switches; no retries on paid calls by the gateway; credits are prepaid so the worst case is the balance. |
| Abuse | one customer = one workspace account: safety strikes (3 blocks in 24 h pause creation) stay per customer; contract allows immediate suspension; content takedown path (`PUBLISHING_AND_COMPLIANCE.md` section 7). |
| Dependency and secrets hygiene | no secret in the repo or CDK context (secrets are created by the admin tool into Secrets Manager/Cognito); `pip-audit`/`npm audit` and a pinned lockfile in CI for the gateway Lambdas; Dependabot-style weekly check; minimal Lambda packages; SBOM list kept per release; IAM role per Lambda, no `*` resources; KMS key policy limited to the stack roles; secret scanning in CI and the existing `record_test_run.py` redaction; rotation drill each quarter; `cdk-nag`/IAM Access Analyzer run on `cdk synth`. |

## 10. Threat model (STRIDE style)

| # | Threat | STRIDE | Mitigation | Residual risk |
|---|---|---|---|---|
| T1 | Stolen client secret or API key used from the attacker's machine | Spoofing | IP allow-list, 60-min tokens, two factors (JWT + API key), instant revoke, alarm on new IP | Low: attacker needs both secrets and a customer IP; if the customer's server itself is compromised, calls come from the allowed IP (spend caps limit damage) |
| T2 | Bearer token leaked in a customer log, replayed | Spoofing/Repudiation | 60-min expiry; IP allow-list; idempotency keys stop double-charge replays | Low-medium inside the token window from an allowed IP |
| T3 | Tenant A reads or deletes tenant B's video/asset (BOLA) | Elevation/Info disclosure | account derived from credential; every lookup keyed by mapped account; random ids; 404 on foreign ids; cross-tenant tests in CI | Low (depends on test coverage: keep as release gate) |
| T4 | Body injects `account`, `plan`, `price`, `credits` (mass assignment) | Tampering | closed request schemas, server-side mapping, response never echoes internal fields | Low |
| T5 | Prompt/content abuse to produce unsafe or illegal video | Abuse | VideoMK safety gate mandatory, strikes per account, daily caps, human onboarding | Medium (content risk is inherent; detection + suspension) |
| T6 | Cost runaway: loop or leaked key creates thousands of videos | DoS (economic) | prepaid credits only, per-key daily caps, usage plan quotas, Budgets alarms, kill switch | Low (loss bounded by one day's cap or the balance) |
| T7 | Volumetric DDoS / request floods | DoS | Shield Standard, WAF rate rules, API key checked first, throttles | Low-medium (large L7 attack could still run up WAF/API request fees: alarm + kill switch) |
| T8 | Credential stuffing / brute force on the token endpoint | Spoofing | Cognito client secrets are random 256-bit; WAF rate rule on the token path; alarm on 401 bursts | Low |
| T9 | SSRF through webhooks or media URLs | Info disclosure/Elevation | HTTPS + hostname allowlist, private-range block with IP pinning, no redirects, egress role without data access | Low |
| T10 | Forged webhook calls to the customer or from Stripe/platform to us | Spoofing | HMAC signature with timestamp, tolerance 5 min, per-subscription secret; Stripe signature verification (`PAYMENTS_STRIPE.md`) | Low |
| T11 | Malicious file upload (polyglot, huge, malware) | Tampering/DoS | pre-signed POST conditions (size, type, key), magic-byte and decode checks, no execution, isolated prefix | Low-medium (media parsers are a classic target: keep libraries patched) |
| T12 | Secrets exposed through logs, errors, support tickets | Info disclosure | no secrets in logs, redacted WAF logs, generic error bodies with `request_id`, secret scanning | Low |
| T13 | Insider or compromised admin identity issues keys/grants credits | Elevation/Repudiation | admin tool with step-up auth, CloudTrail alarms on admin actions, two-person rule for caps above default (process), no external route for grants | Medium (process control) |
| T14 | Supply chain: malicious dependency in the gateway Lambdas | Tampering | pinned lockfiles, audit in CI, minimal packages, no wildcard IAM | Low-medium |
| T15 | Misconfiguration exposes the default `execute-api` endpoint or a public bucket | Info disclosure | default endpoint disabled, S3 Block Public Access, `cdk synth` assertions in CI, IAM Access Analyzer | Low |
| T16 | Replay of an old signed webhook or stale event | Repudiation | timestamp window, event ids deduped | Low |
| T17 | Data residency/regulatory exposure of a customer's content | Compliance | processor terms (DPA), sub-processor list, region promise only per `ARCHITECTURE.md` 10 | Medium (legal flag) |
| T18 | Customer endpoint down causes webhook retry storm | DoS (self) | 8 retries over 24 h, DLQ, per-customer circuit breaker | Low |

## 11. Pre-launch security checklist (all items must pass before enabling `extapi`)

**OWASP API Security Top 10 (2023) mapping**

| OWASP | Control in this design | Test before launch |
|---|---|---|
| API1 Broken object level authorisation | mapped account in every key; 404 on foreign ids | automated cross-tenant matrix for every route (two test tenants) |
| API2 Broken authentication | Cognito client-credentials, 60-min tokens, API key, IP allow-list, no credentials in URLs | token tampering, expired token, wrong audience, wrong issuer, alg=none, missing scope cases |
| API3 Broken object property level authorisation | closed schemas, response allow-list serialiser, no internal fields | mass-assignment and over-exposure tests; response schema diff |
| API4 Unrestricted resource consumption | usage plans, WAF rate rules, per-key caps, body and batch limits, timeouts | load test at 3x caps on fakes; confirm 429 and alarms; large-body and deep-JSON tests |
| API5 Broken function level authorisation | scopes per route, admin routes not exposed | scope matrix test; attempt `S01/S03/S05/S27` via external host (must 404) |
| API6 Unrestricted access to sensitive business flows | caps on creates/day, prepaid credits, idempotency, safety gate | scripted abuse: bulk create, retry loop, cancel/refund cycling (no free credits) |
| API7 Server-side request forgery | webhook allowlist, private-range block, IP pinning, no redirects | SSRF test suite (metadata IP, DNS rebinding, redirects, IPv6, decimal IP) |
| API8 Security misconfiguration | default endpoint disabled, TLS 1.2, security headers, no CORS (server-to-server), IaC assertions | `cdk synth` policy tests; external scan (testssl, header check) |
| API9 Improper inventory management | OpenAPI is the inventory, versioned `/v1`, one stage, old versions removed | route diff between OpenAPI and deployed stage must be empty |
| API10 Unsafe consumption of APIs | outbound calls only to VideoMK internal code, platform APIs unchanged; validate third-party responses | contract tests; timeouts and size limits on outbound calls |

**Checklist**
1. Threat model (section 10) reviewed by someone who did not write it; open residual risks accepted in writing by the owner.
2. **Independent penetration test** of the deployed QA external stack (scope: authn/authz, BOLA matrix, injection, SSRF, upload, rate limits, WAF bypass, webhook signing, token handling). Budget: a small boutique test is typically a few thousand USD (CNV, quote needed): this is the **one non-trivial cost** and the owner must approve it before go-live.
3. Automated tests green: cross-tenant matrix, scope matrix, schema fuzz (Schemathesis or equivalent, against the fake backend: **zero paid calls**), SSRF suite, idempotency replay, kill-switch drill (flag off returns 503 within 60 s), revoke drill (token dies on the next request), spend-cap drill (cap trips, alarm fires).
4. WAF ran in count mode for at least 7 days with no false positives on the customers' real calls, then block mode.
5. Alarms wired to a person with a phone (SNS), runbook written, on-call owner named, a tabletop exercise "leaked key at 3 a.m." done once.
6. Secrets: none in the repo, none in logs (grep test), rotation drill done, CloudTrail alarms active.
7. Legal: DPA and Terms for API customers (acceptable use, rate limits, suspension, liability), sub-processor list, incident notification duty (72 h GDPR) and a security contact page (`security.txt`).
8. Data: retention and deletion tested end to end for an external customer (`S05`), pre-signed URL expiry verified (5 min up, 15 min down).
9. Cost: Budgets alerts live, monthly estimate below confirmed against the first bill (within 20 %).
10. Rollback: `cdk destroy videomk-<stage>-extapi` rehearsed on QA; no data lost because the stack holds none.
11. QA first (account 552357225438, eu-west-1). Prod only when the owner says (account untouched until then).

## 12. Monthly cost of the always-on pieces (E, from list prices read 29 Nov 2026)

Assumptions: 3 beta customers, 1,000,000 external requests per month, 1 token per hour per customer (always on), 1 GB of logs, eu-west-1 treated as equal to the us-east-1 list price.

| Item | Basis (L) | USD / month |
|---|---|---|
| WAF web ACL | USD 5.00 per ACL | 5.00 |
| WAF managed rule groups x3 | USD 1.00 each (core, known bad inputs, IP reputation) | 3.00 |
| WAF custom rules x2 (rate-based, IP allowlist) | USD 1.00 each | 2.00 |
| WAF requests | USD 0.60 per million x 1 | 0.60 |
| API Gateway REST API | USD 3.50 per million x 1 (the 12-month free tier is ignored) | 3.50 |
| Cognito M2M tokens | USD 0.00225 per token request x 3 x 730 = 2,190 requests (no free tier) | 4.93 |
| KMS customer-managed key | USD 1.00 + USD 1.00 for the first rotation; requests inside the 20,000 free | 2.00 |
| Secrets Manager | USD 0.40 per secret x 3 webhook secrets | 1.20 |
| CloudWatch | about 12 alarms x USD 0.10 = 1.20; about 1 GB logs about 0.60 | 1.80 |
| Route 53 + ACM | hosted zone USD 0.50 + queries; ACM public certificates are free (skip if the zone exists) | 1.00 |
| DynamoDB on demand, Lambda, SQS | tiny volumes | 0.50 |
| AWS Budgets, CloudTrail first trail, Shield Standard, TLS certificate | free | 0.00 |
| **Total with traffic (3 customers)** | | **about 25.5** |
| **Total idle (no traffic, no tokens)** | WAF 10 + KMS 2 + secrets 1.2 + alarms 1.2 + DNS 1 | **about 15.4** |
| **From 1 Feb 2027 (WAF per-resource pricing)** | WAF fixed becomes about 7.30: total about 22.8 with traffic, about 12.7 idle | |
Not included: the pen-test (section 11, one-off), video generation cost (credits are prepaid by the customer), Stripe fees. Cost grows mostly with Cognito tokens (USD 1.64 per always-on customer per month) and requests (USD 4.10 per million for WAF + gateway). **Verdict: inside the owner's USD 10 to 30 per month band; the realistic range is USD 13 to 26.** The 60-minute token TTL is the cost basis; a 15-minute TTL would raise the token line to about USD 6.57 per always-on customer (about USD 19.7 for 3) and the total to about USD 40, outside the band, unless tokens are refreshed lazily (only when the customer actually calls): measure in the beta (**E**: USD 2 to 20 for tokens). If shorter tokens are wanted, pair them with the IP allow-list or use the section 5 fallback (about USD 1).

## 13. Go / no-go

**Go (enable `extapi` on QA for one invited customer) only if all hold:** the checklist (section 11) has passed, including the independent pen test and the drills; the always-on cost is confirmed under USD 30 per month; the owner accepts the residual risks T2, T5, T7, T13 in writing; a named person owns alarms and the runbook; one real customer asks for it (a signed pilot, not a hypothetical).
**No-go (stay internal) if any of:** the pen test has an open high finding; the cross-tenant matrix is not fully automated; there is no one on call; the customer cannot give static IPs and will not accept mTLS (then the beta stays bearer-only, which is not acceptable for write scopes); or the owner is not comfortable.
**Recommendation: keep the service API internal (IAM-signed, same account) until the checklist passes.** The skeleton (contract, scopes, stack name, flag, OpenAPI `external` subset) is kept current in `VIDEOMK_SERVICE_API.md` so nothing is lost; building the stack is about 5 to 8 agent-days (**E**), plus the pen test, and only starts when a pilot customer exists. Re-read the AWS prices and the WAF February 2027 change before the go decision.

Sources (read 29 Nov 2026): aws.amazon.com/waf/pricing; aws.amazon.com/cognito/pricing; aws.amazon.com/api-gateway/pricing; aws.amazon.com/secrets-manager/pricing; aws.amazon.com/kms/pricing; docs.aws.amazon.com/waf/latest/developerguide/waf-chapter.html; OWASP API Security Top 10 2023.
