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
    return {"en": dict(EN), "es": dict(ES)}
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
EN.update({"credits.line.illustrations": "Illustrations made for ideas that have no photograph"})
ES.update({"credits.line.illustrations": "Ilustraciones hechas para ideas que no tienen fotografía"})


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
