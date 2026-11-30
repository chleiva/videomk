package com.videomk.app.data

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.os.BatteryManager
import android.os.Build
import android.os.PowerManager
import com.videomk.app.core.DeviceState
import com.videomk.app.core.RawPace
import com.videomk.app.core.UploadPacing

/**
 * R284: what the phone says about its heat and battery, kept in memory and updated when the system tells us (thermal status listener, battery and battery saver broadcasts), so asking "how hard may
 * I work?" before each upload costs nothing (no binder call). The rules are [UploadPacing].
 */
class DevicePace(context: Context) {
    private val app = context.applicationContext
    @Volatile private var thermal = 0
    @Volatile private var percent = 100
    @Volatile private var charging = false
    @Volatile private var powerSave = false

    private val receiver = object : BroadcastReceiver() {
        override fun onReceive(c: Context, i: Intent) {
            when (i.action) {
                Intent.ACTION_BATTERY_CHANGED -> readBattery(i)
                PowerManager.ACTION_POWER_SAVE_MODE_CHANGED -> powerSave = runCatching { (app.getSystemService(Context.POWER_SERVICE) as PowerManager).isPowerSaveMode }.getOrDefault(false)
            }
        }
    }

    init {
        runCatching {
            val sticky = app.registerReceiver(receiver, IntentFilter().apply { addAction(Intent.ACTION_BATTERY_CHANGED); addAction(PowerManager.ACTION_POWER_SAVE_MODE_CHANGED) })
            sticky?.let { readBattery(it) }
            powerSave = (app.getSystemService(Context.POWER_SERVICE) as PowerManager).isPowerSaveMode
        }
        if (Build.VERSION.SDK_INT >= 29) runCatching {
            val pm = app.getSystemService(Context.POWER_SERVICE) as PowerManager
            thermal = pm.currentThermalStatus
            pm.addThermalStatusListener(Runnable::run) { status -> thermal = status; onChange?.invoke() }
        }
    }

    /** Called when the heat level changes (the queue carries on by itself when it cools). */
    @Volatile var onChange: (() -> Unit)? = null

    private fun readBattery(i: Intent) {
        val level = i.getIntExtra(BatteryManager.EXTRA_LEVEL, -1); val scale = i.getIntExtra(BatteryManager.EXTRA_SCALE, 100)
        if (level >= 0 && scale > 0) percent = level * 100 / scale
        val status = i.getIntExtra(BatteryManager.EXTRA_STATUS, -1)
        charging = status == BatteryManager.BATTERY_STATUS_CHARGING || status == BatteryManager.BATTERY_STATUS_FULL
        onChange?.invoke()
    }

    fun state(metered: Boolean) = DeviceState(thermal, percent, charging, powerSave, metered)
    fun pace(max: Int, metered: Boolean): RawPace = UploadPacing.pace(max, state(metered))
}
