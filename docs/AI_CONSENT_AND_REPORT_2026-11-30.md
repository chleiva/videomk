# AI data consent and Report this video (R269, 30 Nov 2026)

**Status: BUILT, NOT DEPLOYED, DARK.** Branch `ai-consent-report` (from `d5b95f43`). Server, iPhone and Android. Deterministic tests only, no model call, no AWS write, live spend USD 0.00.
Closes E3 and E4 of `docs/STORE_COMPLIANCE_AUDIT_2026-11-30.md` (Apple 5.1.2(i) and 1.2; Google Play AI-generated content).

## 1. AI data consent

### What the person sees
One sheet, at the first action that would send their content, never at launch, never again after agreeing unless the server's version rises:
Create (the first tap), Better dictation (the mic, only where Better dictation would be used), adding a video to Create, adding photos or videos to My media.
**Not now** (or swiping the sheet away) sends nothing: Create stays as it is and asks again next time; the mic falls back to the phone's own dictation; the picked media is left out.
Nothing is ticked beforehand; the two buttons are equally easy to reach.

Text (English; the Spanish twin is in the string catalogs, `consent.*` on iPhone, `strings_consent.xml` on Android):

> **Your content and AI**
> To make a video, VideoMK sends what you type or say, your photos, and the pictures and sound of your videos to AI services.
> The services we use are Amazon Web Services, OpenAI and Tavily. (the names come from the server list; "What each one does" opens one line per provider)
> They write and narrate your video, understand your media and check that it is safe.
> We do not use your content to train AI models. You can change your mind any time in Settings.
> Read the Privacy Policy
> [Agree and continue]  [Not now]

Spanish: "Tu contenido y la IA", "Para crear un video, VideoMK envía a servicios de IA lo que escribes o dices, tus fotos, y las imágenes y el sonido de tus videos.", "Los servicios que usamos son ...", "Escriben y narran tu video, entienden tu contenido y revisan que sea seguro.", "No usamos tu contenido para entrenar modelos de IA. Puedes cambiar de opinión cuando quieras en Ajustes.", "Aceptar y continuar" / "Ahora no".

Where the claims come from (nothing invented): providers and purposes from audit A3 and C1 (`common/ai_consent.PROVIDERS`: AWS = Bedrock with Anthropic Claude and Cohere models plus Polly; OpenAI = speech to text for Better dictation and video sound, and safety checks of photos and videos; Tavily = web search with a short query from the topic, never photos, "may use queries to improve its own service" as `privacy.ts` says). "We do not use your content to train AI models" is the first sentence of the privacy page. The sheet does NOT say that providers are contractually barred from training: the audit marks that UNVERIFIED for OpenAI. Google (generic clip prompts only), the stock libraries and the stores receive none of the person's content and are not listed.

**Settings**: row "AI data use" / "Uso de datos con IA" with the status (Allowed / Not allowed), opening the same text with "You allowed this on 30 November 2026." and **Withdraw permission** (a confirmation dialog: "VideoMK will ask again before it sends anything to AI services. Videos you already made stay as they are."). After withdrawal the sheet shows again at the next action. If not allowed, the same screen offers "Agree".

### Contract (server)
Record: one item per account in the **usage table**, `{user_id: "aiconsent:<sub>", day: "v", version, at, platform, app_version}`, no TTL. Chosen over the wallet or entitlements tables because capabilities, the wallet function (which serves the routes), the launcher, dictation and the video-upload API already reach the usage table, so the feature adds no table, no function and one IAM statement (video-upload API: `GetItem` on keys `aiconsent:*` only). `common/deletion.USAGE_PREFIXES` lists the prefix: **account deletion removes the record** (test: `test_the_account_deletion_removes_the_record`, and the existing deletion tests write every prefix).

Routes (Cognito, path user must be the token subject, like every neighbour; served by the wallet function; native apps only, no CORS preflight yet):

| Call | Answer |
|---|---|
| `GET /users/{id}/ai-consent` | 200 `{required, version, consented, consent: {version, at, platform, app_version} or null, providers: [{id, name, what}], privacy_url}` (localized by `X-Locale`, `Cache-Control: no-store`) |
| `PUT` `{version, platform: ios|android|web, app_version?}` | 200 the same status. 409 `{code: "ai_consent_version", version: <current>}` when the version sent is not the current one. The same version again keeps the first date. 400 `bad_request` |
| `DELETE` | 200 the same status (withdrawn; deleting an absent record is fine) |

The same block is `capabilities.ai_consent`, so the apps need no extra call at start (they adopt it only when nothing is known yet; a call's answer is newer than a cached copy). Providers live in ONE place, `backend/lambdas/common/ai_consent.py` `PROVIDERS` (en and es); the apps carry a bundled fallback (`consent.p.*`).

### Enforcement and the knob
Knobs in `common/plans.KNOBS`, set with `backend/scripts/plans_admin.py config set <knob> <value>` (live within a minute, no deploy):
- `ai_consent_version` (int, default 1): raise it when the provider list or the purposes change; everybody is asked again at their next action.
- `ai_consent_required` (bool, default **false**): ON makes these answer **403** `{"code": "ai_consent_required", "message": ..., "version": N}` until the account agreed to the current version: the Create launcher (generate, retry, resume; not quote, cancel, delete or draft), Better dictation (before the audio is read), the video-upload `analyse` and `from-library` calls. OFF: nothing is refused (today's builds keep working) and the record is never read. With the knob ON a read problem answers 503 `ai_consent_unavailable` (nothing is sent without a confirmed consent).
The apps never treat the 403 as a sign-out; it makes the next action show the sheet (`ApiError.consentRequired` / `ConsentRequired`).

### Flip procedure
1. Deploy the main stack, the video-upload stack and the share stack (section 3).
2. Ship store builds that carry the sheet (the apps ask regardless of the knob; the knob only makes the server refuse).
3. When the builds are out (or the lead decides): `plans_admin.py config set ai_consent_required true --stage <stage>`. Roll back: `... false`.
4. After a text change: `config set ai_consent_version <n+1>`.
Released builds without the sheet receive the 403 as a generic failure: switch the knob on only after the forced or expected update.

### Not enforced on the server (client asks, server does not refuse)
- Adding photos or videos to My media (library upload and ingest: moderation, descriptions, fingerprints). The apps ask first; there is no server refusal yet (not wired in this task).
- The request check `POST .../videos/brief` (a Claude call on the typed words) runs just before generate; the apps ask before it, the server refuses at generate.
- Long-video summaries (`lv` stack), deck upload.
Each is a small follow-up if the owner wants it enforced.

## 2. Report this video

Apps: **Report this video** / **Denunciar este video** in the video More menu (finished videos), a short sheet: four reasons as a list of chips (Offensive or harmful; Wrong or misleading; Someone's privacy; Something else), none chosen beforehand, an optional text (1000), Send. Confirmation: "We received your report. A person will review it within 2 working days." Failures keep the typed text and offer Try again.
It posts through the existing feedback route: `POST /users/{id}/feedback {"kind": "content_report", "video_id", "reason": "harmful|misleading|privacy|other", "text"?, "app", "version", "locale", "context": "video_menu"}` (docs/FEEDBACK.md section 8). Same rate limit as feedback. The video id is not checked against the account (a person can only know their own ids).

**How it reaches the admin.** There is no admin-console feedback view: feedback reaches the owner only by the daily email (`feedback_digest`). The smallest change that makes reports visible: the email now lists `content_report` first (`=== content_report (n) ===`) with one `REPORT of video <id> (reason: ...)` line per report, and the table row carries `video_id` and `reason`.

**Public share page.** Viewers without an account see "Report this video" under the video (only on pages made after the share stack has the report route: `REPORT_ENABLED`). It opens a plain HTML form (no JavaScript, same origin `/report`) served by a new function in the share stack through a CloudFront behavior `/report` in front of an HTTP API of its own (`share_report.py`):
- GET `/report?t=<token>&l=en|es` shows the form; POST `/report` (fields `t`, `reason`, `text`, a hidden trap field `website`) stores the report and shows a thank-you page. English and Spanish; other page languages show English.
- Stored in the **same feedback table**: `kind` `content_report`, `video_id` `share:<token>`, `share_token`, `reason`, `app` `share`, `userId` `anonymous`, so the digest lists it. Find the video: scan the videos table for `share_token = <token>`.
- Limits (all before anything is written): per viewer 5 an hour and 15 a day; per share 20 a day; everybody 300 a day; body at most 8 KB, text at most 1000 characters; the function has reserved concurrency 5; API throttle 5 per second, burst 10. A filled trap field is answered like a success and stored nowhere; a share that is not live (no page in the bucket) is answered "no longer shared".
- No address is stored: the viewer is the `CloudFront-Viewer-Address` header (set by CloudFront), hashed with a salt of the day, kept in counters with a TTL of about a day (an IPv6 address counts by its /64). The report row has no address. The text is never logged.
- Weak point, stated: the HTTP API is also reachable directly, where the viewer header could be sent by the caller; the per-share and global limits still hold.
- Deploy: `-c shareFeedbackTable=<main stack output FeedbackTableName>` (without it the stack and the pages have no report route).

## 3. Resources and deploy

- **Main stack**: +4 resources (the `ai-consent` API resource and its GET, PUT, DELETE methods; one Lambda permission already shared with the wallet function). Sandbox synth with every flag on: 490 to 494 (the guard in `tests/test_plans_cdk.py` is now 494); `cdk synth videomk-qa -c stage=qa` with the usual flags and deviceProof 495; QA as deployed: 479 now, 483 after. Six left under 500.
- **Video-upload stack**: one IAM read statement (the consent rows only).
- **Share stack**: a function, its role and log group, one table (counters), one HTTP API, a CloudFront behavior, an origin request policy and a response headers policy.

## 4. What web still needs
**Update, branch `web-consent-report` (BUILT, NOT DEPLOYED):** everything in this list is built on the web (sheet at first Create, Better dictation and adding media; Settings row with Withdraw; "Report this video" in the watch page menu) and the main stack carries the CORS change below (`PUT`, `DELETE` in `common/http.CORS_HEADERS`, ONE `OPTIONS` preflight on `ai-consent`: +1 resource, 495 in the sandbox, 484 on QA, 491 on prod). The web follows the apps' first-use rule: it asks once even while `ai_consent_required` is off. Only the owner legal review remains. Original list:

- The sheet at the web app's first Create (and Better dictation, adding media), reading `capabilities.ai_consent` and calling the three routes (`platform: "web"`).
- A Settings row "AI data use" with Withdraw.
- CORS: the `ai-consent` resource has no OPTIONS method (the apps are native); web needs `PUT` and `DELETE` allowed in `common/http.CORS_HEADERS` for these responses and one `add_cors_preflight` (1 more resource: 495 sandbox, 484 on QA).
- "Report this video" on the web watch page: `frontend/src/lib/feedback.ts` posts `{text, kind, app, ...}`; it needs `kind: "content_report"`, `video_id`, `reason` and an optional text (the server accepts it today). A small change, not built here.
- The privacy page and `docs/` texts: owner legal review (OpenAI and Tavily named, voice audio, 2-working-day review promise).

## 5. Tests
- Server: `tests/test_ai_consent_r269.py` (state, version bump, knob off = old behaviour, knob on = refusals at generate, retry, resume, dictation, video upload; deletion; capabilities; texts), `tests/test_report_r269.py` (kind validation, email, public route validation and limits, no stored address, share page link, stack shape and least privilege), `tests/test_ai_consent_cdk_r269.py`.
- iPhone: `AIConsentTests`, `ReportTests` in `VideoMKCore` (parsing, status rules, model flows with a fake server, an older server, report body). Android: `AiConsentTest`, `ReportTest` (the same, plus the real client against a mock server).
- Not verified: the sheets were not looked at on a simulator or emulator screen (iPhone: built only; Android: compiled and unit-tested only); no instrumented UI test was run; the share-page route and CloudFront behavior were synthesized, not deployed.
