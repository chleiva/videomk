package com.videomk.app.data

import android.content.Context
import com.videomk.app.core.AiConsentLocal

/** The agreement of a person on a server that has no consent route yet: the version agreed to, per account (nothing secret). Wiped with the account (see LocalDataWiper). */
class AiConsentPrefs(context: Context) : AiConsentLocal {
    private val prefs = context.applicationContext.getSharedPreferences("vmk_ai_consent", Context.MODE_PRIVATE)
    override fun agreed(user: String?, version: Int): Boolean = user != null && runCatching { prefs.getInt(user, 0) >= version }.getOrDefault(false)
    override fun record(user: String?, version: Int) { if (user != null) runCatching { prefs.edit().putInt(user, version).apply() } }
    override fun forget(user: String?) { if (user != null) runCatching { prefs.edit().remove(user).apply() } }
}
