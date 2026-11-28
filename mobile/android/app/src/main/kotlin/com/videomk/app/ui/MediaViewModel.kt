package com.videomk.app.ui

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.videomk.app.R
import com.videomk.app.core.ApiError
import com.videomk.app.core.Txt
import com.videomk.app.core.ArrivalPoller
import com.videomk.app.core.ArrivalTracker
import com.videomk.app.core.MediaApi
import com.videomk.app.core.SelectAll
import com.videomk.app.core.MediaCache
import com.videomk.app.core.MediaCollection
import com.videomk.app.core.MediaFilter
import com.videomk.app.core.MediaKind
import com.videomk.app.core.KindSession
import com.videomk.app.core.MediaCounts
import com.videomk.app.core.MediaVideoAdder
import com.videomk.app.core.AddTile
import com.videomk.app.core.KeepResult
import com.videomk.app.core.MediaListing
import com.videomk.app.core.MediaPhoto
import com.videomk.app.core.MediaSummary
import com.videomk.app.core.SearchChip
import com.videomk.app.core.SearchDebouncer
import com.videomk.app.core.SearchResult
import com.videomk.app.core.SearchState
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch

/**
 * One view of My media: the whole library, one collection, or the picker sheet in the composer. Holds the timeline (cursor paging), the search with its
 * understood chips, the selection and the collections. Screens only read these fields and call the functions.
 */
class MediaViewModel(
    private val api: MediaApi?, private val collectionId: String? = null, private val cache: MediaCache? = null,
    private var limit: Int = Int.MAX_VALUE, private val tracker: ArrivalTracker = ArrivalTracker(),
) : ViewModel() {
    private val listing = MediaListing()
    /** The album chip chosen in the picker (null: all photos). A collection screen has its own fixed [collectionId]. */
    var activeCollection by mutableStateOf<String?>(null); private set
    private val col: String? get() = activeCollection ?: collectionId
    private val picked = HashMap<String, MediaPhoto>()   // the photos behind the selected ids (a search result may no longer be on screen)

    fun setLimit(n: Int) { limit = n }

    /** The segmented filter All | Photos | Videos: remembered for the session ([KindSession]); every call below sends it. */
    var kind by mutableStateOf(KindSession.kind); private set
    /** What the view holds, by kind: from the listing or the search (`counts`), else the summary's. Drives the segment numbers. */
    var counts by mutableStateOf<MediaCounts?>(null); private set
    private val shownCounts: MediaCounts? get() = counts ?: summary?.counts
    val segmentCounts: MediaCounts? get() = shownCounts

    fun chooseKind(k: MediaKind) {
        if (k == kind) return
        kind = k; KindSession.kind = k
        // the list of the other kind is fetched fresh; what was loaded belongs to the old kind
        listing.replace(com.videomk.app.core.MediaPage(emptyList(), null)); photos = emptyList()
        if (search.active) { viewModelScope.launch { runSearch(search.query.trim(), search.dropped) } }
        refresh()
    }
    private fun filter() = MediaFilter(collection = col, kind = kind, counts = true)

    fun setCollectionFilter(id: String?) { activeCollection = id; clearSearchOnly(); refresh() }
    private fun clearSearchOnly() { debouncer.cancel(); search = SearchState(); searchResult = null; understoodChips = emptyList(); fromPrompt = false; counts = null }
    var summary by mutableStateOf<MediaSummary?>(null); private set
    var collections by mutableStateOf<List<MediaCollection>>(emptyList()); private set
    var photos by mutableStateOf<List<MediaPhoto>>(emptyList()); private set      // what the grid shows right now (timeline or search result)
    var loading by mutableStateOf(true); private set
    var loadingMore by mutableStateOf(false); private set
    var error by mutableStateOf<String?>(null); private set
    var offline by mutableStateOf(false); private set
    var search by mutableStateOf(SearchState()); private set
    var understoodChips by mutableStateOf<List<SearchChip>>(emptyList()); private set
    var searching by mutableStateOf(false); private set
    val selection = mutableStateListOf<String>()
    var selecting by mutableStateOf(false); private set
    var viewerIndex by mutableStateOf<Int?>(null)
    var notice by mutableStateOf<String?>(null)
    var fromPrompt by mutableStateOf(false); private set
    private var searchResult: SearchResult? = null
    private var started = false

    /** Photos uploaded but not listed yet (the server is preparing them): the "Getting N photos ready" line. */
    var gettingReady by mutableStateOf(0); private set
    var refreshing by mutableStateOf(false); private set
    private var seenUploaded = 0
    private val poller = ArrivalPoller(viewModelScope, tracker, { refreshHead() })

    /** Fetches the first page and the summary, puts new photos at the top (scroll position, paging and selection untouched). Returns the library's photo count, or null on failure. */
    private suspend fun refreshHead(): Int? {
        val a = api ?: return null
        return try {
            val page = a.items(60, null, filter())
            listing.mergeHead(page); offline = false; if (searchResult == null) page.counts?.let { counts = it }
            if (searchResult == null) photos = listing.items
            val s = a.summary(); summary = s
            runCatching { collections = a.collections() }
            gettingReady = tracker.missing(s.count)
            s.count
        } catch (e: CancellationException) { throw e } catch (e: Exception) { null }
    }

    /** The queue says [uploadedTotal] photos have been uploaded so far; the new ones are awaited until the server lists them. Duplicates never raise this number. */
    fun onUploaded(uploadedTotal: Int) {
        if (uploadedTotal < seenUploaded) seenUploaded = 0
        val delta = uploadedTotal - seenUploaded
        seenUploaded = uploadedTotal
        if (delta <= 0) return
        tracker.expect(summary?.count ?: listing.items.size, delta)
        gettingReady = tracker.missing(summary?.count ?: listing.items.size)
        if (!search.active) poller.start()
    }

    /** The screen became visible again (tab, foreground, picker opened): refresh now and keep waiting for anything still pending. */
    fun onVisible() {
        if (!started) return
        viewModelScope.launch { refreshHead() }
        if (tracker.pending && !search.active) poller.start()
    }

    fun stopWaiting() { poller.stop() }

    fun pullRefresh() {
        viewModelScope.launch { refreshing = true; refreshHead(); refreshing = false }
    }

    private val debouncer = SearchDebouncer(viewModelScope, 400) { q -> runSearch(q) }

    /** Semantic results are ordered by relevance: the grid keeps that order and shows no month headers. */
    val flatOrder: Boolean get() = searchResult?.isSemantic == true
    val hasMore: Boolean get() = if (searchResult != null) searchResult?.cursor != null else listing.hasMore

    fun start() { if (!started) { started = true; refresh() } }

    fun refresh() {
        val a = api ?: run { loading = false; error = Txt.s(R.string.media_err_unavailable); return }
        viewModelScope.launch {
            loading = photos.isEmpty(); error = null
            try {
                val page = a.items(60, null, filter())
                listing.replace(page); offline = false; if (searchResult == null) page.counts?.let { counts = it }
                if (collectionId == null) cache?.savePage("first-${kind.wire}", page)
                if (searchResult == null) photos = listing.items
                runCatching { summary = a.summary(); collections = a.collections() }
            } catch (e: CancellationException) { throw e
            } catch (e: ApiError.Network) {
                offline = true
                val cached = if (collectionId == null) cache?.loadPage("first-${kind.wire}") else null
                if (cached != null && photos.isEmpty()) { listing.replace(cached); photos = listing.items } else if (photos.isEmpty()) error = e.message
            } catch (e: ApiError) { error = e.message } catch (e: Exception) { error = ApiError.Server.message }
            loading = false
        }
    }

    fun loadMore() {
        if (api == null || loadingMore || !hasMore) return
        viewModelScope.launch { loadNextPage() }
    }

    /** One more page of what is in view (timeline or search result). Returns false when nothing was added (failed, or the end). */
    private suspend fun loadNextPage(): Boolean {
        val a = api ?: return false
        if (loadingMore || !hasMore) return false
        val before = photos.size
        loadingMore = true
        try {
            val r = searchResult
            if (r != null) {
                val next = a.search(search.query.trim(), 60, search.dropped, r.cursor, kind)
                searchResult = SearchResult(next.understood, r.items + next.items.filter { n -> r.items.none { it.id == n.id } }, next.mode, next.cursor, next.counts ?: r.counts)
                photos = searchResult!!.items
            } else {
                listing.append(a.items(60, listing.cursor, filter())); photos = listing.items
            }
        } catch (e: CancellationException) { throw e } catch (e: Exception) { /* the next scroll tries again */ }
        loadingMore = false
        return photos.size > before
    }

    /** Thumbnail links last an hour: when the screen comes back after a while, fetch the first page again and swap in fresh links. */
    fun refreshLinksIfStale() {
        val a = api ?: return
        if (!listing.linksStale()) return
        viewModelScope.launch { runCatching { listing.refreshLinks(a.items(60, null, filter()).items); if (searchResult == null) photos = listing.items } }
    }

    // adding videos (the clip pipeline, then "keep")

    /** The batch of videos being added: one tile each (poster, ring, shimmer, calm failure). Empty when nothing is going on. */
    var adding by mutableStateOf<List<AddTile>>(emptyList()); private set
    /** The clips the one sound question is open for (a batch asks once). */
    var addAsking by mutableStateOf<List<com.videomk.app.core.ClipEntry>>(emptyList()); private set
    private var adder: MediaVideoAdder? = null
    var addNote by mutableStateOf<String?>(null)

    /** Set up the add flow once the capabilities and the clip API are known (idempotent; later calls only refresh the capabilities). */
    fun attachVideos(root: java.io.File, media: com.videomk.app.core.ClipMedia, clipApi: com.videomk.app.core.ClipApi?, uploader: com.videomk.app.core.ClipUploader?, caps: com.videomk.app.core.VideoUploadCaps?) {
        val a = adder ?: MediaVideoAdder(viewModelScope, root, media, keep = { id -> val m = api ?: throw ApiError.Server; m.keep(id) }, onKept = { _, item -> onVideoKept(item) }, onChange = { syncAdding() }).also { adder = it }
        a.attach(clipApi, uploader, caps)
    }
    val canAddVideos: Boolean get() = adder != null

    private fun syncAdding() { adding = adder?.tiles() ?: emptyList(); addAsking = adder?.askingClips ?: emptyList() }

    /** The picker's answer (already cut to the first 5 seconds by the pipeline when longer). Returns how many were taken. */
    fun addVideos(picks: List<com.videomk.app.core.VideoPick>): Int {
        val a = adder ?: return 0
        val n = a.add(picks)
        if (n < picks.size) addNote = Txt.s(R.string.mvid_err_daily)   // the day's clips: said as a limit
        return n
    }
    fun answerSound(keepSound: Boolean) { adder?.answerAll(keepSound) }
    fun dismissSound() { adder?.dismissAsking() }
    fun retryAdd(id: String) { adder?.retry(id) }
    fun removeAdd(id: String) { adder?.remove(id) }

    private fun onVideoKept(item: MediaPhoto?) {
        if (item != null && kind != MediaKind.Photo && !search.active && col == null) { listing.mergeHead(com.videomk.app.core.MediaPage(listOf(item), listing.cursor)); photos = listing.items }
        viewModelScope.launch { refreshHead() }
    }

    override fun onCleared() { adder?.release(); super.onCleared() }

    // search

    fun onQuery(text: String) { search = search.withQuery(text); debouncer.submit(text); if (text.isNotBlank()) poller.stop() }

    /** "Photos from your prompt": search with the video prompt, then preselect everything found (up to the limit), chips visible so the person can adjust. */
    fun promptSearch(text: String) {
        search = search.withQuery(text); debouncer.cancel()
        viewModelScope.launch { runSearch(text.trim()); fromPrompt = understoodChips.isNotEmpty() || photos.isNotEmpty(); if (photos.isNotEmpty()) preselect(photos.map { it.id }) }
    }

    fun clearSearch() { debouncer.cancel(); search = SearchState(); searchResult = null; understoodChips = emptyList(); fromPrompt = false; photos = listing.items; counts = null; if (tracker.pending) poller.start() }

    fun dropChip(label: String) {
        search = search.drop(label)
        viewModelScope.launch { runSearch(search.query.trim(), search.dropped) }
    }

    private suspend fun runSearch(q: String, drop: List<String> = emptyList()) {
        val a = api ?: return
        if (q.isBlank()) { clearSearch(); return }
        searching = true
        try {
            val r = a.search(q, if (limit < 100) 100 else 60, drop, null, kind)
            searchResult = r; understoodChips = r.understood.chips; photos = r.items; r.counts?.let { counts = it }
        } catch (e: CancellationException) { throw e
        } catch (e: ApiError) { notice = e.message } catch (e: Exception) { notice = ApiError.Server.message }
        searching = false
    }

    // selection

    /** The toolbar's "Select": selection mode with nothing chosen yet. */
    fun beginSelecting() { selecting = true }

    fun startSelecting(id: String) { selecting = true; if (id !in selection && selection.size < limit) { selection.add(id); photos.firstOrNull { it.id == id }?.let { picked[id] = it } } }
    fun toggle(id: String) {
        if (id in selection) selection.remove(id) else if (selection.size < limit) { selection.add(id); photos.firstOrNull { it.id == id }?.let { picked[id] = it } } else notice = com.videomk.app.core.AddPhotosLogic.LIMIT_MESSAGE
        if (selection.isEmpty() && limit == Int.MAX_VALUE) selecting = false
    }
    /** Photos in the view: exact when everything is loaded, else the library's or the collection's known count, else unknown (null). */
    val viewCount: Int? get() {
        val known = if (searchResult != null) null else if (col != null) collections.firstOrNull { it.id == col }?.let { c -> c.counts?.of(kind) ?: c.count } else (counts ?: summary?.counts)?.of(kind)
        return SelectAll.viewCount(photos.size, hasMore, known)
    }
    val allInViewSelected: Boolean get() = SelectAll.allSelected(photos.map { it.id }, selection, limit, hasMore)
    var selectingAll by mutableStateOf(false); private set

    /** "Select all" for whatever is in view; loads more pages when needed, up to the limit. Toggles to clearing when everything is already selected. */
    fun toggleSelectAll() {
        if (selectingAll) return
        if (allInViewSelected) { selection.clear(); picked.clear(); return }
        selecting = true
        viewModelScope.launch {
            selectingAll = true
            try {
                while (true) {
                    for (id in SelectAll.toAdd(photos.map { it.id }, selection, limit)) { selection.add(id); photos.firstOrNull { it.id == id }?.let { picked[id] = it } }
                    if (selection.size >= limit || !hasMore) break
                    if (!loadNextPage()) break
                }
                val more = hasMore || photos.any { it.id !in selection }
                if (selection.size >= limit && more) notice = SelectAll.limitNote(limit)
            } finally { selectingAll = false }
        }
    }
    fun selectAllInView() { toggleSelectAllOnly() }
    private fun toggleSelectAllOnly() { if (!allInViewSelected) toggleSelectAll() }
    fun preselect(ids: List<String>) { selection.clear(); selection.addAll(ids.take(limit)); ids.take(limit).forEach { id -> photos.firstOrNull { it.id == id }?.let { picked[id] = it } }; selecting = true }
    fun clearSelection() { selection.clear(); picked.clear(); selecting = false }

    /** The picker sheet starts in selection mode with what is already chosen. */
    fun startPicker(existing: List<MediaPhoto>) { selection.clear(); picked.clear(); existing.take(limit).forEach { selection.add(it.id); picked[it.id] = it }; selecting = true }
    fun selectedPhotos(): List<MediaPhoto> = selection.mapNotNull { id -> picked[id] ?: photos.firstOrNull { it.id == id } ?: listing.get(id) }

    // actions

    /** "Deleted · Undo" for photos and collections (set by the screen; without it a removal is sent at once, as in tests). */
    var undo: com.videomk.app.core.UndoCenter? = null

    fun deleteSelected() { deleteIds(selection.toList()); clearSelection() }

    /**
     * The photos leave the grid at once and "Deleted · Undo" shows; the server is asked only when the undo time is over. Undo reads the grid again from the server,
     * where nothing was removed.
     */
    fun deleteIds(ids: List<String>) {
        val a = api ?: return
        if (ids.isEmpty()) return
        val u = undo
        if (u == null) { viewModelScope.launch { deleteNow(a, ids, alreadyHidden = false) }; return }
        hide(ids)
        u.offer(Txt.s(R.string.common_deleted), commit = { deleteNow(a, ids, alreadyHidden = true) }, undo = { refresh() })
    }

    private fun hide(ids: List<String>) {
        listing.remove(ids); photos = photos.filter { it.id !in ids }
        searchResult = searchResult?.let { r -> SearchResult(r.understood, r.items.filter { it.id !in ids }, r.mode, null, r.counts) }
        viewerIndex?.let { i -> if (photos.isEmpty()) viewerIndex = null else if (i >= photos.size) viewerIndex = photos.size - 1 }
    }

    private suspend fun deleteNow(a: com.videomk.app.core.MediaApi, ids: List<String>, alreadyHidden: Boolean) {
        try {
            for (chunk in ids.chunked(100)) a.delete(chunk)
            kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.Main.immediate) {
                if (!alreadyHidden) { hide(ids); notice = Txt.n(R.plurals.media_deleted, ids.size) }
                runCatching { summary = a.summary(); collections = a.collections() }
            }
        } catch (e: CancellationException) { throw e } catch (e: Exception) {
            // it could not be removed: say why and show what the server still has
            kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.Main.immediate) { notice = (e as? ApiError)?.message ?: ApiError.Server.message; if (alreadyHidden) refresh() }
        }
    }

    fun addToCollection(collection: MediaCollection, ids: List<String>) {
        val a = api ?: return
        viewModelScope.launch {
            try {
                for (chunk in ids.chunked(100)) a.editCollection(collection.id, add = chunk)
                notice = Txt.s(R.string.media_added_to, collection.name)
                runCatching { collections = a.collections() }
                photos = photos.map { if (it.id in ids) it.copy(collections = (it.collections + collection.id).distinct()) else it }
                photos.filter { it.id in ids }.forEach { listing.update(it) }
            } catch (e: CancellationException) { throw e } catch (e: ApiError) { notice = e.message } catch (e: Exception) { notice = ApiError.Server.message }
        }
        clearSelection()
    }

    fun removeFromCollection(ids: List<String>) {
        val a = api ?: return
        val cid = collectionId ?: return
        viewModelScope.launch {
            try {
                for (chunk in ids.chunked(100)) a.editCollection(cid, remove = chunk)
                listing.remove(ids); photos = photos.filter { it.id !in ids }
                runCatching { collections = a.collections() }
            } catch (e: CancellationException) { throw e } catch (e: ApiError) { notice = e.message } catch (e: Exception) { notice = ApiError.Server.message }
        }
        clearSelection()
    }

    fun createCollection(name: String, then: (MediaCollection) -> Unit = {}) {
        val a = api ?: return
        if (name.isBlank()) return
        viewModelScope.launch {
            try { val c = a.createCollection(name.trim()); collections = collections + c; then(c) } catch (e: CancellationException) { throw e } catch (e: ApiError) { notice = e.message } catch (e: Exception) { notice = ApiError.Server.message }
        }
    }

    fun renameCollection(id: String, name: String) {
        val a = api ?: return
        viewModelScope.launch {
            try { val c = a.updateCollection(id, name = name); collections = collections.map { if (it.id == id) c else it } } catch (e: CancellationException) { throw e } catch (e: ApiError) { notice = e.message } catch (e: Exception) { notice = ApiError.Server.message }
        }
    }

    /** The collection leaves the list at once (its photos stay in Media); the server is asked when the undo time is over. */
    fun deleteCollection(id: String, done: () -> Unit = {}) {
        val a = api ?: return
        val before = collections
        val u = undo
        suspend fun now() {
            try { a.deleteCollection(id); kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.Main.immediate) { collections = collections.filter { it.id != id } } }
            catch (e: CancellationException) { throw e } catch (e: Exception) { kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.Main.immediate) { notice = (e as? ApiError)?.message ?: ApiError.Server.message; collections = before } }
        }
        if (u == null) { viewModelScope.launch { now(); done() }; return }
        collections = collections.filter { it.id != id }; done()
        u.offer(Txt.s(R.string.common_deleted), commit = { now() }, undo = { collections = before })
    }

    /** The photo's own read (with the full-size link, valid 10 minutes) for the viewer. */
    suspend fun fullPhoto(id: String): MediaPhoto? = try { api?.item(id) } catch (e: CancellationException) { throw e } catch (e: Exception) { null }

    /** After an upload finished: the new photos belong at the top. */

}
