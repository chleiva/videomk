package com.videomk.app.data

import android.content.Context

/** R228: the one-time hint above the attach button ("Attach a long video"): shown once, never again after "Got it" or after a video was attached. A per-phone convenience: it comes back empty and shows once more at worst. */
class LongVideoPrefs(context: Context) {
    private val prefs = context.getSharedPreferences("long_video", Context.MODE_PRIVATE)
    var hintSeen: Boolean
        get() = runCatching { prefs.getBoolean(HINT_SEEN, false) }.getOrDefault(false)
        set(v) { runCatching { prefs.edit().putBoolean(HINT_SEEN, v).apply() } }

    private companion object { const val HINT_SEEN = "hint_seen" }
}
