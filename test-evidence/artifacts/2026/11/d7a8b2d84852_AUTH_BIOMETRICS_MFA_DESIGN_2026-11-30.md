# Biometrics and MFA: design and recommendation (2026-11-30)

Tracker row: R239. Status: **design done, nothing built**. Spend: USD 0 (documentation reading and read-only `describe` calls on QA).

**Owner question (30 Nov 2026):** "Shall we implement login with biometrics? And MFA for Web?" Delegated to the lead's recommendation.

Words used. **App lock**: the app asks for Face ID, Touch ID or fingerprint (or the phone passcode) when it opens; the sign-in itself is unchanged. **TOTP**: the six-digit code from an authenticator app. **Passkey**: a sign-in key kept on the phone or computer and unlocked with Face ID, fingerprint or the screen lock; nothing to type, cannot be phished. **MFA**: a second proof after the password.

Source dates: every AWS page below was read on 2026-11-30 (the AWS pages show no date; "read" is the date that counts). AWS state is from read-only `describe` calls on QA (account 552357225438, eu-west-1) on the same day. **Prod was not touched.**

---

## 0. The answer in one table

The lead's starting view mostly held. Where the evidence changed it (admin MFA already built, no refresh-token binding in v1, the apps also ask for the code, a linked Google or Apple login bypasses app MFA) the change is in bold in the last column.

| Option | Who it protects | Effort | Cost | Risk | Recommendation |
|---|---|---|---|---|---|
| **A. Admin console MFA** (mandatory) | The owner console (kill switches, customer prompts, costs) | **Already built and live on QA**: pool MFA `ON`, passkey with user verification, Essentials. Left: prove the token claims, a second break-glass admin, decide the passkey address before prod. S | USD 0 (1 MAU, inside the free tier) | Passkey is bound to a `cloudfront.net` address: a later move to our own domain makes every admin register again | **Do first, but as a verification slice, not a build.** The lead's "make it mandatory" is already true on QA |
| **B. Mobile biometric app lock** (opt-in, off by default) | Someone holding the owner's unlocked phone | iOS M, Android M (3 to 4 days each), no server change | USD 0 | Annoying if it prompts too often (photo picker, share sheet, dictation permission) | **Do second.** Gate the screen and the sensitive actions. **Do not bind the refresh token to the biometric in v1** (section 4.2: it breaks background uploads and refresh for little gain) |
| **C. Optional TOTP for native web and app accounts** | Accounts whose password leaks (reuse, stuffing) | L (pool setting, a short-lived enrolment app client, Settings screen, recovery flow) | USD 0 extra per user (TOTP is in every plan) | Recovery is the hard part (section 3); needs a deploy to QA and prod | **Do third, optional for users, never forced.** **Not "MFA on the web only": once a user enrols, the apps ask for the code too, inside Cognito's own sign-in page, with no app change** |
| **D. Passkeys for customers** | Same as C, with less friction | M to L, mostly pool config and device testing | USD 0 extra on Essentials | Unproven in the app's browser sheet; passkeys are for native accounts only | **Do last, behind a QA proof.** Better than TOTP when it works; the owner's console already uses it |
| E. SMS MFA | Weak: SIM swap | S | Per message through SNS, price varies by country (not looked up: see 2.6) | Sandbox, origination identities, fraud | **No** |
| F. Email-code MFA | Very weak: email is also the recovery channel | S | SES | Cognito will not allow it with our "email only" recovery | **No** |
| G. Adaptive (risk-based) auth | Account takeover attempts | M | Plus plan: USD 0.020 per MAU with **no free tier** (2.5) | Does not cover Google or Apple users; MFA must be optional | **Not now.** Revisit past 10,000 MAU |
| H. Bind the refresh token to a biometric key | Device malware | M to L | USD 0 | Breaks background refresh; key invalidation signs people out | **Not in v1** |
| I. Users who sign in with Google or Apple | Provider's job | none | none | A linked account is only as strong as its weakest sign-in method (2.4) | **Agree with the lead:** app MFA covers native accounts only, and we say so honestly |

Three decisions for the owner are at the end (section 7).

---

## 1. What exists today (verified)

### 1.1 Cognito pools

| | Customer pool `videomk-qa` (`eu-west-1_NiWZ6eHoo`) | Admin pool `videomk-admin-qa` (`eu-west-1_zipW5vzZq`) |
|---|---|---|
| Defined in | `backend/backend_stack.py` lines 468 to 527 | `backend/admin_stack.py` lines 194 to 225 |
| Feature plan (live) | **ESSENTIALS** (`UserPoolTier`). The CDK does not set it; it is the AWS default for new pools | **ESSENTIALS**, set explicitly (`FeaturePlan.ESSENTIALS`, "passkeys need Essentials") |
| MFA (live) | **`OFF`** (`get-user-pool-mfa-config`) | **`ON`**, software token enabled, WebAuthn relying party `d1aoqi2jnahm8s.cloudfront.net`, user verification `required` |
| First factors | `PASSWORD` | `PASSWORD`, `WEB_AUTHN` |
| Recovery | verified email only | `admin_only` (no "forgot password"; command line) |
| Sign-up | self sign-up on, email as the name, password 10+ characters | off; 20+ characters; one user |
| Users | about 26 (estimate) | 1 |
| Identity providers | Google, Sign in with Apple (QA has both on) | none |
| Sign-in page | **Managed login (newer)**, domain `videomk-qa-225438` version `20261122212940` (`login_branding/cdk.py`, on by default) | no domain, no hosted page; the console page calls Cognito's API directly |
| Triggers | Pre sign-up `auth_presignup` (links Google/Apple to the email account) | Post authentication (audit file plus email to the owner) |

App clients of the customer pool (live):

| Client | Flows | Tokens | Notes |
|---|---|---|---|
| `MobileClient` | `ALLOW_ADMIN_USER_PASSWORD_AUTH`, `ALLOW_REFRESH_TOKEN_AUTH`, authorization code | access 60 min, id 60 min, **refresh 60 days** | The admin password flow is created only when `stage != prod` and needs IAM credentials: it is for QA scripts. **The apps do not use it**: iOS `AuthService.swift` and Android `Auth.kt` use authorize with code and PKCE (`scope=openid email profile`) through `ASWebAuthenticationSession` and a Custom Tab, then `/oauth2/token` |
| `WebClient` | authorization code | access and id 60 min (default), **refresh 30 days** (default) | token revocation on for both clients |

So the lead's worry about `ADMIN_USER_PASSWORD_AUTH` is smaller than it looked: turning MFA on does not break the apps. It matters only for QA scripts (section 2.7).

### 1.2 Where tokens live and the refresh flow

| Platform | Storage | Protection | Refresh |
|---|---|---|---|
| iOS | Keychain generic password, `kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly` (`VideoMKCore/TokenStore.swift`) | Device-bound, not in backups, readable after first unlock **on purpose**: background refresh, push-triggered fetches and finished background transfers need it | `grant_type=refresh_token` inside `APIClient.perform`; foreground refresh on return (`AppModel.swift`) |
| Android | `EncryptedSharedPreferences`, AES-256, master key in the Android Keystore (`SecureTokenStore.kt`); `allowBackup=false` | Key is not user-authentication-bound | `Auth.kt` refresh |
| Web | **`localStorage`** key `vmk_auth_tokens` (`frontend/src/lib/auth.ts`, comment: "XSS is the main risk") | Readable by any script on the origin | refresh token exchange in `getTokensIfAvailable`; the code keeps the old refresh token because Cognito does not return a new one today |

### 1.3 Sensitive actions and re-authentication today

| Action | Exists? | Re-auth today |
|---|---|---|
| **Delete account** | Yes, app and web | **Server-enforced**: `auth_time` at most 10 minutes old, else 401 `reauth_required` (`common/deletion.recent_auth`). Apps log out of the hosted page and re-authorize with `prompt=login&max_age=0` (`AuthService.swift:54`, `Auth.kt:191`). The old doc says "classic hosted UI ignores it"; **QA is now on managed login, where `prompt=login` is supported** (2.3) |
| Purchases | **Not live**: routes answer 501 (`docs/PLANS.md` section 9) | The store sheet (Face ID or Apple ID or Google) is the OS's. Nothing of ours yet |
| Wallet / credits | The app can only **read** the wallet. Credits are given by hand with `scripts/wallet_admin.py` (AWS credentials, never an API) | Staff authentication is AWS IAM |
| Share links | Yes, opt-in per video, revocable, owner-only | None; low risk |
| Create a video (spends credits) | Yes | None; the cost is capped elsewhere (daily and plan limits) |
| Admin console switches | Yes (QA) | **Server-enforced step-up**: `auth_time` within 300 s (`admin_common.STEP_UP_SECONDS`, `admin_act.py:22`); the page asks for the passkey again |

There is no staff or wallet-admin role inside the customer pool (no group is read anywhere in `backend/`). Staff work through AWS credentials, so "mandatory MFA for staff" is an **AWS** question (1.5), not an app one.

### 1.4 How the admin sign in works

Own pool, no hosted page, `USER_AUTH` flow from the console page. Normal way in: passkey with user verification, which Cognito counts as both factors (`MULTI_FACTOR_WITH_USER_VERIFICATION`). Recovery way in: 20+ character password plus an authenticator code. Tokens last 10 minutes, renewal 60 minutes. Every API route sits behind an API Gateway JWT authorizer for this pool and this client. Pool MFA is **`ON`**, so no token of this pool can exist without a second factor. This is the strongest server-side enforcement there is; the claims check in 5.6 is a second belt.

### 1.5 AWS account itself (read-only look)

QA account: root user MFA on. One IAM user (`local-deployment`, the deploy key), **no MFA device on it, one long-lived access key**. That key can run `account_admin.py`, `wallet_admin.py` and `AdminDeleteSoftwareToken`. This is the real root of trust for every recovery path below. Already open as `ADMIN_CONSOLE_DESIGN` decision 7.9; here it is made specific in section 3.5. Prod was not looked at.

---

## 2. Cognito facts (verified from AWS documentation, read 2026-11-30)

Base URL for all `docs.aws.amazon.com/cognito/latest/developerguide/` pages.

### 2.1 Feature plans and what the pools run
- Three plans: Lite, Essentials, Plus. "The default plan selection for new user pools is Essentials." `cognito-sign-in-feature-plans.html`.
- **Both our QA pools run ESSENTIALS** (live `describe-user-pool`). Prod: not checked. A pool created after 22 Nov 2024 defaults to Essentials; **pin `feature_plan=ESSENTIALS` explicitly on the customer pool in CDK** so a rebuild cannot land on another plan (the admin pool already does).
- By plan (same page, "Features by plan"): TOTP and SMS MFA, ACR/AMR claims in tokens, custom triggers: all plans. Email-OTP MFA, **passkeys**, **step-up authentication**, session management, refresh token rotation, managed login branding: Essentials and Plus. Compromised-credentials detection and **adaptive authentication (risk-based)**: **Plus only** (`cognito-user-pool-settings-threat-protection.html`: "Threat protection is available in the Plus feature plan").

### 2.2 TOTP
- Authenticator-app MFA is in every plan; "Amazon Cognito doesn't support hardware-based MFA"; codes must be HMAC-SHA1 (`user-pool-settings-mfa-totp.html`). Tolerance is 30 seconds either side. After five failed codes the lockout starts (1 second, doubling per extra failure, to about 15 minutes; `authentication-flow-things-to-know.html`, "Lockout behavior").
- **Managed login handles the code prompt at sign-in, and handles enrolment only when MFA is `required`.** With MFA `optional`: "managed login doesn't prompt users. To work with optional MFA, you must build an interface in your app" (`user-pool-settings-mfa.html`); managed login "doesn't support ... setting of MFA preference" (`cognito-user-pools-managed-login.html`, "Managed login scope of operations").
- Enrolment calls: `AssociateSoftwareToken` then `VerifySoftwareToken`, then `SetUserMFAPreference`. **`AssociateSoftwareToken` with an access token needs the scope `aws.cognito.signin.user.admin`** (API reference, `API_AssociateSoftwareToken.html`: "It must include the scope `aws.cognito.signin.user.admin`"). **Our web and mobile clients do not request that scope** (`openid email profile`), so as built today the access token cannot enrol TOTP. This drives the design in 5.1.
- Remove: `AdminDeleteSoftwareToken` ("Use this operation when your user loses access to their TOTP-generating device"), IAM-authorised.

### 2.3 Passkeys (WebAuthn), step-up, claims
- Passkeys: "available in all feature plans except for Lite ... only available in the choice-based authentication flow"; managed login does the work; each user can register up to **20**; registration needs a prior sign-in; **RP ID cannot be on the public suffix list**; "If you change your RP ID, your users must register again"; passkeys cannot be a second factor after a password, but "passkeys with user verification can satisfy MFA requirements" with `MULTI_FACTOR_WITH_USER_VERIFICATION`; no attestation enforcement (`amazon-cognito-user-pools-authentication-flow-methods.html`, passkey section; `authentication-flow-things-to-know.html`). The RP ID defaults to the custom domain, else the prefix domain.
- Mobile caveat quoted from the same page: "Passkey is only functional in mobile applications when Amazon Cognito can locate a `.well-known` association file with your RP ID as the domain." Our apps use a browser sheet, not the native passkey API, so this may not apply. **Unproven: test on QA before promising anything.**
- Passkeys are not offered in the classic hosted UI (`cognito-user-pools-managed-login.html`), which is why the managed-login switch on QA matters.
- With MFA optional, "Optional / TOTP configured: can set up WebAuthn but can't sign in with passkey" (the table in `user-pool-settings-mfa.html`); setting `FactorConfiguration` to `MULTI_FACTOR_WITH_USER_VERIFICATION` fixes that for passkeys with user verification. We would set it.
- ACR and AMR: `amr` values `pwd`, `otp` (TOTP), `swk` (platform passkey), `hwk`, `sms`, `email_otp`, `mfa` (two or more factors), `fed`. ACR level 4 = password plus TOTP; level 3 = passkey alone. **Refresh keeps `acr` and `amr` and does not reset `auth_time`.** Step-up (`acr_values`, `max_age`) needs Essentials and **managed login**; the classic UI "silently ignores" them and reports level 1 even after MFA. **"This feature is rolling out gradually and might not yet be available to your user pool"**: prove it on QA (6.3). (`cognito-user-pools-step-up-authentication.html`, `authorization-endpoint.html`.)
- `prompt=login` re-authenticates even with a session; managed login only; forwarded to Google and Apple, which may still sign the person in silently (`authorization-endpoint.html`).

### 2.4 Federated users (Google, Apple), Hosted UI, custom UI
- "In the case of federated users, Amazon Cognito delegates all authentication processes to the IdP and doesn't offer them additional authentication factors." (`user-pool-settings-mfa.html`). Threat protection cannot be used with federated sign-in either.
- **Consequence for us, not in the lead's view:** `auth_presignup.py` links a Google or Apple identity to the native account with the same verified email. That linked person can then sign in with Google **without any app code even if they enrolled TOTP**. The account is as strong as the weakest method linked to it. Fine and honest, but the settings text must say "two-step sign-in applies when you sign in with your email and password".
- Hosted vs own UI: with managed login, Cognito shows the code prompt automatically ("After a user with MFA signs in with username and password in the managed login pages, they're automatically prompted"); the session for that prompt is 3 minutes. Managed login **does not offer to remember devices** (`amazon-cognito-user-pools-device-tracking.html`: "managed login ... doesn't offer to remember devices"). Remembered devices exist only for SDK flows. So there is no "remember this device"; in practice **the refresh token is the memory**: 30 days on the web client, 60 on the mobile client, MFA asked only at interactive sign-in.
- Our admin console is the own-UI case (SDK calls from the page), already working.

### 2.5 Money (all from https://aws.amazon.com/cognito/pricing/ )
- Essentials: **USD 0.015 per MAU** above **10,000 free MAU** (direct and social sign-in; social users are priced as direct users). Plus: **USD 0.020 per MAU, no free tier**. Lite: tiered from USD 0.0055. Free tier is per account or organisation and does not expire.
- TOTP and passkeys are listed as plan features; **the page states no separate charge** for TOTP, passkeys or step-up. SMS and email messages are billed separately by SNS and SES (page: "see SNS pricing"; SMS rates are per destination, https://aws.amazon.com/sns/sms-pricing/ , **not quoted here**).
- Meaning for us (arithmetic on those rates): QA and prod are separate accounts, so each has its own 10,000 free MAU. At 5,000 MAU nothing is billed with or without MFA. At 20,000 MAU Essentials is USD 150 a month; the same pool on Plus (to get adaptive auth) would be USD 400. MFA, passkeys and the app lock do not change the bill; going to Plus does.
- Region: AWS's launch post says Essentials and Plus are in all Regions where Cognito runs (found through search; the page itself was not opened). **Verified in practice for eu-west-1**: QA pools are Essentials, and the admin pool holds a WebAuthn configuration. **us-west-2 (prod) not verified** (prod not touched).

### 2.6 SMS and email as MFA
SMS needs SNS (sandbox exit, origination identity) and cannot be switched off once configured; email MFA needs Essentials plus **our own SES** and the docs say email MFA cannot be combined with "Email only" recovery, which is our customer-pool setting (`user-pool-settings-mfa.html`, `...-sms-email-message.html`). Rejected for cost, SIM-swap and "the second factor is the recovery channel".

### 2.7 MFA and `ADMIN_USER_PASSWORD_AUTH` (QA scripts)
With optional MFA only users who enrolled get a challenge. A user who has TOTP gets `SOFTWARE_TOKEN_MFA` after `AdminInitiateAuth`; the script must answer with `AdminRespondToAuthChallenge` (`ChallengeName=SOFTWARE_TOKEN_MFA`, `SOFTWARE_TOKEN_MFA_CODE`, `USERNAME`, `Session`) (API model described in `user-pool-settings-mfa-totp.html` and `user-pools-API-operations.html`). Rule: **QA test users used by scripts never enrol**; only the throwaway MFA test user does. The admin flow also does not support remembered devices (same API page).

### 2.8 Adaptive / risk-based
Plus only, needs MFA `optional`, works with username-password flows and managed login, not with federated sign-in, audit-only mode first (two weeks advised). Not recommended now (cost 2.5, no federated cover, little traffic to learn from).

---

## 3. Recovery and lockout design

MFA projects fail at "I lost my phone". The honest limits first.

- **Cognito has no recovery codes.** None are documented in the MFA pages read, and custom challenges (which could verify codes) "can't be done in managed login". Do not promise codes.
- **Password reset by email does not remove TOTP**: after a reset the person still needs the code. The only downgrade point is the explicit "reset two-step sign-in", so that is where the controls go.
- MFA therefore defends against **leaked or reused passwords**, not against someone who controls the person's mailbox (they can reset the password and the two-step). Say that in plain words in the help text.

### 3.1 Customer accounts (optional TOTP)
| Situation | What happens |
|---|---|
| Phone lost, **setup key was saved** | Add the key to a new authenticator app. At enrolment the screen says "Save this key in your password manager. It is the way back if you lose your phone." |
| Phone lost, no key, **another sign-in method** (Google or Apple linked, or a passkey synced by iCloud or Google) | Sign in that way, go to Settings, turn two-step off and on again |
| Nothing left | **Self-service reset by email with a delay**: sign-in page link "I lost my authenticator" starts it. We email the address on file: "Someone asked to turn off two-step sign-in. If this was you, do nothing: it turns off in 24 hours. If not, tap Cancel." Notify again at 12 hours and when done. After 24 hours: `AdminDeleteSoftwareToken`, `AdminSetUserMFAPreference` (disabled), `AdminUserGlobalSignOut`. Built as one small Lambda plus a table with TTL; the cancel link needs no sign-in. This keeps the legitimate owner's exposure to a day of waiting and gives a hijacked-mailbox victim a day only if they can read mail |
| Support asked by chat or mail | **Support never turns two-step off on a claim.** The only support route is the same email loop, started by staff with `scripts/account_admin.py mfa-reset <email>` (to build) which sends the same message and waits the same 24 hours. No ID checks by phone, no "urgent" shortcut: urgency is how this abuse works. Every step goes to an audit record (no email address in it) |
| Locked out by guesses | Five failures start timeouts of 1 s doubling to about 15 minutes. Nothing to do; text says "wait a few minutes" |
| New phone | Passkeys follow the person's iCloud or Google account. TOTP: move the account in the authenticator app (export) or re-add the saved key |

Existing users are never forced into MFA, so launch cannot lock anyone out.

### 3.2 Linked accounts (native plus Google or Apple)
Losing the authenticator never blocks them if the provider still works. If the provider account is lost, the email loop above applies.

### 3.3 Admin console (one owner)
Today the recovery is `admin-delete-user` plus `admin-create-user` (`docs/ADMIN_RUNBOOK.md`: "Locked out"). It works but is a single point of failure on one AWS key. Changes:
1. **Second break-glass admin user** in the same admin pool (costs one MAU, nothing), different name, with its own TOTP and passkey, secret kept offline (paper in a safe). Its sign-in already emails the owner. This is the "second admin resets MFA" without a second person: the second user can sign in and the first is reset with `AdminDeleteSoftwareToken` from the AWS side.
2. Remove a lost passkey without deleting the user: `ListWebAuthnCredentials` / `DeleteWebAuthnCredential` exist for the signed-in user (token-authorised, `user-pools-API-operations.html`); add them to the console's account page so a lost phone does not need the delete-and-recreate.
3. `AdminDeleteSoftwareToken`, `AdminCreateUser`, `AdminSetUserPassword` on the admin pool only for a role that requires `aws:MultiFactorAuthPresent` (IAM condition).

### 3.4 Email-based recovery impact
Customer pool recovery stays "email only". TOTP and passkeys are compatible with it; **email MFA is not** (2.6), which is one more reason it is out.

### 3.5 The AWS root of trust
All admin recovery ends at AWS credentials. Move humans to SSO or role assumption with MFA, keep the deploy key for CI only, rotate it, and confirm root MFA in both accounts (QA done; prod to check by the owner). Without that, console MFA protects the door while the key is under the mat.

---

## 4. Mobile app lock (iOS and Android)

### 4.1 What it protects, and what it does not
It protects the **screen**: a stranger with the unlocked phone cannot open videos, credits or Settings. It does **not** replace the password, does not protect the account on other devices, and does not stop malware. The opt-in text says exactly that.

### 4.2 Gate, not token binding (overturning the lead on one point)
The lead proposed binding the refresh token to a Keychain or Keystore key that needs the user's authentication. Reasons not to, in v1:
- The apps work **in the background** by design: finished background uploads, push-triggered refresh, background refresh (`TokenStore.swift` comment). A token that needs Face ID cannot be read there. The access token lasts 1 hour, so long uploads and push-driven updates would fail whenever the phone is locked.
- Android: a Keystore key with `setUserAuthenticationRequired(true)` is invalidated when biometrics change (`KeyPermanentlyInvalidatedException`), which in practice means signing the user out for a settings change. The current code already treats a Keystore failure as "signed out".
- The threat it adds protection against (someone extracting tokens from a locked, not-backed-up device) is already covered by `ThisDeviceOnly`, no backups (`allowBackup=false`), Keystore encryption.
- A gate plus **fresh authentication before sensitive actions** (below) covers the stolen-unlocked-phone case.
Revisit (call it v2) only if the owner wants protection against a phone that is unlocked **and** rooted, or if a customer contract asks for it.

### 4.3 When the prompt appears
| Moment | Behaviour |
|---|---|
| Cold start | Lock screen first, before any list, cache or credit number is drawn. The token refresh may continue behind it (nothing visible) |
| Return from background | After the grace time: **1 minute** by default; choices "Right away", "1 minute", "5 minutes" in Settings |
| Our own system sheets (photo picker, share sheet, microphone and speech permission, Apple and Google sign-in) | **Do not count as leaving the app.** iOS: only `background` counts, not `inactive`. Android: set an `expectingReturn` flag before launching the picker or permission dialog and clear it on return. This is the number-one cause of annoying locks |
| App switcher | Cover the screen with the logo while locked (iOS: when `inactive`; Android 13+: `setRecentsScreenshotEnabled(false)`). Do **not** use `FLAG_SECURE`: owners screenshot their own videos |
| Sensitive actions | **Delete account**: keep the existing server-enforced full sign-in (the lock never substitutes). Purchases, once live: the store's own Face ID or Google check, plus the lock gate to reach the screen. Wallet, create video, share link: **no extra prompt** (low risk, high annoyance) |

### 4.4 iOS
- `LocalAuthentication`, `LAContext.evaluatePolicy(.deviceOwnerAuthentication, ...)`: biometrics first, **device passcode as fallback**, no custom fallback button needed. Check `canEvaluatePolicy` first.
- `NSFaceIDUsageDescription` in `Info.plist` (and the `InfoPlist.xcstrings` en/es entry): required for Face ID.
- Detect enrolment changes with `evaluatedPolicyDomainState`; store the last value (not secret) next to the setting.
- No Keychain access-control change: the token store stays as is (4.2).
- Layer: logic in `VideoMKCore` (a `LockPolicy` state machine, pure Swift, testable with `swift test`), view in `VideoMK/` (`AppLockView.swift`), setting in `SettingsView.swift`, `AppModel` owns the locked flag.

### 4.5 Android
- `androidx.biometric` `BiometricPrompt` with `BIOMETRIC_STRONG or DEVICE_CREDENTIAL`. Do not set a negative button when `DEVICE_CREDENTIAL` is allowed. `minSdk` is 26: the strong-plus-credential combination is **not supported on Android 10 and lower (API 29 and lower)**; there, use `BIOMETRIC_STRONG` first and `KeyguardManager.createConfirmDeviceCredentialIntent` as the fallback (to confirm on a real device; not tested here).
- Logic in `core/` as a plain Kotlin `LockPolicy` (the `AuthTest.kt` style), UI in `ui/`.
- Biometric prompt without a `CryptoObject` is enough for a gate; no key, so nothing to invalidate.

### 4.6 Removal, change, sign-out, deletion
| Event | Result |
|---|---|
| Biometrics added or changed | Gate keeps working with biometrics or passcode; show nothing. (An attacker who knows the passcode could use it anyway; sensitive actions need a full sign-in regardless) |
| All biometrics removed | Passcode still works |
| **Screen lock removed** | Cannot evaluate: turn the app lock off and show once "App lock is off because this phone has no screen lock." Stay signed in |
| Too many wrong tries | OS locks biometrics and offers the passcode; the lock screen also has a visible **Sign out** link so nobody is trapped |
| Sign out | Clears the setting and the "offered" flag |
| Account deletion | After the 202, the local wipe (already specified in `ACCOUNT_DELETION.md` section 3) also clears the lock settings |
| Raw biometric data | Never leaves the device and is never visible to the app: the OS returns only success or failure |

### 4.7 Store policy and privacy
- **App Store**: `NSFaceIDUsageDescription` mandatory; no biometric data is collected, so the privacy label does not change (**owner or legal to confirm**; the app only receives pass or fail). No required-reason API entry is needed for `LocalAuthentication` that we know of; check against `PrivacyInfo.xcprivacy` when building.
- **Google Play**: no declaration; do not log or send any biometric result. Data safety form: no change.
- Add one sentence to the privacy text (marked for owner review, like the other legal text): "If you turn on App lock, your phone checks your face or fingerprint. We never receive or store it."

### 4.8 Accessibility
Use the system prompts only (VoiceOver and TalkBack work, they are the OS's own). Lock screen: one button "Unlock", the title read first, focus on the button on appear, announce "Locked" and "Unlocked", no timed auto-dismiss, a text alternative (passcode) always present, Dynamic Type and font scale supported, Spanish text grows about 25% (`docs/I18N.md`). A person who cannot use biometrics never has to turn it on; it is optional.

### 4.9 Opt-in sheet (offered once, after the first sign-in, and always reachable in Settings)
Minimalist and honest. `{biometric}` = Face ID, Touch ID, fingerprint or face unlock (from the platform), or "your phone passcode" when none is enrolled.

| Key | English | Spanish |
|---|---|---|
| `lock.optin.title` | Lock VideoMK with {biometric}? | ¿Bloquear VideoMK con {biometric}? |
| `lock.optin.body` | VideoMK will ask for {biometric} or your phone passcode when you open it. It keeps other people out if they pick up your unlocked phone. | VideoMK pedirá {biometric} o el código de tu teléfono al abrirla. Así nadie más entra si coge tu teléfono desbloqueado. |
| `lock.optin.honest` | This is a lock for this phone only. It does not replace your password or protect your account on other devices. Your face or fingerprint never leaves your phone. | Es un bloqueo solo para este teléfono. No sustituye tu contraseña ni protege tu cuenta en otros dispositivos. Tu cara o tu huella nunca salen del teléfono. |
| `lock.optin.on` | Turn on | Activar |
| `lock.optin.later` | Not now | Ahora no |
| `lock.optin.footer` | You can change this any time in Settings. | Puedes cambiarlo cuando quieras en Ajustes. |
| `lock.settings.title` | App lock | Bloqueo de la app |
| `lock.settings.after` | Ask for {biometric} | Pedir {biometric} |
| `lock.after.now` / `.1m` / `.5m` | Right away / After 1 minute / After 5 minutes | Al instante / Tras 1 minuto / Tras 5 minutos |
| `lock.screen.title` | VideoMK is locked | VideoMK está bloqueada |
| `lock.screen.unlock` | Unlock | Desbloquear |
| `lock.screen.signout` | Sign out | Cerrar sesión |
| `lock.off.noscreenlock` | App lock is off because this phone has no screen lock. | El bloqueo de la app está desactivado porque este teléfono no tiene bloqueo de pantalla. |
| `lock.prompt.reason` (OS prompt text) | Unlock VideoMK | Desbloquear VideoMK |

"Off by default, offered once": "Not now" marks the offer as shown on this device; it never reappears on its own.

---

## 5. Web and cross-device MFA (optional TOTP, passkeys, admin enforcement)

### 5.1 Pool and client changes (customer pool)
1. `mfa=OPTIONAL`, `mfa_second_factor=otp only` (CDK `cognito.Mfa.OPTIONAL`; `sms=False, email=False`). In-place pool update; confirm with `cdk diff` before deploy. MFA must be optional for passkeys-with-MFA and for any later adaptive auth.
2. **A third app client `SecurityClient`** (public, authorization code and PKCE, scope `openid aws.cognito.signin.user.admin`, same callback host, access token 5 to 10 minutes, tokens **kept in memory only**, no refresh token stored). Why not add the scope to `WebClient`: that scope lets any access token call `SetUserMFAPreference` (an XSS thief could turn MFA off), `DeleteUser` (delete the Cognito user, bypassing our deletion pipeline) and `UpdateUserAttributes` (`user-pools-API-operations.html` token-authorised list). Our web tokens are in `localStorage`; the broad scope would put those powers there for 30 days.
3. Keep `WebClient` and `MobileClient` unchanged. Managed login shows the TOTP prompt to enrolled users with no client change.

### 5.2 Enrolment UI (Web Settings, new "Security" card)
Flow, all on the `SecurityClient`:
1. Settings, Security: "Two-step sign-in" with a status line (Off or On, "with an authenticator app") and one button.
2. Press **Turn on**: redirect to authorize with `client_id=SecurityClient`, `prompt=login`, `max_age=0` (a fresh password sign-in proves it is the person; works on managed login, 2.3). Back on `/settings/security` with the code; exchange for tokens in memory.
3. `AssociateSoftwareToken` returns the secret. Show **a QR code (an `otpauth://` URL drawn locally; no external service) and the key in groups of four with a Copy button**, then the line "Save this key in your password manager. It is the way back if you lose your phone."
4. A **6-digit field** (`inputmode="numeric"`, `autocomplete="one-time-code"`, paste allowed, one field not six boxes). `VerifySoftwareToken`; on success `SetUserMFAPreference` (TOTP enabled and preferred). Drop all tokens. Toast "Two-step sign-in is on."
5. **Turn off**: same re-authentication (the sign-in itself now asks the code, which proves possession), then `SetUserMFAPreference` disabled. Federated-only accounts see the card disabled with "You sign in with Google/Apple, which handle this for you."
Mirror: the admin console already implements enrolment against the SDK flow (`admin_console/site/app.js`); reuse its approach and error mapping, not its code (different site, different pool).
Mobile: no enrolment screen in v1; a person enrols on the web and then the apps ask for the code in the browser sheet. **Prove on QA that the browser-sheet redirect to `com.videomk.app://auth/callback` still happens after the code prompt.**

### 5.3 Challenge screen
Cognito's managed-login page (already branded, en and es through `lang`). Nothing to build. Session for the code is 3 minutes (2.4). We do not own the text; if the Cognito wording is not good enough, that is a branding setting, not code.

### 5.4 "Remember this device"
**Not offered, deliberately** (2.4): managed login cannot do it, and the SDK route would mean replacing the sign-in page. In practice the refresh token is the memory (web 30 days, apps 60 days) and the code is asked only at interactive sign-in. The tradeoff to know: a stolen web refresh token (XSS on `localStorage`) skips MFA for up to 30 days, because refresh keeps `amr`. Mitigations in order of value: keep third-party scripts out (already the rule), keep token revocation on (it is), and consider **refresh token rotation** (Essentials; docs `amazon-cognito-user-pools-using-the-refresh-token.html`, not read in detail) with a change in `auth.ts` `toTokens`, which today keeps the old refresh token.

### 5.5 Passkeys for customers (slice D)
Pool: add `WEB_AUTHN` to `AllowedFirstAuthFactors`, `UserVerification=required`, `FactorConfiguration=MULTI_FACTOR_WITH_USER_VERIFICATION`, app clients `ALLOW_USER_AUTH`. Managed login offers registration to **new** sign-ups only; existing users are sent to the passkey registration page from Settings. RP ID: prod `login.videomk.com` (custom domain); QA the prefix domain. Passkeys are for native accounts. The two unknowns to prove on QA: registration and sign-in inside `ASWebAuthenticationSession` and a Custom Tab (the `.well-known` caveat, 2.3), and a passkey on `app.videomk.com` with the RP ID on `login.videomk.com`.

### 5.6 Admin console: server-side enforcement
Enforcement is already **at the pool**: MFA `ON` means no token exists without the second factor or a passkey with user verification (the one-time first-sign-in token does not apply: it is for self-service apps, and the user is admin-created and signs in through the SDK flow, which "immediately challenges to set up MFA", `user-pool-settings-mfa-totp.html`). Then API Gateway checks signature, issuer and client before our code. Add in `admin_common.py` a **claims check as a second belt**: require the `amr` claim to contain `mfa` or `swk` or `hwk` (and `acr` of level 3 or 4) once step-up is proven live; until then **log only** (`ADMIN_AMR_MISSING`) because the feature is "rolling out gradually". Keep `auth_time` freshness for switches as built. Also decide the address before prod: the passkey RP ID is the `cloudfront.net` host, and a later custom domain forces re-registration ("If you change your RP ID, your users must register again").

### 5.7 WCAG notes (2.2 AA)
- 3.3.8 Accessible Authentication: allow paste and `autocomplete="one-time-code"`, no memory or transcription puzzle, passkey as the no-typing alternative.
- 1.1.1 / 1.3.1: QR has a text alternative, which is the key itself, in the page, readable by screen readers.
- 3.3.1 / 3.3.3 / 4.1.3: errors named in text, associated with the field, announced (`role="alert"`); not colour only.
- 2.2.1: the three-minute code session is stated and "start again" is one tap.
- 2.4.3 / 2.4.7: focus goes to the field on open and to the result after verification; visible focus.
- 1.4.4 / 1.4.10: layout works at 200% zoom and 320 px; Spanish strings about 25% longer.

---

## 6. Rollout plan

Order as recommended: admin, mobile lock, web TOTP, passkeys. Effort: S under 1 day, M 2 to 4 days, L about 1 week or more.

| # | Slice | Effort | Deploy to QA? | Notes |
|---|---|---|---|---|
| 0 | **Admin MFA: verify and harden** (the build is done) | S to M | admin stack only (`scripts/admin_console.sh qa deploy`) | Throwaway QA admin user proves `amr` and `acr` on a real token; add the log-only claims check; second break-glass user; `DeleteWebAuthnCredential` on the account page; IAM condition for the reset calls; pin `feature_plan=ESSENTIALS` on the customer pool (no behaviour change); decide the admin address before prod; prod admin stack is **not known to exist** (`stages.json` has no prod `adminHost`) |
| 1 | **Mobile app lock** | iOS M, Android M | No (client only; no server change) | `LockPolicy` in `VideoMKCore` and `core/`, lock view, opt-in sheet, Settings row, en and es strings, `NSFaceIDUsageDescription`, privacy sentence; builders must not run both at once (16 GB Mac) |
| 2 | **Optional TOTP for native accounts** | L | **Yes**, main stack (pool `OPTIONAL`, `SecurityClient`), then prod after a QA week | Web Settings card; reset-by-email Lambda and `account_admin.py mfa-reset`; help text; owner approves recovery policy first |
| 3 | **Passkeys for customers** | M to L | Yes, same pool | Go or no-go after the two QA proofs in 5.5 |
| later | Refresh token rotation on web; mobile enrolment screen; mobile token binding (v2); adaptive auth on Plus | | | Only on evidence |

### 6.1 Test plan
- **Unit (no model, no network)**: `LockPolicy` (grace times, `expectingReturn`, screen-lock removed, domain-state change) in Kotlin JUnit (`AuthTest.kt` style) and Swift (`swift test`); the reset-by-email state machine (delay, cancel, replay, expiry) on fake AWS like `test_account_deletion.py`; CDK template tests: customer pool `MfaConfiguration=OPTIONAL` with TOTP only, `SecurityClient` has the admin scope and **no** refresh storage, `WebClient` and `MobileClient` scopes unchanged, admin pool unchanged (`test_admin_cdk.py` already pins MFA required); i18n check (`scripts/i18n_check.py`) for the new web keys.
- **moto**: can cover API shapes at best (associate, verify, preference calls); **it will not issue `acr`/`amr`, managed login, passkeys, step-up or lockout timing**. Not verified here which calls the installed moto version supports; check before relying on it.
- **Real throwaway QA user** (cost USD 0, inside the free tier): `AdminCreateUser` with a permanent password and no email, sign in through the QA `MobileClient` admin flow, enrol TOTP with the access token (that flow's access token carries the admin scope), set preference, sign in again and answer `SOFTWARE_TOKEN_MFA`, decode the tokens and record `amr`, `acr`, `auth_time`, refresh behaviour; then the browser path (`SecurityClient` with `prompt=login`) by hand in Chrome; then delete the user. Same procedure on the admin pool for 5.6. No model, speech or render call.
- **Manual**: browser-sheet redirect after the code prompt on a real phone; passkey registration in the sheet; lock behaviour with photo picker and share sheet on one iPhone and one Android; TalkBack and VoiceOver pass over the lock screen and the Security card.

### 6.2 Costs
- Cognito: none of the slices adds a per-user charge on Essentials; billing starts above 10,000 MAU per account at USD 0.015 (QA about 26 users, prod small). Plus (adaptive auth) is USD 0.020 per MAU with no free tier. Source 2.5.
- AWS other: reset-by-email Lambda, one small table, a few SES mails: cents a month. SMS: not used.
- Spend of this design task: USD 0.

---

## 7. Risks and decisions for the owner (five)

1. **Recovery policy for optional TOTP (decision).** MFA cannot stop a hijacked mailbox, and Cognito has no recovery codes. *Recommendation:* the email-confirmed reset with a 24-hour delay, cancel link and notices (3.1), no support shortcut; say the limit in plain words in Settings. Alternative: no self-service, support only (safer, painful).
2. **Admin console before production (decision).** QA is protected today. *Recommendation:* do slice 0 now; add the second break-glass admin; **choose the console's final address before prod** because the passkey is bound to it; move people from the long-lived deploy key to MFA-protected access (3.5). The prod console does not appear to be deployed.
3. **App lock scope and default (decision).** *Recommendation:* off by default, offered once after the first sign-in, gate plus the existing deletion re-authentication, **no token binding in v1** (4.2), purchases rely on the stores' own checks when they arrive. Also approve the privacy sentence (4.7).
4. **Passkeys for customers (go or no-go later).** *Recommendation:* try on QA after slice 2; go only if registration works in the app's browser sheet; no Plus plan for it.
5. **Web token storage (risk).** Web tokens are in `localStorage`; a script injection takes a 30-day refresh token that skips MFA. *Recommendation:* keep the strict no-third-party-script rule, add the dedicated `SecurityClient` so the broad scope never lives there, and consider refresh token rotation after slice 2.

## 8. Sources (all read 2026-11-30)

- Feature plans: https://docs.aws.amazon.com/cognito/latest/developerguide/cognito-sign-in-feature-plans.html and `.../feature-plans-features-essentials.html`
- MFA: https://docs.aws.amazon.com/cognito/latest/developerguide/user-pool-settings-mfa.html ; TOTP: `.../user-pool-settings-mfa-totp.html` ; SMS and email: `.../user-pool-settings-mfa-sms-email-message.html`
- Passkeys and flows: `.../amazon-cognito-user-pools-authentication-flow-methods.html` ; lockout and RP rules: `.../authentication-flow-things-to-know.html`
- Step-up, ACR and AMR: `.../cognito-user-pools-step-up-authentication.html` ; authorize endpoint and `prompt`: `.../authorization-endpoint.html`
- Managed login scope and limits: `.../cognito-user-pools-managed-login.html` ; devices: `.../amazon-cognito-user-pools-device-tracking.html`
- API authorisation model: `.../user-pools-API-operations.html` ; `AssociateSoftwareToken` scope: https://docs.aws.amazon.com/cognito-user-identity-pools/latest/APIReference/API_AssociateSoftwareToken.html
- Threat protection: `.../cognito-user-pool-settings-threat-protection.html`
- Pricing: https://aws.amazon.com/cognito/pricing/ ; SMS rates (not quoted): https://aws.amazon.com/sns/sms-pricing/
- Region note: AWS What's New, 2024-11, "new feature tiers Essentials and Plus" (found by search, not opened)
- Repo: `backend/backend_stack.py`, `backend/admin_stack.py`, `backend/admin_console/lambdas/admin_common.py`, `docs/ADMIN_CONSOLE_DESIGN_2026-11-28.md`, `docs/ADMIN_RUNBOOK.md`, `docs/ACCOUNT_DELETION.md`, `docs/AUTH_SOCIAL.md`, `frontend/src/lib/auth.ts`, `mobile/ios/Packages/VideoMKCore/Sources/VideoMKCore/TokenStore.swift`, `AuthService.swift`, `mobile/android/.../data/SecureTokenStore.kt`, `core/Auth.kt`
- Live (QA, read-only, 2026-11-30): `describe-user-pool`, `get-user-pool-mfa-config`, `describe-user-pool-client`, `describe-user-pool-domain`, `iam get-account-summary`, `iam list-mfa-devices`
