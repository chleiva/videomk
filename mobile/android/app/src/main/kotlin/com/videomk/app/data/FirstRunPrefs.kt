package com.videomk.app.data

import android.content.Context
import com.videomk.app.core.FirstRunStore

/** R196: the first video's id, whether its reveal was shown and whether its second video was started, in one small preference file (ids only; wiped with the rest on sign-out and account deletion). */
class FirstRunPrefs(context: Context) : FirstRunStore {
    private val prefs = context.applicationContext.getSharedPreferences(FILE, Context.MODE_PRIVATE)
    private fun read(key: String): Set<String> = runCatching { prefs.getStringSet(key, emptySet())?.toSet() }.getOrNull().orEmpty()
    private fun add(key: String, id: String) { runCatching { prefs.edit().putStringSet(key, (read(key) + id).toList().takeLast(MAX).toSet()).apply() } }
    override fun firstIds() = read("first")
    override fun revealed() = read("revealed")
    override fun secondStarted() = read("second")
    override fun addFirst(id: String) = add("first", id)
    override fun markRevealed(id: String) = add("revealed", id)
    override fun markSecondStarted(id: String) = add("second", id)

    companion object { const val FILE = "first_run"; private const val MAX = 20 }
}
