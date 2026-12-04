"""Korean (`ko`) and Japanese (`ja`) texts of the server-composed lines: the "We understood" lines (common/understood.py) and the delivery record "What we did with your
request" (common/delivery.py), plus the names of languages in Korean and Japanese.

Machine translation by Claude, 4 Dec 2026, NOT reviewed by a native speaker (docs/I18N_KO_JA_GLOSSARY.md is the contract: ko 해요체, ja です・ます, short labels are noun
phrases, placeholders copied exactly). The English and Spanish texts stay in their own modules; each table here is merged into its module's table at import time
(`merge`, `merge_flat`), so the en/es lines are untouched and a ko/ja entry that is missing here falls back to English, never a KeyError.

Composition rules kept here (the lines are built from pieces):
  * Korean: no particle whose form depends on the placeholder's last sound (은/는, 이/가, 을/를, (으)로) right after a placeholder, except after a language name
    (every Korean language name in LANGUAGE_NAMES ends in 어, a vowel: "{language}로"; checked by the tests) and after fixed counters (개, 건, 분).
  * Japanese: no space between Japanese words and a placeholder; full-width 。、：; quotes 「」.
  * Dates are numeric: 2026년 12월 4일 / 2026年12月4日 (`DATE`).
Pure data, no imports of the modules that use it.
"""
from typing import Any, Dict

LOCALES = ("ko", "ja")

# ================================================================================================ common/understood.py
UNDERSTOOD_TEXT: Dict[str, Dict[str, str]] = {
    # A14 enumeration (the creator's own list; {noun} is the creator's word)
    "enumeration.list": {"ko": "{noun} {count}개: {names}", "ja": "{noun}{count}件：{names}"},
    "enumeration.names": {"ko": "내 목록: {names}", "ja": "リスト：{names}"},
    "enumeration.count": {"ko": "{noun} {count}개", "ja": "{noun}{count}件"},
    "music.off": {"ko": "음악 없음", "ja": "音楽なし"},
    "music.on": {"ko": "음악 있음", "ja": "音楽あり"},
    "captions.off": {"ko": "자막 없음", "ja": "字幕なし"},
    "captions.on": {"ko": "자막 있음", "ja": "字幕あり"},
    "narration.none": {"ko": "내레이션 없음", "ja": "ナレーションなし"},
    "sound_effects.off": {"ko": "효과음 없음", "ja": "効果音なし"},
    "look.real": {"ko": "실사", "ja": "実写"},
    "look.whiteboard": {"ko": "화이트보드 스타일", "ja": "ホワイトボードスタイル"},
    "look.cartoon": {"ko": "카툰 스타일", "ja": "カートゥーンスタイル"},
    "look.no_whiteboard": {"ko": "화이트보드 없음", "ja": "ホワイトボードなし"},
    "look.no_real": {"ko": "실사 없음", "ja": "実写なし"},
    "board.off": {"ko": "화이트보드 장면 없음", "ja": "ホワイトボードのシーンなし"},
    "background.still": {"ko": "단색 배경", "ja": "無地の背景"},
    "background.moving": {"ko": "움직이는 배경", "ja": "動く背景"},
    "background.3d": {"ko": "3D 배경", "ja": "3D背景"},
    # {colour} is an adjective phrase of COLOURS ("밝은", "明るい"): it goes before the noun
    "background.colour": {"ko": "{colour} 배경", "ja": "{colour}背景"},
    "background.still.colour": {"ko": "{colour} 단색 배경", "ja": "{colour}無地の背景"},
    "background.moving.colour": {"ko": "움직이는 {colour} 배경", "ja": "動く{colour}背景"},
    "background.3d.colour": {"ko": "{colour} 3D 배경", "ja": "{colour}3D背景"},
    "script.verbatim": {"ko": "내 글 그대로", "ja": "テキストをそのまま"},
    "script.as_written": {"ko": "내 글 그대로 ({length})", "ja": "テキストをそのまま ({length})"},
    "script.too_long": {"ko": "글이 약 {length} 분량이에요. 동영상은 최대 {max}분까지예요", "ja": "テキストは約{length}です。動画は最長{max}分です"},
    "script.ask": {"ko": "글을 그대로 사용할까요?", "ja": "テキストをそのまま使いますか？"},
    "script.answer.as_written": {"ko": "그대로", "ja": "そのまま"},
    "script.answer.about": {"ko": "이 내용으로 동영상 만들기", "ja": "この内容で動画を作成"},
    "structure.list": {"ko": "{n}개 항목 리스트로 구성", "ja": "{n}項目のリスト形式"},
    "structure.comparison": {"ko": "비교 형식으로 구성", "ja": "比較形式"},
    "structure.steps": {"ko": "단계별 구성", "ja": "ステップごとの構成"},
    "structure.story": {"ko": "이야기 형식", "ja": "ストーリー形式"},
    "language.asked": {"ko": "언어: {language}", "ja": "言語：{language}"},
    "platform.for": {"ko": "{platform}용", "ja": "{platform}向け"},
    "aspect.9:16": {"ko": "세로형 (9:16)", "ja": "縦型 (9:16)"},
    "aspect.16:9": {"ko": "가로형 (16:9)", "ja": "横型 (16:9)"},
    "aspect.1:1": {"ko": "정사각형 (1:1)", "ja": "正方形 (1:1)"},
    "aspect.4:5": {"ko": "포트레이트 (4:5)", "ja": "ポートレート (4:5)"},
    "look.cartoon_in_style": {"ko": "카툰은 스타일에서 선택해요", "ja": "カートゥーンはスタイルで選択します"},
    "look.whiteboard_unavailable": {"ko": "화이트보드 스타일은 아직 사용할 수 없어요", "ja": "ホワイトボードスタイルはまだ利用できません"},
    "narration.unavailable": {"ko": "내레이션 없는 동영상은 아직 만들 수 없어요", "ja": "ナレーションなしの動画はまだ作成できません"},
    "voice.in_settings": {"ko": "목소리는 동영상 설정에서 선택해요", "ja": "声は動画の設定で選択します"},
    "voice.unavailable": {"ko": "말로 목소리를 고르는 기능은 아직 없어요", "ja": "言葉で声を選ぶことはまだできません"},
    "script.unavailable": {"ko": "입력한 글을 그대로 읽는 기능은 아직 없어요", "ja": "入力したテキストをそのまま読むことはまだできません"},
    "sound_effects.fixed": {"ko": "효과음은 아직 끌 수 없어요", "ja": "効果音はまだオフにできません"},
    "voice.gender.female": {"ko": "여성 목소리", "ja": "女性の声"},
    "voice.gender.male": {"ko": "남성 목소리", "ja": "男性の声"},
    "voice.accent": {"ko": "{accent} 억양", "ja": "{accent}のアクセント"},
    "voice.gender_accent.female": {"ko": "여성 목소리, {accent} 억양", "ja": "女性の声、{accent}のアクセント"},
    "voice.gender_accent.male": {"ko": "남성 목소리, {accent} 억양", "ja": "男性の声、{accent}のアクセント"},
    "pace.slower": {"ko": "더 느린 내레이션", "ja": "ゆっくりめのナレーション"},
    "pace.faster": {"ko": "더 빠른 내레이션", "ja": "速めのナレーション"},
    "pace.unavailable": {"ko": "속도는 아직 바꿀 수 없어요", "ja": "話す速さはまだ変更できません"},
    "voice.timbre_unavailable": {"ko": "음색으로 목소리를 고르는 기능은 아직 없어요", "ja": "声質で声を選ぶことはまだできません"},
    "captions.kept_no_narration": {"ko": "자막은 켜 둬요: 자막이 내용을 전달해요", "ja": "字幕はオンのままです：字幕で内容を伝えます"},
    "music_mood.calm": {"ko": "차분한 음악", "ja": "落ち着いた音楽"},
    "music_mood.warm": {"ko": "따뜻한 음악", "ja": "温かみのある音楽"},
    "music_mood.upbeat": {"ko": "경쾌한 음악", "ja": "軽快な音楽"},
    "music_mood.inspiring": {"ko": "감동적인 음악", "ja": "感動的な音楽"},
    "music_mood.dramatic": {"ko": "극적인 음악", "ja": "ドラマチックな音楽"},
    "music_mood.modern": {"ko": "모던한 음악", "ja": "モダンな音楽"},
    "setting": {"ko": "{line} (내 설정)", "ja": "{line} (設定どおり)"},
    # the offers: a fixed noun (동영상) carries the particle, never the ratio in brackets
    "offer.platform": {"ko": "{platform}용 ({aspect}) 동영상으로 만들까요?", "ja": "{platform}向け ({aspect}) にしますか？"},
    "offer.aspect.9:16": {"ko": "세로형 (9:16) 동영상으로 만들까요?", "ja": "縦型 (9:16) にしますか？"},
    "offer.aspect.16:9": {"ko": "가로형 (16:9) 동영상으로 만들까요?", "ja": "横型 (16:9) にしますか？"},
    "offer.aspect.1:1": {"ko": "정사각형 (1:1) 동영상으로 만들까요?", "ja": "正方形 (1:1) にしますか？"},
    "offer.aspect.4:5": {"ko": "포트레이트 (4:5) 동영상으로 만들까요?", "ja": "ポートレート (4:5) にしますか？"},
    "offer.use": {"ko": "적용", "ja": "適用"},
    "about.scenes": {"ko": "장면", "ja": "シーン"},
    "about.unmapped": {"ko": "다른 요청", "ja": "その他のご要望"},
    "about.own_media": {"ko": "내 사진과 동영상만", "ja": "自分の写真と動画のみ"},
}
# "{accent} 억양" / "{accent}のアクセント"
ACCENT_NAMES: Dict[str, Dict[str, str]] = {
    "en-GB": {"ko": "영국식", "ja": "イギリス英語"}, "en-US": {"ko": "미국식", "ja": "アメリカ英語"}, "en-AU": {"ko": "호주식", "ja": "オーストラリア英語"},
    "en-IE": {"ko": "아일랜드식", "ja": "アイルランド英語"}, "en-NZ": {"ko": "뉴질랜드식", "ja": "ニュージーランド英語"}, "en-ZA": {"ko": "남아프리카식", "ja": "南アフリカ英語"},
    "en-IN": {"ko": "인도식", "ja": "インド英語"}, "en-SG": {"ko": "싱가포르식", "ja": "シンガポール英語"}, "es-MX": {"ko": "멕시코식", "ja": "メキシコ・スペイン語"},
    "es-ES": {"ko": "스페인 본토식", "ja": "スペイン本国のスペイン語"}, "es-US": {"ko": "중남미식", "ja": "中南米スペイン語"}, "fr-CA": {"ko": "캐나다식", "ja": "カナダ・フランス語"},
    "fr-BE": {"ko": "벨기에식", "ja": "ベルギー・フランス語"}, "de-AT": {"ko": "오스트리아식", "ja": "オーストリア・ドイツ語"}, "de-CH": {"ko": "스위스식", "ja": "スイス・ドイツ語"},
    "pt-BR": {"ko": "브라질식", "ja": "ブラジル・ポルトガル語"},
}
# adjective phrases, placed before the noun ("밝은 배경", "明るい背景")
COLOURS: Dict[str, Dict[str, str]] = {
    "light": {"ko": "밝은", "ja": "明るい"}, "dark": {"ko": "어두운", "ja": "暗い"}, "warm": {"ko": "따뜻한 톤의", "ja": "暖色系の"},
    "cool": {"ko": "차가운 톤의", "ja": "寒色系の"}, "brand": {"ko": "보라색", "ja": "紫の"},
}
# durations of the script-mode lines ("1분 40초", "1分40秒")
UNITS: Dict[str, Dict[str, str]] = {
    "ko": {"s": "{s}초", "min": "{m}분", "min_s": "{m}분 {s}초"},
    "ja": {"s": "{s}秒", "min": "{m}分", "min_s": "{m}分{s}秒"},
}

# ================================================================================================ common/delivery.py
REASON_TEXT: Dict[str, Dict[str, str]] = {
    "scene_invalid": {"ko": "{asked} 장면을 제대로 그리지 못해 텍스트 카드로 보여 줘요.", "ja": "{asked}のシーンを正しく描けなかったため、テキストカードで表示しています。"},
    "element_budget": {"ko": "{asked} 장면이 들어갈 수 있는 수보다 많아서, 넘치는 장면은 텍스트 카드로 만들었어요.", "ja": "{asked}のシーンが入りきらなかったため、超えた分はテキストカードにしています。"},
    "image_budget": {"ko": "스톡 사진을 쓸 수 있는 수에 도달해서, 나머지는 다른 방식으로 보여 줘요.", "ja": "ストック写真の上限に達したため、残りは別の形で表示しています。"},
    "no_footage_current_events": {"ko": "시사 주제에서는 스톡 영상이 오해를 줄 수 있는 곳에 사진을 보여 줘요.", "ja": "時事的な話題では、ストック映像が誤解を招くおそれのある箇所に写真を表示しています。"},
    "narration_too_long_for_footage": {"ko": "긴 장면에서는 스톡 영상이 멈춰 보이기 때문에 사진을 보여 줘요.", "ja": "長いシーンではストック映像が止まって見えるため、写真を表示しています。"},
    "narration_too_short_for_montage": {"ko": "짧은 장면이라 클립 수를 줄였어요.", "ja": "短いシーンのため、クリップの数を減らしています。"},
    "photo_not_found": {"ko": "한 장면에서 지정한 사진을 찾지 못해 다른 방식으로 보여 줘요.", "ja": "あるシーンで指定された写真が見つからなかったため、別の形で表示しています。"},
    "scene_dropped": {"ko": "전할 내용이 너무 적은 장면을 뺐어요.", "ja": "伝える内容が少なすぎるシーンを削除しました。"},
    "scene_over_word_limit": {"ko": "한 장면에 담을 수 있는 길이보다 긴 장면이 있어 줄였어요.", "ja": "1つのシーンに収まらない長さのシーンがあったため、短くしました。"},
    "pause_limit": {"ko": "대본에 적힌 것보다 쉬는 구간이 적어요.", "ja": "台本の指定よりポーズが少なくなっています。"},
    "voice_closest": {"ko": "가장 비슷한 목소리를 사용했어요.", "ja": "利用できる中で最も近い声を使用しました。"},
    "script_lengthened": {"ko": "요청한 길이에 맞추려고 대본을 늘렸어요.", "ja": "ご希望の長さに合わせるため、台本を長くしました。"},
    "script_shortened": {"ko": "요청한 길이에 맞추려고 대본을 줄였어요.", "ja": "ご希望の長さに収めるため、台本を短くしました。"},
    "fact_not_supported": {"ko": "확인할 수 없는 구체적인 주장은 더 일반적인 표현으로 바꿨어요.", "ja": "確認できなかった具体的な主張は、より一般的な表現にしています。"},
    "opening_picture": {"ko": "이미지로 시작하도록 첫 장면을 바꿨어요.", "ja": "画像から始まるように最初のシーンを変更しました。"},
    "look_kept": {"ko": "동영상 스타일을 유지하려고 일부 장면을 바꿨어요.", "ja": "動画のスタイルを保つため、一部のシーンを変換しました。"},
    "look_repair_failed": {"ko": "일부 장면이 동영상 스타일과 맞지 않을 수 있어요.", "ja": "一部のシーンが動画のスタイルと合っていない可能性があります。"},
    "cartoon_select_in_form": {"ko": "카툰: 카툰 스타일을 선택하면 만들 수 있어요.", "ja": "カートゥーン：カートゥーンスタイルを選択すると作成できます。"},
    "written_on_board": {"ko": "{asked} 장면을 화이트보드에 글로 적었어요.", "ja": "{asked}のシーンをホワイトボードに文字で書きました。"},
    "drawing_not_in_library": {"ko": "일부 그림은 아직 라이브러리에 없어서 라벨로 적었어요.", "ja": "一部のイラストはまだライブラリにないため、ラベルとして書いています。"},
    "board_kept_other_scene": {"ko": "일부 장면은 화이트보드에 그리지 않았어요.", "ja": "一部のシーンはホワイトボードに描いていません。"},
    "board_limits": {"ko": "일부 화이트보드 장면은 일반 장면이 되었어요.", "ja": "一部のホワイトボードのシーンは通常のシーンになりました。"},
    "presenter_placed": {"ko": "진행자가 보일 수 있는 장면에 진행자를 배치했어요.", "ja": "プレゼンターを表示できるシーンに配置しました。"},
    "line_in_other_language": {"ko": "한 줄이 다른 언어로 남아 있어요.", "ja": "1行が別の言語のまま残っています。"},
    "languages_adapted": {"ko": "등장인물의 언어를 조정했어요.", "ja": "登場人物の言語を調整しました。"},
    "own_media_only": {"ko": "직접 올린 사진과 동영상만 보여 줘요.", "ja": "ご自身の写真と動画のみを表示しています。"},
    "own_media_missing_repaired": {"ko": "올린 사진을 동영상에 추가했어요.", "ja": "ご自身の写真を動画に追加しました。"},
    "own_media_placed": {"ko": "올린 미디어 일부는 정해진 규칙에 따라 배치했어요.", "ja": "ご自身のメディアの一部は、所定のルールに従って配置しました。"},
    "capture_time_order": {"ko": "사진과 동영상을 찍은 순서대로 보여 줘요.", "ja": "写真と動画を撮影した順に表示しています。"},
    "cartoon_scene_limit": {"ko": "일부 카툰 장면은 다른 방식으로 보여 줘요.", "ja": "一部のカートゥーンのシーンは別の形で表示しています。"},
    "fact_check_own_media": {"ko": "사실 확인은 하지 않았어요: 직접 올린 미디어로 직접 겪은 이야기를 전하는 동영상이에요.", "ja": "事実確認は行っていません：ご自身のメディアでご自身のストーリーを伝える動画です。"},
    "fact_check_off": {"ko": "이 동영상은 사실 확인을 하지 않았어요.", "ja": "この動画では事実確認を行っていません。"},
    "fact_check_cap": {"ko": "주장이 가장 많은 장면의 사실을 확인했고, 다른 장면은 확인하지 않았어요.", "ja": "主張が最も多いシーンの事実を確認し、その他のシーンは確認していません。"},
    # {n}{facts}: the count and its counter ("3건", "3件"), see CLAIM_WORDS
    "claims_not_checked": {"ko": "사실 {n}{facts}을 확인하지 못했어요: {claims}.", "ja": "{n}{facts}の事実を確認できませんでした：{claims}。"},
    "facts_from_material": {"ko": "제공한 자료에서 가져왔고 다른 출처와 대조하지 않았어요: {claims}.", "ja": "お手持ちの資料からの内容で、他の情報源とは照合していません：{claims}。"},
    "claims_unverified": {"ko": "확인할 수 없는 구체적인 주장이 내레이션에 남아 있어요.", "ja": "確認できなかった具体的な主張がナレーションに残っています。"},
    "language_of_the_script": {"ko": "동영상은 대본이 쓰인 언어로 만들었어요.", "ja": "動画は台本が書かれた言語で作成しています。"},
    "look_not_available": {"ko": "요청한 스타일은 아직 여기서 사용할 수 없어요.", "ja": "ご希望のスタイルはまだここではご利用いただけません。"},
    "look_serious": {"ko": "실제 사건을 다루는 주제라 실사로 보여 줘요.", "ja": "実際の出来事を扱うテーマのため、実写で表示しています。"},
    "look_too_short": {"ko": "요청한 스타일을 쓰기에는 동영상이 너무 짧아요.", "ja": "ご希望のスタイルには動画が短すぎます。"},
    "look_deck": {"ko": "프레젠테이션은 자체 페이지를 스타일로 유지해요.", "ja": "プレゼンテーションは元のページをそのままスタイルとして使います。"},
    "look_adapted": {"ko": "이 동영상으로 보여 줄 수 있는 내용에 맞춰 스타일을 조정했어요.", "ja": "この動画で表示できる内容に合わせてスタイルを調整しました。"},
    "look_first_video": {"ko": "첫 동영상이라 {look} 스타일로 만들었어요.", "ja": "最初の動画なので{look}スタイルにしました。"},
    "numbers_said": {"ko": "요청대로 각 항목을 번호와 함께 말해요.", "ja": "ご希望どおり、各項目を番号付きで読み上げています。"},
    "numbers_not_said": {"ko": "각 항목의 번호를 말해 달라고 요청했지만, 대본에서 모든 번호를 말하지는 않아요.", "ja": "各項目の番号の読み上げをご希望でしたが、台本ではすべての番号を読み上げていません。"},
    "form_choice_wins": {"ko": "요청 문구가 아니라 양식에서 고른 설정을 사용했어요.", "ja": "ご依頼の文章ではなく、フォームで選んだ設定を使用しました。"},
    "not_sure": {"ko": "이 요청은 확실하지 않아서 아무것도 바꾸지 않았어요.", "ja": "このご要望ははっきりしなかったため、何も変更していません。"},
    "whiteboard_soon": {"ko": "화이트보드 스타일은 아직 여기서 사용할 수 없어요.", "ja": "ホワイトボードスタイルはまだここではご利用いただけません。"},
    "no_narration_soon": {"ko": "내레이션 없는 동영상은 아직 만들 수 없어요.", "ja": "ナレーションなしの動画はまだ作成できません。"},
    "voice_choice_soon": {"ko": "말로 목소리를 고르는 기능은 아직 없어서, 가장 비슷한 목소리를 골랐어요.", "ja": "言葉で声を選ぶことはまだできないため、最も近い声を選びました。"},
    "script_as_written": {"ko": "글을 그대로 사용했어요: 모든 단어를 쓴 순서대로요.", "ja": "テキストをそのまま使用しました：すべての言葉を、書かれた順番どおりに。"},
    "script_not_verified": {"ko": "글을 사용했지만, 모든 단어가 그대로인지 확인하지 못했어요.", "ja": "テキストを使用しましたが、すべての言葉がそのまま残っているかは確認できませんでした。"},
    "too_long": {"ko": "글이 가장 긴 동영상보다 길어서 그대로 사용하지 않았어요.", "ja": "テキストが最長の動画より長いため、そのままでは使用していません。"},
    "rewrite_asked": {"ko": "글을 다시 쓰거나 줄여 달라고 하셔서 그대로 읽지 않았어요.", "ja": "テキストの書き直しや短縮をご希望だったため、そのままでは読み上げていません。"},
    "no_text": {"ko": "그대로 읽을 글이 없어서 동영상 대본을 새로 썼어요.", "ja": "そのまま読み上げるテキストがなかったため、動画の台本を作成しました。"},
    "script_mode_soon": {"ko": "요청에 적은 글을 그대로 쓰는 기능은 아직 없어요.", "ja": "ご依頼に書かれたテキストをそのまま使うことはまだできません。"},
    "platform_in_form": {"ko": "동영상 화면 비율을 바꾸려면 양식에서 플랫폼이나 화면 비율을 선택해 주세요.", "ja": "動画の縦横比を変えるには、フォームでプラットフォームまたは縦横比を選択してください。"},
    "sound_effects_fixed": {"ko": "효과음은 아직 말로 바꿀 수 없어요.", "ja": "効果音はまだ言葉では変更できません。"},
    # {structure}: STRUCTURE_NAMES, in brackets after a fixed noun (no particle on the placeholder)
    "structure_noted": {"ko": "요청 내용({structure})은 대본 작가에게 전달했어요.", "ja": "ご希望の内容（{structure}）は台本担当に伝えました。"},
    "background_not_shown": {"ko": "이 동영상에는 바꿀 텍스트 배경이 없어요.", "ja": "この動画には変更できるテキストの背景がありません。"},
    "backdrop_not_in_shape": {"ko": "고른 장소는 이 화면 비율로 그려져 있지 않아서 다른 그림 장소를 골랐어요.", "ja": "選んだ場所はこの画面比率では描かれていないため、別の描かれた場所を選びました。"},   # R538
    "backdrop_too_small": {"ko": "배경 이미지가 너무 작아서 배경을 대신 골랐어요.", "ja": "背景画像が小さすぎたため、背景はこちらで選びました。"},
    "backdrop_not_suitable": {"ko": "배경 이미지를 사용할 수 없어서 배경을 대신 골랐어요.", "ja": "背景画像を使用できなかったため、背景はこちらで選びました。"},
    "backdrop_unreadable": {"ko": "배경 이미지를 읽을 수 없어서 배경을 대신 골랐어요.", "ja": "背景画像を読み込めなかったため、背景はこちらで選びました。"},
    "backdrop_not_shown": {"ko": "이 동영상에는 선택한 배경을 보여 주는 장면이 없어요.", "ja": "この動画には選んだ背景が表示されるシーンがありません。"},
    "narration_kept": {"ko": "이번에는 내레이션 없는 동영상을 만들 수 없어서 내레이션을 넣었어요.", "ja": "今回はナレーションなしの動画を作成できなかったため、ナレーションを入れています。"},
    "captions_needed_no_narration": {"ko": "내레이션 없는 동영상에서는 자막을 켜 둬요: 자막이 내용을 전달해요.", "ja": "ナレーションなしの動画では字幕をオンのままにします：字幕で内容を伝えます。"},
    "captions_forced_no_narration": {"ko": "내레이션 없는 동영상에서는 자막을 켜 둬요: 자막이 내용을 전달해요.", "ja": "ナレーションなしの動画では字幕をオンのままにします：字幕で内容を伝えます。"},
    "no_narration": {"ko": "내레이션이 없어서 목소리를 고르지 않았어요.", "ja": "ナレーションがないため、声は選んでいません。"},
    "pace_soon": {"ko": "속도는 아직 바꿀 수 없어서, 목소리가 보통 속도로 말해요.", "ja": "話す速さはまだ変更できないため、通常の速さで話します。"},
    "pace_not_applied": {"ko": "이번에는 속도를 바꾸지 못해서, 목소리가 보통 속도로 말해요.", "ja": "今回は話す速さを変更できなかったため、通常の速さで話します。"},
    "voice_timbre_unknown": {"ko": "음색으로 목소리를 고르는 기능은 아직 없어요. 동영상 설정에서 목소리를 들어 볼 수 있어요.", "ja": "声質で声を選ぶことはまだできません。動画の設定で声を試聴できます。"},
    "music_off": {"ko": "음악이 꺼져 있어서 분위기를 적용하지 않았어요.", "ja": "音楽がオフのため、雰囲気は使用していません。"},
    "voice_other_language": {"ko": "선택한 목소리가 이 동영상의 언어를 지원하지 않아서, 가장 비슷한 목소리로 말해요.", "ja": "選んだ声はこの動画の言語に対応していないため、最も近い声で話します。"},
    "voice_conversation": {"ko": "대화 형식의 동영상이라 등장인물마다 각자의 목소리를 유지해요.", "ja": "会話形式の動画のため、登場人物はそれぞれの声のままです。"},
    "music_track_unavailable": {"ko": "선택한 트랙을 사용할 수 없어서 음악을 대신 골랐어요.", "ja": "選んだ曲が利用できないため、音楽はこちらで選びました。"},
    "music_mood_unavailable": {"ko": "선택한 분위기의 트랙이 없어서 음악을 대신 골랐어요.", "ja": "選んだ雰囲気の曲がないため、音楽はこちらで選びました。"},
    "not_possible_yet": {"ko": "이 요청은 아직 반영할 수 없어요.", "ja": "このご要望にはまだ対応できません。"},
    "brand_contrast": {"ko": "이 배경에서 제목이 잘 읽히도록 브랜드 색상을 조금 조정했어요.", "ja": "この背景でタイトルが読みやすいよう、ブランドカラーを少し調整しました。"},
    "chart_simpler": {"ko": "{asked} 장면을 적힌 대로 그리지 못해, 더 간단한 차트로 수치를 보여 줘요.", "ja": "{asked}のシーンを指定どおりに描けなかったため、よりシンプルなグラフで数値を表示しています。"},
    "chart_as_stat": {"ko": "{asked} 장면을 데이터로 그리지 못해, 핵심 수치를 카드로 보여 줘요.", "ja": "{asked}のシーンをデータから描けなかったため、主要な数値をカードで表示しています。"},
    "chart_as_text_card": {"ko": "{asked} 장면을 그리지 못했고 보여 줄 수치도 없어서 텍스트 카드로 만들었어요.", "ja": "{asked}のシーンを描けず、表示できる数値もなかったため、テキストカードにしています。"},
    "map_simpler": {"ko": "지도를 적힌 대로 그리지 못해, 더 간단한 지도로 장소를 보여 줘요.", "ja": "地図を指定どおりに描けなかったため、よりシンプルな地図で場所を表示しています。"},
    "map_as_photo": {"ko": "지도를 그리지 못해, 장소 사진을 이름과 함께 보여 줘요.", "ja": "地図を描けなかったため、場所の写真を名前付きで表示しています。"},
    "map_as_photo_budget": {"ko": "동영상에 넣을 수 있는 지도 수가 이미 찼기 때문에, 이 장소는 이름과 함께 사진으로 보여 줘요.", "ja": "動画に入れられる地図の数がすでに上限に達しているため、この場所は名前付きの写真で表示しています。"},
    "map_as_text_card": {"ko": "지도를 그리지 못했고 보여 줄 장소 이름도 없어서 텍스트 카드로 만들었어요.", "ja": "地図を描けず、表示できる地名もなかったため、テキストカードにしています。"},
    "equation_simpler": {"ko": "수식 일부를 조판하지 못해, 조판할 수 있었던 단계만 보여 줘요.", "ja": "数式の一部を組版できなかったため、組版できたステップで表示しています。"},
    "equation_as_formula_card": {"ko": "수식을 조판하지 못해, 공식을 카드에 텍스트로 적었어요.", "ja": "数式を組版できなかったため、式をテキストとしてカードに書いています。"},
    "equation_as_formula_card_budget": {"ko": "동영상에 넣을 수 있는 수식 수가 이미 찼기 때문에, 이 공식은 카드에 텍스트로 적었어요.", "ja": "動画に入れられる数式の数がすでに上限に達しているため、この式はテキストとしてカードに書いています。"},
    "equation_as_text_card": {"ko": "수식을 조판하거나 텍스트로 적을 수 없어서 텍스트 카드로 만들었어요.", "ja": "数式を組版することも書き出すこともできなかったため、テキストカードにしています。"},
    "diagram_simpler": {"ko": "{asked} 장면을 적힌 대로 그리지 못해, 더 간단한 다이어그램으로 구성 요소를 보여 줘요.", "ja": "{asked}のシーンを指定どおりに描けなかったため、よりシンプルな図解で要素を表示しています。"},
    "diagram_as_list": {"ko": "{asked} 장면을 그리지 못해, 구성 요소를 목록으로 보여 줘요.", "ja": "{asked}のシーンを描けなかったため、要素をリストで表示しています。"},
    "diagram_as_text_card": {"ko": "{asked} 장면을 그리지 못했고 구성 요소도 목록으로 만들 수 없어서 텍스트 카드로 만들었어요.", "ja": "{asked}のシーンを描けず、要素をリストにすることもできなかったため、テキストカードにしています。"},
    "timeline_as_dated_card": {"ko": "타임라인에 날짜가 하나뿐이라 그 날짜가 적힌 카드로 보여 줘요.", "ja": "タイムラインの日付が1つだけだったため、その日付入りのカードで表示しています。"},
    "element_refused_swapped": {"ko": "이 요소({what})는 넣지 말라고 하셔서, 그런 종류의 장면은 다른 방식으로 보여 줘요.", "ja": "これ（{what}）は不要とのご要望だったため、その種類のシーンは別の形で表示しています。"},
    "script_shorter_within_margin": {"ko": "대본이 요청보다 조금 짧게 나왔어요(요청 {asked}, 결과 {delivered}). 나머지가 모두 맞아서 그대로 두었어요.",
                                     "ja": "台本がご希望より少し短くなりました（ご希望{asked}、仕上がり{delivered}）。ほかはすべて問題なかったため、そのままにしています。"},
    "script_longer_within_margin": {"ko": "대본이 요청보다 조금 길게 나왔어요(요청 {asked}, 결과 {delivered}). 나머지가 모두 맞아서 그대로 두었어요.",
                                    "ja": "台本がご希望より少し長くなりました（ご希望{asked}、仕上がり{delivered}）。ほかはすべて問題なかったため、そのままにしています。"},
    "fact_sentence_dropped": {"ko": "확인할 수 없는 주장이 담긴 문장을 뺐어요.", "ja": "確認できなかった主張を含む文を削除しました。"},
    "structure_met": {"ko": "요청대로 {count}개 항목 리스트로 만들었어요.", "ja": "ご希望どおり、{count}項目のリストにしています。"},
    "structure_not_met": {"ko": "{count}개 항목 리스트를 요청했지만, 대본에 번호가 붙은 항목은 {delivered}개예요.", "ja": "{count}項目のリストをご希望でしたが、台本で番号が付いた項目は{delivered}個です。"},
    "element_shown": {"ko": "요청한 요소를 동영상에 넣었어요: {what}.", "ja": "ご希望の要素を動画に入れています：{what}。"},
    "element_not_shown": {"ko": "요청한 요소: {what}. 대본에 이 방식으로 사실대로 보여 줄 수 있는 내용이 없어서 동영상에 넣지 않았어요.",
                          "ja": "ご希望の要素：{what}。台本にこの形で正確に表示できる内容がなかったため、動画には入れていません。"},
    "element_adapted": {"ko": "요청한 요소: {what}. 적힌 대로 그리지 못해 다른 방식으로 보여 줘요.", "ja": "ご希望の要素：{what}。指定どおりに描けなかったため、別の形で表示しています。"},
    "element_refused_kept": {"ko": "넣지 말라고 하신 요소는 동영상에 없어요: {what}.", "ja": "不要とのご要望どおり、動画には入れていません：{what}。"},
    "pictures_on_delivered": {"ko": "이미지 {asked}: {delivered}.", "ja": "画像 {asked}：{delivered}。"},
    "partial_no_safe_picture": {"ko": "이미지 {asked}: {delivered}. 일부 장면은 안전하고 적절한 이미지를 찾지 못해 텍스트로 보여 줘요.",
                                "ja": "画像 {asked}：{delivered}。一部のシーンでは安全で適切な画像が見つからなかったため、テキストで表示しています。"},
    "own_media_wins": {"ko": "이미지 없음을 요청했지만, 직접 올린 사진과 동영상은 들어가 있어요: {delivered}.", "ja": "画像なしをご希望でしたが、ご自身の写真と動画は入っています：{delivered}。"},
    "pictures_off_delivered": {"ko": "이미지 끔: 사진이나 영상은 없고, 자체 차트·지도·그래픽은 그대로 있어요.", "ja": "画像オフ：写真や映像はなく、こちらで作るグラフ・地図・図解はそのままです。"},
    "code_tutorial": {"ko": "이미지 자동: 코드가 계속 보이도록 이 동영상에는 이미지가 없어요.", "ja": "画像自動：コードが常に見えるよう、この動画には画像がありません。"},
    "maths_derivation": {"ko": "이미지 자동: 수학 풀이 단계가 계속 보이도록 이 동영상에는 이미지가 없어요.", "ja": "画像自動：数学の手順が常に見えるよう、この動画には画像がありません。"},
    "own_slides": {"ko": "이미지 자동: 올린 슬라이드가 이 동영상의 이미지예요.", "ja": "画像自動：ご自身のスライドがこの動画の画像です。"},
    "fixed_quote": {"ko": "이미지 자동: 인용문이 돋보이도록 이 동영상에는 이미지가 없어요.", "ja": "画像自動：引用が引き立つよう、この動画には画像がありません。"},
    "other": {"ko": "", "ja": ""},
}
ELEMENT_NAMES: Dict[str, Dict[str, str]] = {
    "chart": {"ko": "차트", "ja": "グラフ"}, "map": {"ko": "지도", "ja": "地図"}, "equation": {"ko": "수식", "ja": "数式"},
    "diagram": {"ko": "다이어그램", "ja": "図解"}, "timeline": {"ko": "타임라인", "ja": "タイムライン"},
}
# a scene type inside a sentence ("차트 장면", "グラフのシーン")
SCENE_NAMES: Dict[str, Dict[str, str]] = {
    "chart": {"ko": "차트", "ja": "グラフ"}, "pie": {"ko": "원형 차트", "ja": "円グラフ"}, "area": {"ko": "영역 차트", "ja": "面グラフ"},
    "stacked": {"ko": "누적 차트", "ja": "積み上げグラフ"}, "scatter": {"ko": "산점도", "ja": "散布図"}, "bar_race": {"ko": "바 차트 레이스", "ja": "バーチャートレース"},
    "map": {"ko": "지도", "ja": "地図"}, "equation": {"ko": "수식", "ja": "数式"}, "diagram": {"ko": "다이어그램", "ja": "図解"}, "flowchart": {"ko": "순서도", "ja": "フローチャート"},
    "steps": {"ko": "단계", "ja": "ステップ"}, "sequence": {"ko": "순서", "ja": "順序"}, "funnel": {"ko": "깔때기", "ja": "ファネル"}, "timeline": {"ko": "타임라인", "ja": "タイムライン"},
    "quote": {"ko": "인용문", "ja": "引用"}, "stat": {"ko": "수치", "ja": "数値"}, "bullets": {"ko": "목록", "ja": "箇条書き"}, "comparison": {"ko": "비교", "ja": "比較"},
    "table": {"ko": "표", "ja": "表"}, "code": {"ko": "코드", "ja": "コード"}, "title": {"ko": "제목", "ja": "タイトル"}, "image": {"ko": "이미지", "ja": "画像"},
    "gallery": {"ko": "갤러리", "ja": "ギャラリー"}, "clip": {"ko": "클립", "ja": "クリップ"}, "montage": {"ko": "몽타주", "ja": "モンタージュ"},
    "annotated_image": {"ko": "설명이 있는 이미지", "ja": "注釈付き画像"}, "kinetic_text": {"ko": "움직이는 텍스트", "ja": "動くテキスト"}, "definition": {"ko": "정의", "ja": "定義"},
    "checklist": {"ko": "체크리스트", "ja": "チェックリスト"}, "scene": {"ko": "장면", "ja": "シーン"}, "versus": {"ko": "비교", "ja": "比較"}, "ranking": {"ko": "순위", "ja": "ランキング"},
    "matrix": {"ko": "매트릭스", "ja": "マトリックス"}, "scale_compare": {"ko": "크기 비교", "ja": "大きさの比較"}, "pictogram": {"ko": "픽토그램", "ja": "ピクトグラム"},
    "headline": {"ko": "헤드라인", "ja": "見出し"}, "dialogue": {"ko": "대화", "ja": "会話"}, "icons": {"ko": "아이콘", "ja": "アイコン"},
    "photo_collage": {"ko": "사진 콜라주", "ja": "写真のコラージュ"}, "photo_frame": {"ko": "액자 사진", "ja": "額縁の写真"}, "chapter_card": {"ko": "챕터 카드", "ja": "チャプターカード"},
    "presenter": {"ko": "진행자", "ja": "プレゼンター"}, "slide": {"ko": "슬라이드", "ja": "スライド"}, "counter": {"ko": "카운터", "ja": "カウンター"},
    "vector_scene": {"ko": "카툰", "ja": "カートゥーン"}, "whiteboard": {"ko": "화이트보드", "ja": "ホワイトボード"},
}
STRUCTURE_NAMES: Dict[str, Dict[str, str]] = {
    "list": {"ko": "{n}개 항목 리스트", "ja": "{n}項目のリスト"}, "comparison": {"ko": "비교", "ja": "比較"}, "steps": {"ko": "단계별 동영상", "ja": "ステップごとの動画"},
    "story": {"ko": "이야기", "ja": "ストーリー"}, "": {"ko": "구성", "ja": "構成"},
}
# A14 (delivery.ENUMERATION_TEXT): numbers are digits in Korean and Japanese (the counter follows); each part is its own sentence in Korean and Japanese
ENUMERATION_TEXT: Dict[str, Dict[str, str]] = {
    "head.count_names": {"ko": "{noun} {count}개를 나열했어요", "ja": "{noun}を{count}件挙げました"},
    "head.names": {"ko": "{noun} {n}개를 나열했어요", "ja": "{noun}を{n}件挙げました"},
    "head.count": {"ko": "{noun} {count}개를 요청했어요", "ja": "{noun}を{count}件リクエストしました"},
    "enumeration_names_missing": {"ko": "동영상에는 {named}개가 나와요(빠진 항목: {names})", "ja": "動画で触れているのは{named}件です（不足：{names}）"},
    "enumeration_count_contradicted": {"ko": "동영상에서는 {said}개라고 해요", "ja": "動画では{said}件としています"},
    "enumeration_items_added": {"ko": "{names}도 언급해요", "ja": "{names}にも触れています"},
    "enumeration_count_not_met": {"ko": "동영상에는 {counted}개가 나와요", "ja": "動画では{counted}件です"},
    "enumeration_met": {"ko": "나열한 {noun} {count}개가 동영상에 모두 나와요.", "ja": "挙げた{noun}{count}件はすべて動画に登場します。"},
    "enumeration_met_names": {"ko": "나열한 항목({noun})이 동영상에 모두 나와요.", "ja": "挙げた項目（{noun}）はすべて動画に登場します。"},
    "enumeration_met_count": {"ko": "요청한 {noun} {count}개가 동영상에 들어 있어요.", "ja": "ご希望の{noun}{count}件が動画に含まれています。"},
    "enumeration_count_kept": {"ko": "동영상에서 {noun} {count}개와 다른 숫자를 말하는 곳은 없어요.", "ja": "動画内に、{noun}{count}件と異なる数を示す箇所はありません。"},
}
ENUMERATION_WORDS = {"ko": {"items": "항목", "none": "0", "and": " 및 ", "sep": ". ", "end": "."}, "ja": {"items": "項目", "none": "0", "and": "と", "sep": "。", "end": "。"}}
APPLIED_TEXT = {"ko": "{field}: {delivered}.", "ja": "{field}：{delivered}。"}
FIELD_NAMES: Dict[str, Dict[str, str]] = {
    "enumeration": {"ko": "내 목록", "ja": "リスト"},
    "illustrations": {"ko": "일러스트", "ja": "イラスト"},   # R533: the unused part of the illustrations line came back (common/illustrations_refund.py)
    "music": {"ko": "음악", "ja": "音楽"}, "captions": {"ko": "자막", "ja": "字幕"}, "language": {"ko": "언어", "ja": "言語"}, "look": {"ko": "스타일", "ja": "スタイル"},
    "pictures": {"ko": "이미지", "ja": "画像"}, "narration": {"ko": "내레이션", "ja": "ナレーション"}, "voice": {"ko": "목소리", "ja": "声"},
    "board_scenes": {"ko": "화이트보드 장면", "ja": "ホワイトボードのシーン"}, "background_motion": {"ko": "배경", "ja": "背景"}, "background_colour": {"ko": "배경 색", "ja": "背景色"},
    "platform": {"ko": "플랫폼", "ja": "プラットフォーム"}, "length_s": {"ko": "길이", "ja": "長さ"}, "script_mode": {"ko": "내 글", "ja": "テキスト"},
    "sound_effects": {"ko": "효과음", "ja": "効果音"}, "structure": {"ko": "구성", "ja": "構成"}, "backdrop": {"ko": "배경", "ja": "背景"},
    "facts": {"ko": "사실 확인", "ja": "事実確認"}, "script": {"ko": "대본", "ja": "台本"}, "brand": {"ko": "내 브랜드", "ja": "ブランド"}, "source": {"ko": "출처", "ja": "出典"},
    "numbering": {"ko": "번호 매긴 항목", "ja": "番号付きの項目"}, "pace": {"ko": "속도", "ja": "話す速さ"}, "music_mood": {"ko": "음악", "ja": "音楽"}, "voice_timbre": {"ko": "목소리", "ja": "声"},
}
LOOK_NAMES: Dict[str, Dict[str, str]] = {
    "whiteboard": {"ko": "화이트보드", "ja": "ホワイトボード"}, "real": {"ko": "실사", "ja": "実写"}, "footage": {"ko": "실사", "ja": "実写"},
    "cartoon": {"ko": "카툰", "ja": "カートゥーン"}, "mix": {"ko": "혼합", "ja": "ミックス"},
}
AS_ASKED_TEXT = {"ko": "요청대로 만들었어요: {what}.", "ja": "ご希望どおりに作成しました：{what}。"}
LANGUAGE_TEXT = {"ko": "동영상은 {language} 내레이션이에요.", "ja": "動画のナレーションは{language}です。"}
LANGUAGE_VOICELESS_TEXT = {"ko": "자막과 화면의 글자는 {language}로 표시돼요.", "ja": "字幕と画面上の文字は{language}です。"}   # (로: every Korean language name ends in 어)
MUSIC_ON_TEXT = {"ko": "동영상에 배경 음악이 있어요.", "ja": "動画にはBGMが入っています。"}
MUSIC_MOOD_TEXT = {"ko": "{mood}: “{track}”.", "ja": "{mood}：「{track}」。"}
# Korean and Japanese have no plural forms: an `other`-only block (common/delivery._plural reads it)
REUSE_TEXT: Dict[str, Dict[str, str]] = {
    "reuse_shape": {"ko": "{date}에 만든 동영상을 바탕으로 만들었어요: 같은 이미지와 대본, 새 화면 비율({shape}).", "ja": "{date}の動画をもとに作成しました：同じ画像と台本で、新しい縦横比（{shape}）。"},
    "reuse_language": {"ko": "{date}에 만든 동영상을 바탕으로 만들었어요: 같은 이미지, 새 언어({language}).", "ja": "{date}の動画をもとに作成しました：同じ画像で、新しい言語（{language}）。"},
    "reuse_pictures_found_again": {"ko": "첫 동영상의 이미지 {n, plural, other {#개}}가 만료되어 다시 찾았어요.",
                                   "ja": "最初の動画の画像{n, plural, other {#枚}}の期限が切れていたため、もう一度探しました。"},
    "reuse_numbers_changed": {"ko": "장면 {n, plural, other {#개}}의 숫자를 확인해 주세요: 번역에서 첫 동영상과 다르게 표기된 숫자가 있어요.",
                              "ja": "{n, plural, other {#シーン}}の数字をご確認ください：翻訳で、最初の動画とは数字の書き方が異なっています。"},
    "shorts_clip": {"ko": "{date}에 만든 동영상에서 잘라냈어요: 녹화 영상의 {start}부터 {end}까지, 화면 전체로 보여 줘요.",
                    "ja": "{date}の動画から切り出しました：録画の{start}から{end}まで、全体を表示しています。"},
}
REUSE_TITLE: Dict[str, Dict[str, str]] = {"made_from": {"ko": "기존 동영상으로 만듦", "ja": "元の動画から作成"}}
SHAPE_NAMES: Dict[str, Dict[str, str]] = {
    "16:9": {"ko": "가로형 16:9", "ja": "横型 16:9"}, "9:16": {"ko": "세로형 9:16", "ja": "縦型 9:16"},
    "1:1": {"ko": "정사각형 1:1", "ja": "正方形 1:1"}, "4:5": {"ko": "포트레이트 4:5", "ja": "ポートレート 4:5"},
}
CLAIMS_PLAIN: Dict[str, Dict[str, str]] = {   # ("claims_not_checked" is REASON_TEXT["claims_unverified"], merged above)
    "facts_from_material": {"ko": "일부 사실은 제공한 자료에서 가져왔고 다른 출처와 대조하지 않았어요.", "ja": "一部の事実はお手持ちの資料からのもので、他の情報源とは照合していません。"},
}
NARRATION_PART_NOT_CHECKED = {"ko": "내레이션 일부를 확인하지 못했어요.", "ja": "ナレーションの一部を確認できませんでした。"}
# the claims of a claims line: counter, "and N more", quotes and separator (common/delivery._claims_words)
CLAIM_WORDS: Dict[str, Dict[str, str]] = {
    "ko": {"facts": "건", "more": " 외 {more}건", "quote": "“{c}”", "sep": ", "},
    "ja": {"facts": "件", "more": "ほか{more}件", "quote": "「{c}」", "sep": "、"},
}
# the delivered values the generic line ("{field}: {delivered}.") names, like delivery.VALUE_ES: by (field, value), ("", value) for any field
VALUE_TEXT: Dict[str, Dict[Any, str]] = {
    "ko": {("music", "none"): "없음", ("narration", "none"): "없음", ("music_mood", "none"): "없음", ("narration", "narrator"): "내레이터 있음",
           ("captions", "off"): "꺼짐", ("captions", "on"): "켜짐", ("pace", "faster"): "더 빠르게", ("pace", "slower"): "더 느리게",
           ("background_colour", "light"): "밝은 색", ("background_colour", "warm"): "따뜻한 톤", ("background_colour", "dark"): "어두운 색",
           ("background_motion", "still"): "정지", ("background_motion", "moving"): "움직임", ("background_motion", "3d"): "3D",
           ("backdrop", "behind the characters"): "인물 뒤", ("backdrop", "behind the text scenes"): "텍스트 장면 뒤", ("backdrop", "automatic"): "자동",
           ("pictures", "own media only"): "내 사진과 동영상만", ("", "none"): "없음", ("", "off"): "꺼짐", ("", "on"): "켜짐", ("", "normal"): "보통"},
    "ja": {("music", "none"): "なし", ("narration", "none"): "なし", ("music_mood", "none"): "なし", ("narration", "narrator"): "ナレーターあり",
           ("captions", "off"): "オフ", ("captions", "on"): "オン", ("pace", "faster"): "速め", ("pace", "slower"): "ゆっくりめ",
           ("background_colour", "light"): "明るい色", ("background_colour", "warm"): "暖色系", ("background_colour", "dark"): "暗い色",
           ("background_motion", "still"): "静止", ("background_motion", "moving"): "動きあり", ("background_motion", "3d"): "3D",
           ("backdrop", "behind the characters"): "キャラクターの後ろ", ("backdrop", "behind the text scenes"): "テキストのシーンの後ろ", ("backdrop", "automatic"): "自動",
           ("pictures", "own media only"): "自分の写真と動画のみ", ("", "none"): "なし", ("", "off"): "オフ", ("", "on"): "オン", ("", "normal"): "標準"},
}
WEB_PAGE = {"ko": "웹 페이지", "ja": "ウェブページ"}   # "web page, Wikipedia" -> "웹 페이지, Wikipedia", "ウェブページ、Wikipedia"
LIST_SEP = {"ko": ", ", "ja": "、"}
DATE = {"ko": "{y}년 {m}월 {d}일", "ja": "{y}年{m}月{d}日"}

# ================================================================================================ language names (common/lang_names.ENGLISH_NAME's codes)
KOREAN_NAME = {"en": "영어", "es": "스페인어", "fr": "프랑스어", "de": "독일어", "it": "이탈리아어", "pt": "포르투갈어", "nl": "네덜란드어", "pl": "폴란드어", "fi": "핀란드어",
               "ko": "한국어", "ja": "일본어", "zh": "중국어", "ru": "러시아어", "ar": "아랍어", "hi": "힌디어", "tr": "튀르키예어"}
JAPANESE_NAME = {"en": "英語", "es": "スペイン語", "fr": "フランス語", "de": "ドイツ語", "it": "イタリア語", "pt": "ポルトガル語", "nl": "オランダ語", "pl": "ポーランド語", "fi": "フィンランド語",
                 "ko": "韓国語", "ja": "日本語", "zh": "中国語", "ru": "ロシア語", "ar": "アラビア語", "hi": "ヒンディー語", "tr": "トルコ語"}
LANGUAGE_NAMES = {"ko": KOREAN_NAME, "ja": JAPANESE_NAME}


def language_name(code: str, loc: str) -> str:
    """The name of a language in Korean or Japanese ("영어", "英語"); the English name for a code without one; '' for an unknown code."""
    c = str(code or "")[:2].lower()
    got = LANGUAGE_NAMES.get(loc, {}).get(c)
    if got:
        return got
    try:
        from common import lang_names
        return lang_names.ENGLISH_NAME.get(c, "")
    except Exception:   # noqa: BLE001
        return ""


# ================================================================================================ merging into the en/es tables
def merge(table: Dict[str, Dict[str, str]], extra: Dict[str, Dict[str, str]]) -> None:
    """Adds the ko/ja texts of `extra` to the entries of `table` ({key: {"en", "es"}}). A key `table` does not have is ignored (a stale translation); an entry with no ko/ja
    text gets the English one, so a lookup never raises."""
    for key, texts in extra.items():
        if key in table:
            table[key].update({k: v for k, v in texts.items() if k in LOCALES})
    for texts in table.values():
        if isinstance(texts, dict) and "en" in texts:
            for loc in LOCALES:
                texts.setdefault(loc, texts["en"])


def merge_flat(table: Dict[str, str], extra: Dict[str, str]) -> None:
    """The same for a one-text table ({"en", "es"})."""
    table.update({k: v for k, v in extra.items() if k in LOCALES})
    for loc in LOCALES:
        table.setdefault(loc, table.get("en", ""))
