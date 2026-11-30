package com.videomk.app.data

import android.content.Context
import com.videomk.app.core.PendingTokens

/** Purchase tokens paid but not yet confirmed by the server, kept on the phone until an answer (R280). Private app storage; a token is never logged. */
class PendingTokensPrefs(context: Context) : PendingTokens {
    private val prefs = context.applicationContext.getSharedPreferences("vmk_pending_purchases", Context.MODE_PRIVATE)
    override fun all(): Set<String> = prefs.getStringSet("tokens", emptySet()).orEmpty().toSet()
    override fun add(token: String) { prefs.edit().putStringSet("tokens", all() + token).commit() }   // commit: it must be on disk before the call goes out
    override fun remove(token: String) { prefs.edit().putStringSet("tokens", all() - token).apply() }
}
