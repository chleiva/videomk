package com.videomk.app.data

import android.content.Context
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities

/**
 * R249: tells the upload rule ([com.videomk.app.core.UploadGate]) when the connection changes (a network came or went, or it became metered or not), so an upload that waits for Wi-Fi or for a
 * connection goes on by itself. Registered once per process; the callback only wakes the gate, which asks the system what it is now.
 */
object NetworkMonitor {
    @Volatile private var started = false

    fun start(context: Context, onChange: () -> Unit) {
        if (started) return
        started = true
        val cm = context.applicationContext.getSystemService(Context.CONNECTIVITY_SERVICE) as? ConnectivityManager ?: return
        val callback = object : ConnectivityManager.NetworkCallback() {
            override fun onAvailable(network: Network) = onChange()
            override fun onLost(network: Network) = onChange()
            override fun onCapabilitiesChanged(network: Network, caps: NetworkCapabilities) = onChange()
        }
        runCatching { cm.registerDefaultNetworkCallback(callback) }
    }
}
