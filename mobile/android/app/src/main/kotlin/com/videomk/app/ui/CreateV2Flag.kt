package com.videomk.app.ui

import android.content.Context
import com.videomk.app.BuildConfig
import com.videomk.app.core.CreateSettingsFlag

/**
 * R362 / R363: the Android side of the flag `create_settings_v2` (rules in core/CreateSettingsV2.kt). Release builds: OFF. Debug builds: ON. The hidden developer setting (seven taps on the
 * version row of Settings) flips it and keeps the choice on this phone; it takes effect the next time Create opens. A failure to read it means "no choice made".
 */
object CreateV2Flag {
    private fun prefs(c: Context) = c.getSharedPreferences(CreateSettingsFlag.PREFS, Context.MODE_PRIVATE)

    fun override(c: Context): Boolean? = runCatching { prefs(c).takeIf { it.contains(CreateSettingsFlag.KEY) }?.getBoolean(CreateSettingsFlag.KEY, false) }.getOrNull()
    fun enabled(c: Context): Boolean = CreateSettingsFlag.enabled(BuildConfig.DEBUG, override(c), BuildConfig.CREATE_V2_DEFAULT)
    fun set(c: Context, on: Boolean) { runCatching { prefs(c).edit().putBoolean(CreateSettingsFlag.KEY, on).apply() } }

    fun coachSeen(c: Context): Boolean = runCatching { prefs(c).getBoolean("v2_coach_seen", false) }.getOrDefault(false)
    fun markCoachSeen(c: Context) { runCatching { prefs(c).edit().putBoolean("v2_coach_seen", true).apply() } }
}
