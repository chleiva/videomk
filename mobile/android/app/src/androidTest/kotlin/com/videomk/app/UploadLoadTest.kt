package com.videomk.app

import android.content.ContentValues
import android.net.Uri
import android.os.SystemClock
import android.provider.MediaStore
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.uiautomator.By
import androidx.test.uiautomator.Until
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assume
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File

/**
 * R284: the upload load scenario (scripts/upload-load.sh, docs/ANDROID_UPLOAD_PERFORMANCE_2026-11-30.md). Hundreds of REAL files (made by scripts/upload-load-gen.sh, copied into the
 * phone's MediaStore here) go to the same entry point the picker result uses (`RawVideoController.add`, `MediaUploadController.add`) against the debug build's load fakes (no server, no account,
 * USD 0.00), while the grid is scrolled and the tabs are switched and [PerfProbe] records frame times, main-thread stalls, StrictMode violations, heap, GC and CPU.
 * Runs only with `-e load 1`. Arguments: `label` (the report's name), `seconds` (default 120), `count` (default all), `cfg` (fake_load lines separated by `,`), `shots` (a folder name: screenshots at 10 s and 40 s).
 * Files are expected in the app's files/loadmedia (videos) and files/loadphotos (photos), copied there with run-as by scripts/upload-load.sh (an app cannot list a folder adb made on the shared storage).
 */
@RunWith(AndroidJUnit4::class)
class UploadLoadTest {
    private val device get() = Ui.device
    private val args get() = InstrumentationRegistry.getArguments()
    private val app get() = Ui.context.applicationContext as VideoMkApp
    private val seconds get() = args.getString("seconds")?.toIntOrNull() ?: 120
    private val label get() = args.getString("label") ?: "run"
    private fun flag(name: String, content: String? = "") { File(Ui.context.filesDir, name).let { if (content == null) it.delete() else it.writeText(content) } }
    private fun fakeToken(): String {
        val enc = java.util.Base64.getUrlEncoder().withoutPadding()
        return enc.encodeToString("{\"alg\":\"none\"}".toByteArray()) + "." + enc.encodeToString("{\"sub\":\"load-tester\",\"email\":\"load@example.com\",\"exp\":${System.currentTimeMillis() / 1000 + 86400}}".toByteArray()) + ".sig"
    }

    @Before fun setUp() {
        Assume.assumeTrue("the load scenario runs only when asked (-e load 1)", args.getString("load") != null)
        flag("fake_backend"); flag("fake_intake", "ok"); flag("fake_media", ""); flag("fake_videos", "mixed")
        flag("fake_load", (args.getString("cfg") ?: "").split(",").joinToString("\n"))
        for (other in listOf("fake_plan", "fake_deck", "fake_balance", "fake_finish", "fake_making", "fake_many", "fake_empty_home", "fake_social", "fake_consent", "fake_report", "fake_search", "fake_experimental", "fake_whole", "fake_net")) flag(other, null)
        if (args.getString("keepqueue") == null) { File(Ui.context.filesDir, "raw-videos").deleteRecursively(); File(Ui.context.filesDir, "media-queue").deleteRecursively() }
        Ui.context.getSharedPreferences("videomk_create", 0).edit().clear().commit()
        Ui.context.getSharedPreferences("videomk_settings", 0).edit().putBoolean("media_privacy_seen", true).putBoolean("media_select_hint_seen", true).commit()
    }

    private fun launch() { Ui.launch(signedIn = true, tokens = fakeToken() to "") }
    private fun openMedia() { Ui.require("tabMedia", 30_000).click(); Ui.require("mediaSearch", 20_000); Thread.sleep(1200) }

    /** Copies the generated files into the MediaStore (rows owned by this app, so they are readable without a permission) once, and returns their content URIs. */
    private fun mediaUris(video: Boolean, limit: Int): List<Uri> {
        val resolver = Ui.context.contentResolver
        val collection = if (video) MediaStore.Video.Media.EXTERNAL_CONTENT_URI else MediaStore.Images.Media.EXTERNAL_CONTENT_URI
        val folder = if (video) "Movies/vmk-r284" else "Pictures/vmk-r284"
        val src = File(Ui.context.filesDir, if (video) "loadmedia" else "loadphotos")
        val files = (src.listFiles() ?: emptyArray()).sortedBy { it.name }
        check(files.isNotEmpty() || existing0(collection, folder, resolver)) { "no files in $src: run scripts/upload-load.sh push" }
        fun existing(): Map<String, Uri> {
            val m = HashMap<String, Uri>()
            resolver.query(collection, arrayOf(MediaStore.MediaColumns._ID, MediaStore.MediaColumns.DISPLAY_NAME, MediaStore.MediaColumns.RELATIVE_PATH), null, null, null)?.use { c ->
                while (c.moveToNext()) if (c.getString(2)?.startsWith(folder) == true) m[c.getString(1)] = android.content.ContentUris.withAppendedId(collection, c.getLong(0))
            }
            return m
        }
        val have = existing()
        for (f in files) {
            if (f.name in have) continue
            val v = ContentValues().apply {
                put(MediaStore.MediaColumns.DISPLAY_NAME, f.name); put(MediaStore.MediaColumns.MIME_TYPE, if (video) "video/mp4" else "image/jpeg")
                put(MediaStore.MediaColumns.RELATIVE_PATH, folder); put(MediaStore.MediaColumns.IS_PENDING, 1)
            }
            val uri = resolver.insert(collection, v) ?: continue
            resolver.openOutputStream(uri)?.use { o -> f.inputStream().use { it.copyTo(o, 1 shl 20) } }
            resolver.update(uri, ContentValues().apply { put(MediaStore.MediaColumns.IS_PENDING, 0) }, null, null)
            f.delete()   // the MediaStore copy is the one the scenario uses: the phone's disk holds each file once
        }
        val now = existing()
        return now.entries.sortedBy { it.key.hashCode() }.map { it.value }.take(limit)   // a mixed order (the big files are not all first)
    }

    private fun existing0(collection: Uri, folder: String, resolver: android.content.ContentResolver): Boolean =
        resolver.query(collection, arrayOf(MediaStore.MediaColumns.RELATIVE_PATH), null, null, null)?.use { c -> var any = false; while (c.moveToNext()) if (c.getString(0)?.startsWith(folder) == true) { any = true; break }; any } == true

    private fun shot(name: String) {
        val dir = args.getString("shots") ?: return
        val d = File(Ui.context.getExternalFilesDir(null), "looks/$dir").apply { mkdirs() }
        device.takeScreenshot(File(d, "$name.png"))
    }

    /** What a person would do while it uploads: scroll the grid down and up, and every few rounds go to another tab and back. Returns the tab switch times (ms until the Media tab shows again). */
    private var tilesSeen = 0
    private var statusSeen = ""
    private fun drive(secs: Int, tell: (Int) -> Unit = {}): List<Long> {
        val w = device.displayWidth; val h = device.displayHeight
        val end = SystemClock.uptimeMillis() + secs * 1000L
        val t0 = SystemClock.uptimeMillis()
        val switches = ArrayList<Long>()
        val steps = args.getString("steps")?.toIntOrNull() ?: 8   // a fling: about 40 ms from one end to the other
        val down = args.getString("down")?.toIntOrNull() ?: 6; val up = args.getString("up")?.toIntOrNull() ?: 12   // more up than down: a round ends at the top, where the tiles of the add are
        var round = 0; var shot1 = false; var shot2 = false
        val still = args.getString("still") != null   // no scrolling: for looking at the screen
        while (SystemClock.uptimeMillis() < end) {
            if (still) { Thread.sleep(1000); val el = (SystemClock.uptimeMillis() - t0) / 1000; if (el == 3L || el == 8L || el == 20L) shot("still_${el}s"); tilesSeen = maxOf(tilesSeen, device.findObjects(By.res("addingTile")).size); continue }
            repeat(down) { device.swipe(w / 2, (h * 0.85).toInt(), w / 2, (h * 0.20).toInt(), steps); Thread.sleep(300) }
            repeat(up) { device.swipe(w / 2, (h * 0.20).toInt(), w / 2, (h * 0.85).toInt(), steps); Thread.sleep(300) }
            if (round % 3 == 2) {
                (Ui.find("tabVideos", 5000) ?: error("no Videos tab")).click(); Thread.sleep(1500)
                val t = SystemClock.uptimeMillis()
                (Ui.find("tabMedia", 5000) ?: error("no Media tab")).click()
                device.wait(Until.hasObject(By.res("mediaSearch")), 15_000)
                switches.add(SystemClock.uptimeMillis() - t)
            }
            val el = (SystemClock.uptimeMillis() - t0) / 1000
            if (!shot1 && el >= 10) { shot1 = true; shot("a_10s") }
            if (!shot2 && el >= 40) { shot2 = true; shot("b_40s") }
            tell(el.toInt())
            tilesSeen = maxOf(tilesSeen, device.findObjects(By.res("addingTile")).size)
            statusSeen = device.findObject(By.res("addingStatus"))?.contentDescription ?: statusSeen
            round++
        }
        return switches
    }

    private fun queueSnapshot(): JSONObject {
        val o = JSONObject()
        val q = app.container.rawVideos?.queue
        if (q != null) {
            val items = q.items.value
            o.put("raw_items_in_queue", items.size)
            o.put("raw_phases", JSONObject().also { j -> items.groupBy { it.phase.name }.forEach { (k, v) -> j.put(k, v.size) } })
            o.put("queue_stats", JSONObject().put("state_changes", q.stats.mutations.get()).put("saves", q.stats.saves.get()).put("save_ms_total", q.stats.saveNanos.get() / 1e6))
            o.put("raw_batch", q.batch.value.let { JSONObject().put("total", it.total).put("done", it.done).put("failed", it.failed).put("duplicates", it.duplicates).put("active", it.active) })
        }
        app.container.mediaUploads?.queue?.let { pq ->
            val p = pq.progress.value
            o.put("photo_progress", JSONObject().put("total", p.total).put("finished", p.finished).put("uploaded", p.uploaded).put("active", p.active))
        }
        LoadFakeMediaApi.instance?.let { api -> o.put("server_calls", JSONObject().also { j -> api.calls.forEach { (k, v) -> j.put(k, v.get()) } }) }
        LoadFakeUploader.instance?.let { o.put("bytes_accepted_mb", it.acceptedBytes.get() / 1048576.0) }
        return o
    }

    private fun finish(extra: JSONObject) {
        val r = PerfProbe.stop(app, extra)
        println("R284 REPORT " + r.getJSONObject("frames").toString() + " stalls=" + r.getJSONObject("stalls").optString("longest_ms"))
    }

    /** 300+ videos handed to the picker's entry point, then 2 minutes of scrolling and tab switching while they upload. */
    @Test fun videos() {
        val count = args.getString("count")?.toIntOrNull() ?: Int.MAX_VALUE
        val uris = mediaUris(video = true, limit = count)
        launch(); openMedia()
        PerfProbe.start(app, label)
        val t0 = SystemClock.uptimeMillis()
        app.container.rawVideos!!.add(uris)
        val addReturnedMs = SystemClock.uptimeMillis() - t0
        val sw = drive(seconds)
        val extra = queueSnapshot().put("adding_tiles_seen_on_screen_max", tilesSeen).put("adding_status_seen", statusSeen).put("videos_handed_over", uris.size).put("add_call_returned_ms", addReturnedMs).put("tab_switch_ms", JSONArray(sw))
        finish(extra)
    }

    /** Photos: the same, through the photo controller (copy, prepare, hash, queue). */
    @Test fun photos() {
        val count = args.getString("count")?.toIntOrNull() ?: Int.MAX_VALUE
        val uris = mediaUris(video = false, limit = count)
        launch(); openMedia()
        PerfProbe.start(app, label)
        val t0 = SystemClock.uptimeMillis()
        app.container.mediaUploads!!.add(Ui.context.contentResolver, uris)
        val addReturnedMs = SystemClock.uptimeMillis() - t0
        val sw = drive(seconds)
        finish(queueSnapshot().put("photos_handed_over", uris.size).put("add_call_returned_ms", addReturnedMs).put("tab_switch_ms", JSONArray(sw)))
    }

    /** Hands over the videos and waits, so the script can kill the process in the middle of the uploads. */
    @Test fun addAndLeave() {
        val uris = mediaUris(video = true, limit = args.getString("count")?.toIntOrNull() ?: Int.MAX_VALUE)
        launch(); openMedia()
        app.container.rawVideos!!.add(uris)
        Thread.sleep(seconds * 1000L)
        File(Ui.context.getExternalFilesDir(null), "perf").apply { mkdirs() }.resolve("$label.json").writeText(queueSnapshot().put("videos_handed_over", uris.size).toString(2))
    }

    /** After the process was killed: the app opens with the saved queue, the Media tab is scrolled for a while, and the queue is counted again (it must have carried on, not started over). */
    @Test fun resumeAfterKill() {
        launch()
        val t0 = SystemClock.uptimeMillis()
        Ui.require("tabMedia", 30_000).click(); Ui.require("mediaSearch", 20_000)
        val toMedia = SystemClock.uptimeMillis() - t0
        val before = queueSnapshot()
        PerfProbe.start(app, label)
        val sw = drive(seconds)
        finish(queueSnapshot().put("queue_at_open", before).put("open_to_media_tab_ms", toMedia).put("tab_switch_ms", JSONArray(sw)))
    }

    /**
     * What the pieces cost on this device, one by one (the report's "micro costs"): the grid's grouping of N library items with and without a capture date (a raw video has none until the server reads one),
     * one string lookup (`Txt.s`), a 384 px poster decode, and the saved queue's JSON for N items. Written to perf/<label>.json as `micro`.
     */
    @Test fun microCosts() {
        fun median(f: () -> Unit): Double { val t = LongArray(5) { val a = System.nanoTime(); f(); System.nanoTime() - a }; t.sort(); return t[2] / 1e6 }
        val o = JSONObject()
        for (n in listOf(200, 500, 1000, 2000)) {
            val undated = List(n) { i -> com.videomk.app.core.MediaPhoto("v$i", null, "2026-11-30T1${i % 10}:00:00Z", null, 640, 360, 1000L, null, kind = com.videomk.app.core.MediaKind.Video) }
            val dated = List(n) { i -> com.videomk.app.core.MediaPhoto("p$i", "2026-11-${10 + i % 15}T0${i % 10}:00:00", "2026-11-30T10:00:00Z", null, 640, 360, 1000L, null) }
            o.put("group_${n}_items_without_taken_ms", median { com.videomk.app.core.MediaGrouping.group(undated) })
            o.put("group_${n}_items_with_taken_ms", median { com.videomk.app.core.MediaGrouping.group(dated) })
        }
        o.put("txt_s_call_us", median { repeat(1000) { com.videomk.app.core.Txt.s(R.string.app_name) } } * 1000 / 1000)
        val jpg = File(Ui.context.cacheDir, "bench-poster.jpg")
        android.graphics.Bitmap.createBitmap(384, 216, android.graphics.Bitmap.Config.ARGB_8888).also { b -> android.graphics.Canvas(b).drawColor(android.graphics.Color.rgb(90, 40, 160)); jpg.outputStream().use { b.compress(android.graphics.Bitmap.CompressFormat.JPEG, 80, it) } }
        o.put("poster_decode_384px_ms", median { android.graphics.BitmapFactory.decodeFile(jpg.path) })
        val cm = Ui.context.getSystemService(android.content.Context.CONNECTIVITY_SERVICE) as android.net.ConnectivityManager
        o.put("metered_check_binder_us", median { repeat(1000) { cm.isActiveNetworkMetered } } * 1000 / 1000)
        File(Ui.context.getExternalFilesDir(null), "perf").apply { mkdirs() }.resolve("$label.json").writeText(o.toString(2))
        println("R284 MICRO $o")
    }
}
