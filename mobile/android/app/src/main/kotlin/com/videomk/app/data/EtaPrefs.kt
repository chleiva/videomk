package com.videomk.app.data

import android.content.Context
import com.videomk.app.core.EtaStore

/** R253 (C4): the server's time estimates of the videos being made, kept in the app's own preferences (at most 30), so a restart still says "About 12 min left" from the same number. */
class EtaPrefs(context: Context) : EtaStore {
    private val prefs = context.applicationContext.getSharedPreferences("video_eta", Context.MODE_PRIVATE)

    override fun put(videoId: String, seconds: Double, sinceMillis: Long) {
        runCatching {
            val all = all().toMutableMap(); all[videoId] = seconds to sinceMillis
            val keep = all.entries.sortedByDescending { it.value.second }.take(30)
            prefs.edit().clear().apply { keep.forEach { putString(it.key, "${it.value.first}|${it.value.second}") } }.apply()
        }
    }

    override fun all(): Map<String, Pair<Double, Long>> = runCatching {
        prefs.all.mapNotNull { (k, v) -> (v as? String)?.split('|')?.let { p -> p.getOrNull(0)?.toDoubleOrNull()?.let { a -> p.getOrNull(1)?.toLongOrNull()?.let { b -> k to (a to b) } } } }.toMap()
    }.getOrDefault(emptyMap())
}
