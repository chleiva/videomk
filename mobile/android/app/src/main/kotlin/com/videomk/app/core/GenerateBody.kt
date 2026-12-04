package com.videomk.app.core

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

/**
 * The body of `POST /videos/generate`, built from what the person chose (pure, so every look's request is unit-tested: LookAwareOptionsTest). It sends what the options hold:
 * which options APPLY to the chosen look is decided before, by [OptionsRules.forRequest] (a hidden choice never reaches this function).
 */
object GenerateBody {
    fun build(prompt: String, clientRequestId: String, options: CreateOptions, media: List<String>, mediaMeta: JsonObject?, libraryMedia: List<String>, brief: JsonObject?, deck: String?, dictationIds: List<String>, clipIds: List<String>, libraryChoices: Map<String, LibraryChoice>, priceToken: String? = null): JsonObject {
        val ownAttached = media.isNotEmpty() || libraryMedia.isNotEmpty() || clipIds.isNotEmpty()
        val body = buildJsonObject {
            // a presentation needs no description: an empty one is simply not sent (the server then uses its short default)
            // a background wish is asked for in words: the server's own phrase goes at the end of the description (docs/CREATE_API.md "Looks")
            val text = Brief.normalized(listOfNotNull(prompt, options.backgroundWish?.takeIf { deck == null && !ownAttached }).joinToString(" ")).take(Brief.MAX_LENGTH)
            if ((deck == null && options.documents.isEmpty()) || text.isNotEmpty()) put("prompt", text)
            deck?.let { put("deck", it) }
            if (options.documents.isNotEmpty()) put("documents", DocRef.list(options.documents))   // R408: the typed field of the attached text; the price token below binds to it
            put("client_request_id", clientRequestId)
            // a presentation made at its suggested length sends no length: the server charges exactly the suggestion it showed
            if (options.autoLength && deck == null) put("target_minutes", "auto")   // R283: the server resolves Auto with the function the quote used; the price token below binds the number the person saw
            else if (deck == null || !options.useSuggestedLength) put("target_minutes", options.minutes)
            if (media.isNotEmpty()) put("media", JsonArray(media.map { JsonPrimitive(it) }))
            if (libraryMedia.isNotEmpty()) {
                put("library_media", LibraryMediaRequests.json(libraryMedia, libraryChoices))
                put("prepare_after_create", true)   // R192: the server prepares a My media video AFTER it has accepted this request (an older server ignores the field and answers 409 for one it has not prepared)
            }
            if (media.isNotEmpty() && mediaMeta != null) put("media_meta", mediaMeta)
            options.look?.let { put("theme", it.wire) }
            if (options.coldOpen) put("cold_open", true)   // R333: sent only when on, never false
            if (!options.captions) put("captions", false)   // on is the server default: only the choice to turn them off is sent
            // creation options: absent means today's behaviour, so only choices away from the defaults are sent
            if (options.platform != "other") put("platform", options.platform)
            if (options.aspect != "16:9") put("aspect", options.aspect)
            if (options.resolution != "1080p") put("resolution", options.resolution)
            if (options.language != "auto") put("language", options.language)
            if (options.style != "auto" && options.lookChoice.isAuto) put("style", options.style)   // a chosen look replaces the older style wish
            options.lookChoice.putInto(this)   // look, cast, extras (docs/CREATE_API.md "Video look"): nothing at all for Auto, so an older server sees no new key
            options.backdrop.putInto(this)   // R485: the Background picture (`backdrop`); nothing for Automatic
            CreateExtras.putInto(this, options)   // 4 Dec 2026: brand false, voice, pace, music_mood/track, script_mode, web_address (send-ready: only what the person chose)
            V2Rules.putInto(this, options.v2)   // R363: ingredients, sketch_style, music off, typed edit (cut-out, layout, dub): only what the person chose, already filtered by OptionsRules.forRequest
            options.watermarkMode?.let { mode -> put("watermark", buildJsonObject { put("mode", mode); if (mode == "videomk") options.watermarkPresence?.let { put("presence", it) } }) }
            // R194: the person's choice "Only use my media", sent explicitly (true or false) whenever the toggle was shown; nothing when nothing of their own is attached
            if (ownAttached) options.ownMediaOnly?.let { put("own_media_only", it) }
            brief?.let { put("brief", it) }
            // R249: the price the person was shown; Create charges at most this (a changed request that costs more answers 409 price_changed). Only a real token is sent.
            priceToken?.takeIf { it.isNotBlank() && it.length <= 600 }?.let { put("price_token", it) }
            // every better dictation that produced text for this brief: the server adds its cost to the video (docs/SPEECH_TO_TEXT_2026-11-28.md section 10)
            // the person's own ready video clips (docs/VIDEO_UPLOAD_2026-11-28.md): ids only, ready ones only, never more than the plan's clips per video (the server checks)
            if (clipIds.isNotEmpty()) put("video_assets", ClipRequests.assetsJson(clipIds))
            if (dictationIds.isNotEmpty()) put("dictation_ids", JsonArray(dictationIds.take(DictationIds.MAXIMUM).map { JsonPrimitive(it) }))
        }
        // templates: the settings the person did not change are left to the server (sending one is a 400 `template_untouched_value`); the template object is added. No template: the very same body.
        return TemplateRules.shape(body, options.template)
    }
}
