package com.videomk.app.data

import android.content.Context
import com.videomk.app.core.ConsentsLocal

/** What the phone remembers for the R351 consents (nothing secret): see [ConsentsLocal]. Wiped with the app's preferences on sign-out and account deletion. */
class ConsentsPrefs(context: Context) : ConsentsLocal {
    private val prefs = context.applicationContext.getSharedPreferences("vmk_consents", Context.MODE_PRIVATE)
    override fun asked(user: String?): Boolean = user != null && runCatching { prefs.getBoolean("asked|$user", false) }.getOrDefault(false)
    override fun markAsked(user: String?) { if (user != null) runCatching { prefs.edit().putBoolean("asked|$user", true).apply() } }
    override var termsPending: Boolean
        get() = runCatching { prefs.getBoolean("terms_pending", false) }.getOrDefault(false)
        set(v) { runCatching { prefs.edit().putBoolean("terms_pending", v).apply() } }
    override var photoMetaMirror: Boolean
        get() = runCatching { prefs.getBoolean("photo_meta_mirror_v1", false) }.getOrDefault(false)
        set(v) { runCatching { prefs.edit().putBoolean("photo_meta_mirror_v1", v).apply() } }
}
