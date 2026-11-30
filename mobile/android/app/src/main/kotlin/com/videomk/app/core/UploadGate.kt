package com.videomk.app.core

import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.update
import java.util.concurrent.ConcurrentHashMap

/*
 * R249 (spec 3.6): the network rule of every upload on the phone, as one small object the photo queue, the video clips, the saved Create requests and My media's raw videos all ask.
 *   * No connection: "Waiting for connection"; it resumes by itself when one is back. Never a failure.
 *   * Mobile data (metered): an upload waits for Wi-Fi when MORE THAN 100 MB are still to send in total ("Waiting for Wi-Fi"), unless the person tapped "Use mobile data" (this session, for what is
 *     queued) or chose "Always upload" in Settings. Less than that just goes. No dialog, no sheet, no toast, ever.
 */

/** What the phone's connection is right now. */
data class UploadNet(val online: Boolean, val metered: Boolean)

/** The Settings row "Uploads on mobile data". */
enum class MobilePolicy { WaitForWifi, Always }

object UploadRules {
    /** "More than 100 MB still to send in total" (spec 3.6). */
    const val BIG_BYTES: Long = 100L * 1024 * 1024

    enum class Hold { None, Offline, Wifi }

    /** Why an upload must wait right now, or [Hold.None]. [bytesLeft] is everything still to send (photos, clips, saved requests together). [mobileOk]: "Use mobile data" was tapped. */
    fun hold(net: UploadNet, bytesLeft: Long, policy: MobilePolicy, mobileOk: Boolean): Hold = when {
        !net.online -> Hold.Offline
        net.metered && policy == MobilePolicy.WaitForWifi && !mobileOk && bytesLeft > BIG_BYTES -> Hold.Wifi
        else -> Hold.None
    }
}

/**
 * The shared rule object. Every sender [report]s how many bytes it still has to send (under its own key), asks [hold] before it starts a part, and waits in [awaitOpen]. A change of connection,
 * of policy or of the bytes left wakes the waiting ones through [version]. [useMobileData] applies to what is queued now: it is forgotten as soon as nothing is left to send.
 */
class UploadGate(private val net: () -> UploadNet, private val policy: () -> MobilePolicy = { MobilePolicy.WaitForWifi }) {
    private val left = ConcurrentHashMap<String, Long>()
    @Volatile var mobileOk: Boolean = false
        private set
    private val tick = MutableStateFlow(0)
    /** Bumps on every change that can lift or start a hold (the connection, the policy, the bytes left, "Use mobile data"). */
    val version: StateFlow<Int> get() = tick

    fun bump() { tick.update { it + 1 } }

    /** [key] has [bytes] still to send (0 or less: nothing). */
    fun report(key: String, bytes: Long) {
        val before = left[key]
        if (bytes <= 0) left.remove(key) else left[key] = bytes
        if (left.isEmpty()) mobileOk = false
        if (before != (if (bytes <= 0) null else bytes)) bump()
    }

    fun totalLeft(): Long = left.values.sum()

    fun current(): UploadNet = net()

    fun hold(): UploadRules.Hold = UploadRules.hold(net(), totalLeft(), policy(), mobileOk)

    /** "Use mobile data": send what is queued now. */
    fun useMobileData() { mobileOk = true; bump() }

    /** Returns when nothing holds; while something does, [onHold] says what (again whenever it changes). */
    suspend fun awaitOpen(onHold: (UploadRules.Hold) -> Unit = {}) {
        while (true) {
            val v = tick.value
            val h = hold()
            if (h == UploadRules.Hold.None) return
            onHold(h)
            tick.first { it != v }
        }
    }
}
