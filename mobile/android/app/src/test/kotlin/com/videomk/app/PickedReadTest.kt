package com.videomk.app

import com.videomk.app.core.PickedCache
import com.videomk.app.core.PickedRead
import com.videomk.app.core.PickedSource
import java.io.ByteArrayInputStream
import java.io.File
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Regression, Android attach (Dec 2026): a photo chosen in the system photo picker came back to Create with NOTHING attached once ACCESS_MEDIA_LOCATION was granted, because the
 * app asked the media provider for the "original" of a PICKER uri ("Require Original is not supported for Picker URI") and the read threw. Picker uris are never asked for the original,
 * and any failed read of the original falls back to the uri as it was handed over.
 */
class PickedReadTest {
    @Test fun `picker uris are recognised and never asked for the original`() {
        assertTrue(PickedRead.isPickerUri("media", "picker"))                       // content://media/picker/0/com.android.providers.media.photopicker/media/1000001097
        assertTrue(PickedRead.isPickerUri("media", "picker_get_content"))
        assertTrue(PickedRead.isPickerUri("com.android.providers.media.photopicker", "media"))
        assertTrue(PickedRead.isPickerUri("com.google.android.providers.media.module.photopicker", null))
        assertFalse(PickedRead.isPickerUri("media", "external"))                    // a gallery uri: the original may be asked for
        assertFalse(PickedRead.isPickerUri("com.android.externalstorage.documents", "document"))
        assertFalse(PickedRead.isPickerUri(null, null))
    }

    @Test fun `a read of the original that throws falls back to the picked uri`() {
        val stream = PickedRead.open(listOf({ throw UnsupportedOperationException("Require Original is not supported for Picker URI") }, { ByteArrayInputStream(byteArrayOf(1, 2, 3)) }))
        assertNotNull(stream)
        assertEquals(3, stream!!.readBytes().size)
    }

    @Test fun `a read of the original that gives nothing falls back, and nothing at all is null`() {
        assertNotNull(PickedRead.open(listOf({ null }, { ByteArrayInputStream(byteArrayOf(9)) })))
        assertEquals(null, PickedRead.open(listOf({ null }, { throw SecurityException("no") })))
    }

    @Test fun `the first readable attempt wins and later ones are not opened`() {
        var second = false
        val s = PickedRead.open(listOf({ ByteArrayInputStream(byteArrayOf(1)) }, { second = true; ByteArrayInputStream(byteArrayOf(2)) }))
        assertEquals(1, s!!.readBytes().single().toInt())
        assertFalse(second)
    }

    @Test fun `a picked photo whose original cannot be read still lands in the private copy`() {
        val root = File.createTempFile("picked", "dir").also { it.delete(); it.mkdirs() }
        try {
            val cache = PickedCache(root)
            val source = PickedSource<String> { PickedRead.open(listOf({ throw UnsupportedOperationException("Require Original is not supported for Picker URI $it") }, { ByteArrayInputStream(ByteArray(2048) { 7 }) })) }
            val copied = (1..12).map { cache.copy("picker/$it", source) }   // 10+ photos in one pick
            assertTrue("every picked photo is copied", copied.all { it != null && it.length() == 2048L })
        } finally { root.deleteRecursively() }
    }
}
