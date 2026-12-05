# Korean and Japanese: what to review (4 Dec 2026)

**Every Korean and Japanese text listed here was machine-translated by Claude and has NOT been reviewed by a native speaker.** Status of every row below:
`translated by Claude, not natively reviewed`. The legal pages additionally need a **native legal review before any launch in Korea or Japan** (section 3).
Terms, register and style: `docs/I18N_KO_JA_GLOSSARY.md`. Code that the native apps still need: `docs/I18N_KO_JA_MOBILE_NOTES.md`.

How it was made: the unique English strings of the web, iOS and Android catalogs (2,858 after de-duplication, about 93,000 characters) were translated once into
both languages and written to every place that uses the same English (placeholders mapped per platform). Server texts, the "We understood" / delivery lines and
the legal pages were translated separately from their English source. USD 0 of live model calls (translation by the agent itself, no API).

## 1. Files and key groups

| Surface | File | Key groups (count per language) | Status |
|---|---|---|---|
| Web: shell, footer, consent banner, errors | `frontend/src/i18n/common.ko.json`, `common.ja.json` | consent (34), footer (15), api (10), val (10), shell (9), nav (7), time (6), status (5), theme (4), notfound, meta, common | translated by Claude, not natively reviewed |
| Web: landing, FAQ, pricing, legal labels | `marketing.ko.json`, `marketing.ja.json` | landing (46), hero (13), faq (12), legal (11), gallery (8), pricing (6 minus the pending ones, section 4), home | translated by Claude, not natively reviewed; **FAQ and landing still say "English and Spanish" narration** (`faq.a_lang`, `landing.feat_voice_b`, `landing.meta_desc`): update the English first, then re-translate |
| Web: sign-in | `auth.ko.json`, `auth.ja.json` | signin (11), callback (5), authErr (4) | translated by Claude, not natively reviewed; check "Apple로 로그인" / "Appleでサインイン" and "Google로 계속하기" / "Googleで続ける" against the providers' current Korean and Japanese button texts |
| Web: Create, presentations, templates, intake | `app-create.ko.json`, `app-create.ja.json` | create (243), deck (113), cx2 (87), cx (83), tpl (83), questions (9), prompt (6) | translated by Claude, not natively reviewed |
| Web: Videos, My media, fixes, Making | `app-library.ko.json`, `app-library.ja.json` | media (144), gen (101), fix (49), making (27), upload (17), library (13), collections (2) | translated by Claude, not natively reviewed |
| Web: watch page, Settings, editor, wallet, share | `app-player.ko.json`, `app-player.ja.json` | watch (122), settings (117, includes the brand kit), editor (114), wallet (74), share (35), scene (29), feedback (23), player (14), credits (11 minus pending) | translated by Claude, not natively reviewed |
| Web: sample titles on the landing page | `frontend/src/data/samples.ts` (`ko`, `ja` of `title`, `description`) | 8 samples | translated by Claude, not natively reviewed |
| Server: every message, capabilities labels | `backend/lambdas/common/i18n_koja.py` (`KO`, `JA`) | all 658 keys of `common/i18n.EN` (err, create, intake, web, safety, cap.*, plan.*, xref, rec, grace, ...) except the pending one | translated by Claude, not natively reviewed |
| Server: "We understood" and "What we did with your request" | `backend/lambdas/common/lines_koja.py` | understood TEXT, accents, colours; delivery REASON_TEXT, scene/element/structure/field/look names, reuse, shapes, claims, enumeration (A14), language names | translated by Claude, not natively reviewed; Korean particles after placeholders were avoided by construction (test), Japanese `{accent}のアクセント` reads heavy |
| Server: consent and payment texts | `common/pay_consent.py`, `common/ai_consent.py`, `common/consents.py` | checkout boxes, refund policy, checkout note; AI providers; privacy URLs | translated by Claude, not natively reviewed; **legal wording: native legal review** (section 3). `pay_consent.VERSION` was not changed: decide whether the ko/ja launch needs a new consent version |
| Server: shared-video page and report form | `backend/lambdas/share/share_page.py`, `share_report.py`, `share_watch.py` | STRINGS, OFF, REPORT_LINK, report form | translated by Claude, not natively reviewed |
| Server: templates | `backend/lambdas/common/data/templates_catalog.json`, `common/template_suggest.py` | name, promise, scaffold, slot labels, keywords, suggestion lines | translated by Claude, not natively reviewed |
| Server: first-video starters | `backend/lambdas/common/first_video_starters.json` | titles and prompts in ko/ja | translated by Claude, not natively reviewed, **not vetted** (the vetting run of `docs/FIRST_VIDEO_EXPERIENCE_DESIGN.md`); NOT served: Korean and Japanese accounts get the English starters until vetted |
| Server: other | `pricing_labels.py` (receipt lines), `eta.py`, `lv/eta.py`, `ops_switches.py` (maintenance), `experimental_refund.py` (dates), `presenter_humans.py` / `capabilities_api.py` (presenter roles) | | translated by Claude, not natively reviewed |
| iOS | `mobile/ios/Packages/VideoMKCore/Sources/VideoMKCore/Strings/Localizable.xcstrings` (`ko`, `ja` of every key; plurals `other` only) | all 1,586 keys except the pending ones | translated by Claude, not natively reviewed; **not shown by the app yet** (code change: mobile notes) |
| Android | `mobile/android/app/src/main/res/values-ko/strings*.xml`, `values-ja/strings*.xml` (34 files each, plurals `other` only) | every translatable string except the pending ones | translated by Claude, not natively reviewed; shown on a Korean or Japanese phone by the system's resource selection as soon as a build ships (see mobile notes) |
| Android: pending purchase (R545) | `mobile/android/app/src/main/res/values-ko/strings_pending.xml`, `values-ja/strings_pending.xml` | `pend_*` (12): confirming card, delayed and store-waiting lines, Check now, Close, banner, chip | translated by Claude, not natively reviewed; the wording is payment reassurance ("your payment is safe", "you don't need to pay again"): have a native reader check it before a Korea or Japan launch |
| Legal pages | `frontend/src/data/legal/terms.ko.ts`, `terms.ja.ts`, `privacy.ko.ts`, `privacy.ja.ts`, `support.*`, `refunds.*`, `delete.*`, `subscription.koja.ts` | every section of the English draft of 4 Dec 2026 (Terms, Privacy) and 1 Dec 2026 (others) | **machine translation of the English draft, not reviewed; the English text prevails; needs native legal review before launch in Korea or Japan** |

## 2. Quality checks done (automated and by hand)

* `python3 scripts/i18n_koja_check.py`: every key of English present in ko and ja on web, iOS and Android (minus the pending list), placeholders identical per platform,
  plurals `other` only, JSON / XML / xcstrings valid, Android apostrophes and quotes escaped, no Hangul in Japanese or kana in Korean, no untranslated English
  (allow-list: brands, formats, URLs), no credit-minute phrase. Result at the last run: 0 errors, 0 warnings; 10,392 ko+ja entries checked.
* `backend/scripts/i18n_check.py` (server and web, now es, ko, ja), `frontend/src/i18n/catalog.test.ts`, `backend/tests/test_i18n.py`, `tests/test_lines_koja.py`,
  `tests/test_server_texts_koja.py`, `frontend/src/data/legal/legal.test.ts` (same structure and numbers as English, retention facts, no credit-minute phrase).
* Width: buttons, chips and tabs wider than 1.3 x English are listed by `--widths`; the long ones were shortened (Make shorts ショートを作成, Wrong/Right 틀린/바른 표기 and 誤表記/正表記,
  New 만들기, Presentation プレゼン, Not ready lines). 27 remain, all at most 8 to 11 CJK columns (メディア, トピック, ショート, ダウンロード, ウェブページ, 시작하는 중, 만드는 중): acceptable.
* Back-translation spot check (40 random web strings, alternately ko and ja, seed 20261204): 38 kept the meaning; 2 needed a fix: "Remove {n}" (a count: now
  {n}개 제거 / {n}件を外す, while the media chip "Remove {label}" keeps the name) and "Tick both boxes to continue" (ja drops "to continue": acceptable).
* Screenshots (dev server, every API mocked with the server's own ko/ja text): Settings, Create, the credit card with "We understood", the voice picker, the
  watch page with "What we did with your request" and Make another, the shape sheet, the Terms and the landing page; 390 and 1440, light and dark.
  Critique in the final report of 4 Dec 2026 (no overflow found; the email row and the Japanese heading breaks were fixed).

## 3. Needs native LEGAL review before a launch in Korea or Japan

`terms.ko.ts`, `terms.ja.ts`, `privacy.ko.ts`, `privacy.ja.ts`, `refunds.ko.ts`, `refunds.ja.ts`, `support.ko.ts`, `support.ja.ts`, `delete.ko.ts`, `delete.ja.ts`,
`subscription.koja.ts` (store purchase texts), the consent and checkout texts in `pay_consent.py` and `ai_consent.py`, the consent banner (`consent.*` keys) and
the age line at sign-in. Local-law questions: `docs/LEGAL_DRAFT_2026-12-04.md` section 6, questions 17 to 22.

## 4. Left out on purpose (pending)

`scripts/i18n_koja_pending.json`: keys whose English still relates credits to minutes or length (owner decision of 4 Dec 2026: no such sentence in any language).
They are NOT translated; the apps show the English until another agent rewrites the English and Spanish, then they are translated from the new English and
removed from the list. The Korean and Japanese Terms drop the per-minute price cells, their example and the glance clause for the same reason.

## 5. Terms decided during translation (to confirm with a native reviewer)

Collected from the translators' reports; the glossary holds the main ones.

| English | Korean | Japanese |
|---|---|---|
| clip | 클립 | クリップ |
| template | 템플릿 | テンプレート |
| upload | 업로드 | アップロード |
| storage | 저장 공간 | ストレージ |
| script | 대본 | 台本 |
| presentation / slides | 프레젠테이션 / 슬라이드 (장) | プレゼンテーション (プレゼン on the Android card) / スライド (枚) |
| dictation / Better dictation | 받아쓰기 / 고급 받아쓰기 (also 향상된 받아쓰기 in the server: unify) | 音声入力 / 高精度の音声入力 |
| collection | 컬렉션 | コレクション |
| wallet / balance | 지갑 / 잔액 | ウォレット / 残高 |
| watermark | 워터마크 | ウォーターマーク (透かし in some web strings: unify) |
| cut-out (the person) | 배경에서 인물 분리 (인물 누끼 in the server: unify) | 人物の切り抜き |
| withdraw (legal right) | 청약철회 | 撤回 (not クーリング・オフ) |
| report (a video) | 신고 | 報告 / 通報 (unify) |
| sketchboard / sketch | 스케치보드 / 스케치 | スケッチボード / スケッチ |
| counters | 개 (items), 장 (photos, slides), 곳 (places), 회 (times) | 件 (items), 点 (photos and videos), 本 (videos), 枚 (photos, slides), か所, 回 |
| phone | 휴대폰 | スマートフォン, 端末 (unify) |
| Free plan | 무료 요금제 | 無料プラン |

Known inconsistencies to settle in review (each appears in a few strings): Better dictation (ko two forms), watermark (ja two forms), cut-out (ko two forms),
report (ja two forms), phone (ja two forms). They do not change meaning.

## R546 (5 Dec 2026): plan change failure line, ko and ja machine translated, needs review

`pay_change_failed` (strings_pay.xml): en "We couldn't start the change. Nothing was charged. Try again in a moment." ko "변경을 시작하지 못했어요. 요금은 청구되지 않았어요. 잠시 후 다시 시도해 주세요." ja "変更を開始できませんでした。料金は請求されていません。しばらくしてからもう一度お試しください。"

## R549 (5 Dec 2026): out-of-credits action, ko and ja machine translated, needs review

`oc_see_purchase` (strings_nudge.xml): en "See purchase status" ko "구매 상태 보기" ja "購入の状況を見る" (button on the locked Create screen while a purchase waits for confirmation).

## R556 (5 Dec 2026): watermark small line over "VideoMK", ko and ja machine chosen, needs review

`backend/lambdas/engine/language.py` `_MADE_WITH_LINE` (the small line over the Latin word "VideoMK" in the lockup, knob `watermark_made_with_on`): en "Made with" es "Hecho con" ko "제작" ja "制作". Read together with the word under it ("제작 / VideoMK", "制作 / VideoMK") it says "produced with/by VideoMK"; it follows the wording of the closing card ("VideoMK로 제작", "VideoMKで制作"). Machine chosen by Claude, not natively reviewed. A native speaker should say if "제작" / "制作" read naturally as a short label above a brand name, or if the English "Made with" is the better choice for the corner mark (the swap is one line in `_MADE_WITH_LINE`). Fonts: Noto Sans KR / JP Regular (bundled).
