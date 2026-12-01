package com.videomk.app.data

import android.content.Context
import com.videomk.app.core.PhotoMetaPolicy

/**
 * Photo and video time and place (R351, docs/R351_CODE_NOTES.md): ONE consent, OFF until the person says yes (the first-upload sheet or the Settings switch). The server holds the record
 * ([com.videomk.app.core.ConsentsController]); this reads the phone's mirror of it ([ConsentsPrefs.photoMetaMirror], written only after the server answered) so the upload code stays synchronous.
 * The old keys `photo_use_dates` and `photo_use_locations` (default on) are NEVER read again: a default-on switch was not consent. Unset is off.
 */
class PhotoSettings(context: Context) {
    private val prefs = context.applicationContext.getSharedPreferences("videomk_settings", Context.MODE_PRIVATE)
    private val consents = ConsentsPrefs(context)

    val useDates: Boolean get() = consents.photoMetaMirror
    val useLocations: Boolean get() = consents.photoMetaMirror

    /** R352: the person was already asked (our explanation, then the system's) for the permission that lets the app read the place of a picked photo or video. Asked once. */
    var locationAsked: Boolean
        get() = runCatching { prefs.getBoolean("media_location_asked", false) }.getOrDefault(false)
        set(v) { runCatching { prefs.edit().putBoolean("media_location_asked", v).apply() } }

    /** The first-visit privacy note of My media was read. */
    var mediaPrivacySeen: Boolean
        get() = runCatching { prefs.getBoolean(MEDIA_PRIVACY, false) }.getOrDefault(false)
        set(v) { runCatching { prefs.edit().putBoolean(MEDIA_PRIVACY, v).apply() } }

    /** The one-time "Tap Select, choose photos, then Make a video" tip of My media was seen. */
    var mediaSelectHintSeen: Boolean
        get() = runCatching { prefs.getBoolean(MEDIA_SELECT_HINT, false) }.getOrDefault(false)
        set(v) { runCatching { prefs.edit().putBoolean(MEDIA_SELECT_HINT, v).apply() } }

    /** R249 (spec 3.6, the Settings row "Uploads on mobile data"): false = wait for Wi-Fi for big files (the default), true = always upload. */
    var uploadsAlways: Boolean
        get() = runCatching { prefs.getBoolean(UPLOADS_ALWAYS, false) }.getOrDefault(false)
        set(v) { runCatching { prefs.edit().putBoolean(UPLOADS_ALWAYS, v).apply() } }

    val policy: PhotoMetaPolicy get() = PhotoMetaPolicy(useDates, useLocations)

    /** The one line "Videos keep their first 5 seconds." shows in the Add menu until a video was added once. */
    var mediaVideoHintSeen: Boolean
        get() = runCatching { prefs.getBoolean(MEDIA_VIDEO_HINT, false) }.getOrDefault(false)
        set(v) { runCatching { prefs.edit().putBoolean(MEDIA_VIDEO_HINT, v).apply() } }

    private companion object { const val MEDIA_VIDEO_HINT = "media_video_hint_seen"; const val MEDIA_PRIVACY = "media_privacy_seen"; const val MEDIA_SELECT_HINT = "media_select_hint_seen"; const val UPLOADS_ALWAYS = "uploads_mobile_always" }
}

/** What Create remembers per person (platform, format, resolution, length, look, subtitles, language), in plain preferences. Prompt and photos never. */
class CreatePrefsStore(context: Context) {
    private val prefs = context.applicationContext.getSharedPreferences("videomk_create", Context.MODE_PRIVATE)
    fun load(person: String?): com.videomk.app.core.CreatePrefs? = runCatching { com.videomk.app.core.CreatePrefs.fromJson(prefs.getString(key(person), null)) }.getOrNull()
    fun save(person: String?, p: com.videomk.app.core.CreatePrefs) { runCatching { prefs.edit().putString(key(person), p.toJson()).apply() } }
    private fun key(person: String?) = "create_${person ?: "me"}"
}

/** R209: the last good capabilities answer, one copy per account and language, so Create shows its options at once on a slow or failing network (core/CapsLoader.kt). */
class CapsPrefsStore(context: Context) : com.videomk.app.core.CapsStore {
    private val prefs = context.applicationContext.getSharedPreferences("videomk_caps", Context.MODE_PRIVATE)
    override fun read(key: String): String? = runCatching { prefs.getString(key, null) }.getOrNull()
    override fun write(key: String, json: String) { runCatching { prefs.edit().putString(key, json).apply() } }
}
