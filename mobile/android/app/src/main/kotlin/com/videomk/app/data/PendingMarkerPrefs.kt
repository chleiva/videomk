package com.videomk.app.data

import android.content.Context
import com.videomk.app.core.PendingMarker
import com.videomk.app.core.PendingMarkerStore

/** The pending purchase marker (R545), one file per signed-in account, in private app storage. No token, no account id: only the plan and a time. */
class PendingMarkerPrefs(context: Context, userId: String) : PendingMarkerStore {
    private val prefs = context.applicationContext.getSharedPreferences("vmk_pending_marker_" + userId.filter { it.isLetterOrDigit() || it == '-' || it == '_' }.take(64), Context.MODE_PRIVATE)
    override fun load(): PendingMarker? = if (!prefs.contains("startedAt")) null else PendingMarker(prefs.getString("plan", null), prefs.getLong("startedAt", 0L), prefs.getBoolean("storeWaiting", false))
    override fun save(marker: PendingMarker) { prefs.edit().putString("plan", marker.planId).putLong("startedAt", marker.startedAt).putBoolean("storeWaiting", marker.storeWaiting).commit() }
    override fun clear() { prefs.edit().clear().commit() }
}
