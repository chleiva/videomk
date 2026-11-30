package com.videomk.app

import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.LinearGradient
import android.graphics.Paint
import android.graphics.Shader
import android.util.Base64
import com.videomk.app.core.*
import java.io.ByteArrayOutputStream
import java.time.LocalDateTime

/** Debug only: made-up My media data with gradient thumbnails (data: URIs), to look at the screens without a server. Never in a release build. */
class FakeMediaApi(private val full: Boolean = false, private val dupes: Boolean = false, private val context: android.content.Context? = null, private val videoMode: String = "mixed") : MediaApi {
    private val places = listOf("Phuket, Thailand", "Lisbon, Portugal", "Kyoto, Japan", null, "Cape Town, South Africa", null)
    private val photos = MutableList(150) { i ->
        val t = LocalDateTime.of(2025, 9, 28, 14, 0).minusDays(i * 2L).minusHours(i % 5L)
        MediaPhoto("p$i", if (i % 11 == 7) null else t.toString().take(19).let { if (it.length == 16) "$it:00" else it }, t.plusDays(1).toString().take(16) + ":00Z",
            places[i % places.size], 1536, 2048, 900_000L + i * 4000, thumb(i), if (i % 9 == 0) listOf("c1") else emptyList())
    }
    // videos (docs/MEDIA_VIDEOS_2026-11-28.md): modes "mixed" (14 videos), "none" (enabled, no videos yet), "paused", "full" (10 of 10), "off" (not deployed)
    private val videoDescriptions = listOf("Waves roll onto a beach.", "A cat stretches on a sofa.", "Children run through a park.", "A train pulls into a station at dusk.", "Steam rises from a street food stall.", "A drone view over a harbour.", "Rain on a window, lights blurred behind.")
    private val videos = MutableList(if (videoMode == "none" || videoMode == "off") 0 else if (videoMode == "full") 10 else 14) { j ->
        val t = LocalDateTime.of(2025, 9, 26, 18, 0).minusDays(j * 6L).minusHours(j % 4L)
        MediaPhoto("v$j", t.toString().take(16) + ":00", t.plusDays(1).toString().take(16) + ":00Z", null, 1920, 1080, 3_100_000L + j * 90_000, thumb(40 + j), if (j % 5 == 0) listOf("c1") else emptyList(),
            kind = MediaKind.Video, duration = if (j % 4 == 0) 5.0 else 2.0 + (j % 3), hasAudio = j % 3 != 1, sound = j % 3 == 0, description = videoDescriptions[j % videoDescriptions.size],
            lines = (0 until 5).map { k -> videoDescriptions[(j + k) % videoDescriptions.size] })
    }
    private fun all(kind: MediaKind): List<MediaPhoto> = when (kind) {
        MediaKind.Photo -> photos.toList()
        MediaKind.Video -> videos.sortedByDescending { it.taken ?: it.added }
        MediaKind.All -> (photos + videos).sortedByDescending { it.taken ?: it.added }
    }
    private fun counts(inCollection: String? = null): MediaCounts {
        val p = photos.count { inCollection == null || inCollection in it.collections }; val v = videos.count { inCollection == null || inCollection in it.collections }
        return MediaCounts(p, v, p + v)
    }
    private fun videoLibrary() = VideoLibrary(enabled = videoMode != "off", paused = videoMode == "paused", limitItems = 10, usedItems = videos.size, limitBytes = 100_000_000, usedBytes = videos.sumOf { it.bytes }, canAdd = videoMode != "full" && videoMode != "paused")
    private val clipFile: String? by lazy {
        context?.let { c -> java.io.File(c.cacheDir, "fake_clip.mp4").also { f -> if (!f.exists()) c.assets.open("fake_clip.mp4").use { i -> f.outputStream().use { o -> i.copyTo(o) } } }.toURI().toString() }
    }
    private var kept = 0

    private val cols = mutableListOf(MediaCollection("c1", "Family", "👪", photos.count { "c1" in it.collections }, "p0"), MediaCollection("c2", "Thailand", "🏝️", 0, null),
        MediaCollection("x1", "London · May 2026", null, 71, "p9", thumb(9), auto = true), MediaCollection("x2", "Phuket · 14-21 Jul 2024", null, 188, "p12", thumb(12), auto = true))

    private fun thumb(i: Int): String {
        val bmp = Bitmap.createBitmap(96, 96, Bitmap.Config.ARGB_8888)
        val hue = (i * 37) % 360
        Canvas(bmp).drawRect(0f, 0f, 96f, 96f, Paint().apply { shader = LinearGradient(0f, 0f, 96f, 96f, Color.HSVToColor(floatArrayOf(hue.toFloat(), 0.55f, 0.95f)), Color.HSVToColor(floatArrayOf(((hue + 50) % 360).toFloat(), 0.7f, 0.55f)), Shader.TileMode.CLAMP) })
        val out = ByteArrayOutputStream(); bmp.compress(Bitmap.CompressFormat.PNG, 100, out)
        return "data:image/png;base64," + Base64.encodeToString(out.toByteArray(), Base64.NO_WRAP)
    }

    override suspend fun summary() = MediaSummary("free", 2_000_000_000, if (full) 2_000_000_000 else 1_790_000_000, photos.size, false, listOf(YearCount(2025, 110), YearCount(2024, 40)),
        listOf(PlaceCount("Phuket", "Thailand", 25)), cols.toList(), organizePref = organizePref, counts = counts(), videos = videoLibrary())
    override suspend fun requestUploads(items: List<UploadRequestItem>) = UploadsResponse(items.mapIndexed { i, _ ->
        if (full) return@mapIndexed UploadSlotResult(i, if (i < 3) SlotStatus.Upload else SlotStatus.NoSpace, if (i < 3) "new$i" else null, "https://fake.invalid/up", mapOf("key" to "ok$i"), null, null)
        when (i % 6) {
            2 -> UploadSlotResult(i, SlotStatus.Duplicate, null, null, emptyMap(), "p0", null)
            4 -> UploadSlotResult(i, SlotStatus.Upload, "new$i", "https://fake.invalid/up", mapOf("key" to "fail"), null, null)
            else -> UploadSlotResult(i, SlotStatus.Upload, "new$i", "https://fake.invalid/up", mapOf("key" to "ok$i"), null, null)
        }
    }, 1_790_000_000, 2_000_000_000)
    override suspend fun items(limit: Int, cursor: String?, filter: MediaFilter): MediaPage {
        val all = all(filter.kind).filter { filter.collection == null || filter.collection in it.collections }
        val start = cursor?.toIntOrNull() ?: 0
        val end = minOf(all.size, start + limit)
        // `files/fake_dupes`: every page repeats some ids and photos share a timestamp (what a server hiccup can send), to prove the grids survive it
        val page = all.subList(start, end).let { p -> if (dupes) p + p.take(5) + p.takeLast(3).map { it.copy(taken = p.first().taken) } else p }
        return MediaPage(page, if (end < all.size) end.toString() else null, if (filter.counts) counts(filter.collection) else null)
    }
    override suspend fun item(id: String): MediaPhoto = videos.firstOrNull { it.id == id }?.copy(url = clipFile) ?: photos.first { it.id == id }.let { it.copy(url = it.thumbUrl) }
    override suspend fun keep(clipId: String, taken: String?): KeepResult {
        kotlinx.coroutines.delay(600)
        if (context?.let { java.io.File(it.filesDir, "fake_keep_full").exists() } == true) throw ApiError.LibraryVideo("library_videos_full", "Your videos are full (10 videos). Pro holds more. You can also delete some.", 10, videos.size, "pro")
        kept++
        val v = MediaPhoto("vk$kept", LocalDateTime.now().toString().take(19), java.time.Instant.now().toString(), null, 1920, 1080, 3_000_000L, thumb(60 + kept), emptyList(), kind = MediaKind.Video, duration = 3.0, hasAudio = true, sound = false,
            description = "A new clip from your phone.", lines = listOf("A new clip from your phone."))
        videos.add(0, v)
        return KeepResult(false, v)
    }
    // R253: the library's raw-video routes for `transient: true` (a phone video of any length for ONE Create): a multipart slot of 64 MiB parts, the file arrives, the poll says ready after a few asks
    private var rawCounter = 0
    private val polls = HashMap<String, Int>()
    private fun wholeMode() = runCatching { java.io.File("/data/data/com.videomk.app/files/fake_whole").readText().trim() }.getOrDefault("")
    override suspend fun rawInit(items: List<RawInit>): List<RawSlot> = items.map { r ->
        if (wholeMode() == "full" && r.transient) return@map RawSlot.Refused("transient_full", "Too many videos waiting to be used.")
        val id = "t${++rawCounter}"
        val part = 64L * 1024 * 1024
        val n = maxOf(1, Math.ceil(r.sizeBytes.toDouble() / part).toInt())
        RawSlot.Upload(id, RawPlan.Multipart(part, (1..n).map { RawPartLink(it, "https://fake.invalid/$id/p$it", minOf(part, r.sizeBytes - (it - 1) * part)) }))
    }
    override suspend fun rawComplete(id: String, parts: List<RawPart>): RawPoll = RawPoll(id, RawStatus.Processing)
    override suspend fun rawLinks(id: String): RawSlot = RawSlot.Processing(id)
    override suspend fun rawPoll(ids: List<String>): List<RawPoll> = ids.map { id ->
        if (polls.merge(id, 1, Int::plus)!! < 3) RawPoll(id, RawStatus.Processing)
        else RawPoll(id, RawStatus.Ready, MediaPhoto(id, null, java.time.Instant.now().toString(), null, 1920, 1080, 4_200_000_000L, thumb(77), kind = MediaKind.Video, duration = 1214.0, hasAudio = true, original = true, transient = true))
    }
    override suspend fun delete(ids: List<String>): DeleteResult { photos.removeAll { it.id in ids }; videos.removeAll { it.id in ids }; return DeleteResult(ids.size, 1_700_000_000) }
    override suspend fun search(query: String, limit: Int, drop: List<String>, cursor: String?, kind: MediaKind): SearchResult {
        // `files/fake_search` (R273 screenshots): "slow" (the question runs for a minute: the skeleton), "fail" (it fails: "Try again"), "relaxed" (the server let a place go)
        when (runCatching { java.io.File(context?.filesDir, "fake_search").readText().trim() }.getOrDefault("")) {
            "slow" -> kotlinx.coroutines.delay(60_000)
            "fail" -> { kotlinx.coroutines.delay(400); throw ApiError.Server }
            "relaxed" -> {
                val some = (photos.take(8) + videos.take(2)).sortedByDescending { it.taken ?: it.added }
                return SearchResult(Understood("snow peaks", null, null, emptyList(), listOf(SearchChip("text", "snow peaks")), relaxed = listOf("Switzerland")), some.take(limit), "vector", null, MediaCounts(8, 2, 10))
            }
        }
        val chips = listOf(SearchChip("place", "Thailand"), SearchChip("date", "2025")).filter { it.label !in drop }
        val ph = photos.filter { it.place?.contains("Thailand") == true }; val vi = videos.take(3)
        val items = when (kind) { MediaKind.Photo -> ph; MediaKind.Video -> vi; MediaKind.All -> (ph.take(6) + vi).sortedByDescending { it.taken ?: it.added } }
        return SearchResult(Understood(null, "2025-01-01", "2025-12-31", listOf("Thailand"), chips), items.take(limit), "timeline", null, MediaCounts(ph.size, vi.size, ph.size + vi.size))
    }
    override suspend fun collections() = cols.toList()
    override suspend fun createCollection(name: String, emoji: String?) = MediaCollection("c${cols.size + 1}", name, emoji, 0, null).also { cols += it }
    override suspend fun updateCollection(id: String, name: String?, emoji: String?) = cols.first { it.id == id }.copy(name = name ?: cols.first { it.id == id }.name).also { n -> cols.replaceAll { if (it.id == id) n else it } }
    override suspend fun deleteCollection(id: String) { cols.removeAll { it.id == id } }
    override suspend fun editCollection(id: String, add: List<String>, remove: List<String>) {
        photos.replaceAll { p -> when { p.id in add -> p.copy(collections = (p.collections + id).distinct()); p.id in remove -> p.copy(collections = p.collections - id); else -> p } }
        cols.replaceAll { if (it.id == id) it.copy(count = photos.count { p -> id in p.collections }) else it }
    }

    // smart collections: 842 photos, 14 groups, about 300 photos a call, two seconds each so the progress can be looked at
    private var organizeRemaining = -1
    private val groupNames = listOf("London · Apr 2026" to 214, "Phuket · 14-21 Jul 2024" to 188, "Lisbon · 3-6 Oct 2025" to 96, "London · May 2026" to 71, "Jun 2025" to 52) +
        (1..9).map { "Group $it · Aug 2025" to 20 }
    override suspend fun organizePreview(since: String?): OrganizePreview = OrganizePreview(
        842, 0, 37, "London",
        groupNames.mapIndexed { i, (n, c) -> OrganizeGroup(n, c, i == 0 || i == 3, listOf("p${i * 3}", "p${i * 3 + 1}", "p${i * 3 + 2}")) },
    )
    override suspend fun organizeApply(single: Boolean, since: String?, name: String?, collectionId: String?): OrganizeApplyResult {
        kotlinx.coroutines.delay(2500)
        if (organizeRemaining < 0) organizeRemaining = 842
        val n = minOf(300, organizeRemaining); organizeRemaining -= n
        if (organizeRemaining == 0) {
            organizeRemaining = -1
            if (single) cols.add(0, MediaCollection("s1", name ?: "All", null, 842, "p0", photos[0].thumbUrl, auto = false))
            else for ((i, g) in groupNames.take(3).withIndex()) cols.add(0, MediaCollection("a$i", g.first, null, g.second, "p${i * 3}", photos[i * 3].thumbUrl, auto = true))
        }
        return OrganizeApplyResult(n, organizeRemaining.coerceAtLeast(0), if (organizeRemaining <= 0) 14 else 0, 0, 0, if (single) "s1" else null)
    }
    override suspend fun setOrganizePref(pref: OrganizePref) { organizePref = pref }
    var organizePref = OrganizePref.Ask
}
