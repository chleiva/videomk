package com.videomk.app.core

import com.videomk.app.R
import kotlin.math.ceil
import kotlin.math.roundToLong

/** What the sheet before a big add says (R216): the size, the time on this connection when it is known, and a line about mobile data. */
data class RawAdvice(val needsConfirm: Boolean, val totalBytes: Long, val sizeText: String, val estimateText: String?, val mobileLine: String?) {
    /** The one line under the title: "6.4 GB · About 25 min on this connection" (just the size when the speed is not known). */
    val summaryLine: String get() = listOfNotNull(sizeText, estimateText).joinToString(" · ")
}

/** Where the measured upload speed is kept between runs (bytes per second). */
interface SpeedStore {
    fun load(): Double?
    fun save(bytesPerSecond: Double)
}

class MemorySpeedStore(private var v: Double? = null) : SpeedStore {
    override fun load() = v
    override fun save(bytesPerSecond: Double) { v = bytesPerSecond }
}

/**
 * Pure rules of the big-add sheet; nothing here touches the phone. The time estimate comes ONLY from what this phone measured on its own uploads (a moving average): without a
 * measurement the sheet says the size and no time, never an invented number.
 */
object RawUploadAdvice {
    private const val ALPHA = 0.3

    /** Decimal units, as storage counts: "850 MB", "6.4 GB", "10 GB". */
    fun sizeText(bytes: Long, roundUp: Boolean = false): String {
        val b = bytes.coerceAtLeast(0)
        if (b < 1_000_000_000L) return "${if (b == 0L) 0L else maxOf(1L, (b / 1_000_000.0).roundToLong())} MB"
        val gb = b / 1e9
        val one = (if (roundUp) ceil(gb * 10 - 1e-9) else (gb * 10).roundToLong().toDouble()) / 10.0   // a file over the limit is never shown as the limit itself ("10 GB, the most is 10 GB")
        return if (one == one.toLong().toDouble()) "${one.toLong()} GB" else String.format(Txt.provider.locale, "%.1f GB", one)
    }

    /** "About 25 min on this connection", "About 2 h 10 min on this connection", "Under a minute on this connection". Null when the speed is unknown. */
    fun estimateText(totalBytes: Long, bytesPerSecond: Double?): String? {
        val bps = bytesPerSecond?.takeIf { it > 0 && it.isFinite() } ?: return null
        val seconds = totalBytes / bps
        if (seconds < 60) return Txt.s(R.string.mvid_estimate_under_minute)
        val minutes = ceil(seconds / 60.0).toLong()
        val h = minutes / 60; val m = minutes % 60
        return when {
            h == 0L -> Txt.s(R.string.mvid_estimate_min, m.toInt())
            m == 0L -> Txt.s(R.string.mvid_estimate_h, h.toInt())
            else -> Txt.s(R.string.mvid_estimate_h_min, h.toInt(), m.toInt())
        }
    }

    fun advise(totalBytes: Long, metered: Boolean, bytesPerSecond: Double?): RawAdvice {
        val size = sizeText(totalBytes)
        return RawAdvice(
            needsConfirm = totalBytes >= RawVideoRules.CONFIRM_BYTES, totalBytes = totalBytes, sizeText = size,
            estimateText = estimateText(totalBytes, bytesPerSecond),
            mobileLine = if (metered) Txt.s(R.string.mvid_offer_mobile, size) else null,
        )
    }

    /** The new moving average after a transfer of [bytes] that took [millis]; unchanged when the transfer is too small to say anything. */
    fun learn(old: Double?, bytes: Long, millis: Long): Double? {
        if (bytes < RawVideoRules.SPEED_MIN_BYTES || millis <= 0) return old
        val sample = bytes * 1000.0 / millis
        return if (old == null || old <= 0) sample else ALPHA * sample + (1 - ALPHA) * old
    }
}

/** The picks, split at the true maximum. */
data class RawPickSplit(val tooBig: List<RawItem>, val ok: List<RawItem>) {
    companion object {
        fun of(items: List<RawItem>, maxBytes: Long) = items.partition { it.size > maxBytes }.let { RawPickSplit(it.first, it.second) }
    }
}
