"""The words of the price lines, English and Spanish (R262). `common/pricing.price()` returns `label_key`s; an app maps them to its own strings, or shows these (the price list carries both languages). No number is ever inside a
label: quantities, rates and credits come from the line, so the sheet, the receipt and the website cannot disagree. One short phrase per key."""
from typing import Dict

EN: Dict[str, str] = {
    "credits.line.video": "Video",
    "credits.line.video_long": "Video, minutes 4 and up",
    "credits.line.video_4k": "4K video",
    "credits.line.video_4k_long": "4K video, minutes 4 and up",
    "credits.line.sources": "Long videos we watch",
    "credits.line.items": "Photos and short videos (the first ones are free)",
    "credits.line.rounding": "Rounded up once",
    "credits.line.total": "Total",
    "credits.unit.minute": "minute",
    "credits.unit.attachment": "photo or short video",
    "credits.list.title": "How credits are priced",
}
ES: Dict[str, str] = {
    "credits.line.video": "Video",
    "credits.line.video_long": "Video, desde el minuto 4",
    "credits.line.video_4k": "Video 4K",
    "credits.line.video_4k_long": "Video 4K, desde el minuto 4",
    "credits.line.sources": "Videos largos que vemos",
    "credits.line.items": "Fotos y videos cortos (los primeros son gratis)",
    "credits.line.rounding": "Redondeado una sola vez",
    "credits.line.total": "Total",
    "credits.unit.minute": "minuto",
    "credits.unit.attachment": "foto o video corto",
    "credits.list.title": "Cómo se calculan los créditos",
}
# the receipt and the activity: why credits came back, and what a row is (codes are stable, words live here and in the apps' string files)
EN.update({"credits.reason.failed": "We couldn't finish it", "credits.reason.cancelled": "You stopped it", "credits.reason.lower_use": "Less was used than quoted", "credits.reason.part_dropped": "We couldn't use one of your videos",
           "credits.reason.not_started": "It did not start", "credits.reason.window_cancel": "Cancelled before it started", "credits.reason.make_good": "From VideoMK support"})
ES.update({"credits.reason.failed": "No pudimos terminarlo", "credits.reason.cancelled": "Lo detuviste", "credits.reason.lower_use": "Se usó menos de lo cotizado", "credits.reason.part_dropped": "No pudimos usar uno de tus videos",
           "credits.reason.not_started": "No empezó", "credits.reason.window_cancel": "Cancelado antes de empezar", "credits.reason.make_good": "De soporte de VideoMK"})


# R264: the lines of an edit's price, the unit words and the stages of a stop (the cancel receipt)
EN.update({"credits.line.edit_scenes": "Scenes made again", "credits.line.edit_voices": "Voices made again", "credits.line.edit_length": "Added length", "credits.line.edit_minimum": "Minimum for an edit",
           "credits.unit.scene": "scene", "credits.unit.second": "second",
           "credits.stage.watching": "Watching your videos and photos", "credits.stage.writing": "Writing your story", "credits.stage.voices": "Voices and pictures", "credits.stage.making": "Putting it together",
           "credits.kept.title": "Work already started"})
ES.update({"credits.line.edit_scenes": "Escenas rehechas", "credits.line.edit_voices": "Voces rehechas", "credits.line.edit_length": "Duración añadida", "credits.line.edit_minimum": "Mínimo por una edición",
           "credits.unit.scene": "escena", "credits.unit.second": "segundo",
           "credits.stage.watching": "Ver tus videos y fotos", "credits.stage.writing": "Escribir tu historia", "credits.stage.voices": "Voces e imágenes", "credits.stage.making": "Montarlo todo",
           "credits.kept.title": "Trabajo ya empezado"})


# R321: the line a price floor adds (common/price_floor.py): one per price class, `credits.line.look_<class>`
EN.update({"credits.line.look_recording": "Your own recording", "credits.line.look_recording_boards": "Your own recording with sketch scenes"})   # R358: classes of a video that keeps the person's own audio (no row in the default table)
ES.update({"credits.line.look_recording": "Tu propia grabación", "credits.line.look_recording_boards": "Tu propia grabación con escenas dibujadas"})
EN.update({"credits.line.look_whiteboard": "Sketch look","credits.line.look_cartoon": "Cartoon look", "credits.line.look_real": "Real footage and photos"})   # R358: cartoon and real are classes too
ES.update({"credits.line.look_whiteboard": "Estilo dibujado", "credits.line.look_cartoon": "Estilo dibujos animados", "credits.line.look_real": "Imágenes reales y fotos"})


def labels() -> Dict[str, Dict[str, str]]:
    return {"en": dict(EN), "es": dict(ES), "ko": dict(KO), "ja": dict(JA)}   # ko, ja (4 Dec 2026, docs/I18N_KO_JA_GLOSSARY.md): machine-translated, not yet reviewed by a native speaker
EN.update({"credits.line.edit_scenes": "Extra scenes over your recording (returned if none are made)", "credits.unit.credit": "credit"})   # R333
ES.update({"credits.line.edit_scenes": "Escenas extra sobre tu grabación (se devuelven si no se hace ninguna)", "credits.unit.credit": "crédito"})

EN.update({"credits.line.edit_cutout": "Cut-out of you from your background (returned if it cannot be made)"})   # R360
ES.update({"credits.line.edit_cutout": "Recorte de ti sobre el fondo (se devuelve si no se puede hacer)"})
EN.update({"credits.line.edit_dub": "Second voice in another language (returned if it cannot be made)"})   # R365
ES.update({"credits.line.edit_dub": "Segunda voz en otro idioma (se devuelve si no se puede hacer)"})

# R408. No number in the label (the rule at the top; tests/test_price_lines_r262.py): the free pages are a runtime knob (plans `doc_free_pages`), so "the first 10" here could disagree with what is charged.
EN.update({"credits.line.documents": "Reading your document (pages after the free ones)"})
ES.update({"credits.line.documents": "Lectura de tu documento (páginas después de las gratuitas)"})
# R521 (common/pictures_choice.illustration_ref): the generated illustrations a video with pictures may get (no number in the label: the cap is code)
EN.update({"credits.line.illustrations": "Illustrations made for ideas that have no photograph (the ones not used are returned)"})   # R533: the unused part comes back when the video is ready (common/illustrations_refund.py)
ES.update({"credits.line.illustrations": "Ilustraciones hechas para ideas que no tienen fotografía (las que no se usan se devuelven)"})
EN.update({"credits.reason.illustrations_unused": "Drawn pictures we did not need"})   # R533: the ledger return of that part
ES.update({"credits.reason.illustrations_unused": "Ilustraciones que no necesitamos"})


# W3.2 (docs/MAKE_ANOTHER.md): the lines of "the same video in another shape or language" (common/video_reuse.price)
EN.update({"credits.line.reuse_render": "Same video, made again in the new shape or language", "credits.line.reuse_language": "New language: translation and voice", "credits.line.reuse_fixed": "Per video",
           "credits.unit.video": "video"})
ES.update({"credits.line.reuse_render": "El mismo video, hecho de nuevo en el nuevo formato o idioma", "credits.line.reuse_language": "Nuevo idioma: traducción y voz", "credits.line.reuse_fixed": "Por video",
           "credits.unit.video": "video"})
# W3.3 (docs/CLIP_SHORTS.md): the lines of "Make shorts" (common/clip_shorts.price)
EN.update({"credits.line.shorts_clip": "Shorts cut from your recording", "credits.line.shorts_select": "Finding the best moments"})
ES.update({"credits.line.shorts_clip": "Shorts recortados de tu grabación", "credits.line.shorts_select": "Buscar los mejores momentos"})
EN.update({"credits.line.voice_longform": "Long-form narrator voice (premium speech)"})   # 4 Dec 2026, knob voice_longform_on (quote_api.with_longform)
ES.update({"credits.line.voice_longform": "Voz de narración de formato largo (voz premium)"})


# Korean and Japanese (4 Dec 2026, docs/I18N_KO_JA_GLOSSARY.md; machine-translated by Claude, not yet reviewed by a native speaker: docs/I18N_KO_JA_REVIEW.md). Same keys as EN (tests/test_server_texts_koja.py).
KO: Dict[str, str] = {
    "credits.line.video": "동영상", "credits.line.video_long": "동영상, 4분째부터", "credits.line.video_4k": "4K 동영상", "credits.line.video_4k_long": "4K 동영상, 4분째부터",
    "credits.line.sources": "분석하는 긴 동영상", "credits.line.items": "사진과 짧은 동영상(처음 몇 개는 무료)", "credits.line.rounding": "한 번만 올림", "credits.line.total": "합계",
    "credits.unit.minute": "분", "credits.unit.attachment": "사진 또는 짧은 동영상", "credits.list.title": "크레딧 요금 계산 방법",
    "credits.reason.failed": "완성하지 못했어요", "credits.reason.cancelled": "직접 중지했어요", "credits.reason.lower_use": "견적보다 적게 사용했어요", "credits.reason.part_dropped": "동영상 하나를 사용하지 못했어요",
    "credits.reason.not_started": "시작되지 않았어요", "credits.reason.window_cancel": "시작 전에 취소됨", "credits.reason.make_good": "VideoMK 지원팀 제공",
    "credits.line.edit_scenes": "녹화 영상 위에 더하는 장면(하나도 만들지 못하면 크레딧 반환)", "credits.line.edit_voices": "다시 만든 목소리", "credits.line.edit_length": "늘어난 길이",
    "credits.line.edit_minimum": "편집 최소 요금", "credits.unit.scene": "장면", "credits.unit.second": "초",
    "credits.stage.watching": "동영상과 사진 확인", "credits.stage.writing": "스토리 작성", "credits.stage.voices": "목소리와 그림", "credits.stage.making": "하나로 합치기",
    "credits.kept.title": "이미 시작된 작업",
    "credits.line.look_recording": "내 녹화 영상", "credits.line.look_recording_boards": "내 녹화 영상과 스케치 장면",
    "credits.line.look_whiteboard": "스케치 스타일", "credits.line.look_cartoon": "카툰 스타일", "credits.line.look_real": "실사 영상과 사진",
    "credits.unit.credit": "크레딧", "credits.line.edit_cutout": "배경에서 인물만 분리(만들지 못하면 크레딧 반환)", "credits.line.edit_dub": "다른 언어로 된 두 번째 목소리(만들지 못하면 크레딧 반환)",
    "credits.line.documents": "문서 읽기(무료 페이지 이후)", "credits.line.illustrations": "사진이 없는 내용을 위해 만든 일러스트(사용하지 않은 일러스트는 크레딧 반환)", "credits.reason.illustrations_unused": "필요하지 않았던 일러스트",
    "credits.line.reuse_render": "같은 동영상을 새 화면 비율이나 언어로 다시 만들기", "credits.line.reuse_language": "새 언어: 번역과 목소리", "credits.line.reuse_fixed": "동영상당",
    "credits.unit.video": "동영상", "credits.line.shorts_clip": "녹화 영상에서 잘라 낸 쇼츠", "credits.line.shorts_select": "가장 좋은 순간 찾기",
    "credits.line.voice_longform": "긴 형식 내레이션 목소리(프리미엄 음성)",
}
JA: Dict[str, str] = {
    "credits.line.video": "動画", "credits.line.video_long": "動画（4分目以降）", "credits.line.video_4k": "4K動画", "credits.line.video_4k_long": "4K動画（4分目以降）",
    "credits.line.sources": "解析する長い動画", "credits.line.items": "写真と短い動画（最初の数点は無料）", "credits.line.rounding": "切り上げ（1回のみ）", "credits.line.total": "合計",
    "credits.unit.minute": "分", "credits.unit.attachment": "写真または短い動画", "credits.list.title": "クレジットの料金の仕組み",
    "credits.reason.failed": "完成できませんでした", "credits.reason.cancelled": "ご自身で停止しました", "credits.reason.lower_use": "見積もりより使用量が少なくなりました", "credits.reason.part_dropped": "動画の1本を使用できませんでした",
    "credits.reason.not_started": "開始されませんでした", "credits.reason.window_cancel": "開始前にキャンセル", "credits.reason.make_good": "VideoMKサポートより",
    "credits.line.edit_scenes": "録画に重ねる追加シーン（1つも作成できない場合はクレジットを返却）", "credits.line.edit_voices": "作り直した声", "credits.line.edit_length": "追加した長さ",
    "credits.line.edit_minimum": "編集の最低料金", "credits.unit.scene": "シーン", "credits.unit.second": "秒",
    "credits.stage.watching": "動画と写真の確認", "credits.stage.writing": "ストーリーの作成", "credits.stage.voices": "声と画像", "credits.stage.making": "仕上げ",
    "credits.kept.title": "すでに開始した作業",
    "credits.line.look_recording": "ご自身の録画", "credits.line.look_recording_boards": "ご自身の録画とスケッチのシーン",
    "credits.line.look_whiteboard": "スケッチスタイル", "credits.line.look_cartoon": "カートゥーンスタイル", "credits.line.look_real": "実写映像と写真",
    "credits.unit.credit": "クレジット", "credits.line.edit_cutout": "背景から人物を切り抜き（作成できない場合はクレジットを返却）", "credits.line.edit_dub": "別の言語の2つ目の声（作成できない場合はクレジットを返却）",
    "credits.line.documents": "ドキュメントの読み込み（無料ページ以降）", "credits.line.illustrations": "写真のない内容のために作成したイラスト（使用しなかった分はクレジットを返却）", "credits.reason.illustrations_unused": "不要だったイラスト",
    "credits.line.reuse_render": "同じ動画を新しい形または言語で作り直し", "credits.line.reuse_language": "新しい言語：翻訳と声", "credits.line.reuse_fixed": "動画1本あたり",
    "credits.unit.video": "動画", "credits.line.shorts_clip": "録画から切り出したショート動画", "credits.line.shorts_select": "ベストな場面の検出",
    "credits.line.voice_longform": "長尺向けナレーションの声（プレミアム音声）",
}
