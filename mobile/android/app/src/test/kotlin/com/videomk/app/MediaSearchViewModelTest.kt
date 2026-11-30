package com.videomk.app

import com.videomk.app.core.*
import com.videomk.app.ui.MediaViewModel
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.UnconfinedTestDispatcher
import kotlinx.coroutines.test.advanceTimeBy
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.runCurrent
import kotlinx.coroutines.test.setMain
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonObject
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

private fun m(id: String, video: Boolean = false) = MediaPhoto(id, null, "2026-05-10T10:00:00Z", null, 1, 1, 1, null, kind = if (video) MediaKind.Video else MediaKind.Photo, duration = if (video) 4.0 else null)

/** R273: a fake library whose search answer the test decides (an answer, a failure, or one held back). */
private class SearchApi : MediaApi {
    val timeline = listOf(m("t1"), m("t2"), m("t3", video = true))
    val asked = mutableListOf<Triple<String, List<String>, MediaKind>>()
    var answer: suspend (String) -> SearchResult = { SearchResult(Understood.NONE, listOf(m("s1")), "semantic", null, MediaCounts(1, 0, 1)) }
    override suspend fun summary() = MediaSummary("pro", 100, 1, 2, false, emptyList(), emptyList(), emptyList(), counts = MediaCounts(2, 1, 3), videos = VideoLibrary(true, false, 10, 1, 100, 1, true))
    override suspend fun items(limit: Int, cursor: String?, filter: MediaFilter) = MediaPage(timeline, null, MediaCounts(2, 1, 3))
    override suspend fun search(query: String, limit: Int, drop: List<String>, cursor: String?, kind: MediaKind): SearchResult { asked += Triple(query, drop, kind); return answer(query) }
    override suspend fun collections(): List<MediaCollection> = emptyList()
    override suspend fun item(id: String) = timeline.first { it.id == id }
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
class MediaSearchViewModelTest {
    @Before fun setUp() { Txt.provider = JvmStringProvider(); Dispatchers.setMain(UnconfinedTestDispatcher()); KindSession.reset() }
    @After fun tearDown() { Dispatchers.resetMain(); KindSession.reset() }

    private fun ids(vm: MediaViewModel) = vm.photos.map { it.id }

    @Test fun `a typed question is answered after the pause, the answer replaces the timeline and its counts replace the segment numbers`() {
        val api = SearchApi()
        api.answer = { SearchResult(Understood(null, null, null, emptyList(), listOf(SearchChip("topic", "switzerland"))), listOf(m("s1"), m("s2")), "semantic", null, MediaCounts(2, 0, 2)) }
        val vm = MediaViewModel(api, pickerKind = MediaKind.All); vm.start()
        assertEquals(listOf("t1", "t2", "t3"), ids(vm)); assertEquals(MediaCounts(2, 1, 3), vm.segmentCounts)
        vm.onQuery("switzerland"); vm.searchNow()
        assertEquals(listOf("s1", "s2"), ids(vm)); assertEquals(MediaCounts(2, 0, 2), vm.segmentCounts)
        assertEquals(listOf("switzerland"), vm.understoodChips.map { it.label }); assertEquals("switzerland", vm.search.query)
        assertNull(vm.searchError); assertFalse(vm.searching)
        assertTrue(api.asked.all { it.first == "switzerland" && it.third == MediaKind.All })
    }

    @Test fun `a failed search leaves the question in the field, empties the grid, says so, and the timeline's own refresh never paints over it`() {
        val api = SearchApi(); api.answer = { throw ApiError.Network }
        val vm = MediaViewModel(api); vm.start()
        vm.onQuery("wengen"); vm.searchNow()
        assertEquals("wengen", vm.search.query); assertTrue(vm.search.active)
        assertTrue(vm.photos.isEmpty()); assertNotNull(vm.searchError); assertFalse(vm.searching)
        vm.pullRefresh(); vm.onVisible(); vm.refresh()   // the poller, a pull and a screen return all fetch the timeline again
        assertTrue("the unfiltered timeline must not come back under a typed question", vm.photos.isEmpty())
        assertEquals(MediaCounts(2, 1, 3), vm.segmentCounts)   // the counts are the library's own again, not a stale search's
        api.answer = { SearchResult(Understood.NONE, listOf(m("s1")), "semantic", null, MediaCounts(1, 0, 1)) }
        vm.searchNow()   // "Try again"
        assertNull(vm.searchError); assertEquals(listOf("s1"), ids(vm))
    }

    @Test fun `while a question is being asked the old timeline is not shown as if it were the answer`() {
        val api = SearchApi(); val hold = CompletableDeferred<SearchResult>(); api.answer = { hold.await() }
        val vm = MediaViewModel(api); vm.start()
        vm.onQuery("snow peaks"); vm.searchNow()
        assertTrue(vm.searching); assertTrue(vm.photos.isEmpty())
        hold.complete(SearchResult(Understood.NONE, listOf(m("s1")), "semantic", null, MediaCounts(1, 0, 1)))
        assertFalse(vm.searching); assertEquals(listOf("s1"), ids(vm))
    }

    @Test fun `an empty answer is an empty list with the question kept, not the timeline and not an error`() {
        val api = SearchApi(); api.answer = { SearchResult(Understood.NONE, emptyList(), "timeline", null, MediaCounts(0, 0, 0)) }
        val vm = MediaViewModel(api); vm.start()
        vm.onQuery("march"); vm.searchNow()
        assertTrue(vm.photos.isEmpty()); assertNull(vm.searchError); assertTrue(vm.search.active); assertFalse(vm.searching)
        assertEquals(MediaCounts(0, 0, 0), vm.segmentCounts)
    }

    @Test fun `an older slow answer never overwrites a newer one`() {
        val api = SearchApi(); val slow = CompletableDeferred<SearchResult>()
        api.answer = { q -> if (q == "first") slow.await() else SearchResult(Understood.NONE, listOf(m("new")), "semantic", null, MediaCounts(1, 0, 1)) }
        val vm = MediaViewModel(api); vm.start()
        vm.onQuery("first"); vm.searchNow()
        vm.onQuery("second"); vm.searchNow()
        assertEquals(listOf("new"), ids(vm))
        slow.complete(SearchResult(Understood.NONE, listOf(m("old")), "semantic", null, MediaCounts(1, 0, 1)))
        assertEquals(listOf("new"), ids(vm)); assertFalse(vm.searching)
    }

    @Test fun `clearing the search brings the timeline and the library counts back and stops the spinner`() {
        val api = SearchApi(); api.answer = { throw ApiError.Server }
        val vm = MediaViewModel(api); vm.start()
        vm.onQuery("x1"); vm.searchNow()
        vm.clearSearch()
        assertEquals(listOf("t1", "t2", "t3"), ids(vm)); assertNull(vm.searchError); assertFalse(vm.searching); assertFalse(vm.search.active)
        vm.onQuery("   ")   // blank is not a search
        assertEquals(listOf("t1", "t2", "t3"), ids(vm))
    }

    @Test fun `removing a chip asks again with that label dropped and keeps the kind`() {
        val api = SearchApi(); val vm = MediaViewModel(api, pickerKind = MediaKind.All); vm.start()
        vm.onQuery("snow peaks in switzerland"); vm.searchNow(); vm.dropChip("switzerland")
        assertEquals(listOf("switzerland"), api.asked.last().second); assertEquals(MediaKind.All, api.asked.last().third)
    }

    @Test fun `what the server let go is read from the answer`() {
        val o = Json.parseToJsonElement("""{"understood":{"text":"snow peaks","from":null,"to":null,"places":[],"chips":[{"kind":"topic","label":"snow peaks"}],"relaxed":["March 2030"]},"mode":"semantic","items":[],"counts":{"photo":0,"video":0,"all":0}}""").jsonObject
        val r = SearchResult.fromJson(o)
        assertEquals(listOf("March 2030"), r.understood.relaxed)
        assertEquals(emptyList<String>(), Understood.fromJson(Json.parseToJsonElement("""{"text":"a","chips":[]}""").jsonObject).relaxed)   // an older server sends none
        val api = SearchApi(); api.answer = { r.copy(items = listOf(m("s1"))) }
        val vm = MediaViewModel(api); vm.start(); vm.onQuery("snow peaks in march 2030"); vm.searchNow()
        assertEquals(listOf("March 2030"), vm.relaxedFilters)
    }

    @Test fun `typing asks once, after the pause, with the last text`() {
        val scheduler = kotlinx.coroutines.test.TestCoroutineScheduler()
        Dispatchers.setMain(StandardTestDispatcher(scheduler))
        val api = SearchApi(); val vm = MediaViewModel(api); vm.start(); scheduler.runCurrent()
        vm.onQuery("s"); scheduler.advanceTimeBy(100); vm.onQuery("sn"); scheduler.advanceTimeBy(100); vm.onQuery("snow"); scheduler.advanceTimeBy(300); scheduler.runCurrent()
        assertTrue("still inside the pause", api.asked.isEmpty())
        scheduler.advanceTimeBy(150); scheduler.runCurrent()
        assertEquals(listOf("snow"), api.asked.map { it.first })
    }

    @Test fun `the picker sheet shares the path and asks with kind All`() {
        val api = SearchApi(); val vm = MediaViewModel(api, null, null, 100, ArrivalTracker(), pickerKind = MediaKind.All); vm.start()
        vm.onQuery("snow peaks"); vm.searchNow()
        assertEquals(listOf(MediaKind.All), api.asked.map { it.third }.distinct()); assertEquals(listOf("s1"), ids(vm))
    }
}
