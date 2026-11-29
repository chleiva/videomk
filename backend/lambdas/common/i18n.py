"""Server-sent user-facing text in English and Spanish (docs/I18N.md).

  pick_locale(event)   -> 'en' | 'es'   from X-Locale (the apps), else Accept-Language (browsers), else English
  explicit_locale(ev)  -> 'en' | 'es' | None   only when X-Locale is present (None: the caller may fall back on its own guess, e.g. the prompt language)
  t(key, locale, **p)  -> the message; `{name}` placeholders and `{n, plural, one {# x} other {# xs}}` (one/other only, `#` is the number)

English is the default and the fallback: an unknown locale, a missing Spanish key or a request without locale gives exactly the English text that
existed before localization (tests/test_i18n.py proves it). Machine codes (`code`, `status`, ids) are never localized. Developer-facing protocol
errors ("'media' must be a non-empty list") stay English on purpose: the apps never show them.
"""
import re
from typing import Any, Dict, Optional

LOCALES = ("en", "es")
DEFAULT = "en"

EN: Dict[str, str] = {
    # ---- request problems every endpoint can answer
    "err.unauthorized": "Unauthorized",
    "err.forbidden": "Forbidden",
    "err.generic": "Something went wrong. Please try again.",
    "err.server_config": "Server configuration error",
    "err.not_found": "not found",
    "err.busy": "Busy, please try again.",
    # ---- create (sf_launcher, intake)
    "create.prompt_required": "'prompt' is required",
    "create.prompt_min": "'prompt' must be at least {min} characters",
    "create.prompt_max": "'prompt' must be at most {max} characters",
    "create.language_unavailable": "This language is not available yet",
    "create.format_unavailable": "This format is not available yet",
    "create.resolution_unavailable": "This resolution is not available yet",
    "create.photo_unfinished": "One of your photos didn't finish uploading. Please try again.",
    "create.photo_missing": "One of the photos you chose is no longer in your library.",
    "create.photo_prepare": "Could not prepare your photos. Please try again.",
    "create.test_limit": "Daily limit for this test account reached.",
    "create.credits_needed": "This video needs {needed, plural, one {# credit} other {# credits}} and you have {balance}.",
    "create.start_failed": "Failed to start workflow",
    # ---- retry / delete a video that did not finish
    "retry.not_found": "That video was not found.",
    "retry.not_failed": "This video is not waiting for a retry.",
    "retry.rejected": "This request can't be made, so it can't be retried.",
    "retry.limit": "This video has been retried {max, plural, one {# time} other {# times}}. Start a new one instead.",
    "retry.media_expired": "Your photos are no longer stored. Start again with your photos.",
    "retry.deck_used": "The presentation was used up. Start again from Create.",
    "retry.no_request": "We can't repeat this one. Start again from Create.",
    "retry.resume_not_resumable": "This video can't pick up where it stopped. Start it over instead.",
    "retry.resume_limit": "We already tried to finish this video several times. Start it over instead.",
    # ---- what a failed video tells the person (common/failure_kinds.py, R199): what happened, what to do, what to expect
    "fail.internal": "Sorry, we could not finish this video. This is on our side and we are looking into it.",
    "fail.cost_hard": "Sorry, we cannot process this video. We hit an internal error and we are investigating it so we can fix it.",
    "fail.repeated": "We tried again and the same problem came back, so trying again will not help. This is on our side and we are looking into it.",
    "fail.tried_enough": "We tried several times to finish this video and it did not work. This is on our side and we are looking into it.",
    "fail.continue": "This video stopped part of the way, probably for a temporary reason. Continue it and it picks up where it stopped.",
    "fail.try_again": "Something went wrong while making this video, and it may work if you try again.",
    "fail.media": "None of the clips or photos you chose could be used in this video. Choose other ones, or remove them, and send it again.",
    "fail.not_charged": "You were not charged.",
    # ---- long-video summarization (lv stack, R189): what a failed or partly done job tells the person
    "fail.lv_limit": "This video is longer than your plan allows. Choose a shorter video or change your plan, and send it again.",
    "fail.lv_unreadable": "We could not read this video file. Choose another file, or export it again, and send it again.",
    "fail.lv_expired": "The original of this video is no longer stored (originals are kept for 7 days). Upload it again.",
    "fail.lv_cost": "This video needs more processing than we can do for its price, so we stopped it. Try a shorter video or a part of it. Nothing more to do on your side.",
    "lv.degraded": "Part of this video had no usable speech, so its summary is based on the pictures there. Half of the credits for it were returned.",
    "lv.err.plan_limit": "This video is {minutes} minutes long and your plan allows {max} minutes per video.",
    "lv.err.too_big": "This video file is over 20 GB.",
    "lv.err.credits": "This needs {needed} credits and you have {balance}.",
    "lv.err.unreadable": "We could not read this video file.",
    "lv.err.not_ready": "Long-video summaries are not available yet.",
    "lv.err.paused": "Long-video summaries are briefly paused. Please try again in a little while.",
    "lv.err.bad_request": "The request is not valid.",
    "lv.err.not_found": "We could not find this summary.",
    "lv.err.free_not_available": "Free credits cannot be used for long-video summaries on this account or device. You can choose a plan to summarize long videos.",
    "lv.err.free_app_only": "Free credits are used in the VideoMK app. Here you can choose a plan to summarize long videos.",
    "lv.err.daily_limit": "You have started {limit} long summaries today, which is the daily limit. Please try again tomorrow.",
    "lv.err.not_running": "This summary has already finished, so there is nothing to cancel.",
    "lv.err.not_resumable": "This summary cannot be continued. Start it again from the beginning.",
    "lv.err.still_settling": "This summary is still being closed. Please try again in a minute.",
    "lv.err.bad_upload": "This upload is not valid. Please start the upload again.",
    "lv.cancelled": "This summary was cancelled. The credits for the parts that were not finished were returned.",
    "lv.cancelled_none": "This summary was cancelled. Nothing was charged for the parts that were not finished.",
    "fail.lv_blocked": "We can't make a summary of this video. If you had something else in mind, try a different request or video.",
    "fail.nothing_to_do": "You do not need to do anything.",
    "retry.not_deletable": "This video is still being made. Cancel it first, then remove it.",
    "retry.cancel_not_making": "This video is not being made, so there is nothing to cancel.",
    "retry.cancel_try_again": "The video moved to its next step. Try cancelling once more.",
    "retry.delete_unavailable": "We could not remove this video's shared link just now, so the video was not deleted. Try again in a minute.",
    "retry.delete_busy": "An edit of this video is still rendering. Try again in a few minutes.",
    # ---- uploads, wallet, account
    "uploads.too_many": "Too many photos uploaded today. Try again tomorrow.",
    "deck.err.deck_too_large": "This file is too large. Decks can be up to {max_mb} MB.",
    "deck.err.deck_too_many_slides": "This deck has too many slides. The limit is {max_slides}.",
    "deck.err.deck_unsupported": "We can only use PowerPoint (.pptx) and PDF files.",
    "deck.err.deck_corrupt": "We couldn't read this file. It may be damaged. Try saving it again as .pptx or PDF.",
    "deck.err.deck_encrypted": "This file is password protected or in the old .ppt format. Save it as .pptx or PDF without a password and try again.",
    "deck.err.deck_macro": "This file contains macros or embedded programs, which we don't accept. Save a copy without them.",
    "deck.err.deck_empty": "This deck has no slides we can use.",
    "deck.err.deck_unsafe": "We couldn't accept this file because it looks unsafe.",
    "deck.err.deck_convert_timeout": "This deck took too long to process. Try a smaller deck or fewer large images.",
    "deck.err.deck_convert_failed": "We couldn't turn this deck into pictures. Try exporting it as PDF.",
    "deck.unavailable": "Decks aren't available yet.",
    "deck.not_ready": "Your deck is still being prepared. Try again in a moment.",
    "deck.missing": "We couldn't find that deck. Please upload it again.",
    "deck.with_photos": "A video can be made from a deck or from photos, not both.",
    "deck.blocked": "We can't make a video from this deck.",
    "deck.unusable": "We couldn't make a video from this deck. Try a different one.",
    "uploads.too_many_decks": "Too many decks uploaded today. Try again tomorrow.",
    "wallet.read_failed": "Couldn't read your credits. Please try again.",
    "account.reauth": "Please sign in again to confirm.",
    "account.delete_first": "Delete the account first.",
    "account.already_deleted": "The account is already deleted.",
    "account.no_apple": "This account has no Sign in with Apple identity.",
    "feedback.text_length": "Please write between {min} and {max} characters.",
    "feedback.invalid": "That feedback could not be sent. Please check it and try again.",
    "feedback.rate_limited": "You have sent a lot of feedback just now. Please try again a little later.",
    "wm.required": "The VideoMK watermark is included on this plan and stays on for the whole video.",
    "wm.style.mark": "Mark only", "wm.style.lockup": "With name",
    "wm.presence.always": "Always visible", "wm.presence.always_note": "Stays in the corner for the whole video.",
    "wm.presence.moments": "Now and then", "wm.presence.moments_note": "Fades in for a few seconds near the start and about every 30 seconds.",
    "wm.forced_note": "The VideoMK watermark is included on this plan.",
    "wm.mode.none": "No watermark",
    "wm.mode.videomk": "VideoMK watermark",
    "wm.mode.custom": "Your logo",
    "wm.mode.moments": "Only at moments",
    # ---- plans (docs/PLANS.md): what a plan does not include, and the free plan's states
    "plan.length": "Videos on your plan can be up to {max} long. {plan_name} makes longer ones.",
    "plan.length.top": "Videos can be up to {max} long.",
    "plan.resolution": "{resolution} is part of the {plan_name} plan.",
    "plan.resolution.top": "{resolution} is not available.",
    "plan.photos": "Your plan uses up to {max} photos in a video. {plan_name} uses more.",
    "plan.photos.top": "A video can use up to {max} photos.",
    "plan.dictation": "Better dictation is part of {plan_name}. Your phone's own dictation keeps working.",
    "plan.dictation.top": "Better dictation is not available right now. Your phone's own dictation keeps working.",
    "dictation.quota": "You have used today's better dictation. {plan_name} gives more. Your phone's own dictation keeps working.",
    "dictation.quota.top": "You have used today's better dictation. It comes back tomorrow. Your phone's own dictation keeps working.",
    "dictation.paused": "Better dictation is paused for a while. Your phone's own dictation keeps working.",
    "dictation.too_long": "That recording is too long. The limit is {max} minutes.",
    "dictation.bad_audio": "We could not read that recording. Please try again.",
    "dictation.failed": "Better dictation did not work this time. Your phone's own dictation keeps working.",
    "plan.video_clips": "{plan_name} lets you use more video clips in one video.",
    "plan.video_clips.top": "That is the most video clips one video can use. The limit is {max}.",
    "plan.video_upload": "Video clips are not available on your plan.",
    "plan.video_upload.top": "Video clips are not available right now.",
    "vidup.quota": "You have added today's video clips. {plan_name} allows more. They come back tomorrow.",
    "vidup.quota.top": "You have added today's video clips. They come back tomorrow.",
    "vidup.paused": "Adding video clips is paused for a while. Photos still work.",
    "vidup.too_big": "This clip is still too large after trimming (the limit is {max} MB). Try a shorter or lower-resolution clip.",
    "vidup.bad_file": "We could not use that video. Try another one, or record it again.",
    "vidup.rejected": "We could not use this clip. Please choose a different one.",
    "vidup.not_found": "That clip was not found.",
    "vidup.not_ready": "That clip is not ready yet.",
    "vidup.unfinished": "That video has not finished uploading.",
    "vidup.failed": "We could not prepare that clip this time. Please try again.",
    "plan.watermark": "This watermark option is not part of your plan.",
    "plan.free.off": "Creating videos needs a plan. Watch what VideoMK makes in the gallery.",
    "plan.free.app_only": "Free videos are made in the VideoMK app. Here you can watch the gallery or choose a plan.",
    "plan.free.not_available": "Free videos are not available for this account. You can still watch, and choose a plan to create.",
    "plan.free.paused": "Free videos are done for today. They are back tomorrow, or choose a plan to make yours now.",
    "plan.free.monthly_cap": "You have made this month's free videos. Choose a plan to keep creating.",
    "plan.free.used": "You have used your free credits. Choose a plan to keep creating.",
    "plan.fv.tag.whiteboard": "Sketch", "plan.fv.tag.real": "Real footage",
    "plan.fv.budget_spent": "So many people are making their first video today that we are at the limit. Please try again tomorrow, your free video is waiting.",
    "plan.fv.second_note": "Make the same idea again as real footage or as a sketch.",
    "plan.fv.followup_bad": "Choose one of your videos to make again.",
    "plan.fv.followup_missing": "That video was not found.",
    "plan.fv.followup_not_ready": "That video is not finished yet.",
    "plan.fv.gate_failed": "We could not make this one good enough. Your free video is back, please try another idea.",
    "plan.purchases_unavailable": "Plans cannot be bought yet.",
    "plan.device_unverified": "We could not verify this device.",
    "wm.premium": "Your own logo as a watermark is part of the Pro plan.",
    "wm.premium_max": "Your own logo as a watermark is part of the Max plan.",   # where plans are on (docs/PLANS.md): own logo is Max only
    "wm.logo_missing": "Add your logo first, then choose it as the watermark.",
    "wm.logo_size": "That logo is too large. Please use a file under {mb} MB.",
    "wm.logo_type": "That file is not a PNG, JPEG or SVG image.",
    "wm.logo_svg": "That SVG cannot be used. Export it again as a plain image without scripts or linked files.",
    "wm.logo_px": "That image is too large. Please use one up to {px} pixels on each side.",
    "wm.logo_empty": "That logo looks empty. Please use an image with a visible logo.",
    "wm.invalid": "That watermark setting is not valid.",
    "wm.rate_limited": "You have changed your logo a lot just now. Please try again a little later.",
    # ---- library (My media)
    "library.name_length": "the name must be 1 to 40 characters",
    "library.too_many_collections": "too many collections",
    "library.query_empty": "'query' must be a non-empty text",
    "library.query_long": "'query' is too long (at most {max} characters)",
    "library.videos_full": "Your videos are full ({limit} videos). {plan_name} holds more. You can also delete some.",
    "library.videos_full.top": "Your videos are full ({limit} videos). Delete some to add more.",
    "library.videos_bytes_full": "Your videos take all their space ({limit_mb} MB). {plan_name} holds more. You can also delete some.",
    "library.videos_bytes_full.top": "Your videos take all their space ({limit_mb} MB). Delete some to add more.",
    "library.video.unsupported": "We could not add this video. Try another one.",
    "library.video.too_long": "This video is longer than {minutes} minutes. Try a shorter one.",
    "library.video.too_big": "This video is larger than {max_gb} GB. Try a smaller one.",
    "library.video.bad_type": "That kind of video cannot be added. Choose an MP4, MOV or WebM video.",
    "library.video.failed": "We could not add this video this time. Please try again.",
    "library.video.adds": "You have added many videos today. Please try again tomorrow.",
    "library.video.preparing": "That video is still being prepared. Try again in a moment.",
    "library.video.not_prepared": "That video has not been prepared yet.",
    "vidup.too_many_clips": "One video can use up to {max} videos. Remove some and send it again.",
    # ---- videos and the editor
    "video.not_found": "Video not found",
    "video.not_ready": "Video not ready",
    "video.get_failed": "Failed to get video",
    "video.sign_failed": "Failed to sign url",
    "video.list_failed": "Failed to query videos",
    # ---- the Making status: one short plain line for what is happening now (common/making.py; at most 8 words, no step names, no numbers)
    "making.line.clip_of": "Adding footage of {subject}",
    "making.line.clip": "Adding footage to this scene",
    "making.line.image_of": "Finding pictures of {subject}",
    "making.line.image": "Finding the right picture",
    "making.line.own": "Placing your photos",
    "making.line.slide": "Placing your slides",
    "making.line.words_of": "Narrating “{subject}”",
    "making.line.words": "Recording the narration",
    "making.line.assemble": "Putting the scenes together",
    "making.line.finish": "Adding the finishing touches",
    "edit.stale": "This video changed since you loaded it. Reload to continue.",
    "edit.already_rendered": "This revision is already rendered.",
    "edit.daily_limit": "Daily edit limit reached.",
    "edit.busy": "An edit is already rendering. Wait for it to finish.",
    "edit.render_failed": "Couldn't start the render. Please try again.",
    "edit.not_editable": "This video was made with the previous engine and can't be edited.",
    "edit.nothing": "Nothing to edit",
    # ---- safety stops (short, neutral, kind: never name the rule)
    "safety.blocked": "We can't make this video. If you had something else in mind, try describing a different idea.",
    "safety.paused": "Video creation is paused on your account for now. Please try again later.",
    "safety.hold": "Video creation is on hold while we take a look at your account. If you think this is a mistake, please contact support.",
    # ---- capabilities: labels and notes
    "cap.look.auto": "Auto",
    "cap.look.auto_note": "We choose: photos and footage, with cartoon scenes only where they suit the topic.",
    "cap.look.auto_note_real": "We choose the pictures that suit the topic.",
    "cap.look.cartoon": "Illustrated",
    "cap.look.cartoon_note": "Adds animated cartoon scenes. Good for children's topics and simple ideas.",
    "cap.look.real": "Real",
    "cap.look.real_note": "Only photos and footage, never cartoon scenes.",
    "cap.look.whiteboard": "Whiteboard", "cap.look.whiteboard_note": "The whole video is drawn and written by a marker on a whiteboard. Good for explaining how something works.",
    "cap.look.whiteboard_say": "as a whiteboard video",
    "cap.look.backgrounds_note": "Moving backgrounds behind text scenes are chosen for each video. Videos made from your photos keep a still background.",
    "cap.look.bg.purple": "Purple 3D gas", "cap.look.bg.purple_say": "with a purple 3D background",
    "cap.look.bg.warm": "Warm 3D embers", "cap.look.bg.warm_say": "with a warm 3D background",
    "cap.look.bg.green": "Green 3D aurora", "cap.look.bg.green_say": "with a green 3D background",
    "cap.look.bg.light": "Light 3D gas", "cap.look.bg.light_say": "with a light 3D background",
    "cap.look.bg.animated": "Any moving background", "cap.look.bg.animated_say": "with an animated background",
    "cap.look.bg.none": "Still background", "cap.look.bg.none_say": "no moving background",
    "cap.presenter.auto": "Auto", "cap.presenter.auto_note": "A presenter only where it fits: children's and fun explainers, tutorials.",
    "cap.presenter.none": "No presenter", "cap.presenter.none_note": "Never a character on screen.",
    "cap.presenter.say": "with a presenter",
    "cap.presenter.note": "A cartoon presenter opens the video, explains the key points and says goodbye. Not used for news or for videos of your own photos.",
    "cap.presenter.soon": "Presenter characters are coming soon.",
    # ---- a look the person asked for that was adapted (common/looks.py): one short friendly line, never a refusal. {base} is the look the video gets.
    # ---- the video look a person chooses (common/look_choice.py; docs/CREATE_API.md "Video look (chosen and enforced)")
    "cap.pick.auto": "Auto", "cap.pick.auto_note": "Picked for your topic",
    "cap.pick.real": "Real", "cap.pick.real_note": "Photos and footage",
    "cap.pick.whiteboard": "Whiteboard", "cap.pick.whiteboard_note": "Drawn by hand",
    "cap.pick.cartoon": "Cartoon", "cap.pick.cartoon_note": "Characters explain it",
    "cap.pick.extra.board": "Characters explain at a board", "cap.pick.extra.board_note": "A board beside them is drawn by hand as they speak.",
    "cap.cast.auto": "Auto", "cap.cast.auto_note": "We pick for you. Or choose up to 3.",
    "cap.cast.conversation_note": "They talk it through.",
    "cap.cast.languages_note": "Each character can speak its own language. Choose one per character; the video shows a translation line.",
    "cap.cast.lang_women_only": "{language} has only women's voices here, so a man's character speaks with a woman's voice.",
    "cap.cast.translation.auto": "Automatic", "cap.cast.translation.on": "Always show", "cap.cast.translation.off": "Hide",
    "cap.cast.topic.school": "Learning", "cap.cast.topic.technology": "Technology", "cap.cast.topic.health": "Health", "cap.cast.topic.food": "Food", "cap.cast.topic.kids": "For children",
    "cap.cast.topic.science": "Science and history", "cap.cast.topic.feelings": "Feelings and bedtime", "cap.cast.topic.gadgets": "How things work", "cap.cast.topic.travel": "Travel and languages",
    "cap.cast.topic.nature": "Nature",
    "look.choice.not_available": "The {look} look is coming soon here, so we chose the look for this video.",
    "look.choice.own_photos": "Made from your photos: the {look} look is not used with your own photos.",
    "look.choice.deck": "Made from your slides: the {look} look is not used with a presentation.",
    "look.choice.too_short": "One character presents. A conversation needs 20 s or more.",
    "polyglot.note.app_chose": "You asked for different languages without choosing them, so we chose: {pairs}.",
    "polyglot.note.reduced": "Each character speaks its own language ({pairs}). A video has at most 3 languages, so these were left out: {dropped}.",
    "polyglot.note.phrasebook": "Each character speaks one language. One character saying the same words in several languages is coming soon.",
    "polyglot.note.unavailable": "Not available yet, so left out: {dropped}.",
    "polyglot.note.women_voice": "{language} has only women's voices here, so {character} speaks it with a woman's voice.",
    "polyglot.note.needs_cartoon": "Characters that speak their own language need the cartoon look, so this video is made in one language.",
    "polyglot.note.needs_two": "One character cannot take turns with itself, so this video is made in one language. Choose two or three characters.",
    "polyglot.note.too_short": "Three languages need 30 s or more, so only two characters speak their own language.",
    "polyglot.note.say_languages": "Name a language for each character to hear them speak different languages.",
    "look.choice.lang_not_available": "Characters that speak their own language are coming soon here, so everyone speaks the video's language.",
    "look.choice.lang_needs_cartoon": "Characters speak their own language only in the cartoon look, so the video is made in one language.",
    "look.choice.lang_needs_two": "One character cannot take turns with itself, so the video is made in one language. Choose two or three characters.",
    "look.choice.lang_too_short": "Three languages need 30 s or more, so two characters speak their own language and the third speaks the video's.",
    "look.base.animated": "a narrated explainer with animated backgrounds",
    "look.base.plain": "a narrated explainer with photos and footage",
    "look.base.cartoon": "a narrated video with illustrated cartoon scenes",
    "look.base.whiteboard": "a hand-drawn whiteboard video",
    "look.note.characters_soon": "Made as {base}; talking characters are coming soon.",
    "look.note.characters_serious": "Made as {base}: presenter characters are not used for news and real events.",
    "look.note.characters_photos": "Made from your photos: presenter characters are not added to videos of your own photos.",
    "look.note.characters_whiteboard": "Made as {base}: presenter characters do not appear in whiteboard videos.",
    "look.note.cartoon_soon": "Made as {base}; cartoon scenes are coming soon.",
    "look.note.cartoon_serious": "Made as {base}: cartoon scenes are not used for news and real events.",
    "look.note.cartoon_photos": "Made from your photos: cartoon scenes are not added to videos of your own photos.",
    "look.note.whiteboard_soon": "Made as {base}; the whiteboard look is coming soon.",
    "look.note.whiteboard_serious": "Made as {base}: the whiteboard look is not used for news and real events.",
    "look.note.whiteboard_photos": "Made from your photos: the whiteboard look is not used for videos of your own photos.",
    # ---- "not supported" when the model's own sentence cannot be shown (it spoke as "I"): the product speaks
    "intake.unsupported": "VideoMK can't make this one as described.",
    "intake.unsupported_suggestion": "Try describing it as a narrated explainer video.",
    "cap.aspect.16:9": "Landscape",
    "cap.aspect.9:16": "Vertical",
    "cap.aspect.1:1": "Square",
    "cap.aspect.4:5": "Portrait",
    "cap.platform.other": "Just a video",
    "cap.platform_note": "{shape} {aspect} · 1080p · about {dur}",
    "cap.resolution.2160p.note": "4K (2160p) costs {n}x the credits. Best for YouTube and large screens.",
    "cap.note_4k": "{platform} publishes at 1080p or lower; 4K would cost {n}x the credits for no visible gain.",
}

ES: Dict[str, str] = {
    "err.unauthorized": "Tu sesión no es válida. Inicia sesión de nuevo.",
    "err.forbidden": "No tienes acceso a esto.",
    "err.generic": "Algo salió mal. Inténtalo de nuevo.",
    "err.server_config": "Error del servidor. Inténtalo más tarde.",
    "err.not_found": "No encontrado",
    "err.busy": "Estamos ocupados. Inténtalo de nuevo.",
    "create.prompt_required": "Escribe una descripción para tu video.",
    "create.prompt_min": "La descripción debe tener al menos {min} caracteres.",
    "create.prompt_max": "La descripción debe tener como máximo {max} caracteres.",
    "create.language_unavailable": "Este idioma aún no está disponible.",
    "create.format_unavailable": "Este formato aún no está disponible.",
    "create.resolution_unavailable": "Esta resolución aún no está disponible.",
    "create.photo_unfinished": "Una de tus fotos no terminó de subirse. Inténtalo de nuevo.",
    "create.photo_missing": "Una de las fotos que elegiste ya no está en tu biblioteca.",
    "create.photo_prepare": "No pudimos preparar tus fotos. Inténtalo de nuevo.",
    "create.test_limit": "Se alcanzó el límite diario de esta cuenta de prueba.",
    "create.credits_needed": "Este video necesita {needed, plural, one {# crédito} other {# créditos}} y tienes {balance}.",
    "create.start_failed": "No pudimos iniciar tu video.",
    # ---- reintentar / quitar un video que no terminó
    "retry.not_found": "No encontramos ese video.",
    "retry.not_failed": "Este video no está esperando un reintento.",
    "retry.rejected": "Este pedido no se puede hacer, así que no se puede reintentar.",
    "retry.limit": "Este video ya se reintentó {max, plural, one {# vez} other {# veces}}. Crea uno nuevo.",
    "retry.media_expired": "Ya no guardamos tus fotos. Empieza de nuevo con tus fotos.",
    "retry.deck_used": "La presentación ya se usó. Empieza de nuevo desde Crear.",
    "retry.no_request": "No podemos repetir este. Empieza de nuevo desde Crear.",
    "retry.resume_not_resumable": "Este video no puede continuar donde se quedó. Empiézalo de nuevo.",
    "retry.resume_limit": "Ya intentamos terminar este video varias veces. Empiézalo de nuevo.",
    "fail.internal": "Lo sentimos, no pudimos terminar este video. El problema es nuestro y lo estamos revisando.",
    "fail.cost_hard": "Lo sentimos, no podemos procesar este video. Tuvimos un error interno y lo estamos investigando para corregirlo.",
    "fail.repeated": "Lo intentamos otra vez y volvió el mismo problema, así que reintentar no ayudará. El problema es nuestro y lo estamos revisando.",
    "fail.tried_enough": "Intentamos terminar este video varias veces y no funcionó. El problema es nuestro y lo estamos revisando.",
    "fail.continue": "Este video se detuvo a medias, probablemente por un motivo temporal. Continúalo y sigue donde se quedó.",
    "fail.try_again": "Algo salió mal al crear este video y puede funcionar si lo intentas de nuevo.",
    "fail.media": "No se pudo usar ninguno de los clips o fotos que elegiste en este video. Elige otros, o quítalos, y envíalo de nuevo.",
    "fail.not_charged": "No se te cobró.",
    # ---- resúmenes de video largo (stack lv, R189)
    "fail.lv_limit": "Este video es más largo de lo que permite tu plan. Elige un video más corto o cambia de plan, y envíalo de nuevo.",
    "fail.lv_unreadable": "No pudimos leer este archivo de video. Elige otro archivo, o expórtalo de nuevo, y envíalo otra vez.",
    "fail.lv_expired": "El original de este video ya no está guardado (los originales se guardan 7 días). Súbelo de nuevo.",
    "fail.lv_cost": "Este video necesita más procesamiento del que podemos hacer por su precio, así que lo detuvimos. Prueba con un video más corto o una parte. No tienes que hacer nada más.",
    "lv.degraded": "Una parte de este video no tenía voz utilizable, así que su resumen se basa en las imágenes de ese tramo. Te devolvimos la mitad de los créditos de ese video.",
    "lv.err.plan_limit": "Este video dura {minutes} minutos y tu plan permite {max} minutos por video.",
    "lv.err.too_big": "Este archivo de video pesa más de 20 GB.",
    "lv.err.credits": "Esto necesita {needed} créditos y tienes {balance}.",
    "lv.err.unreadable": "No pudimos leer este archivo de video.",
    "lv.err.not_ready": "Los resúmenes de video largo todavía no están disponibles.",
    "lv.err.paused": "Los resúmenes de video largo están en pausa un momento. Inténtalo de nuevo en un rato.",
    "lv.err.bad_request": "La solicitud no es válida.",
    "lv.err.not_found": "No encontramos este resumen.",
    "lv.err.free_not_available": "Los créditos gratis no se pueden usar para resúmenes de video largo en esta cuenta o este dispositivo. Puedes elegir un plan para resumir videos largos.",
    "lv.err.free_app_only": "Los créditos gratis se usan en la app de VideoMK. Aquí puedes elegir un plan para resumir videos largos.",
    "lv.err.daily_limit": "Hoy ya empezaste {limit} resúmenes largos, que es el límite diario. Inténtalo de nuevo mañana.",
    "lv.err.not_running": "Este resumen ya terminó, así que no hay nada que cancelar.",
    "lv.err.not_resumable": "Este resumen no se puede continuar. Empiézalo de nuevo desde el principio.",
    "lv.err.still_settling": "Este resumen todavía se está cerrando. Inténtalo de nuevo en un minuto.",
    "lv.err.bad_upload": "Esta subida no es válida. Empieza la subida de nuevo.",
    "lv.cancelled": "Este resumen se canceló. Te devolvimos los créditos de las partes que no se terminaron.",
    "lv.cancelled_none": "Este resumen se canceló. No se cobró nada por las partes que no se terminaron.",
    "fail.lv_blocked": "No podemos hacer un resumen de este video. Si tenías otra idea en mente, prueba con otra solicitud u otro video.",
    "fail.nothing_to_do": "No tienes que hacer nada.",
    "retry.not_deletable": "Este video todavía se está creando. Cancélalo primero y luego quítalo.",
    "retry.cancel_not_making": "Este video no se está creando, así que no hay nada que cancelar.",
    "retry.cancel_try_again": "El video pasó a su siguiente paso. Intenta cancelarlo otra vez.",
    "retry.delete_unavailable": "No pudimos quitar ahora el enlace compartido de este video, así que no se borró. Inténtalo de nuevo en un minuto.",
    "retry.delete_busy": "Todavía se está generando una edición de este video. Inténtalo de nuevo en unos minutos.",
    "uploads.too_many": "Subiste demasiadas fotos hoy. Inténtalo de nuevo mañana.",
    "deck.err.deck_too_large": "Este archivo es demasiado grande. Las presentaciones pueden pesar hasta {max_mb} MB.",
    "deck.err.deck_too_many_slides": "Esta presentación tiene demasiadas diapositivas. El límite es {max_slides}.",
    "deck.err.deck_unsupported": "Solo podemos usar archivos de PowerPoint (.pptx) y PDF.",
    "deck.err.deck_corrupt": "No pudimos leer este archivo. Puede estar dañado. Prueba a guardarlo de nuevo como .pptx o PDF.",
    "deck.err.deck_encrypted": "Este archivo tiene contraseña o está en el formato antiguo .ppt. Guárdalo como .pptx o PDF sin contraseña e inténtalo de nuevo.",
    "deck.err.deck_macro": "Este archivo contiene macros o programas incrustados, que no aceptamos. Guarda una copia sin ellos.",
    "deck.err.deck_empty": "Esta presentación no tiene diapositivas que podamos usar.",
    "deck.err.deck_unsafe": "No pudimos aceptar este archivo porque parece poco seguro.",
    "deck.err.deck_convert_timeout": "Esta presentación tardó demasiado en procesarse. Prueba con una más pequeña o con menos imágenes grandes.",
    "deck.err.deck_convert_failed": "No pudimos convertir esta presentación en imágenes. Prueba a exportarla como PDF.",
    "deck.unavailable": "Las presentaciones aún no están disponibles.",
    "deck.not_ready": "Tu presentación aún se está preparando. Inténtalo de nuevo en un momento.",
    "deck.missing": "No encontramos esa presentación. Súbela de nuevo.",
    "deck.with_photos": "Un video se puede hacer con una presentación o con fotos, no con ambas.",
    "deck.blocked": "No podemos hacer un video con esta presentación.",
    "deck.unusable": "No pudimos hacer un video con esta presentación. Prueba con otra.",
    "uploads.too_many_decks": "Subiste demasiadas presentaciones hoy. Inténtalo de nuevo mañana.",
    "wallet.read_failed": "No pudimos cargar tus créditos. Inténtalo de nuevo.",
    "account.reauth": "Inicia sesión de nuevo para confirmar.",
    "account.delete_first": "Primero elimina la cuenta.",
    "account.already_deleted": "La cuenta ya está eliminada.",
    "account.no_apple": "Esta cuenta no usa Iniciar sesión con Apple.",
    "feedback.text_length": "Escribe entre {min} y {max} caracteres.",
    "feedback.invalid": "No pudimos enviar tu mensaje. Revísalo e inténtalo de nuevo.",
    "feedback.rate_limited": "Has enviado muchos mensajes hace poco. Inténtalo de nuevo un poco más tarde.",
    "wm.required": "La marca de agua de VideoMK va incluida en este plan y se mantiene durante todo el video.",
    "wm.style.mark": "Solo el icono", "wm.style.lockup": "Con el nombre",
    "wm.presence.always": "Siempre visible", "wm.presence.always_note": "Se queda en la esquina durante todo el video.",
    "wm.presence.moments": "De vez en cuando", "wm.presence.moments_note": "Aparece unos segundos cerca del inicio y más o menos cada 30 segundos.",
    "wm.forced_note": "La marca de agua de VideoMK va incluida en este plan.",
    "wm.mode.none": "Sin marca de agua",
    "wm.mode.videomk": "Marca de agua de VideoMK",
    "wm.mode.custom": "Tu logo",
    "wm.mode.moments": "Solo por momentos",
    # ---- planes
    "plan.length": "Con tu plan los videos duran hasta {max}. {plan_name} permite videos más largos.",
    "plan.length.top": "Los videos duran hasta {max}.",
    "plan.resolution": "{resolution} es parte del plan {plan_name}.",
    "plan.resolution.top": "{resolution} no está disponible.",
    "plan.photos": "Tu plan usa hasta {max} fotos en un video. {plan_name} usa más.",
    "plan.photos.top": "Un video puede usar hasta {max} fotos.",
    "plan.dictation": "El dictado mejorado es parte de {plan_name}. El dictado de tu teléfono sigue funcionando.",
    "plan.dictation.top": "El dictado mejorado no está disponible ahora. El dictado de tu teléfono sigue funcionando.",
    "dictation.quota": "Ya usaste el dictado mejorado de hoy. {plan_name} da más. El dictado de tu teléfono sigue funcionando.",
    "dictation.quota.top": "Ya usaste el dictado mejorado de hoy. Vuelve mañana. El dictado de tu teléfono sigue funcionando.",
    "dictation.paused": "El dictado mejorado está en pausa por un rato. El dictado de tu teléfono sigue funcionando.",
    "dictation.too_long": "Esa grabación es demasiado larga. El límite es de {max} minutos.",
    "dictation.bad_audio": "No pudimos leer esa grabación. Inténtalo de nuevo.",
    "dictation.failed": "El dictado mejorado no funcionó esta vez. El dictado de tu teléfono sigue funcionando.",
    "plan.video_clips": "{plan_name} te deja usar más clips de video en un video.",
    "plan.video_clips.top": "Es el máximo de clips de video para un video. El límite es {max}.",
    "plan.video_upload": "Los clips de video no están disponibles en tu plan.",
    "plan.video_upload.top": "Los clips de video no están disponibles ahora.",
    "vidup.quota": "Ya agregaste los clips de video de hoy. {plan_name} permite más. Vuelven mañana.",
    "vidup.quota.top": "Ya agregaste los clips de video de hoy. Vuelven mañana.",
    "vidup.paused": "Agregar clips de video está en pausa por un rato. Las fotos siguen funcionando.",
    "vidup.too_big": "Este clip sigue siendo demasiado grande después de recortarlo (el límite es de {max} MB). Prueba con uno más corto o de menor resolución.",
    "vidup.bad_file": "No pudimos usar ese video. Prueba con otro, o grábalo de nuevo.",
    "vidup.rejected": "No pudimos usar este clip. Elige uno distinto.",
    "vidup.not_found": "No encontramos ese clip.",
    "vidup.not_ready": "Ese clip todavía no está listo.",
    "vidup.unfinished": "Ese video no terminó de subirse.",
    "vidup.failed": "No pudimos preparar ese clip esta vez. Inténtalo de nuevo.",
    "plan.watermark": "Esta opción de marca de agua no es parte de tu plan.",
    "plan.free.off": "Para crear videos necesitas un plan. Mira en la galería lo que hace VideoMK.",
    "plan.free.app_only": "Los videos gratis se crean en la app de VideoMK. Aquí puedes ver la galería o elegir un plan.",
    "plan.free.not_available": "Los videos gratis no están disponibles para esta cuenta. Puedes seguir viendo videos y elegir un plan para crear.",
    "plan.free.paused": "Los videos gratis de hoy se terminaron. Vuelven mañana, o elige un plan para crear el tuyo ahora.",
    "plan.free.monthly_cap": "Ya creaste los videos gratis de este mes. Elige un plan para seguir creando.",
    "plan.free.used": "Ya usaste tus créditos gratis. Elige un plan para seguir creando.",
    "plan.fv.tag.whiteboard": "Boceto", "plan.fv.tag.real": "Imágenes reales",
    "plan.fv.budget_spent": "Hoy hay tantas personas haciendo su primer video que llegamos al límite. Inténtalo de nuevo mañana, tu video gratis te espera.",
    "plan.fv.second_note": "Haz la misma idea otra vez con imágenes reales o como un boceto.",
    "plan.fv.followup_bad": "Elige uno de tus videos para hacerlo otra vez.",
    "plan.fv.followup_missing": "No encontramos ese video.",
    "plan.fv.followup_not_ready": "Ese video todavía no está terminado.",
    "plan.fv.gate_failed": "No logramos hacer este video con la calidad que queremos. Tu video gratis volvió, prueba con otra idea.",
    "plan.purchases_unavailable": "Todavía no se pueden comprar planes.",
    "plan.device_unverified": "No pudimos verificar este dispositivo.",
    "wm.premium": "Usar tu propio logo como marca de agua forma parte del plan Pro.",
    "wm.premium_max": "Usar tu propio logo como marca de agua forma parte del plan Max.",
    "wm.logo_missing": "Primero añade tu logo y luego elígelo como marca de agua.",
    "wm.logo_size": "Ese logo es demasiado grande. Usa un archivo de menos de {mb} MB.",
    "wm.logo_type": "Ese archivo no es una imagen PNG, JPEG o SVG.",
    "wm.logo_svg": "Ese SVG no se puede usar. Expórtalo de nuevo como imagen simple, sin scripts ni archivos enlazados.",
    "wm.logo_px": "Esa imagen es demasiado grande. Usa una de hasta {px} píxeles por lado.",
    "wm.logo_empty": "Ese logo parece vacío. Usa una imagen con el logo visible.",
    "wm.invalid": "Esa opción de marca de agua no es válida.",
    "wm.rate_limited": "Has cambiado tu logo muchas veces hace poco. Inténtalo de nuevo un poco más tarde.",
    "library.name_length": "El nombre debe tener entre 1 y 40 caracteres.",
    "library.too_many_collections": "Tienes demasiadas colecciones.",
    "library.query_empty": "Escribe algo para buscar.",
    "library.query_long": "La búsqueda es demasiado larga (máximo {max} caracteres).",
    "library.videos_full": "Tus videos están llenos ({limit} videos). {plan_name} guarda más. También puedes borrar algunos.",
    "library.videos_full.top": "Tus videos están llenos ({limit} videos). Borra algunos para agregar más.",
    "library.videos_bytes_full": "Tus videos ocupan todo su espacio ({limit_mb} MB). {plan_name} guarda más. También puedes borrar algunos.",
    "library.videos_bytes_full.top": "Tus videos ocupan todo su espacio ({limit_mb} MB). Borra algunos para agregar más.",
    "library.video.unsupported": "No pudimos agregar este video. Prueba con otro.",
    "library.video.too_long": "Este video dura más de {minutes} minutos. Prueba con uno más corto.",
    "library.video.too_big": "Este video pesa más de {max_gb} GB. Prueba con uno más pequeño.",
    "library.video.bad_type": "Ese tipo de video no se puede agregar. Elige un video MP4, MOV o WebM.",
    "library.video.failed": "No pudimos agregar este video esta vez. Inténtalo de nuevo.",
    "library.video.adds": "Hoy agregaste muchos videos. Inténtalo de nuevo mañana.",
    "library.video.preparing": "Ese video todavía se está preparando. Inténtalo de nuevo en un momento.",
    "library.video.not_prepared": "Ese video todavía no está preparado.",
    "vidup.too_many_clips": "Un video puede usar hasta {max} videos. Quita algunos y envíalo de nuevo.",
    "video.not_found": "No encontramos este video.",
    "video.not_ready": "El video aún no está listo.",
    "video.get_failed": "No pudimos cargar el video. Inténtalo de nuevo.",
    "video.sign_failed": "No pudimos cargar el video. Inténtalo de nuevo.",
    "video.list_failed": "No pudimos cargar tus videos. Inténtalo de nuevo.",
    # ---- el estado "Creando": una línea corta y clara de lo que pasa ahora
    "making.line.clip_of": "Añadiendo video de {subject}",
    "making.line.clip": "Añadiendo video a esta escena",
    "making.line.image_of": "Buscando imágenes de {subject}",
    "making.line.image": "Buscando la imagen adecuada",
    "making.line.own": "Colocando tus fotos",
    "making.line.slide": "Colocando tus diapositivas",
    "making.line.words_of": "Narrando «{subject}»",
    "making.line.words": "Grabando la narración",
    "making.line.assemble": "Uniendo las escenas",
    "making.line.finish": "Dando los últimos toques",
    "edit.stale": "Este video cambió desde que lo abriste. Recarga para continuar.",
    "edit.already_rendered": "Esta versión ya está lista.",
    "edit.daily_limit": "Alcanzaste el límite diario de ediciones.",
    "edit.busy": "Ya se está procesando una edición. Espera a que termine.",
    "edit.render_failed": "No pudimos iniciar el procesamiento. Inténtalo de nuevo.",
    "edit.not_editable": "Este video se creó con una versión anterior y no se puede editar.",
    "edit.nothing": "No hay nada que editar.",
    "safety.blocked": "No podemos crear este video. Si tenías otra idea en mente, prueba a describir una distinta.",
    "safety.paused": "La creación de videos está en pausa en tu cuenta por ahora. Inténtalo de nuevo más tarde.",
    "safety.hold": "La creación de videos está detenida mientras revisamos tu cuenta. Si crees que es un error, escribe a soporte.",
    "cap.look.auto": "Automático",
    "cap.look.auto_note": "Elegimos nosotros: fotos y vídeo, con escenas de dibujos solo cuando encajan con el tema.",
    "cap.look.auto_note_real": "Elegimos las imágenes que encajan con el tema.",
    "cap.look.cartoon": "Ilustradas",
    "cap.look.cartoon_note": "Añade escenas de dibujos animados. Va bien para temas infantiles e ideas sencillas.",
    "cap.look.real": "Reales",
    "cap.look.real_note": "Solo fotos y vídeo, nunca escenas de dibujos.",
    "cap.look.whiteboard": "Pizarra", "cap.look.whiteboard_note": "Todo el vídeo se dibuja y se escribe con rotulador en una pizarra blanca. Bueno para explicar cómo funciona algo.",
    "cap.look.whiteboard_say": "estilo pizarra",
    "cap.look.backgrounds_note": "Los fondos en movimiento detrás de las escenas de texto se eligen para cada video. Los videos hechos con tus fotos mantienen un fondo fijo.",
    "cap.look.bg.purple": "Gas 3D morado", "cap.look.bg.purple_say": "con un fondo 3D morado",
    "cap.look.bg.warm": "Brasas 3D cálidas", "cap.look.bg.warm_say": "con un fondo 3D cálido",
    "cap.look.bg.green": "Aurora 3D verde", "cap.look.bg.green_say": "con un fondo 3D verde",
    "cap.look.bg.light": "Gas 3D claro", "cap.look.bg.light_say": "con un fondo 3D claro",
    "cap.look.bg.animated": "Cualquier fondo en movimiento", "cap.look.bg.animated_say": "con un fondo animado",
    "cap.look.bg.none": "Fondo fijo", "cap.look.bg.none_say": "con fondo fijo",
    "cap.presenter.auto": "Automático", "cap.presenter.auto_note": "Un presentador solo cuando encaja: videos infantiles y divertidos, tutoriales.",
    "cap.presenter.none": "Sin presentador", "cap.presenter.none_note": "Nunca un personaje en pantalla.",
    "cap.presenter.say": "con un presentador",
    "cap.presenter.note": "Un presentador de dibujos abre el video, explica los puntos clave y se despide. No se usa en noticias ni en videos de tus propias fotos.",
    "cap.presenter.soon": "Los personajes presentadores llegarán pronto.",
    "cap.pick.auto": "Auto", "cap.pick.auto_note": "Elegido según tu tema",
    "cap.pick.real": "Real", "cap.pick.real_note": "Fotos y video",
    "cap.pick.whiteboard": "Pizarra", "cap.pick.whiteboard_note": "Dibujado a mano",
    "cap.pick.cartoon": "Animado", "cap.pick.cartoon_note": "Personajes lo explican",
    "cap.pick.extra.board": "Los personajes explican en una pizarra", "cap.pick.extra.board_note": "A su lado, una pizarra se dibuja a mano mientras hablan.",
    "cap.cast.auto": "Auto", "cap.cast.auto_note": "Elegimos por ti. O elige hasta 3.",
    "cap.cast.conversation_note": "Lo conversan.",
    "cap.cast.languages_note": "Cada personaje puede hablar su propio idioma. Elige uno por personaje; el video muestra una línea de traducción.",
    "cap.cast.lang_women_only": "{language} solo tiene voces de mujer aquí, así que un personaje masculino habla con voz de mujer.",
    "cap.cast.translation.auto": "Automática", "cap.cast.translation.on": "Mostrar siempre", "cap.cast.translation.off": "Ocultar",
    "cap.cast.topic.school": "Aprender", "cap.cast.topic.technology": "Tecnología", "cap.cast.topic.health": "Salud", "cap.cast.topic.food": "Cocina", "cap.cast.topic.kids": "Para niños",
    "cap.cast.topic.science": "Ciencia e historia", "cap.cast.topic.feelings": "Emociones y hora de dormir", "cap.cast.topic.gadgets": "Cómo funcionan las cosas", "cap.cast.topic.travel": "Viajes e idiomas",
    "cap.cast.topic.nature": "Naturaleza",
    "look.choice.not_available": "El estilo {look} llegará pronto aquí, así que elegimos el estilo de este video.",
    "look.choice.own_photos": "Lo hacemos con tus fotos: el estilo {look} no se usa con tus propias fotos.",
    "look.choice.deck": "Lo hacemos con tus diapositivas: el estilo {look} no se usa con una presentación.",
    "look.choice.too_short": "Presenta un solo personaje. Una conversación necesita 20 s o más.",
    "polyglot.note.app_chose": "Pediste idiomas distintos sin elegirlos, así que elegimos: {pairs}.",
    "polyglot.note.reduced": "Cada personaje habla su propio idioma ({pairs}). Un video tiene como máximo 3 idiomas, así que quedaron fuera: {dropped}.",
    "polyglot.note.phrasebook": "Cada personaje habla un idioma. Un personaje que dice lo mismo en varios idiomas llegará pronto.",
    "polyglot.note.unavailable": "Todavía no disponible, así que quedó fuera: {dropped}.",
    "polyglot.note.women_voice": "{language} solo tiene voces de mujer aquí, así que {character} lo habla con voz de mujer.",
    "polyglot.note.needs_cartoon": "Los personajes que hablan su propio idioma necesitan el estilo de dibujos animados, así que este video se hace en un solo idioma.",
    "polyglot.note.needs_two": "Un personaje no puede turnarse consigo mismo, así que este video se hace en un solo idioma. Elige dos o tres personajes.",
    "polyglot.note.too_short": "Tres idiomas necesitan 30 s o más, así que solo dos personajes hablan su propio idioma.",
    "polyglot.note.say_languages": "Indica un idioma para cada personaje para oírlos hablar idiomas distintos.",
    "look.choice.lang_not_available": "Los personajes que hablan su propio idioma llegarán pronto, así que todos hablan el idioma del video.",
    "look.choice.lang_needs_cartoon": "Los personajes hablan su propio idioma solo en el estilo de dibujos animados, así que el video se hace en un solo idioma.",
    "look.choice.lang_needs_two": "Un personaje no puede turnarse consigo mismo, así que el video se hace en un solo idioma. Elige dos o tres personajes.",
    "look.choice.lang_too_short": "Tres idiomas necesitan 30 s o más, así que dos personajes hablan su propio idioma y el tercero habla el del video.",
    "look.base.animated": "un video explicativo narrado con fondos animados",
    "look.base.plain": "un video explicativo narrado con fotos y video",
    "look.base.cartoon": "un video narrado con escenas de dibujos animados",
    "look.base.whiteboard": "un video dibujado a mano en pizarra",
    "look.note.characters_soon": "Lo hacemos como {base}; los personajes que hablan llegarán pronto.",
    "look.note.characters_serious": "Lo hacemos como {base}: los personajes presentadores no se usan en noticias ni hechos reales.",
    "look.note.characters_photos": "Lo hacemos con tus fotos: los personajes presentadores no se añaden a los videos de tus propias fotos.",
    "look.note.characters_whiteboard": "Lo hacemos como {base}: los personajes presentadores no aparecen en los videos de pizarra.",
    "look.note.cartoon_soon": "Lo hacemos como {base}; las escenas de dibujos animados llegarán pronto.",
    "look.note.cartoon_serious": "Lo hacemos como {base}: las escenas de dibujos no se usan en noticias ni hechos reales.",
    "look.note.cartoon_photos": "Lo hacemos con tus fotos: las escenas de dibujos no se añaden a los videos de tus propias fotos.",
    "look.note.whiteboard_soon": "Lo hacemos como {base}; el estilo pizarra llegará pronto.",
    "look.note.whiteboard_serious": "Lo hacemos como {base}: el estilo pizarra no se usa en noticias ni hechos reales.",
    "look.note.whiteboard_photos": "Lo hacemos con tus fotos: el estilo pizarra no se usa en los videos de tus propias fotos.",
    "intake.unsupported": "VideoMK no puede crear este video tal como está descrito.",
    "intake.unsupported_suggestion": "Prueba a describirlo como un video explicativo narrado.",
    "cap.aspect.16:9": "Horizontal",
    "cap.aspect.9:16": "Vertical",
    "cap.aspect.1:1": "Cuadrado",
    "cap.aspect.4:5": "Retrato",
    "cap.platform.other": "Solo un video",
    "cap.platform_note": "{shape} {aspect} · 1080p · unos {dur}",
    "cap.resolution.2160p.note": "4K (2160p) cuesta {n} veces los créditos. Ideal para YouTube y pantallas grandes.",
    "cap.note_4k": "{platform} publica en 1080p o menos; el 4K costaría {n} veces los créditos sin una mejora visible.",
}

CATALOG: Dict[str, Dict[str, str]] = {"en": EN, "es": ES}

_PLURAL = re.compile(r"\{(\w+),\s*plural,\s*one\s*\{([^{}]*)\}\s*other\s*\{([^{}]*)\}\s*\}")
_PARAM = re.compile(r"\{(\w+)\}")


def normalize(tag: Any) -> Optional[str]:
    """'es', 'es-MX', 'es_419', 'ES' -> 'es'; 'en-GB' -> 'en'; anything else (including empty) -> None."""
    s = str(tag or "").strip().lower().replace("_", "-")
    primary = s.split("-", 1)[0]
    return primary if primary in LOCALES else None


def _headers(event: Any) -> Dict[str, str]:
    return {str(k).lower(): str(v) for k, v in (((event or {}).get("headers")) or {}).items() if v is not None}


def explicit_locale(event: Any) -> Optional[str]:
    """The app's own choice: the X-Locale header (a device locale mapped to en/es). Present but unknown (say 'fr') means English. Absent: None."""
    raw = _headers(event).get("x-locale", "").strip()
    if not raw:
        return None
    return normalize(raw.split(",")[0]) or DEFAULT


def _accept_language(raw: str) -> Optional[str]:
    """The best supported language of an Accept-Language header by q-value (ties keep the written order)."""
    best, best_q = None, -1.0
    for part in raw.split(",")[:20]:
        tag, _, params = part.strip().partition(";")
        loc = normalize(tag)
        if loc is None or tag.strip() == "*":
            continue
        q = 1.0
        m = re.search(r"q\s*=\s*([0-9.]+)", params)
        if m:
            try:
                q = float(m.group(1))
            except ValueError:
                q = 0.0
        if q > 0 and q > best_q:
            best, best_q = loc, q
    return best


def pick_locale(event: Any) -> str:
    """X-Locale wins; else the best supported Accept-Language; else English. Never raises."""
    try:
        loc = explicit_locale(event)
        if loc:
            return loc
        return _accept_language(_headers(event).get("accept-language", "")) or DEFAULT
    except Exception:   # noqa: BLE001 - a header problem must never break a request
        return DEFAULT


def _plural(text: str, params: Dict[str, Any]) -> str:
    def sub(m: "re.Match[str]") -> str:
        n = params.get(m.group(1), 0)
        body = m.group(2) if n == 1 else m.group(3)
        return body.replace("#", str(n))
    return _PLURAL.sub(sub, text)


def t(key: str, locale: Optional[str] = None, **params: Any) -> str:
    """The message for `key` in `locale` (English when the locale or the key is unknown; the key itself when even English lacks it)."""
    loc = normalize(locale) or DEFAULT
    text = CATALOG[loc].get(key) or EN.get(key) or key
    text = _plural(text, params)
    return _PARAM.sub(lambda m: str(params[m.group(1)]) if m.group(1) in params else m.group(0), text)


class Localized(Exception):
    """An error carrying a catalog key: `str(e)` is the English text (as before), `e.message(locale)` the localized one."""

    def __init__(self, key: str, **params: Any):
        self.key, self.params = key, params
        super().__init__(t(key, "en", **params))

    def message(self, locale: Optional[str] = None) -> str:
        return t(self.key, locale, **self.params)


def error_text(exc: BaseException, locale: Optional[str] = None) -> str:
    """The message of an exception in the person's language when it carries a catalog key (`Localized`, or an error whose `.localized` is one), else its own text."""
    loc = exc if isinstance(exc, Localized) else getattr(exc, "localized", None)
    return loc.message(locale) if isinstance(loc, Localized) else str(exc)


def vary_headers() -> Dict[str, str]:
    """For responses that differ by locale (capabilities): caches must key on the locale."""
    return {"Vary": "X-Locale, Accept-Language"}
