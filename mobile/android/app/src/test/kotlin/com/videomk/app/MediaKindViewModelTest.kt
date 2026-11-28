package com.videomk.app

import com.videomk.app.core.*
import com.videomk.app.ui.MediaViewModel
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.UnconfinedTestDispatcher
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.setMain
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

private fun item(id: String, video: Boolean) = MediaPhoto(id, null, "2025-09-27T10:00:00Z", null, 1, 1, 1, null, kind = if (video) MediaKind.Video else MediaKind.Photo, duration = if (video) 4.0 else null)

private class KindApi : MediaApi {
    val kinds = mutableListOf<MediaKind>(); val searchKinds = mutableListOf<MediaKind>(); var kept = 0
    private val all = listOf(item("p1", false), item("v1", true), item("p2", false))
    override suspend fun summary() = MediaSummary("pro", 100, 1, 2, false, emptyList(), emptyList(), emptyList(), counts = MediaCounts(2, 1, 3), videos = VideoLibrary(true, false, 10, 1, 100, 1, true))
    override suspend fun items(limit: Int, cursor: String?, filter: MediaFilter): MediaPage {
        kinds += filter.kind
        val list = when (filter.kind) { MediaKind.All -> all; MediaKind.Photo -> all.filter { !it.isVideo }; MediaKind.Video -> all.filter { it.isVideo } }
        return MediaPage(list, null, if (filter.counts) MediaCounts(2, 1, 3) else null)
    }
    override suspend fun search(query: String, limit: Int, drop: List<String>, cursor: String?, kind: MediaKind): SearchResult {
        searchKinds += kind
        return SearchResult(Understood.NONE, all.filter { kind == MediaKind.All || (kind == MediaKind.Video) == it.isVideo }, "semantic", null, MediaCounts(1, 1, 2))
    }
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
class MediaKindViewModelTest {
    @Before fun setUp() { Txt.provider = JvmStringProvider(); Dispatchers.setMain(UnconfinedTestDispatcher()); KindSession.reset() }
    @After fun tearDown() { Dispatchers.resetMain(); KindSession.reset() }

    @Test fun `the screen starts on All, asks with kind and counts, and the segments read the counts`() {
        val api = KindApi(); val vm = MediaViewModel(api); vm.start()
        assertEquals(MediaKind.All, vm.kind); assertEquals(listOf(MediaKind.All), api.kinds)
        assertEquals(3, vm.photos.size); assertEquals(MediaCounts(2, 1, 3), vm.segmentCounts)
    }

    @Test fun `choosing Videos lists only videos, is remembered for the session and a new screen starts on it`() {
        val api = KindApi(); val vm = MediaViewModel(api); vm.start()
        vm.chooseKind(MediaKind.Video)
        assertEquals(MediaKind.Video, vm.kind); assertEquals(listOf("v1"), vm.photos.map { it.id }); assertEquals(MediaKind.Video, api.kinds.last())
        assertEquals(MediaKind.Video, MediaViewModel(KindApi()).kind)   // the next view of Media (new screen, same session)
        vm.chooseKind(MediaKind.Photo); assertTrue(vm.photos.none { it.isVideo })
    }

    @Test fun `a search sends the chosen kind and its counts replace the segment numbers`() {
        val api = KindApi(); val vm = MediaViewModel(api); vm.start(); vm.chooseKind(MediaKind.Video)
        vm.promptSearch("cat on the sofa")
        assertEquals(MediaKind.Video, api.searchKinds.last()); assertEquals(MediaCounts(1, 1, 2), vm.segmentCounts)
        vm.clearSearch(); assertEquals(MediaCounts(2, 1, 3), vm.segmentCounts)
    }
}
