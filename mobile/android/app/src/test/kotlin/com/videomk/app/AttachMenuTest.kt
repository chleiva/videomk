package com.videomk.app

import com.videomk.app.core.*
import com.videomk.app.ui.MediaViewModel
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.UnconfinedTestDispatcher
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.test.setMain
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Assert.assertNull
import org.junit.Before
import org.junit.Test

/** Tracker R191: the attach menu on Create is two items; the library behind "From VideoMK" lists photos AND videos, All first, and a video attaches by its media id. */
private fun lib(id: String, video: Boolean) = MediaPhoto(id, null, "2026-11-29T10:00:00Z", null, 1, 1, 1, null, kind = if (video) MediaKind.Video else MediaKind.Photo, duration = if (video) 42.0 else null, original = video)

private class MixedLibrary : MediaApi {
    val kinds = mutableListOf<MediaKind>()
    private val all = listOf(lib("p1", false), lib("v1", true), lib("p2", false), lib("v2", true))
    override suspend fun summary() = MediaSummary("pro", 100, 1, 2, false, emptyList(), emptyList(), emptyList(), counts = MediaCounts(2, 2, 4), videos = VideoLibrary(true, false, 10, 2, 100, 1, true))
    override suspend fun items(limit: Int, cursor: String?, filter: MediaFilter): MediaPage {
        kinds += filter.kind
        val list = when (filter.kind) { MediaKind.All -> all; MediaKind.Photo -> all.filter { !it.isVideo }; MediaKind.Video -> all.filter { it.isVideo } }
        return MediaPage(list, null, if (filter.counts) MediaCounts(2, 2, 4) else null)
    }
    override suspend fun search(query: String, limit: Int, drop: List<String>, cursor: String?, kind: MediaKind) = error("unused")
    override suspend fun collections(): List<MediaCollection> = emptyList()
    override suspend fun item(id: String) = all.first { it.id == id }
    override suspend fun delete(ids: List<String>) = DeleteResult(ids.size, 0)
    override suspend fun requestUploads(items: List<UploadRequestItem>) = error("unused")
    override suspend fun createCollection(name: String, emoji: String?) = error("unused")
    override suspend fun updateCollection(id: String, name: String?, emoji: String?) = error("unused")
    override suspend fun deleteCollection(id: String) = error("unused")
    override suspend fun editCollection(id: String, add: List<String>, remove: List<String>) = error("unused")
    override suspend fun organizePreview(since: String?) = error("unused")
    override suspend fun organizeApply(single: Boolean, since: String?, name: String?, collectionId: String?) = error("unused")
    override suspend fun setOrganizePref(pref: OrganizePref) = error("unused")
}

@OptIn(ExperimentalCoroutinesApi::class)
class AttachMenuTest {
    @Before fun setUp() { Txt.provider = JvmStringProvider(); Dispatchers.setMain(UnconfinedTestDispatcher()); KindSession.reset() }
    @After fun tearDown() { Dispatchers.resetMain(); KindSession.reset() }

    @Test fun `the attach menu has exactly two items, the phone first and the library second`() {
        assertEquals(listOf(AttachMenu.Item.FromPhone, AttachMenu.Item.FromVideoMK), AttachMenu.items)
        assertEquals(2, AttachMenu.items.size); assertEquals(2, AttachMenu.items.map { it.tag }.distinct().size)
    }

    @Test fun `R511 the rows are named by what they bring, in English and Spanish, and the library sheet carries the same name`() {
        assertEquals("Photos and videos", Txt.s(R.string.cx_menu_phone)); assertEquals("Documents", Txt.s(R.string.cx_menu_files)); assertEquals("My VideoMK media", Txt.s(R.string.cx_menu_library))
        assertEquals("My VideoMK media", Txt.s(R.string.photo_picker_title)); assertEquals("Add photos, videos or documents", Txt.s(R.string.create_add_any))
        Txt.provider = JvmStringProvider("es")
        assertEquals("Fotos y videos", Txt.s(R.string.cx_menu_phone)); assertEquals("Documentos", Txt.s(R.string.cx_menu_files)); assertEquals("Mi biblioteca de VideoMK", Txt.s(R.string.cx_menu_library))
        assertEquals("Mi biblioteca de VideoMK", Txt.s(R.string.photo_picker_title)); assertEquals("Agregar fotos, videos o documentos", Txt.s(R.string.create_add_any))
    }

    @Test fun `R511 no row says phone or files any more, and every row fits a 360 dp popup`() {
        for (lang in listOf("en", "es")) {
            Txt.provider = JvmStringProvider(lang)
            val rows = listOf(R.string.cx_menu_phone, R.string.cx_menu_files, R.string.cx_menu_library).map { Txt.s(it) }
            for (r in rows) {
                assertTrue("$lang '$r' is short", r.length <= 24)
                assertTrue("$lang '$r' does not name the phone or files", listOf("phone", "teléfono", "files", "archivos", "from ", "desde ").none { r.lowercase().contains(it) })
            }
            for (h in listOf(R.string.cx_menu_docs_all, R.string.cx_menu_docs_slides, R.string.cx_menu_docs_text)) assertTrue("$lang hint short", Txt.s(h).length <= 30)
        }
    }

    @Test fun `R511 the line under Documents names exactly the kinds the server reads`() {
        assertEquals(R.string.cx_menu_docs_all, AttachMenu.docsHint(deckOffered = true, docsOffered = true))
        assertEquals(R.string.cx_menu_docs_slides, AttachMenu.docsHint(deckOffered = true, docsOffered = false))
        assertEquals(R.string.cx_menu_docs_text, AttachMenu.docsHint(deckOffered = false, docsOffered = true))
        assertNull(AttachMenu.docsHint(deckOffered = false, docsOffered = false))
        assertEquals("PowerPoint, PDF, Word, text", Txt.s(R.string.cx_menu_docs_all)); assertEquals("PowerPoint, PDF", Txt.s(R.string.cx_menu_docs_slides)); assertEquals("PDF, Word, text", Txt.s(R.string.cx_menu_docs_text))
        assertEquals(listOf(AttachMenu.Item.FromPhone, AttachMenu.Item.Files, AttachMenu.Item.FromVideoMK), AttachMenu.items(filesOffered = true))
        assertEquals(listOf(AttachMenu.Item.FromPhone, AttachMenu.Item.FromVideoMK), AttachMenu.items(filesOffered = false))
    }

    @Test fun `From your phone always offers photos and videos together, whatever the plan says about clips (R203)`() {
        assertEquals(AttachMenu.PhoneKinds.PhotosAndVideos, AttachMenu.phoneKinds(50, 2))
        assertEquals(AttachMenu.PhoneKinds.PhotosAndVideos, AttachMenu.phoneKinds(50, VideoCap.room(0)))   // the room is the one total of photos and videos (R230), never the plan: videos are never left out of the picker
        assertEquals(AttachMenu.PhoneKinds.PhotosOnly, AttachMenu.phoneKinds(50, 0))      // this video holds its total already
        assertEquals(AttachMenu.PhoneKinds.VideosOnly, AttachMenu.phoneKinds(0, 2))
        assertEquals(AttachMenu.PhoneKinds.Nothing, AttachMenu.phoneKinds(0, 0))
    }

    @Test fun `a video the plan cannot take is answered in one plain sentence, in English and Spanish`() {
        val caps = VideoUploadCaps(true, false, false, 0, 0, 2, 150L * 1024 * 1024, 5, listOf("video/mp4"), null, "pro")
        assertEquals("Available on the Pro plan", VideoRules.refusal(VideoRules.entry(caps, null, 0), caps))
        assertEquals("Adding videos is not available right now. Photos still work.", VideoRules.refusal(VideoRules.entry(null, null, 0), null))     // a server answer without clips: still a sentence, never silence
        assertEquals(VideoEntry.Unknown, VideoRules.entry(null, null, 0, known = false))                                                             // R209: options not loaded: not "off"
        assertEquals("The options are still loading. Pick the video again in a moment.", VideoRules.refusal(VideoEntry.Unknown, null))
        assertEquals("Adding videos is not available right now. Photos still work.", VideoRules.refusal(VideoRules.entry(caps.copy(enabled = false), null, 0), caps))
        assertEquals("Adding videos is paused for a while. Photos still work.", VideoRules.refusal(VideoRules.entry(caps.copy(available = true, paused = true), null, 0), caps))
        Txt.provider = JvmStringProvider("es")
        assertEquals("Agregar videos no está disponible por ahora. Las fotos siguen funcionando.", VideoRules.refusal(VideoEntry.Hidden, null))
    }

    @Test fun `one picker answer is split by type, order kept inside each group`() {
        val picked = listOf("a" to "image/jpeg", "b" to "video/mp4", "c" to "image/heic", "d" to "video/quicktime", "e" to null)
        val (photos, videos) = AttachMenu.split(picked) { it.second }
        assertEquals(listOf("a", "c", "e"), photos.map { it.first }); assertEquals(listOf("b", "d"), videos.map { it.first })
    }

    @Test fun `the library list with photos and videos shows both on All, and the filter narrows it`() {
        val api = MixedLibrary(); val vm = MediaViewModel(api, pickerKind = MediaKind.All); vm.start()
        assertEquals(listOf("p1", "v1", "p2", "v2"), vm.photos.map { it.id }); assertEquals(MediaCounts(2, 2, 4), vm.segmentCounts)
        assertEquals(42.0, vm.photos.first { it.id == "v1" }.duration!!, 0.0)   // the tile shows the length
        vm.chooseKind(MediaKind.Video); assertEquals(listOf("v1", "v2"), vm.photos.map { it.id })
        vm.chooseKind(MediaKind.Photo); assertEquals(listOf("p1", "p2"), vm.photos.map { it.id })
        vm.chooseKind(MediaKind.All); assertEquals(4, vm.photos.size)
        assertEquals(listOf(MediaKind.All, MediaKind.Video, MediaKind.Photo, MediaKind.All), api.kinds)   // every call asks with a kind (a call without one answers photos only)
    }

    @Test fun `the attach picker opens on All even when the Media tab was left on Photos or Videos, and does not change the tab's choice`() {
        KindSession.kind = MediaKind.Photo       // the person last looked at Photos in the Media tab
        val api = MixedLibrary(); val vm = MediaViewModel(api, pickerKind = MediaKind.All); vm.start()
        assertEquals(MediaKind.All, vm.kind); assertEquals(MediaKind.All, api.kinds.first()); assertEquals(4, vm.photos.size)
        vm.chooseKind(MediaKind.Video); assertEquals(MediaKind.Photo, KindSession.kind)
        vm.reopenPicker()                         // the sheet is opened again: back on everything
        assertEquals(MediaKind.All, vm.kind); assertEquals(4, vm.photos.size)
        assertEquals(MediaKind.Photo, MediaViewModel(MixedLibrary()).kind)   // the Media tab itself still remembers its own choice
    }

    @Test fun `selecting a library video attaches it with its media id and uses its first seconds without asking`() = runTest {
        val api = MixedLibrary(); val vm = MediaViewModel(api, pickerKind = MediaKind.All); vm.start()
        vm.startPicker(emptyList()); vm.toggle("p1"); vm.toggle("v2")
        val chosen = vm.selectedPhotos()
        assertEquals(listOf("p1", "v2"), chosen.map { it.id }); assertTrue(chosen.last().isVideo)
        assertEquals(listOf("v2"), MediaVideoRequests.briefVideoIds(chosen))                    // the brief names the video by its library id
        val clips = LibraryClipController(); clips.sync(chosen)
        assertEquals(listOf("v2"), clips.entries.map { it.id }); assertEquals(LibraryChoice(0.0, false), clips.entries.single().choice)   // ready at once: the first seconds, and this video has no sound (R245: nothing is asked)
    }

    // ---- R230 (owner: "the same number in total of photos and videos, any number"): photos and videos are ONE total, the server's number for the account (PhotoLimits)

    @Test fun `photos and videos share one total that follows the server, the room is what is left, and the counter says N of M over both`() {
        PhotoLimits.reset()
        try {
            assertEquals(500, VideoCap.MAX); assertEquals(405, VideoCap.room(95))   // R241: 500 until the server has spoken
            PhotoLimits.follow(100, 100)
            assertEquals(100, VideoCap.MAX); assertEquals(5, VideoCap.room(95)); assertEquals(0, VideoCap.room(100)); assertEquals(0, VideoCap.room(140)); assertEquals(100, VideoCap.room(0))
            assertEquals("Full: 100 of 100", VideoCap.message())
            PhotoLimits.follow(500, 200)                                                  // a Pro account
            assertEquals(200, VideoCap.MAX); assertEquals(116, VideoCap.room(84)); assertEquals("Full: 200 of 200", VideoCap.message())
            Txt.provider = JvmStringProvider("es")
            assertEquals("Lleno: 200 de 200", VideoCap.message())
        } finally { PhotoLimits.reset() }
    }

    @Test fun `the library picker has no separate cap on videos any more, only the one total, said with the real number`() {
        val api = MixedLibrary(); val vm = MediaViewModel(api, pickerKind = MediaKind.All); vm.start()
        vm.startPicker(emptyList()); vm.setLimit(2)
        vm.toggle("v1"); vm.toggle("v2"); vm.toggle("p1")
        assertEquals(listOf("v1", "v2"), vm.selection.toList())                          // two videos are fine (the old cap of 6 videos is gone); the third item is over the total
        assertEquals(AddPhotosLogic.LIMIT_MESSAGE, vm.notice)
        PhotoLimits.follow(100, 100)
        assertEquals("You can add up to 100 photos and videos. Remove one to choose another.", AddPhotosLogic.LIMIT_MESSAGE)
        PhotoLimits.reset()
    }

    @Test fun `the server's validation sentence for too many videos becomes a plain one and the card offers an edit, not a resend`() {
        val raw = "'video_assets' must be a list of at most 6 different clip ids"
        val p = RejectText.plain(raw)
        assertEquals("A video can use up to 6 photos and videos together. Remove some and send it again.", p.text); assertTrue(p.editable)
        assertEquals("A video can use up to 300 photos and videos together. Remove some and send it again.", RejectText.plain("'video_assets' must be a list of at most 300 different clip ids").text)
        assertTrue("never the raw text", !p.text!!.contains("video_assets") && !p.text!!.contains("'"))
        val other = RejectText.plain("'dictation_ids' must be a list of at most 20 dictation ids")
        assertEquals("Something in this request could not be used. Change it and send it again.", other.text); assertTrue(other.editable)
        assertTrue(RejectText.plain("invalid_request: bad field").editable)
        val human = RejectText.plain("This request is not something we can make a video about.")
        assertEquals("This request is not something we can make a video about.", human.text); assertTrue(!human.editable)   // a moderation reason is already words
        assertEquals(RejectText.Plain(null, false), RejectText.plain(null))
        Txt.provider = JvmStringProvider("es")
        assertEquals("Un video puede usar hasta 6 fotos y videos juntos. Quita algunos y envíalo de nuevo.", RejectText.plain(raw).text)
        assertEquals("Editar y enviar de nuevo", Txt.s(R.string.reject_edit_send))
    }

    @Test fun `the menu surface of the dark theme is lighter than the cards and its words read on it, in both themes (WCAG 4_5)`() {
        for (dark in listOf(false, true)) for (name in listOf("text/surface3 (menu)", "textSecondary/surface3 (menu)")) {
            val p = DesignTokens.colorPairs.first { it.name == name }
            val ratio = DesignTokens.contrast(p.fg.hex(dark), p.bg.hex(dark))
            assertTrue("$name ${if (dark) "dark" else "light"} is $ratio", ratio >= p.minimum)
        }
        // one step above the card the menu opens over (surface), so it is not a cut-out of it
        assertTrue(DesignTokens.contrast(DesignTokens.surface3.hex(true), DesignTokens.background.hex(true)) > DesignTokens.contrast(DesignTokens.surface.hex(true), DesignTokens.background.hex(true)))
    }
}
