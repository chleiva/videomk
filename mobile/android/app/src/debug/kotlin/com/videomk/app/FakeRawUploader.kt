package com.videomk.app

import com.videomk.app.core.ApiError
import com.videomk.app.core.RawSource
import com.videomk.app.core.RawUploadRefused
import com.videomk.app.core.RawUploader
import kotlinx.coroutines.delay

/** Debug only (R253): a part "uploads" in small steps with real progress and the ETag the code expects; nothing is read from the phone and nothing is sent. [mode] is read for every part. */
class FakeRawUploader(private val mode: () -> String) : RawUploader {
    override suspend fun post(url: String, fields: Map<String, String>, contentType: String, source: RawSource, progress: (Long) -> Unit) { step(source.length, progress) }

    override suspend fun putPart(url: String, source: RawSource, offset: Long, length: Long, progress: (Long) -> Unit): String {
        step(length, progress)
        return "fake-etag-" + url.substringAfterLast('/')
    }

    /** A 4 GB video is 63 parts: "slow" is a little over half a second a part (about 40 s in all), "fast" is a blink. */
    private suspend fun step(length: Long, progress: (Long) -> Unit) {
        val m = mode()
        if (m == "offline") throw ApiError.Network
        if (m == "fail") throw java.io.IOException("fake: the bytes did not get there")   // not a refused link (that asks for a fresh one): the upload simply fails
        val total = if (m == "fast") 30L else 600L
        val n = 6
        for (i in 1..n) { delay(total / n); progress(length * i / n) }
    }
}
