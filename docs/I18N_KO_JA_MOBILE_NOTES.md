# Korean and Japanese in the native apps: what the next build must do and verify (4 Dec 2026)

The strings are in place (data only, no build was possible): iOS `Localizable.xcstrings` and `VideoMK/InfoPlist.xcstrings` carry `ko` and `ja` for every key
(plurals: one `other` variation), Android has `res/values-ko/` and `res/values-ja/` mirroring every `res/values/strings*.xml` (plurals: one
`<item quantity="other">`). They are machine translations (`docs/I18N_KO_JA_REVIEW.md`). The static check `python3 scripts/i18n_koja_check.py` passes
(keys, placeholders, plural shape, XML escaping, JSON validity). Keys listed in `scripts/i18n_koja_pending.json` are left out on purpose (credit-minute wording
being rewritten in English): the platform falls back to English for them.

The code below was NOT changed: each item is a few lines, but none could be compiled or run here. One mobile build at a time (lead).

## iOS (`mobile/ios`)

| # | File | Change |
|---|---|---|
| 1 | `Packages/VideoMKCore/Sources/VideoMKCore/Localization.swift` | `enum AppLanguage { case en, es, ko, ja }`; `resolve(preferred:)` maps `ko-*` to `.ko`, `ja-*` to `.ja`; `nativeName`: "한국어", "日本語"; `enum LanguageChoice { case system, en, es, ko, ja }` and the `language` switch. `LocalizationCatalog.form(_:)` may stay (`one` for 1): a ko/ja entry has only `other`, and `format` already falls back to `other`. |
| 2 | `VideoMK/SettingsView.swift:212` | The value shown in the Language row: add `.ko` and `.ja` (`AppLanguage.ko.nativeName` ...). The row is already a menu: add the two options. |
| 3 | `APIClient` / account-deletion client | `X-Locale` sends `Localization.shared.language.rawValue`: `ko` and `ja` flow through once item 1 is done (the server accepts them since 4 Dec 2026; an older server answers in English). |
| 4 | `Packages/VideoMKCore/Sources/VideoMKCore/Organize.swift:47` | Month labels are hand-written (`monthsES` / `months`): for ko/ja use `"\(year)년 \(month)월"` / `"\(year)年\(month)月"`, or a `DateFormatter` with the locale. |
| 5 | `VideoMK/VideoDetailView.swift:381`, `:586` and `Packages/.../MakeAnother.swift:96` | Spanish-or-English choices (`appLanguage == .es`): for ko/ja offer English first (the web does: `languageTarget`), and keep `es` checks for Spanish-only wording. |
| 6 | `Packages/.../DictationText.swift` | The speech locale: `ko-KR`, `ja-JP` for the two new languages. |
| 7 | Hosted sign-in | Add `lang=ko` / `lang=ja` like `lang=es` (Cognito managed login has both). |
| 8 | Project | Add `ko` and `ja` to the project's known regions (Xcode adds them when it sees the catalogs) and check `CFBundleLocalizations` if the Info.plist lists languages. |
| 9 | Tests and gates | `scripts/check_literals.py` and `check_brand.py` read the catalog: run them; add a test that every key has `ko` and `ja` (or call `scripts/i18n_koja_check.py`). |

Verify on a device or simulator in Korean and in Japanese (Settings > General > Language & Region, or the per-app language): every tab, Create, the credit card
with the "We understood" lines, the voice picker, the finished video with "What we did with your request", Make another, the brand kit in Settings, the
permission prompts (microphone, speech, Photos), plurals with 0, 1 and 2 (they read the same in ko/ja), the largest Dynamic Type size (Korean wraps by word,
Japanese by kinsoku rules: look for cut words in buttons), and dark mode.

## Android (`mobile/android`)

**Important:** Android picks `values-ko` and `values-ja` by itself on a Korean or Japanese phone as soon as a build ships them, even before the code below
changes. Until then such a phone shows Korean or Japanese app text while the app still sends `X-Locale: en` (server messages in English) and the Settings
language row says "Same as my phone". Either ship items 1 to 3 in the same build, or accept that mixed state for one build.

| # | File | Change |
|---|---|---|
| 1 | `app/src/main/kotlin/com/videomk/app/core/Txt.kt` (`AppLocale`) | `choices = listOf(SYSTEM, "en", "es", "ko", "ja")`; `tagOf` maps `ko`, `ja` (and `ko-KR`, `ja_JP`) to themselves; `effective` accepts the two. `localeTag` then sends `ko` / `ja` in `X-Locale`. |
| 2 | `ui/LanguageSetting.kt` and `res/values/strings.xml` | `nameOf`: add `settings_language_ko` ("한국어") and `settings_language_ja` ("日本語"), both `translatable="false"` like `settings_language_es`. The row is already a menu. |
| 3 | `res/xml/locales_config.xml` | Add `<locale android:name="ko" />` and `<locale android:name="ja" />` (Android 13 per-app language list). Only together with item 1, or the per-app choice reads as "system". |
| 4 | `test/kotlin/com/videomk/app/LocalizationTest.kt:79-90` | Update the expectations: `tagOf("ko") == "ko"`, `tagOf("ja-JP") == "ja"`; `fr`, `pt-BR`, `zh-Hans` stay English. |
| 5 | Users of `Txt.localeTag` | Check each for an `en`/`es` assumption: `OptionsRules.forRequest(appLanguage)` and `SoundPickers.voiceLanguage` (narration defaults: Korean and Japanese narration exist only with the server knob `narration_cjk_on`; an app language that is not a narration language must not force one), `DictationController` (`DictationLanguage.fromCode`: add ko/ja or fall back to English), `Looks.kt:237` (Spanish-only grammar), `FirstRun.kt:71`, `VideoDetailScreen.kt:319` and `:356` (`delivery_adapted.json` has en/es only: falls back to English), `Auth.kt:189` (`lang=ko` / `lang=ja`). |
| 6 | `StringsGuardTest.kt` | Reads `values` and `values-es` only. Add `values-ko` and `values-ja` to the "summary" and "5 s" scans (Korean: 요약, Japanese: 要約, 5초, 5秒). |
| 7 | Lint | `MissingTranslation` is satisfied (every translatable key exists); `values-ko` / `values-ja` plurals carry only `other`, which lint accepts for these locales. `media_month_year` was fixed by hand to year-first (`%2$d년 %1$s`, `%2$d年%1$s`). |

Verify on an emulator or device in Korean and in Japanese: the same screens as iOS, plus the Play billing sheet texts (`subscription.koja.ts` holds the store
summary strings for the web; the app's own pay strings are in `strings_pay.xml`), TalkBack on the language row, font scale 200 %.

## Both apps

* Legal links: the catalogs point Korean and Japanese to `https://videomk.com/ko/privacy`, `/ko/terms`, `/ja/privacy`, `/ja/terms`. These pages exist only
  after the next site deploy (`backend/scripts/site.sh`); before that the links 404.
* The account-deletion confirmation word stays `DELETE` (shown with a translated instruction), as the glossary says.
