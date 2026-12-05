package com.videomk.app.ui

import android.app.Application
import android.content.ContentResolver
import android.graphics.Bitmap
import android.net.Uri
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.runtime.snapshots.SnapshotStateList
import androidx.compose.runtime.mutableStateListOf
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.videomk.app.DebugHooks
import com.videomk.app.core.VideoCap
import com.videomk.app.core.ConfirmPhase
import com.videomk.app.core.ConfirmState
import com.videomk.app.core.ReviewCredits
import com.videomk.app.core.Brief
import com.videomk.app.core.CreateCapsule
import com.videomk.app.core.CreateCapsule.Event as E
import com.videomk.app.core.CreateSubmit
import com.videomk.app.core.DeckApi
import com.videomk.app.core.ClipApi
import com.videomk.app.core.MediaVideoRequests
import com.videomk.app.core.ClipController
import com.videomk.app.core.ClipEntry
import com.videomk.app.core.ClipPhase
import com.videomk.app.core.ClipUploader
import com.videomk.app.core.VideoPick
import com.videomk.app.data.AndroidClipMedia
import com.videomk.app.core.DeckAttachment
import com.videomk.app.core.DeckJourney
import com.videomk.app.core.DeckOptions
import com.videomk.app.core.DeckPick
import com.videomk.app.core.DeckReady
import com.videomk.app.core.DeckState
import com.videomk.app.core.DeckUploader
import com.videomk.app.core.Txt
import com.videomk.app.core.CapsLoader
import com.videomk.app.core.CapsNotice
import com.videomk.app.core.CapsPhase
import com.videomk.app.core.CapsProblem
import com.videomk.app.R
import com.videomk.app.core.CreateOptions
import com.videomk.app.core.PhotoIntake
import com.videomk.app.core.PlatformChip
import com.videomk.app.core.CreatePlatforms
import com.videomk.app.core.PickedCache
import com.videomk.app.core.PickedSource
import com.videomk.app.core.PhotoLimits
import com.videomk.app.core.prepareInOrder
import com.videomk.app.core.DictationEngine
import com.videomk.app.data.DictationController
import com.videomk.app.data.MediaRecorderClip
import com.videomk.app.core.BetterDictationEngine
import com.videomk.app.core.BetterDictationRules
import com.videomk.app.core.DictationService
import com.videomk.app.core.Answer
import com.videomk.app.core.ApiError
import com.videomk.app.core.Capabilities
import com.videomk.app.core.CreateDefaults
import com.videomk.app.core.CreateErrors
import com.videomk.app.core.CreatePrefs
import com.videomk.app.core.CreateStop
import com.videomk.app.core.IntakeApi
import com.videomk.app.core.IntakeCheck
import com.videomk.app.core.IntakeRequest
import com.videomk.app.core.IntakeResult
import com.videomk.app.core.QuestionFlow
import com.videomk.app.core.SubmitOutcome
import com.videomk.app.core.MediaPhoto
import com.videomk.app.core.PhotoMeta
import com.videomk.app.data.PhotoExif
import com.videomk.app.data.PhotoPrep
import com.videomk.app.data.PhotoSettings
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import java.io.File
import java.util.UUID

/** What the grid sheet's "Remove N" took out of the draft, so Undo can put it back exactly where it was; the clips are only hidden until [ComposerViewModel.commitRemoval]. */
class RemovedBatch(val epoch: Int, val photos: List<Pair<Int, AttachedPhoto>>, val library: List<Pair<Int, MediaPhoto>>, val libraryChoices: Map<String, com.videomk.app.core.LibraryChoice>, val clipIds: List<String>, val wholeIds: List<String> = emptyList()) {
    val count: Int get() = photos.size + library.size + clipIds.size + wholeIds.size
}

/**
 * One attached phone photo (R249): the prepared JPEG is a FILE in the draft folder ([file], [bytes] long), never a byte array held in memory; what stays in memory is the small preview.
 * Its upload state lives in the composer's [com.videomk.app.core.PhotoUploadQueue].
 */
class AttachedPhoto(val id: String = UUID.randomUUID().toString(), val thumbnail: Bitmap?, val meta: PhotoMeta? = null, val file: File? = null, val bytes: Long = 0)

/** What the composer hands over when the user sends: the text, the photos (files of the draft, with the server id of every one that is already up and what was read from its original) and the price the person was shown. */
class Outgoing(val brief: String, val photos: List<com.videomk.app.core.QueueInput>, val libraryIds: List<String> = emptyList(), val deckId: String? = null, val deckTitle: String? = null, val dictationIds: List<String> = emptyList(), val clipIds: List<String> = emptyList(), val libraryChoices: Map<String, com.videomk.app.core.LibraryChoice> = emptyMap(), val restore: com.videomk.app.core.RestoreSnapshot = com.videomk.app.core.RestoreSnapshot(), val priceToken: String? = null,
    /** R253 (C3b): phone videos the request must still wait for (being cut, uploaded or prepared, or failed), how many phone videos it has in all, and the server's time estimate from the quote (seconds). */
    val waits: List<com.videomk.app.core.MediaWait> = emptyList(), val phoneVideos: Int = 0, val etaSeconds: Double? = null,
    /** R287: the saved request this one replaces ("Edit and send again" on a failed card): the app deletes it once this request is saved. */
    val replaces: String? = null)

/**
 * Everything about the video being composed: the text, the length and look, the attached photos (up to 100) and dictation.
 * Lives in the ViewModelStore, so a rotation keeps the half-typed brief, the photos and a running dictation.
 */
private const val OWN_MEDIA_KEY = "default"
/** R257: how long "Edit and send again" waits for the server's draft before it falls back to what this app session remembers. */
private const val DRAFT_WAIT_MILLIS = 15_000L
/** ... and the longest "Edit and send again" holds Create back beyond its asks (R287: the asks have their own limit that grows with the number of items, see RestoreLimits). */
private const val RESTORE_SLACK_MILLIS = 30_000L

class ComposerViewModel(app: Application) : AndroidViewModel(app) {
    var text by mutableStateOf("")
    private var optionsState by mutableStateOf(CreateOptions())
    /** What Create will send. While a template is chosen, a change of a setting the template governs is remembered as the PERSON's (HARD) choice: see [com.videomk.app.core.TemplateRules.changed]. */
    var options: CreateOptions
        get() = optionsState
        set(v) { optionsState = trackTemplate(optionsState, v) }
    val photos: SnapshotStateList<AttachedPhoto> = mutableStateListOf()
    /** R249: where the prepared JPEGs of the draft live (files, not memory) and where the queue saves what it knows, so a killed app finds its draft photos and the ids the server gave them. */
    private val draftDir = File(app.filesDir, "create_draft")
    /** The state of every photo's upload (Compose state: the strip and the grid read it through [items]). */
    var photoStates by mutableStateOf<Map<String, com.videomk.app.core.PhotoUp>>(emptyMap())
        private set
    /** The network rule shared with the clips and the saved requests (null in a build that has none: tests, previews). */
    private val uploadGate: com.videomk.app.core.UploadGate? = runCatching { (app as? com.videomk.app.VideoMkApp)?.container?.uploadGate }.getOrNull()
    private val gateOrLocal: com.videomk.app.core.UploadGate = uploadGate ?: com.videomk.app.core.UploadGate({ com.videomk.app.core.UploadNet(online = true, metered = false) })
    /** Debug and tests only: another way to send a photo (the fake server). */
    var photoSenderOverride: (suspend (ByteArray) -> String)? = null
    private suspend fun sendPhoto(bytes: ByteArray): String {
        photoSenderOverride?.let { return it(bytes) }
        val backend = (getApplication<Application>() as? com.videomk.app.VideoMkApp)?.container?.backend ?: throw ApiError.Unauthorized
        return backend.uploadPhotos(listOf(bytes)) { _, _ -> }.single()
    }
    val photoQueue = com.videomk.app.core.PhotoUploadQueue(
        scope = viewModelScope, send = ::sendPhoto, gate = gateOrLocal, onChange = { photoStates = it }, journal = com.videomk.app.core.FilePhotoJournal(draftDir, ::accountId), io = Dispatchers.IO,
    )
    /** The signed-in account's id, null when nobody is (or the session store is not open yet): a draft belongs to the account that made it. */
    private fun accountId(): String? = runCatching { (getApplication<Application>() as? com.videomk.app.VideoMkApp)?.container?.auth?.userId }.getOrNull()
    /** One counter across photos, My media items and videos: the order they were attached in (R249). */
    private var attachSeq = 0L
    private val seqs = HashMap<String, Long>()
    /** Reserves [n] places in the order attached, for a pick whose items are added by different paths (photos, videos). */
    fun reserveSeqs(n: Int): List<Long> = List(n) { ++attachSeq }
    private fun seqOf(id: String): Long = seqs.getOrPut(id) { ++attachSeq }

    // ---- R253: phone videos longer than the light threshold go up WHOLE (transient My media upload) and the server understands them; the app scope owns the uploads, so they outlive this screen
    private val container: com.videomk.app.AppContainer? = runCatching { (app as? com.videomk.app.VideoMkApp)?.container }.getOrNull()
    private val wholeController: com.videomk.app.data.RawVideoController? get() = runCatching { container?.wholeVideos }.getOrNull()
    /** The ids of the whole videos of THIS draft, in the order attached (their state lives in the app's whole-video queue). */
    private val draftWhole = ArrayList<String>()
    /** R357: the content identity of each whole video of the draft (by item id), so the same recording is never attached twice (the clips check these too). */
    private val wholeIdentities = com.videomk.app.core.TrayIdentities()
    private fun wholeLive(): Set<String> = draftWhole.filter { it !in wholeHidden }.toSet()
    /** One small note under the strip: how many repeats were skipped (clips and whole videos together). */
    private fun announceDuplicates() {
        val n = clipper.duplicatesSkipped + wholeIdentities.skipped
        if (n > 0) showNotice(getApplication<Application>().resources.getQuantityString(R.plurals.attach_duplicates_skipped, n, n))
    }
    private val wholeHidden = LinkedHashSet<String>()
    /** The whole videos of the draft as the queue shows them now (not the ones waiting for their Undo window to end). */
    var wholeItems by mutableStateOf<List<com.videomk.app.core.RawItem>>(emptyList())
        private set
    private fun refreshWhole() {
        val all = wholeController?.queue?.items?.value.orEmpty().associateBy { it.id }
        wholeItems = draftWhole.filter { it !in wholeHidden }.mapNotNull { all[it] }
    }
    /** Videos that go up whole and still count towards the cap (a failed one that cannot be retried does not). */
    private val wholeCount: Int get() = wholeItems.count { it.phase != com.videomk.app.core.RawPhase.Failed || it.failure?.problem?.retry == true }
    /** Bumps when dictation wants the text field focused (the keyboard's own mic is the fallback). */
    var focusRequests by mutableIntStateOf(0)
        private set

    /** "Better dictation" (Pro and Max) wraps the phone's own recognizer, which stays the live preview and the fallback. The Create screen talks to [dictation] only. */
    private val dictationDir = java.io.File(app.cacheDir, "dictation").also { dir -> runCatching { dir.listFiles()?.forEach { it.delete() } } }   // an app start removes a clip a crashed session left
    private val betterPrefs = app.getSharedPreferences("better_dictation", android.content.Context.MODE_PRIVATE)
    private var dictationService: DictationService? = null
    /** The switch in Options (default on): the paid dictation is used when the plan has it and this is on. */
    var betterDictationOn by mutableStateOf(runCatching { betterPrefs.getBoolean(BetterDictationRules.PREFERENCE_KEY, true) }.getOrDefault(true))
        private set
    fun setBetterDictation(on: Boolean) { betterDictationOn = on; runCatching { betterPrefs.edit().putBoolean(BetterDictationRules.PREFERENCE_KEY, on).apply() } }
    /** R194 "Only use my media": on by default; the person's last explicit choice is remembered as the next default (shown only while something of their own is attached). */
    private val ownMediaPrefs = app.getSharedPreferences("own_media_only", android.content.Context.MODE_PRIVATE)
    var ownMediaOnly by mutableStateOf(runCatching { ownMediaPrefs.getBoolean(OWN_MEDIA_KEY, true) }.getOrDefault(true))
        private set
    fun chooseOwnMediaOnly(on: Boolean) { ownMediaOnly = on; touchTemplate("own_media_only"); runCatching { ownMediaPrefs.edit().putBoolean(OWN_MEDIA_KEY, on).apply() } }
    /** The real call (null in a build without a server): without it the mic is the phone's own. */
    fun attachDictationService(service: DictationService?) { dictationService = service }

    /** R291: from Android 13 ONE capture feeds both the clip and the phone's recognizer (live text); before that, today's two clients of the microphone. */
    private val nativeDictation = DictationController(app)
    private val clipRecorder: com.videomk.app.core.ClipRecorder = if (android.os.Build.VERSION.SDK_INT >= com.videomk.app.core.RecognizerAudio.MIN_SDK) com.videomk.app.data.AudioRecordClip().also { nativeDictation.audioFeed = it } else MediaRecorderClip(app)
    val better = BetterDictationEngine(
        native = nativeDictation, recorder = clipRecorder, scope = viewModelScope, tempDir = { dictationDir },
        service = { dictationService }, caps = { caps.dictation }, preferred = { betterDictationOn }, language = { Txt.localeTag },
    ).also { d ->
        d.onText = { text = it }
        d.textProvider = { text }
        d.onKeyboardFallback = { focusRequests++ }
        d.consent = { container?.aiConsent?.isGranted ?: true }   // R269: a recording goes to the speech provider only after the person agreed
    }
    val dictation: DictationEngine get() = better

    /** Photos being prepared in the current batch (the "Preparing N of M" text) and how many of them are finished. */
    var preparing by mutableIntStateOf(0)
        private set
    var prepared by mutableIntStateOf(0)
        private set
    /** A short message about the last selection (photos left out, photos that couldn't be read). Cleared by the next selection or send. */
    var notice by mutableStateOf<String?>(null)
        private set

    var copied by mutableIntStateOf(0)
        private set
    private val cacheRoot = java.io.File(app.cacheDir, "picked")
    private val cache = PickedCache(java.io.File(cacheRoot, "session")).also { PickedCache.cleanLeftovers(cacheRoot) }   // an app start removes what a crashed session left
    private val settings = PhotoSettings(app)
    private val copyLock = kotlinx.coroutines.sync.Mutex()
    private var unreadable = 0
    private val prepLock = kotlinx.coroutines.sync.Mutex()   // batches queue up, so at most PREP_PARALLELISM photos are ever in flight

    /** The capabilities were read at least once this session. */
    val capsRead: Boolean get() = capsLoaded && caps.fromServer
    val loading: Int get() = preparing - prepared
    /** Photos picked from My media (they count towards the same 100 as the phone's photos). */
    val library: SnapshotStateList<MediaPhoto> = mutableStateListOf()
    val totalPhotos: Int get() = photos.size + loading + library.size
    /** Clips picked from the phone (not the failed ones). */
    val clipCount: Int get() = clips.count { it.phase !is com.videomk.app.core.ClipPhase.Failed }
    /** Photos AND videos in this video: ONE total (R230). `totalPhotos` already holds the library's photos and videos; the phone's clips and whole videos are added here. */
    val attachedTotal: Int get() = totalPhotos + clipCount + wholeCount
    val remaining: Int get() = maxOf(0, PhotoLimits.MAX_PHOTOS - attachedTotal)
    /** The most My media items (photos and videos) the picker may hold right now: what is left for them, counting the ones already chosen. */
    val libraryRoom: Int get() = maxOf(0, PhotoLimits.MAX_PHOTOS - photos.size - loading - clipCount - wholeCount)

    /** The picker's answer: exactly this selection replaces the library photos (never beyond the 100 total). */
    fun setLibrary(list: List<MediaPhoto>) {
        if (list.isNotEmpty()) attachment.photosChosen()
        // photos, clips from the phone and library items share ONE total (R230): what does not fit is left out, said in plain words with the real number
        val picked = list.distinctBy { it.id }
        val kept = picked.take(libraryRoom)
        if (kept.size < picked.size) { notice = VideoCap.message(); if (planCapped()) nudgePhotoCap() }
        library.clear(); library.addAll(kept); libraryClipper.sync(library.toList())
    }

    /** What the My media picker shows as already chosen: the library items of the strip. */
    fun libraryChosen(): List<MediaPhoto> = library.toList()

    /** Videos in this video: clips from the phone (not the failed ones) and videos from the library. The one number the cap and the counter read. */
    val videoCount: Int get() = clips.count { it.phase !is com.videomk.app.core.ClipPhase.Failed } + library.count { it.isVideo } + wholeCount

    /** "Make a video from this": adds to the library photos already chosen. */
    fun addLibrary(list: List<MediaPhoto>) { setLibrary(library + list) }

    fun removeLibrary(id: String) { library.removeAll { it.id == id }; libraryClipper.sync(library.toList()) }

    fun requestFocus() { focusRequests++ }

    /** The Add photos sheet is open (null: closed). [tab] 0 is This phone, 1 is My media. */
    class AddPhotosRequest(val tab: Int)
    var addPhotosRequest by mutableStateOf<AddPhotosRequest?>(null); private set
    fun openAddPhotos(tab: Int?) { addPhotosRequest = AddPhotosRequest(tab ?: 0) }
    fun closeAddPhotos() { addPhotosRequest = null }
    /** R543: the plan's number of photos and videos in one video is below what a higher plan allows (the server's `plan_max_photos` under `max_photos`). */
    fun planCapped(): Boolean = caps.fromServer && caps.planMaxPhotos?.let { it < caps.maxPhotos } == true
    /** R543: tell the person plainly that more photos and videos need a higher plan, and offer the way (the plan named is the server's own `locked` answer). */
    fun nudgePhotoCap() { notice = null; com.videomk.app.core.UpgradeNudges.show(com.videomk.app.core.UpgradeNudge.reasonFor(com.videomk.app.core.LimitKind.Photos, caps.plans.plan, number = PhotoLimits.MAX_PHOTOS)) }
    fun flagLimit() { if (planCapped()) nudgePhotoCap() else notice = com.videomk.app.core.AddPhotosLogic.LIMIT_MESSAGE }

    /** A tapped example prompt: fills the field and the length, keeps the cursor in the field, never sends. */
    fun useExample(text: String, minutes: Double?) {
        this.text = text
        if (minutes != null) options = options.copy(minutes = minutes)
        requestFocus()
    }

    fun applyDebugDefaults(minutes: Double?) { if (minutes != null) options = options.copy(minutes = minutes) }

    /** R352: the original of a picked photo (its place included) when the person allowed it; else the picked URI itself. */
    private fun originalFor(uri: Uri): Uri = com.videomk.app.data.MediaOriginal.forReading(getApplication(), uri)

    fun addPhotos(resolver: ContentResolver, uris: List<Uri>, order: List<Long>? = null) =
        enqueue(uris, PickedSource { uri -> com.videomk.app.core.PickedRead.open(listOf({ resolver.openInputStream(originalFor(uri)) }, { resolver.openInputStream(uri) })) }, order) { uri -> com.videomk.app.data.MediaFacts.query(resolver, uri) }   // R296: the gallery's date and the file name, asked while the pick's grant is valid

    fun addPhotoFiles(paths: List<String>) =
        enqueue(paths, PickedSource { path -> java.io.FileInputStream(path) }, null)

    /**
     * Keeps the first selected photos that fit in the room left and tells how many were left out. Then, at once (the gallery's read grant is only
     * valid for a while), each original is streamed into a private cache file a couple at a time; after that the files are prepared a couple at a
     * time off the main thread, each source file deleted as soon as its photo is prepared. Only the prepared JPEG and a small preview are kept.
     */
    private fun <T> enqueue(items: List<T>, source: PickedSource<T>, order: List<Long>?, factsOf: ((T) -> com.videomk.app.data.PickedFacts)? = null) {
        if (items.isNotEmpty()) attachment.photosChosen()   // photos and a presentation are different stories: the last choice wins
        val plan = PhotoIntake.plan(items.size, remaining)
        if (items.isEmpty()) return
        notice = if (plan.leftOut > 0) PhotoIntake.leftOutMessage(plan.leftOut) else null
        if (plan.leftOut > 0 && planCapped()) nudgePhotoCap()   // R543
        if (plan.accepted == 0) return
        val batch = items.take(plan.accepted)
        val places = order?.take(plan.accepted) ?: reserveSeqs(batch.size)   // the place of every photo in the order attached is taken now, before the slow work
        if (loading == 0) { preparing = 0; prepared = 0; copied = 0; unreadable = 0 }
        preparing += batch.size
        reportPreparing()
        viewModelScope.launch {
            val files = ArrayList<Pair<java.io.File?, com.videomk.app.data.PickedFacts?>>(batch.size)
            copyLock.withLock {
                prepareInOrder(batch, PhotoLimits.PREP_PARALLELISM, prepare = { item -> withContext(Dispatchers.IO) { cache.copy(item, source) to factsOf?.let { q -> runCatching { q(item) }.getOrNull() } } }) { _, f ->
                    files += f; copied += 1
                }
            }
            prepLock.withLock { prepareInOrder(
                files, PhotoLimits.PREP_PARALLELISM,
                prepare = { (f, facts) ->
                    withContext(Dispatchers.Default) {
                        if (f == null) null else try {
                            val policy = settings.policy
                            // R296: EXIF first (date and its zone), then the gallery's date taken, then the date in the file name: what the server's one rule trusts, in its order
                            val meta = (PhotoExif.read(f, policy) ?: PhotoMeta()).withFallbacks(facts?.dateTakenMs, facts?.name, policy).takeIf { !it.isEmpty }.also { m -> com.videomk.app.DebugHooks.note("photo", "answer=${when { m == null -> "none"; m.taken != null -> "exif tz=${m.tz != null}"; m.gallery != null -> "gallery"; m.name != null -> "name"; else -> "place only" }}") }   // from the original, before the pixels are re-encoded without any metadata
                            // R249: the prepared JPEG goes to a FILE of the draft at once (never kept as a byte array: 500 photos used to hold 100 to 500 MB), then it is on the upload queue
                            PhotoPrep.jpeg(f.readBytes())?.let { jpeg ->
                                val id = UUID.randomUUID().toString()
                                draftDir.mkdirs()
                                val out = File(draftDir, "$id.jpg")
                                out.writeBytes(jpeg)
                                AttachedPhoto(id = id, thumbnail = PhotoPrep.thumbnail(jpeg), meta = meta, file = out, bytes = jpeg.size.toLong())
                            }
                        } catch (e: Exception) { null } finally { f.delete() }
                    }
                },
            ) { i, photo ->
                if (photo != null && photos.size < PhotoLimits.MAX_PHOTOS) { places.getOrNull(i)?.let { seqs[photo.id] = it }; photos.add(photo); photoQueue.add(com.videomk.app.core.DraftPhoto(photo.id, photo.file!!, photo.bytes, photo.meta)) }
                else { photo?.file?.delete(); unreadable++ }
                prepared += 1
                reportPreparing()
                if (loading == 0) {
                    if (unreadable > 0) notice = listOfNotNull(notice, PhotoIntake.unreadableMessage(unreadable)).joinToString(" ")
                    cleanupIfIdle()
                }
            } }
        }
    }

    /** The photos still being prepared count towards "a lot still to send" at an estimated size, so mobile data holds a big pick from its first photo (spec 3.6). */
    private fun reportPreparing() { gateOrLocal.report(com.videomk.app.core.PhotoUploadQueue.PREPARING_KEY, loading.coerceAtLeast(0) * com.videomk.app.core.PhotoUploadQueue.ESTIMATED_PHOTO_BYTES) }

    /** Copying counts as half of preparing a photo, so the number moves from the first copy on. */
    val preparingText: String get() = PhotoIntake.preparingText((copied + prepared) / 2, preparing)

    private fun cleanupIfIdle() { if (loading == 0) cache.endSession() }

    fun removePhoto(id: String) { photos.removeAll { it.id == id }; photoQueue.remove(id); cleanupIfIdle() }

    /** R228: removes the photos (phone and My media) with these ids in one go (the grid's "Remove selected"). */
    fun removePhotoIds(ids: Set<String>) {
        if (ids.isEmpty()) return
        photos.removeAll { it.id in ids }
        ids.forEach { photoQueue.remove(it) }   // its upload stops and its file goes
        setLibrary(library.filter { it.id !in ids })
        cleanupIfIdle()
    }

    /** A prepared JPEG that is not a file yet ("Edit and send again" brings the photos of a request back): it becomes a file of the draft and goes on the upload queue like any other. */
    private fun addPrepared(jpeg: ByteArray, meta: PhotoMeta?) {
        val id = UUID.randomUUID().toString()
        draftDir.mkdirs()
        val out = File(draftDir, "$id.jpg")
        if (!runCatching { out.writeBytes(jpeg) }.isSuccess) return
        seqs[id] = ++attachSeq
        photos.add(AttachedPhoto(id = id, thumbnail = PhotoPrep.thumbnail(jpeg), meta = meta, file = out, bytes = jpeg.size.toLong()))
        photoQueue.add(com.videomk.app.core.DraftPhoto(id, out, jpeg.size.toLong(), meta))
    }

    /**
     * R249: a killed app finds its draft photos again (the files of the draft folder and the journal beside them): they come back in their old order, the ones the server already has are done,
     * the others go up again. Files nobody remembers (a crash before the journal was written) are removed. The words, options and the My media items are not part of this.
     */
    private var draftRestored = false
    private fun restoreDraft() {
        if (draftRestored) return
        viewModelScope.launch {
            // only for a known account (the draft of another account is removed, never sent); with nobody signed in yet this is tried again when Create opens
            val me = withContext(Dispatchers.IO) { accountId() } ?: return@launch
            if (draftRestored) return@launch
            draftRestored = true
            if (hasDraft) return@launch   // R373: this run already holds a draft of its own: an older one is never mixed into it
            val saved = withContext(Dispatchers.IO) { com.videomk.app.core.FilePhotoJournal(draftDir) { me }.load().filter { it.file.isFile && it.file.length() > 0 } }
            val meta = readMeta()
            val whole = untakenWholeIds()
            // R373: text, attachments and options come back TOGETHER (a young draft the person left) or not at all: the old files are removed and the uploads stop
            if (com.videomk.app.core.DraftPolicy.restoreAll(meta, clock(), saved.size + whole.size)) {
                cold = ColdDraft(saved.take(PhotoLimits.MAX_PHOTOS), whole, meta!!)
                draftLeftAt = meta.leftAt
                if (createOpen) draftOffer = true
            } else dropColdFiles(saved.map { it.file.name }.toSet(), whole)
        }
    }

    /** R373: a draft left before the app was killed, found on the phone and waiting for the person's "Continue" (nothing of it is attached until then). */
    private class ColdDraft(val photos: List<com.videomk.app.core.DraftPhoto>, val whole: List<String>, val meta: com.videomk.app.core.DraftMeta)
    private var cold: ColdDraft? = null
    private val draftPrefs = app.getSharedPreferences("create_draft_meta", android.content.Context.MODE_PRIVATE)
    private fun readMeta(): com.videomk.app.core.DraftMeta? = runCatching { com.videomk.app.core.DraftMeta.fromJson(draftPrefs.getString("meta", null)) }.getOrNull()
    private fun writeMeta(m: com.videomk.app.core.DraftMeta?) { runCatching { draftPrefs.edit().apply { if (m == null) remove("meta") else putString("meta", m.toJson()) }.apply() } }
    /** Tests only: the clock the 30-minute rule reads. */
    var clock: () -> Long = { System.currentTimeMillis() }

    /** Removes what an unwanted older draft left: its photo files (the journal goes with the queue), and its whole videos stop uploading. */
    private fun dropColdFiles(known: Set<String>, whole: List<String>) {
        viewModelScope.launch {
            withContext(Dispatchers.IO) { draftDir.listFiles()?.filter { f -> f.name != "journal.json" && photos.none { it.file == f } }?.forEach { runCatching { it.delete() } } }
            if (photos.isEmpty()) photoQueue.clear()
            for (id in whole) wholeController?.queue?.remove(id)
            writeMeta(null)
        }
    }

    private fun untakenWholeIds(): List<String> {
        val q = wholeController?.queue?.items?.value.orEmpty()
        if (q.isEmpty()) return emptyList()
        val jobs = runCatching { container?.createQueue?.jobs().orEmpty() }.getOrDefault(emptyList())
        val taken = jobs.flatMap { j -> j.waits.filter { it.kind == com.videomk.app.core.MediaWait.Kind.Whole }.map { it.id } }.toSet()
        val used = jobs.flatMap { it.library }.toSet()
        return q.filter { !(it.id in taken || it.id in draftWhole || (it.libId != null && it.libId in used)) }.map { it.id }
    }

    // ---- R373: when a draft may come back (core/DraftPolicy.kt)
    /** When the person left the draft without sending (null: nobody left it). */
    private var draftLeftAt: Long? = null
    /** True while Create is the screen in front. */
    private var createOpen = false
    /** The calm banner "Continue your draft?" shows while this is true; the draft is neither restored nor dropped until the person answers. */
    var draftOffer by mutableStateOf(false)
        private set

    /** The person leaves Create (close, or the app goes to the background) with the draft unsent: it starts to age. An unanswered banner does not renew the age. */
    fun markLeft() {
        if (draftOffer) return
        if (!hasDraft) { draftLeftAt = null; writeMeta(null); return }
        val at = clock()
        draftLeftAt = at
        writeMeta(com.videomk.app.core.DraftMeta(at, text, runCatching { CreatePrefs.of(options).toJson() }.getOrNull()))
        createOpen = false
    }

    /** The app came back to Create: the draft is in use again and does not age. */
    fun markReturned() { if (!draftOffer) { draftLeftAt = null; writeMeta(null) }; createOpen = true }

    /** "Continue": the left draft is back whole (words, attachments, options). */
    fun continueDraft() {
        draftOffer = false
        val c = cold; cold = null
        if (c != null) {
            text = c.meta.text
            c.meta.optionsJson?.let { j -> CreatePrefs.fromJson(j)?.let { storedPrefs = it; options = startOptions(); touched = true } }
            viewModelScope.launch {
                for (e in c.photos) {
                    if (photos.any { it.id == e.id }) continue
                    val thumb = withContext(Dispatchers.Default) { runCatching { PhotoPrep.thumbnail(e.file.readBytes()) }.getOrNull() }
                    seqs[e.id] = ++attachSeq
                    photos.add(AttachedPhoto(id = e.id, thumbnail = thumb, meta = e.meta, file = e.file, bytes = e.file.length()))
                    photoQueue.add(e.copy(bytes = e.file.length()))
                }
                restoreWhole(); ensureWholeIdentities()
            }
        }
        draftLeftAt = null; writeMeta(null); createOpen = true
    }

    /** "Start new": the left draft goes (silently, with its files and uploads) and Create is clean. */
    fun startNewDraft() { dropDraft(); resetOptions() }

    /** Removes every trace of a draft: memory, files, uploads, the remembered age. */
    private fun dropDraft() {
        val c = cold; cold = null
        discardDraft()
        if (c != null) dropColdFiles(c.photos.map { it.file.name }.toSet(), c.whole)
        draftOffer = false; draftLeftAt = null; writeMeta(null)
    }

    private fun resetOptions() {
        touched = false; lengthChosen = false; lengthPick = null
        options = startOptions()
        deck.ready?.let { options = DeckOptions.onReady(options, it) }
    }

    /** Create opens WITH something (a pick from My media, a remix, "Edit and send again", an example): it always starts from a clean draft. */
    fun startFresh(stored: CreatePrefs?) { dropDraft(); openCreate(stored) }

    /**
     * R253: whole videos survive a killed app in the app's queue (their upload carries on from the last part). The ones no saved request has taken are this draft's again, in their old order (the queue keeps the
     * order they were added in); the ones a request waits for or has taken are not.
     */
    /** R357: a whole video of the draft that has no identity yet (restored from the app's queue after a restart) gets one from its file. */
    private fun ensureWholeIdentities() {
        val res = getApplication<Application>().contentResolver
        for (w in wholeItems) {
            if (wholeIdentities.has(w.id)) continue
            wholeIdentities.remember(w.id, com.videomk.app.core.ContentIdentity.of(w.size) { runCatching { res.openInputStream(Uri.parse(w.uri)) }.getOrNull() })
        }
    }

    private fun restoreWhole() {
        val q = wholeController?.queue?.items?.value.orEmpty()
        if (q.isEmpty()) return
        val jobs = runCatching { container?.createQueue?.jobs().orEmpty() }.getOrDefault(emptyList())
        val taken = jobs.flatMap { j -> j.waits.filter { it.kind == com.videomk.app.core.MediaWait.Kind.Whole }.map { it.id } }.toSet()
        val used = jobs.flatMap { it.library }.toSet()
        for (it in q) {
            if (it.id in taken || it.id in draftWhole || (it.libId != null && it.libId in used)) continue
            seqs[it.id] = ++attachSeq; draftWhole += it.id
        }
        refreshWhole()
    }

    /**
     * Every attached photo and video as ONE list (R245): phone photos, then My media items (photos and videos), then the phone's videos. The strip, the counter and the grid sheet all read this.
     * (Within a kind the order is the order added; across kinds it is not yet the exact order of attaching.)
     */
    val items: List<com.videomk.app.core.AttachedItem> get() {
        val out = ArrayList<com.videomk.app.core.AttachedItem>(photos.size + library.size + clips.size)
        val states = photoStates
        for (p in photos) out += com.videomk.app.core.AttachedItem(p.id, com.videomk.app.core.ItemKind.Photo, com.videomk.app.core.ItemOrigin.PhonePhoto, photoItemState(states[p.id]), seq = seqOf(p.id))
        for (m in library.distinctBy { it.id }) out += if (m.isVideo) com.videomk.app.core.AttachedItem(m.id, com.videomk.app.core.ItemKind.Video, com.videomk.app.core.ItemOrigin.LibraryVideo, seconds = m.duration, seq = seqOf(m.id))
            else com.videomk.app.core.AttachedItem(m.id, com.videomk.app.core.ItemKind.Photo, com.videomk.app.core.ItemOrigin.LibraryPhoto, seq = seqOf(m.id))
        for (c in clips) out += com.videomk.app.core.AttachedItem(c.id, com.videomk.app.core.ItemKind.Video, com.videomk.app.core.ItemOrigin.PhoneVideo, clipItemState(c), seconds = c.durationMs?.let { it / 1000.0 }, seq = c.seq ?: seqOf(c.id))
        for (w in wholeItems) out += com.videomk.app.core.AttachedItem(w.id, com.videomk.app.core.ItemKind.Video, com.videomk.app.core.ItemOrigin.PhoneVideo, wholeItemState(w), seconds = w.durationMs?.let { it / 1000.0 }, seq = seqOf(w.id))
        return com.videomk.app.core.CreateAttach.inAttachOrder(out)
    }

    /** A phone photo's tile: nothing once it is up, a bar while it goes, a dimmed tile while it waits, the Wi-Fi or connection mark when the network rule holds it, the red ring when it did not upload. */
    private fun photoItemState(s: com.videomk.app.core.PhotoUp?): com.videomk.app.core.ItemState = when (s) {
        null, is com.videomk.app.core.PhotoUp.Done -> com.videomk.app.core.ItemState.Ready
        com.videomk.app.core.PhotoUp.Queued -> com.videomk.app.core.ItemState.Waiting
        is com.videomk.app.core.PhotoUp.Waiting -> com.videomk.app.core.ItemState.Held(wifi = s.hold == com.videomk.app.core.UploadRules.Hold.Wifi)
        com.videomk.app.core.PhotoUp.Uploading -> com.videomk.app.core.ItemState.Sending(-1)
        is com.videomk.app.core.PhotoUp.Failed -> com.videomk.app.core.ItemState.Failed(s.canRetry)
    }

    /** A whole video's tile: the real share of the bytes that are up, Wi-Fi or connection marks when the network rule holds it, the red ring when it did not upload. */
    private fun wholeItemState(w: com.videomk.app.core.RawItem): com.videomk.app.core.ItemState = when (val s = com.videomk.app.core.WaitMapping.ofRaw(w)) {
        is com.videomk.app.core.WaitState.Ready -> com.videomk.app.core.ItemState.Ready
        is com.videomk.app.core.WaitState.Held -> com.videomk.app.core.ItemState.Held(s.wifi)
        is com.videomk.app.core.WaitState.Failed -> com.videomk.app.core.ItemState.Failed(s.canRetry)
        is com.videomk.app.core.WaitState.Backoff -> com.videomk.app.core.ItemState.Waiting   // R294: waiting for its next automatic try (the panel says when)
        is com.videomk.app.core.WaitState.Busy -> if (w.prep) com.videomk.app.core.ItemState.Preparing(s.percent) else if (w.phase == com.videomk.app.core.RawPhase.Waiting && w.sent == 0L) com.videomk.app.core.ItemState.Waiting else com.videomk.app.core.ItemState.Sending(s.percent)   // R435: a smaller copy is being made
        com.videomk.app.core.WaitState.Lost -> com.videomk.app.core.ItemState.Failed(false)
    }

    private fun clipItemState(c: ClipEntry): com.videomk.app.core.ItemState = when (val ph = c.phase) {
        is ClipPhase.Ready -> com.videomk.app.core.ItemState.Ready
        is ClipPhase.Queued -> com.videomk.app.core.ItemState.Waiting
        is ClipPhase.Held -> com.videomk.app.core.ItemState.Held(ph.wifi)
        is ClipPhase.Failed -> com.videomk.app.core.ItemState.Failed(ph.failure.problem.retry)   // a clip the server is slow to prepare is "didn't upload" with Try again too: it is NOT in the video unless it is ready
        else -> com.videomk.app.core.ItemState.Sending(com.videomk.app.core.CreateAttach.clipPercent(ph))
    }

    private var epoch = 0


    /** The server's estimate of the work after the upload (`eta.max_s` of the quote), in seconds. The server does not send one yet, so this stays null and the estimate line stays hidden. */
    var etaMaxSeconds by mutableStateOf<Double?>(null)
        private set

    fun clearNotice() { notice = null }
    fun showNotice(text: String?) { notice = text }

    /** The grid's "Remove N": the items leave the draft at once; the batch lets Undo bring them back, and [commitRemoval] finishes it when the Undo window is over. */
    fun removeItems(ids: Set<String>): RemovedBatch {
        val ph = photos.withIndex().filter { it.value.id in ids }.map { it.index to it.value }
        val lib = library.withIndex().filter { it.value.id in ids }.map { it.index to it.value }
        val choices = libraryClipper.choices().filterKeys { it in ids }
        val clipIds = clips.filter { it.id in ids }.map { it.id }
        val wholeIds = draftWhole.filter { it in ids && it !in wholeHidden }
        photos.removeAll { it.id in ids }
        library.removeAll { it.id in ids }; libraryClipper.sync(library.toList())
        clipper.hide(clipIds)
        wholeHidden += wholeIds; refreshWhole()
        cleanupIfIdle()
        return RemovedBatch(epoch, ph, lib, choices, clipIds, wholeIds)
    }

    /** Undo of [removeItems]. */
    fun restoreRemoved(b: RemovedBatch) {
        if (b.epoch != epoch) return   // the draft was sent or discarded meanwhile: nothing comes back into a new one
        if (b.photos.isNotEmpty()) { val next = com.videomk.app.core.reinsert(photos.toList(), b.photos); photos.clear(); photos.addAll(next) }
        if (b.library.isNotEmpty()) { val next = com.videomk.app.core.reinsert(library.toList(), b.library); library.clear(); library.addAll(next); libraryClipper.sync(library.toList()); b.libraryChoices.forEach { (id, c) -> libraryClipper.choose(id, c) } }
        clipper.unhide(b.clipIds)
        if (b.wholeIds.isNotEmpty()) { wholeHidden.removeAll(b.wholeIds.toSet()); refreshWhole() }
    }

    /** The Undo window is over: the removed clips stop uploading and their server records go. */
    fun commitRemoval(b: RemovedBatch) {
        clipper.commitRemove(b.clipIds)
        for (id in b.wholeIds) if (id in wholeHidden) { wholeHidden -= id; draftWhole -= id; wholeController?.queue?.remove(id) }   // its upload stops and a copy the server holds goes (a transient one; a duplicate of a My media video is never deleted)
        refreshWhole()
        for ((_, p) in b.photos) photoQueue.remove(p.id)   // R249: the photo's upload stops and its file goes (an upload that already finished stays on the server until the server's own clean-up: there is no delete call for it)
    }

    val canSend: Boolean get() = !restoring && !docBusy && (Brief.sendable(text, attachedTotal > 0 || activeDoc != null) || deckState is DeckState.Ready || (link is com.videomk.app.core.LinkState.Ready && Brief.sendable(text, true))) && !linkReading   // R475: Create waits while the page is read; a read page is enough to send

    /** Hands back what to send and clears the composer, ready for the next request. */
    fun takeForSend(): Outgoing { val out = peekForSend(); clearAfterSend(); return out }

    private var lastWaitClips: List<String> = emptyList()

    /** What would be sent, leaving the draft in place (Create keeps it until generate has answered). */
    fun peekForSend(): Outgoing {
        dictation.stop()
        val policy = settings.policy   // a switch turned off after the photos were prepared still wins
        val ready = deck.ready
        // R253 (C3b): phone videos that are not ready go with the request as waits (it sends them as they get ready); the whole videos that are ready are plain library ids
        val wholeReady = if (ready != null) emptyList() else wholeItems.filter { com.videomk.app.core.WaitMapping.ofRaw(it) is com.videomk.app.core.WaitState.Ready }
        val wholeWaits = if (ready != null) emptyList() else wholeItems.filter { it !in wholeReady }.map { com.videomk.app.core.MediaWait(com.videomk.app.core.MediaWait.Kind.Whole, it.id, it.durationMs?.let { d -> d / 1000.0 }, soundOfVideos && it.hasAudio, it.size) }
        val readyClipIds = if (ready != null) emptyList() else clipper.readyIds
        val clipWaits = if (ready != null) emptyList() else clips.filter { !(it.ready && it.serverId != null && it.serverId in readyClipIds) }.map { com.videomk.app.core.MediaWait(com.videomk.app.core.MediaWait.Kind.Clip, it.id, it.durationMs?.let { d -> d / 1000.0 }) }
        lastWaitClips = clipWaits.map { it.id }
        val wholeChoices = wholeReady.associate { (com.videomk.app.core.WaitMapping.ofRaw(it) as com.videomk.app.core.WaitState.Ready).serverId to com.videomk.app.core.LibraryChoice(0.0, soundOfVideos && it.hasAudio) }
        return Outgoing(
            text, photos.map { p -> com.videomk.app.core.QueueInput(file = p.file, serverId = photoQueue.readyId(p.id), meta = p.meta?.limitedTo(policy)?.takeIf { m -> !m.isEmpty }) }, library.map { it.id } + wholeChoices.keys.filter { id -> library.none { it.id == id } },
            deckId = ready?.id, deckTitle = ready?.let { DeckOptions.title((deckState as? DeckState.Ready)?.name) ?: Txt.s(R.string.deck_title_fallback) } ?: docTitle(),
            dictationIds = better.ids.list, clipIds = readyClipIds,
            libraryChoices = if (ready != null) emptyMap() else libraryClipper.choices() + wholeChoices,
            waits = wholeWaits + clipWaits, phoneVideos = if (ready != null) 0 else wholeItems.size + clips.size,
            etaSeconds = quoteView.result?.let { it.etaExpectedSeconds ?: it.etaHighSeconds },   // R263: the server's expected, else high as before
            // what "Edit and send again" brings back if the request is refused or fails (the words always come back; this is the rest)
            restore = com.videomk.app.core.RestoreSnapshot(library.toList() + wholeReady.mapNotNull { it.item }, libraryClipper.choices() + wholeChoices, if (ready != null) emptyList() else clipper.visible.filter { it.ready && it.serverId != null }),   // R253: a whole video that is ready comes back as a library video (the server still holds its transient copy)
            priceToken = if (ready != null) null else reviewToken,   // R340: the token of the REVIEW the person was shown (never the pre-review quote's)
            replaces = handedFrom,
        )
    }

    /** R287: the saved request this draft was brought back from ("Edit and send again" on a card); it stays on the phone until the request made from this draft is saved. Null: a draft of its own. */
    private var handedFrom: String? = null

    /**
     * R257: whether "Edit and send again" is still bringing the request back. While it is, Create does NOT send (the status line says so): a request that went out with its words while its photos and
     * videos were still arriving once made TWO videos (docs/NO_HARD_STOPS_2026-11-30.md). Ends by itself, on success, a failure or an answer that never comes (the lookups time out).
     */
    private val restoreGate = com.videomk.app.core.RestoreGate()
    var restoring by mutableStateOf(false)
        private set

    /**
     * "Edit and send again": the request comes back WHOLE: its words, its options, the My media photos and videos that still exist (one answer from the server's draft of that video, `loadDraft`), the
     * ready clips, and what is gone is said in one calm line. Where the server has no draft (an older server, or no connection) the library items and clips this app session remembers (the snapshot) are
     * each asked about once, as before. The draft is usable at once for editing; CREATE waits until everything is back ([restoring]), never sending early.
     */
    fun restoreAttachments(snapshot: com.videomk.app.core.RestoreSnapshot, media: com.videomk.app.core.MediaApi?, loadDraft: (suspend (String) -> com.videomk.app.core.VideoDraft?)? = null,
        /** W2.3 Make another: the rest of the request and the chip's change, laid on after the draft. */ finishOptions: (suspend (CreateOptions, com.videomk.app.core.VideoDraft?) -> CreateOptions)? = null, fromVideo: Boolean = false) {
        if (snapshot.isEmpty && snapshot.videoId == null) return
        if (snapshot.pendingId != null && snapshot.pendingId == handedFrom && attachedTotal > 0) return   // the card stays on Videos until its request is sent: a second tap must not add everything again
        notice = null
        handedFrom = snapshot.pendingId ?: handedFrom
        snapshot.options?.let { restoreOptions(it) }
        snapshot.dictationIds.forEach { better.ids.add(it) }   // the speech clips the request was made with go with it again (never more than the engine accepts)
        val token = restoreGate.begin(); restoring = true
        val opened = text
        if (snapshot.photos.isNotEmpty()) {
            attachment.photosChosen()
            snapshot.photos.take(remaining).forEach { p -> addPrepared(p.data, p.meta) }
        }
        viewModelScope.launch {
            try {
                val finished = kotlinx.coroutines.withTimeoutOrNull(com.videomk.app.core.RestoreLimits.overallMillis(snapshot.library.size + snapshot.clips.size) + DRAFT_WAIT_MILLIS + RESTORE_SLACK_MILLIS) {   // Create never waits for ever on a connection that hangs: what has arrived stays, and the line says some may be missing
                val draft = snapshot.videoId?.let { id -> loadDraft?.let { load -> kotlinx.coroutines.withTimeoutOrNull(DRAFT_WAIT_MILLIS) { runCatching { load(id) }.getOrNull() } } }
                if (!restoreGate.current(token)) return@withTimeoutOrNull true
                var gone = 0
                var phone = 0
                if (draft != null) {
                    if (draft.prompt.isNotBlank() && (text.isBlank() || text == opened)) text = draft.prompt   // the words the server kept (the person's own, never the default for media only)
                    updateOptions(draft.applyTo(options))
                    gone += draft.gone; phone = draft.phonePhotos
                    if (draft.library.isNotEmpty()) {
                        attachment.photosChosen()
                        setLibrary(library + draft.library.filter { d -> library.none { it.id == d.id } })
                        for (item in draft.library) draft.picks[item.id]?.let { c -> libraryClipper.choose(item.id, c) }
                    }
                    if (draft.clipIds.isNotEmpty()) gone += clipper.restore(draft.toSnapshot().clips)
                } else {
                    if (snapshot.library.isNotEmpty()) {
                        val r = com.videomk.app.core.AttachRestore.library(snapshot.library) { id -> if (media == null) com.videomk.app.core.Check.Unknown else com.videomk.app.core.AttachRestore.ask { media.item(id) } }
                        gone += r.gone   // unchecked items are in r.items: kept, and Create asks the server about them again
                        if (r.items.isNotEmpty() && restoreGate.current(token)) {
                            attachment.photosChosen()
                            setLibrary(library + r.items)
                            for (item in r.items) snapshot.libraryChoices[item.id]?.let { c -> libraryClipper.choose(item.id, c) }
                        }
                    }
                    if (snapshot.clips.isNotEmpty()) gone += clipper.restore(snapshot.clips)
                }
                if (finishOptions != null && restoreGate.current(token)) updateOptions(finishOptions(options, draft))
                if (restoreGate.current(token)) {
                    if (fromVideo) fromVideoNote = if (gone + phone > 0) Txt.n(R.plurals.nf_from_video_missing, gone + phone) else Txt.s(R.string.nf_from_video)
                    else com.videomk.app.core.DraftNotice.text(gone, phone)?.let { notice = it }
                }
                true
                }
                if (finished == null && restoreGate.current(token)) notice = Txt.s(R.string.restore_left_out)
            } finally {
                restoreGate.end(token); restoring = restoreGate.busy
            }
        }
    }

    /**
     * R287: the options a saved request was made with come back on Create: length (Auto stays Auto), format, resolution, look, captions, language, "only use my media" and the rest. They are the person's
     * own choices now (a remembered default or the server's capabilities no longer override them); "only use my media" is not saved as the next default (the person did not choose it just now).
     */
    private fun restoreOptions(saved: CreateOptions) {
        updateOptions(saved.copy(suggestedCredits = null))
        if (saved.autoLength) setAutoLength() else { lengthChosen = true; lengthPick = false }
        saved.ownMediaOnly?.let { ownMediaOnly = it }
    }

    fun clearAfterSend() {
        handedFrom = null   // the request replaced it (the app deletes the saved one): nothing is carried over into the next draft
        epoch++
        restoreGate.reset(); restoring = false   // R257: an answer of "Edit and send again" that comes after this lands nowhere
        lookNotice = null
        better.abandon(); better.clearIds()   // the video took the dictations: they count once, and nothing lands in the emptied field
        removeLink(); scriptFor = null; options = options.copy(scriptMode = null, webAddress = null); fromVideoNote = null
        photos.clear(); library.clear(); libraryClipper.clear(); deck.cancel(); removeDoc(); clipper.clearAfterSend(keep = lastWaitClips); lastWaitClips = emptyList()
        draftWhole.clear(); wholeHidden.clear(); wholeIdentities.reset(); refreshWhole()   // R253: the request has the whole videos now (it waits for the ones still going up); nothing is cancelled here
        photoQueue.clear()   // R249: the request has its own copies of the files (and the ids of the photos that were up): the draft's files and uploads go
        seqs.clear(); attachSeq = 0
        cleanupIfIdle()
        notice = null
        text = ""
        reviewToken = null; confirm = null; short = null
        // R373: the video was started: nothing of the draft is left to offer later
        draftOffer = false; draftLeftAt = null; cold = null; writeMeta(null); lengthPick = null
    }

    // ---- the Create flow: options, capabilities, the request check and its sheets

    enum class CreateSheetKind { None, Checking, Asking, Summary, Stop }

    /** What the server offers (landscape 16:9 at 1080p only until the capabilities endpoint exists). */
    var caps by mutableStateOf(Capabilities.FALLBACK)
        private set
    private var touched = false
    private var capsLoaded = false
    /** R209: whether Create's options are loading, shown or failed to load (the line under the pills reads this; see core/CapsLoader.kt). */
    var capsPhase by mutableStateOf(CapsPhase.Loading)
        private set
    /** R217: WHY it failed (connection, server, sign in), so the line tells the truth; read with [capsNotice]. */
    var capsProblem by mutableStateOf(CapsProblem.Connection)
        private set
    private var freshCaps = 0   // fresh server answers any caller got (the copy kept on the phone does not count): a late failure of one load never shows over a screen that was answered meanwhile
    private val capsLoader = CapsLoader()
    /** Shows the copy kept on the phone at once, asks the server, retries 2/5/12 s, says so when it cannot (and why), then keeps asking by itself. Never replaces a good answer with the plain fallback. */
    suspend fun loadCapabilities(api: IntakeApi) = capsLoader.load(api, hasAnswer = { caps.fromServer }, apply = { applyCapabilities(it) }, state = { capsPhase = it },
        problem = { p -> if (p != null) capsProblem = p }, showCached = { applyCapabilities(it, fresh = false) }, freshAnswers = { freshCaps })
    val capsNotice: CapsNotice? get() = CapsLoader.notice(capsPhase, caps, capsProblem)

    // ---- R249: the server quote (docs/CREATE_QUOTE_AND_CREDITS_V2_2026-11-30.md). With `capabilities.quote` the price on Create, the time line, the fit line and the plan limits come from the server;
    // without it (an older server) or while it cannot answer, the phone's own price is used, silently.

    /** What the quote last said, whether the next answer is on its way, and whether the last try failed (see [QuoteController]). */
    var quoteView by mutableStateOf(com.videomk.app.core.QuoteView())
        private set
    private var quoteApi by mutableStateOf<IntakeApi?>(null)   // state: the quote is asked as soon as the server calls are handed over
    /** The Create screen hands over the server calls when it opens (null in a build without a server). */
    fun attachQuoteApi(api: IntakeApi?) { quoteApi = api }
    val quote = com.videomk.app.core.QuoteController(viewModelScope, fetch = { inputs ->
        try { (quoteApi ?: throw ApiError.NotFound).quote(inputs, caps.pricing?.quotePath ?: "videos/quote") }
        catch (e: ApiError.Template) { templateRefused(e.code, e.text); throw e }   // templates: the quote refused the template; one plain line, and the price falls back as for any failed quote
        catch (e: ApiError.MotionUnavailable) { withdrawMotion(); throw e }   // R341: the Dynamic switch went off on the server: hide the row, ask again without it
    }, onChange = { quoteView = it })
    /** The ONE price on the Create button: the server's number, or the phone's own (see [com.videomk.app.core.QuoteRules.price]). */
    val price: com.videomk.app.core.QuoteRules.Price get() = com.videomk.app.core.QuoteRules.price(caps, quoteView, effectiveOptions.credits)

    // ---- R283: Auto length (docs/AUTO_LENGTH_2026-11-30.md). The person's choice by hand (true Auto, false a preset, null untouched: Auto once something is attached, where the server offers it); the number is the server's.
    var lengthPick by mutableStateOf<Boolean?>(null)
        private set
    /** Auto is the length choice now: offered by the server (and its quote), not a presentation (it has its own suggested length), and either picked or the default for a draft with media. */
    val autoOn: Boolean get() = !deckState.attached && com.videomk.app.core.AutoLength.selected(com.videomk.app.core.AutoLength.offered(caps), lengthPick, attachedTotal)
    /** The length the screen works with: Auto's number from the quote (the last good one stays while a new one is on its way), else the chosen length. */
    val effectiveMinutes: Double get() = com.videomk.app.core.AutoLength.minutes(autoOn, quoteView.result, options.minutes)
    /** The options with Auto's number in `minutes` (the price, the status and the request check read these); `autoLength` is set only when Auto is chosen. */
    val effectiveOptions: CreateOptions get() = com.videomk.app.core.AutoLength.forRequest(withExtras(options), autoOn, effectiveMinutes).let { if (docRefs.isEmpty()) it else it.copy(documents = docRefs) }

    /** The page's address goes with its document; a script answer only for the very text it answered (a changed text forgets it). */
    private fun withExtras(o: CreateOptions): CreateOptions = o.copy(
        webAddress = (link as? com.videomk.app.core.LinkState.Ready)?.ready?.source?.url,
        scriptMode = o.scriptMode?.takeIf { scriptFor == Brief.normalized(text) },
    )
    /** The person picked "Auto" in the Length menu. */
    fun setAutoLength() { lengthPick = true; touched = true; touchTemplate("length") }
    /** The token of the price the person is looking at; null while that price is being refreshed, after a failure, or without a quote (Create then simply charges the price at that moment). */
    val quoteToken: String? get() = quoteView.takeIf { caps.quote && !deckState.attached && it.result != null && !it.loading && !it.failed }?.result?.priceToken
    private var lastQuoteInputs: com.videomk.app.core.QuoteInputs? = null

    /** The question the quote is asked now, or null when there is none to ask (no quote on this server, no server, a presentation has its own price). */
    private fun quoteInputs(): com.videomk.app.core.QuoteInputs? {
        if (!caps.quote || quoteApi == null || deckState.attached) return null
        if (templateBlock is com.videomk.app.core.TemplateRules.Block.Slot) return null   // a template still missing its recording or photos asks nothing yet ("Nothing is charged until then")
        val o = com.videomk.app.core.OptionsRules.forRequest(withExtras(options).copy(documents = docRefs), caps, attached, ownMediaOnly, videoCount > 0, soundOfVideos)
        val readyIds = if (deck.ready != null) emptyList() else clipper.readyIds
        val pending = clips.filter { it.phase !is ClipPhase.Failed && !(it.ready && it.serverId != null && it.serverId in readyIds) }
        val wholeReady = wholeItems.mapNotNull { (com.videomk.app.core.WaitMapping.ofRaw(it) as? com.videomk.app.core.WaitState.Ready)?.let { r -> r.serverId to it } }
        val wholePending = wholeItems.filter { com.videomk.app.core.WaitMapping.ofRaw(it) !is com.videomk.app.core.WaitState.Ready && it.phase != com.videomk.app.core.RawPhase.Failed }
        val ids = (library.map { it.id } + wholeReady.map { it.first }).distinct()
        val base = com.videomk.app.core.QuoteRules.inputs(
            o, ids, libraryClipper.choices() + wholeReady.associate { (id, w) -> id to com.videomk.app.core.LibraryChoice(0.0, soundOfVideos && w.hasAudio) }, readyIds, phonePhotos = photos.size + loading,
            pendingVideoSeconds = pending.map { it.durationMs?.let { d -> d / 1000.0 } }, usedSeconds = caps.videoUpload?.usedSeconds ?: com.videomk.app.core.VideoRules.USED_SECONDS,
            pendingWholeSeconds = wholePending.map { it.durationMs?.let { d -> d / 1000.0 } },
        )
        return if (autoOn) base.copy(auto = true, prompt = Brief.normalized(text)) else if (docRefs.isNotEmpty()) base.copy(prompt = Brief.normalized(text)) else base   // R408: the words steer the mode of the attached text, so they ride with it
    }

    /** "Try again" on the line that says the price could not be had. */
    fun retryQuote() { quote.refresh() }

    // ---- R340: the credits come from the first review (docs/CREDIT_CONFIRM_R340.md). Create shows no number; when the review answers, a calm card counts 5 s and the video starts by itself.

    /** The confirmation card while it shows: the review's credits, what Create sends once it ends, and the countdown (the screen feeds it real time through [confirmTick]). */
    class ConfirmUi(val credits: ReviewCredits, val brief: kotlinx.serialization.json.JsonObject?, val state: ConfirmState, val assistive: Boolean, val lines: List<com.videomk.app.core.UnderstoodLine> = emptyList()) {
        fun with(s: ConfirmState) = ConfirmUi(credits, brief, s, assistive, lines)
        /** Slices 5 / 7: a question is shown: the card waits (no bar, no Pause, no Start now) until it is answered. */
        val waiting: Boolean get() = com.videomk.app.core.UnderstoodLines.waitsForAnswer(lines)
    }
    /** Not enough credits, decided by the review before any work: nothing was started and nothing was used. */
    data class ShortUi(val needed: Int, val balance: Int)
    var confirm by mutableStateOf<ConfirmUi?>(null)
        private set
    var short by mutableStateOf<ShortUi?>(null)
        private set
    /** TalkBack or Switch Access is on (set by the screen): the countdown is at least 10 s and pauses while accessibility focus is in the card. */
    var assistive by mutableStateOf(false)
    /** The token of the review that is on screen: Create sends it so the number shown is the number charged. Null: no review (Create then charges the price at that moment). */
    private var reviewToken: String? = null
    private var lastAnswers: List<Answer> = emptyList()
    private var reReviews = 0

    private fun ensureChecking() { if (run.phase == CreateSubmit.Phase.Idle) fire(E.Tap(willCheck = true)) }

    /** The review answered (or there was none): show the confirmation, the short card, or go on without a number. */
    /** Slice 5: the review's "We understood" lines of the answer being shown (only an `ok` answer has them). */
    private var pendingLines: List<com.videomk.app.core.UnderstoodLine> = emptyList()

    private fun goOn(brief: kotlinx.serialization.json.JsonObject?, credits: ReviewCredits?) {
        when (val d = com.videomk.app.core.ConfirmRules.decide(credits)) {
            com.videomk.app.core.ConfirmRules.Decision.GoOn -> { reviewToken = null; finish(brief) }
            is com.videomk.app.core.ConfirmRules.Decision.Short -> showShort(d.needed, d.balance)
            is com.videomk.app.core.ConfirmRules.Decision.Confirm -> {
                ensureChecking()
                reviewToken = d.credits.token
                short = null
                val lines = com.videomk.app.core.UnderstoodLines.usable(pendingLines, options, caps)
                confirm = ConfirmUi(d.credits, brief, ConfirmState.start(ConfirmState.seconds(assistive, com.videomk.app.core.UnderstoodLines.confirmSeconds(lines.size))), assistive, lines)
            }
        }
    }

    private fun showShort(needed: Int, balance: Int) { ensureChecking(); reviewToken = null; confirm = null; short = ShortUi(needed, balance) }

    /** A request with no review (no words, or a server without the check): its credits are the quote at the tap (spec 7.5), else it goes on without a number. */
    private fun goOnWithoutReview() {
        val q = quoteView.result
        if (caps.quote && !deckState.attached && quoteToken != null && q != null && !quoteView.loading && !quoteView.failed) goOn(null, ReviewCredits.fromQuote(q)) else { reviewToken = null; finish(null) }
    }

    /** Feeds the countdown real elapsed time. True when it ended by itself and the video was started. */
    fun confirmTick(dtMs: Long): Boolean = if (confirm?.waiting == true || com.videomk.app.DebugHooks.holdCountdown) false else confirmEvent(ConfirmState.Event.Tick(dtMs))
    fun confirmPause() { confirmEvent(ConfirmState.Event.Pause) }
    fun confirmResume() { confirmEvent(ConfirmState.Event.Resume) }
    /** "Start now". */
    fun confirmStartNow() { if (confirm?.waiting != true) confirmEvent(ConfirmState.Event.Now) }
    /** Cancel, the back gesture: the form returns with the words, the pictures and the videos exactly as they were. Nothing was charged. */
    fun confirmCancel() { confirmEvent(ConfirmState.Event.Cancel) }
    /** The app was left (ON_STOP) while it counted: the video starts right away (never lost); nothing waits for a screen nobody sees. */
    fun confirmLeftApp() { if (confirm?.waiting != true && !com.videomk.app.DebugHooks.holdCountdown) confirmEvent(ConfirmState.Event.Left) }   // leaving the app never answers the question

    /** Slice 5: "Use" on the offer line: the platform and shape change (length and quality stay), the request is reviewed again and the card comes back with the new number. Never starts a video. */
    fun useOffer(line: com.videomk.app.core.UnderstoodLine) {
        val c = confirm ?: return
        val next = com.videomk.app.core.UnderstoodLines.applyOffer(options, caps, line.apply) ?: return
        options = next; touched = true
        reReview(c)
    }

    /**
     * Slice 7: an answer to "Use your text as written?". As written: `script_mode: as_written` and the review runs again (the price follows the text). Make a video about it: the question goes and the
     * countdown starts with its full time, no new review.
     */
    fun answerScript(answer: com.videomk.app.core.ScriptAnswer) {
        val c = confirm ?: return
        scriptFor = Brief.normalized(text)
        options = options.copy(scriptMode = answer.wire)
        if (answer == com.videomk.app.core.ScriptAnswer.AsWritten) { reReview(c); return }
        val rest = c.lines.filter { it.answers.isEmpty() }
        confirm = ConfirmUi(c.credits, c.brief, ConfirmState.start(ConfirmState.seconds(c.assistive, com.videomk.app.core.UnderstoodLines.confirmSeconds(rest.size))), c.assistive, rest)
    }

    /** The text the script answer was given for (normalized); another text forgets the answer. */
    private var scriptFor: String? = null

    /** The same review Create makes, again, with the changed form; the capsule says "Checking your request" meanwhile and the card comes back with the answer. */
    private fun reReview(c: ConfirmUi) {
        val intake = intakeApi
        confirm = null; reviewToken = null
        if (!willCheck(intake)) { goOn(c.brief, c.credits); return }
        checkJob = viewModelScope.launch { handle(IntakeCheck(intake).run(request(lastAnswers))) }
    }
    /** "Edit request" on the short card: back to the form, the request kept. */
    fun editAfterShort() { cancelCheck() }

    private fun confirmEvent(e: ConfirmState.Event): Boolean {
        val c = confirm ?: return false
        val next = c.state.reduce(e)
        if (next == c.state) return false
        when (next.phase) {
            ConfirmPhase.Started -> { confirm = null; finish(c.brief); return true }
            ConfirmPhase.Cancelled -> cancelCheck()
            else -> confirm = c.with(next)
        }
        return false
    }

    /** The server said the price moved (409): nothing was charged and no row exists. The request is reviewed again silently (at most twice per tap) and the new number shows in the same confirmation. */
    private fun onPriceChanged() {
        reviewToken = null
        val intake = intakeApi
        if (!com.videomk.app.core.ConfirmRules.canReReview(reReviews) || !willCheck(intake)) { inlineError = ApiError.Server.message; return }
        reReviews++
        fire(E.Tap(willCheck = true))
        checkJob = viewModelScope.launch { handle(IntakeCheck(intake).run(request(lastAnswers))) }
    }

    /** The one calm line about attachments that do not fit the chosen length (spec 3.10), from the server's `capacity`. */
    val fit: com.videomk.app.core.QuoteRules.Fit get() = if (!caps.quote || deckState.attached) com.videomk.app.core.QuoteRules.Fit.None else com.videomk.app.core.QuoteRules.fit(price, effectiveMinutes, null) { caps.lengthAllowed(it) }
    /** The plan's limits and the balance, from the quote (spec 3.11); [com.videomk.app.core.QuoteRules.Limit.None] without one. */
    val limit: com.videomk.app.core.QuoteRules.Limit get() = if (deckState.attached) com.videomk.app.core.QuoteRules.Limit.None else com.videomk.app.core.QuoteRules.limit(price, null)

    /** Try again (the line under the pills and the Options sheet): bumps a counter the Create screen restarts the load on. */
    var capsRetry by mutableIntStateOf(0)
        private set
    fun retryCapabilities() { capsRetry++ }
    /** The run between the tap on Create and its answer: the state machine of core/CreateSubmit.kt (CreateCapsule) is the one source of "is something running". */
    var run by mutableStateOf(CreateCapsule.State())
        private set
    private fun fire(e: E) { run = CreateCapsule.next(run, e) }
    val checking: Boolean get() = run.phase == CreateSubmit.Phase.Checking
    var sheetKind by mutableStateOf(CreateSheetKind.None)
        private set
    var stop by mutableStateOf<CreateStop?>(null)
        private set
    var flow: QuestionFlow? = null
        private set
    var flowVersion by mutableIntStateOf(0)
        private set
    var summaryBrief by mutableStateOf<kotlinx.serialization.json.JsonObject?>(null)
        private set
    var summaryLoading by mutableStateOf(false)
        private set
    private var checkJob: kotlinx.coroutines.Job? = null
    private var submitFn: (suspend (kotlinx.serialization.json.JsonObject?) -> SubmitOutcome)? = null
    private var intakeApi: IntakeApi? = null
    private var storedPrefs: CreatePrefs? = null

    /** A choice the person made on the Create screen (a remembered default no longer overrides it when the capabilities arrive). */
    fun updateOptions(o: CreateOptions) { options = CreateDefaults.priced(o, caps); touched = true }

    /** The length chip (or a one-tap fix): from now on a platform pick keeps this length and only shows its recommendation. */
    fun setLength(minutes: Double) { options = CreateDefaults.priced(DeckOptions.chooseLength(options, minutes), caps); touched = true; lengthChosen = true; lengthPick = false; touchTemplate("length") }
    var lengthChosen = false
        private set

    /** A platform chip: its format and resolution, and its recommended length unless a length was chosen since this screen opened. */
    fun selectPlatform(chip: PlatformChip) {
        // a platform's recommended length never goes over what the plan makes (the server refuses a longer one, it does not shorten it)
        val o = CreatePlatforms.select(options, chip, lengthChosen || deckState is DeckState.Ready, caps.presets)
        options = CreateDefaults.priced(o.copy(minutes = CreateDefaults.withinPlan(o.minutes, caps), resolution = o.resolution.takeIf { caps.resolution(it)?.available != false } ?: options.resolution), caps); touched = true
    }

    /** "Make another" from a finished video: Create opens with the idea filled in and one choice changed (core/Remix.kt). Nothing is sent. */
    fun startRemix(prompt: String, kind: com.videomk.app.core.RemixKind) {
        text = prompt
        com.videomk.app.core.Remix.apply(options, kind, caps)?.let { options = it; touched = true; if (kind == com.videomk.app.core.RemixKind.Cut30) lengthChosen = true }
    }

    /** R196: this person has no video making or finished (set by the screens from the Videos list); with the server's `first_video` it says "this is a first video". */
    var hasVideos by mutableStateOf(false)
        private set
    fun noteVideos(any: Boolean) { hasVideos = any }
    /** The starter ideas and the first-run defaults are on: the server lets this person make a first video here and none exists yet. */
    val firstRun: Boolean get() = com.videomk.app.core.FirstRun.active(caps, hasVideos)
    /** The options Create starts with: the remembered ones, and for a first video 30 seconds, vertical, the sketch look and the app's language (R196). */
    private fun startOptions(c: Capabilities = caps): CreateOptions =
        CreateDefaults.resolve(storedPrefs, c).let { if (com.videomk.app.core.FirstRun.active(c, hasVideos)) com.videomk.app.core.FirstRun.options(it, c) else it }

    /** The Create screen opened: start from what this person used last time (or the first-time defaults). */
    fun openCreate(stored: CreatePrefs?) {
        storedPrefs = stored
        val decision = com.videomk.app.core.DraftPolicy.onOpen(com.videomk.app.core.OpenEntry.NewVideo, hasDraft || cold != null, draftLeftAt, clock())
        when (decision) {
            com.videomk.app.core.OpenDecision.DropSilently -> dropDraft()
            com.videomk.app.core.OpenDecision.OfferContinue -> draftOffer = true   // what was left stays as it is until the person answers
            com.videomk.app.core.OpenDecision.Clean -> { draftOffer = false }
        }
        if (!com.videomk.app.core.DraftPolicy.showsBanner(decision)) resetOptions()
        createOpen = true
        sheetKind = CreateSheetKind.None; cancelCheck(); stop = null; lookNotice = null
        restoreDraft()   // R373: finds a draft left before the app was killed (offered, never attached by itself)
    }

    // ---- the chosen look (docs/CREATE_API.md "Video look"): only when the server lists `looks.look`

    /** One line right above the pills when something about the look was changed for the person (photos sent it back to Auto, a look moved the length). */
    var lookNotice by mutableStateOf<String?>(null)
        private set
    /** What is attached decides which looks can be made (the person's own photos or slides are the pictures of the video). */
    val attached: com.videomk.app.core.LookRules.Attached get() = com.videomk.app.core.LookRules.Attached(photos = totalPhotos > 0 || clips.isNotEmpty(), deck = deckState.attached)
    /**
     * What the LOOK picker takes into account. Today the server still makes a video with the person's own photos in the real look only (each look's `with_photos`), so media attached restricts the
     * tiles. Once the server says `looks_with_media` (R245; its slice M0) nothing restricts a look any more: every style stays selectable and kept, whatever is attached or removed.
     */
    val lookAttached: com.videomk.app.core.LookRules.Attached get() = com.videomk.app.core.LookRules.forLooks(attached, caps.looksWithMedia)
    val lookHasCast: Boolean get() = com.videomk.app.core.LookRules.hasCast(options.lookChoice, caps.lookPicker)

    /** A tap on a look tile; the length moves when the look needs a longer video, and the line above the pills says so (the returned line is also read out). */
    fun pickLook(id: String): String? {
        val looks = caps.lookPicker ?: return null
        lookNotice = null
        options = options.copy(lookChoice = com.videomk.app.core.LookRules.select(id, options.lookChoice, looks, lookAttached)); touched = true
        return applyLookLength()?.let { com.videomk.app.core.LookRules.movedLine(it, options.lookChoice, looks) }?.also { lookNotice = it }
    }

    /** A tap on a face. Two or three are a conversation, which needs its own shortest length: the returned line says when the length was moved. */
    fun toggleCast(member: String): Pair<com.videomk.app.core.LookRules.CastTap, String?> {
        val looks = caps.lookPicker ?: return com.videomk.app.core.LookRules.CastTap.Full to null
        val (choice, tap) = com.videomk.app.core.LookRules.toggle(member, options.lookChoice, looks)
        options = options.copy(lookChoice = choice); touched = true
        val line = if (tap == com.videomk.app.core.LookRules.CastTap.Added) applyLookLength()?.let { com.videomk.app.core.LookRules.movedLine(it, choice, looks) } else null
        return tap to line
    }

    // ---- R362 / R363 Video settings sheet (core/CreateSettingsV2.kt): the choices beyond the look tile

    /** The ingredient chips, style, cut-out and the rest as they stand; the look tile itself is [options].lookChoice. */
    val v2: com.videomk.app.core.V2Choice get() = options.v2
    private val ownAttached: Boolean get() = attached.photos
    val tile: com.videomk.app.core.V2Rules.Tile get() = com.videomk.app.core.V2Rules.tileOf(options.lookChoice, options.v2, caps.v2, ownAttached)
    fun setV2(v: com.videomk.app.core.V2Choice) { options = options.copy(v2 = v); touched = true }

    /** R435: "Upload quality" in the Create settings: Optimised (a smaller copy of a video attached to one Create, default) or Original. A phone choice, never sent with the request; My media always keeps the original. */
    var uploadQuality by mutableStateOf(runCatching { com.videomk.app.data.UploadQualityStore(app).get() }.getOrDefault(com.videomk.app.core.UploadQuality.Optimised))
        private set
    fun chooseUploadQuality(q: com.videomk.app.core.UploadQuality) { uploadQuality = q; runCatching { com.videomk.app.data.UploadQualityStore(getApplication()).set(q) } }

    /** A tap on one of the five tiles. Returns the line to say when the length had to move (Cartoon needs 45 s). Mix is the real look with the sketchboard among its ingredients. */
    fun pickTile(t: com.videomk.app.core.V2Rules.Tile): String? {
        val line = pickLook(com.videomk.app.core.V2Rules.lookIdOf(t))
        options = options.copy(v2 = com.videomk.app.core.V2Rules.afterTile(t, options.v2, caps.v2)); touched = true
        // Mix on a server that does not list the look "real" (cannot happen with the picker) stays as it was
        return line
    }

    /** A tap on an ingredient chip: the new look and set, or the reason nothing changed. */
    fun toggleIngredient(id: String): com.videomk.app.core.V2Rules.Toggle.Blocked? {
        return when (val r = com.videomk.app.core.V2Rules.toggle(id, options.lookChoice, options.v2, caps.v2, ownAttached)) {
            is com.videomk.app.core.V2Rules.Toggle.Changed -> { options = options.copy(lookChoice = r.choice, v2 = r.v2); touched = true; null }
            is com.videomk.app.core.V2Rules.Toggle.Blocked -> r
        }
    }

    /** "Reset to suggested": the look, ingredients, style, cut-out, sound and extras go back to what the app suggests (Auto look, subtitles on, 1080p, same language, no changed watermark). Format and length stay. */
    fun resetSettings() {
        if (options.template != null) { resetToTemplate(); return }   // with a template the way back is the template's own values
        lookNotice = null
        val res = com.videomk.app.core.CreatePlatforms.chip(caps, options.platform)?.resolution ?: "1080p"
        options = CreateDefaults.priced(options.copy(
            lookChoice = com.videomk.app.core.LookChoice(), backdrop = com.videomk.app.core.BackdropChoice(), look = null, backgroundWish = null, style = "auto", captions = true, coldOpen = false, language = "auto",
            watermarkMode = null, watermarkPresence = null, resolution = res.takeIf { caps.resolution(it)?.available != false } ?: "1080p", v2 = com.videomk.app.core.V2Choice(),
            sound = com.videomk.app.core.SoundChoice(), brandOn = true,
        ), caps)
        touched = true
    }

    /** What the next request carries from the sheet (hidden choices dropped). */
    fun v2Ready(): com.videomk.app.core.V2Choice = com.videomk.app.core.V2Rules.sendReady(options.v2, options.lookChoice, caps.v2, ownAttached, videoCount > 0, soundOfVideos)

    // ---- Polish my voice, Trim pauses and fillers, Soften skin (R378, R388, R392): free, Experimental, default OFF, only with the person's own recording

    /** The Polish switch is drawn: the person's own recording with its sound kept, and the server lists it. */
    val polishShown: Boolean get() = com.videomk.app.core.V2Rules.polishShown(caps.v2, videoCount > 0, soundOfVideos)
    /** The sub-switch "Trim pauses and fillers": only while Polish is on and offered. */
    val tightenShown: Boolean get() = com.videomk.app.core.V2Rules.tightenShown(caps.v2, videoCount > 0, soundOfVideos, options.v2.polish)
    val softenShown: Boolean get() = com.videomk.app.core.V2Rules.softenShown(caps.v2, videoCount > 0)
    /** Polish is the voice setting of a template ("Your own, polished"): a change here is the person's choice. Turning Polish off turns its sub-switch off (it is never sent without it). */
    fun setPolish(on: Boolean) { setV2(options.v2.copy(polish = on, tighten = if (on) options.v2.tighten else false)) }
    fun setTighten(on: Boolean) { setV2(options.v2.copy(tighten = on)) }
    fun setSoften(on: Boolean) { setV2(options.v2.copy(soften = on)) }

    // ---- R341: Motion Calm / Dynamic (docs/DYNAMIC_MOTION_BUILD_R341.md section 4). Only where `capabilities.motion_style.available`; the phone's reduced-motion setting keeps the row on Calm.
    val motionShown: Boolean get() = com.videomk.app.core.V2Rules.motionShown(caps.v2)
    /** The phone asks for reduced motion (Settings animator scale 0): the row shows Calm with one line of why, and a Dynamic choice goes out as `reduced_motion: true`. */
    var reducedMotion by mutableStateOf(false)
        private set
    fun syncReducedMotion(reduced: Boolean) { reducedMotion = reduced; com.videomk.app.core.DeviceMotion.reduced = reduced }
    fun setMotion(dynamic: Boolean) { setV2(options.v2.copy(motionDynamic = dynamic)) }
    /** 400 `cap.motion.unavailable`: the server's switch went off since the capabilities were read: the row goes (the next capabilities read brings it back if it is on again). */
    private fun withdrawMotion() { caps = caps.copy(v2 = caps.v2.copy(motion = null)); options = options.copy(v2 = options.v2.copy(motionDynamic = false)) }

    // ---- Templates (docs/TEMPLATES_R387.md; core/Templates.kt): the gallery is drawn from `capabilities.templates`, a template's values become the Create state (SOFT), what the person changes afterwards is HARD

    /** The server lists templates (knob on, at least one usable item). The screen also needs the Create v2 sheet ("Change this" opens it). */
    val templatesCaps: com.videomk.app.core.TemplatesCaps? get() = caps.templates
    /** The chosen template's catalog entry, or null (none chosen, or the server withdrew it). */
    val templateItem: com.videomk.app.core.TplItem? get() = options.template?.let { caps.templates?.find(it.id) }
    private class TplPrev(val lookChoice: com.videomk.app.core.LookChoice, val v2: com.videomk.app.core.V2Choice, val platform: String, val aspect: String, val captions: Boolean, val own: Boolean)
    private var tplPrev: TplPrev? = null
    private var tplInserted: String? = null
    /** "No thanks": a template the person turned down is not suggested again until the app is closed (memory only; never the server). */
    private val tplDismissed = mutableStateListOf<String>()
    /** The server's one plain line about the template (the brief's notes), or what Create needs; shown under the prompt. */
    var templateNote by mutableStateOf<String?>(null)
        private set
    /** A refusal the server gave about the template, as one inline line (the draft is intact). */
    var templateError by mutableStateOf<String?>(null)
        private set
    /** "Change this" opens the settings sheet at this section. */
    var templateJump by mutableStateOf<String?>(null)

    private fun trackTemplate(old: CreateOptions, new: CreateOptions): CreateOptions {
        val ot = old.template; val nt = new.template
        if (ot == null || nt == null || ot.id != nt.id) return new
        val names = com.videomk.app.core.TemplateRules.changed(old, new)
        return if (names.isEmpty()) new else new.copy(template = nt.touch(names))
    }

    /** A setting the person changed on purpose (a length pick, My media only): remembered as HARD. Nothing without a template. */
    private fun touchTemplate(vararg names: String) {
        val t = optionsState.template ?: return
        optionsState = optionsState.copy(template = t.touch(names.toList()))
    }

    /** The first unmet required slot or unreplaced [placeholder] of the chosen template (blocks Create with one inline line); null without a template or when nothing is missing. */
    val templateBlock: com.videomk.app.core.TemplateRules.Block? get() = templateItem?.let { com.videomk.app.core.TemplateRules.block(it, templateCounts()) }
    private fun templateCounts() = com.videomk.app.core.TemplateRules.AttachCounts(photos = attachedTotal - videoCount, videos = videoCount, total = attachedTotal, deck = deckState.attached, text = text)
    /** The dashed "add" tiles: what the template needs and is not attached yet. */
    val templateEmptySlots: List<com.videomk.app.core.TplSlot> get() = templateItem?.let { com.videomk.app.core.TemplateRules.emptySlots(it, templateCounts()) }.orEmpty()

    /** Choosing a template lays its values into the Create state; the scaffold fills an EMPTY prompt (never overwrites what was typed). */
    fun chooseTemplate(item: com.videomk.app.core.TplItem) {
        val prev = tplPrev ?:   // switching template keeps the very first "before" snapshot
 TplPrev(options.lookChoice, options.v2, options.platform, options.aspect, options.captions, ownMediaOnly)
        val sc = com.videomk.app.core.TemplateRules.scaffoldInsert(text, item.scaffold, tplInserted)
        optionsState = com.videomk.app.core.TemplateRules.apply(item, optionsState.copy(template = null), caps.lookPicker, caps.v2).copy(template = com.videomk.app.core.TemplateChoice.of(item))   // the template's own application is never "touched"
        item.flag("own_media_only")?.let { ownMediaOnly = it }
        touched = true; lookNotice = null; templateNote = null; templateError = null
        if (sc.text != text) text = sc.text
        tplInserted = sc.inserted; tplPrev = prev
    }

    /** Removing a template takes the values it laid in back to what was there, and the scaffold it inserted out of the prompt (only while untouched). */
    fun removeTemplate(keepText: Boolean = false) {
        if (optionsState.template == null) return
        val p = tplPrev
        optionsState = if (p != null) optionsState.copy(template = null, lookChoice = p.lookChoice, v2 = p.v2, platform = p.platform, aspect = p.aspect, captions = p.captions) else optionsState.copy(template = null)
        p?.let { ownMediaOnly = it.own }
        if (!keepText) text = com.videomk.app.core.TemplateRules.scaffoldRemove(text, tplInserted)
        tplInserted = null; tplPrev = null; templateNote = null; templateJump = null; lookNotice = null
    }

    /** "Reset to the template": its values again, nothing the person's. */
    fun resetToTemplate() {
        val item = templateItem ?: return
        val t = optionsState.template ?: return
        optionsState = com.videomk.app.core.TemplateRules.apply(item, optionsState, caps.lookPicker, caps.v2).copy(template = t.untouched())
        item.flag("own_media_only")?.let { ownMediaOnly = it }
        lookNotice = null; templateError = null
    }

    fun dismissTemplateSuggestion(id: String) { if (id !in tplDismissed) tplDismissed += id }
    fun clearTemplateError() { templateError = null }
    private fun templateRefused(code: String, text: String?) = templateFailed(code, text) { c -> com.videomk.app.core.Txt.s(templateErrorRes(c)) }
    private fun templateErrorRes(code: String): Int = when (code) {
        "template_unknown" -> R.string.tpl_err_unknown
        "template_version_old" -> R.string.tpl_err_version_old
        "template_touched_invalid" -> R.string.tpl_err_touched_invalid
        "template_untouched_value" -> R.string.tpl_err_untouched_value
        "template_slot_missing" -> R.string.tpl_err_slot_missing
        "template_slot_too_many" -> R.string.tpl_err_slot_too_many
        "template_slot_kind" -> R.string.tpl_err_slot_kind
        else -> R.string.tpl_err_invalid
    }

    /**
     * The one quiet suggestion (a template id and its line, or null): the server's from the quote, else the app's own pure rules over what is attached and typed ([com.videomk.app.core.TemplateRules.suggest], the same vectors as the server).
     * Never while a template is chosen, a setting was changed, or an upload is going; "No thanks" holds for the session. [typedText] is the prompt as it was 600 ms after the last key.
     */
    fun templateSuggestion(typedText: String, changedCount: Int, uploading: Boolean, line: (rule: String, name: String) -> String): Pair<String, String>? {
        val caps = caps.templates ?: return null
        if (options.template != null || changedCount > 0 || uploading) return null
        val ids = caps.items.map { it.id }
        val sv = if (!quoteView.loading && !quoteView.failed) quoteView.result?.templateSuggestion else null
        if (sv != null && sv.template in ids && sv.template !in tplDismissed) return sv.template to sv.line
        val videos = clips.filter { it.phase !is com.videomk.app.core.ClipPhase.Failed }.map { com.videomk.app.core.TemplateRules.Video((it.durationMs ?: 0L) / 1000.0, null) } +
            library.filter { it.isVideo }.map { com.videomk.app.core.TemplateRules.Video(it.duration ?: 0.0, null) } + wholeItems.map { com.videomk.app.core.TemplateRules.Video((it.durationMs ?: 0L) / 1000.0, null) }
        val facts = com.videomk.app.core.TemplateRules.Facts(photos = maxOf(0, attachedTotal - videos.size), decks = if (deckState.attached) 1 else 0, videos = videos)
        val local = com.videomk.app.core.TemplateRules.suggest(facts, typedText, caps.items, com.videomk.app.core.TemplateRules.SuggestOpts(available = ids, dismissed = tplDismissed.toList())) ?: return null
        val name = caps.find(local.template)?.name ?: local.template
        return local.template to line(local.rule, name)
    }

    /** A `template_*` refusal (quote, request check or Create): one plain line, the draft intact; a choice that cannot be used as it is is dropped (the text stays) so the person starts again from the gallery. */
    fun templateFailed(code: String, serverText: String?, fallback: (String) -> String) {
        templateError = serverText?.trim()?.takeIf { it.isNotEmpty() } ?: fallback(code)
        if (com.videomk.app.core.TemplateRules.clearsTemplate(code)) {
            removeTemplate(keepText = true)
            if (code == "template_version_old" || code == "template_unknown") container?.intake?.let { api -> viewModelScope.launch { runCatching { applyCapabilities(api.capabilities()) } } }   // read the fresh list once
        }
    }

    /** The Better dictation switch moved to Settings: Create re-reads it on arrival so a change made there is used. */
    fun refreshBetterDictation() { betterDictationOn = runCatching { betterPrefs.getBoolean(BetterDictationRules.PREFERENCE_KEY, true) }.getOrDefault(true) }

    fun setLookExtra(id: String, on: Boolean) { options = options.copy(lookChoice = com.videomk.app.core.LookRules.setExtra(id, on, options.lookChoice)); touched = true }

    /** The length is shorter than the chosen look (or a conversation) needs: the length to use instead (never one the plan does not make). A presentation keeps its own length. */
    fun lookLengthNudge(): com.videomk.app.core.LookRules.LengthNudge? =
        if (deckState.attached) null else com.videomk.app.core.LookRules.lengthNudge(options.lookChoice, caps.lookPicker, options.minutes, caps.presets.filter { caps.lengthAllowed(it) })

    private fun applyLookLength(): com.videomk.app.core.LookRules.LengthNudge? {
        val nudge = lookLengthNudge() ?: return null
        options = CreateDefaults.priced(options.copy(minutes = nudge.minutes), caps)
        return nudge
    }

    /** Photos or a presentation were attached or removed (or the server's list changed): a look that is not made from them goes back to Auto, with one line saying so. Returns that line. */
    fun syncLook(): String? {
        val was = options.lookChoice
        val r = com.videomk.app.core.LookRules.normalized(was, caps.lookPicker, lookAttached)
        if (r.choice != was) options = options.copy(lookChoice = r.choice)
        val label = caps.lookPicker?.option(was.look)?.label
        if (r.reset != null && label != null) { lookNotice = com.videomk.app.core.LookRules.resetLine(r.reset, label); return lookNotice }
        if (!lookAttached.any && r.choice == was && lookNoticeIsReset) lookNotice = null
        return null
    }
    private val lookNoticeIsReset: Boolean get() = lookNotice != null && options.lookChoice.isAuto

    /** The line was read: the next touch of the pill it sits above takes it away. */
    fun dismissLookNotice() { lookNotice = null }

    /** Stops a running request check (nothing exists on the server yet, so this is clean). Does nothing while the send itself is in flight. */
    private fun cancelCheck() { checkJob?.cancel(); confirm = null; short = null; reviewToken = null; fire(E.Cancel) }

    fun applyCapabilities(c: Capabilities, fresh: Boolean = true) {
        if (clipper.caps != c.videoUpload) clipper.setCaps(c.videoUpload)
        c.videoUpload?.takeIf { it.wholeFile }?.let { wholeController?.setLimits(it.whole) }
        wholeController?.setOptimise(c.uploadOptimise, com.videomk.app.core.UploadOptimise.profileResolution(options.resolution, c.resolutions.filter { it.available }.map { it.id }))   // R435: the smaller copy of a video attached to one Create (never My media), for the output selected now
        com.videomk.app.core.PhotoLimits.follow(c.maxPhotos, c.planMaxPhotos)   // R230: how many photos one video takes is the server's number for this account
        caps = c; capsLoaded = true
        com.videomk.app.core.Brief.maxLength = c.promptMaxChars   // R407: the server's one prompt limit
        if (fresh && c.fromServer) { freshCaps++; container?.aiConsent?.adoptIfUnknown(c.aiConsent); container?.consents?.adoptIfUnknown(c.consents) }   // R269: the consent status rides along with the options: no extra call at start
        if (c.fromServer && capsPhase != CapsPhase.Ready) capsPhase = CapsPhase.Ready   // any caller that got a server answer (Library, Media, Create) settles the line
        if (optionsState.template != null && c.fromServer && c.templates?.find(optionsState.template!!.id) == null) removeTemplate(keepText = true)   // the server withdrew it (knob off, id gone): back to a plain Create
        if (!touched) options = startOptions(c)
        else options = CreateDefaults.priced(options.copy(minutes = if (options.useSuggestedLength) options.minutes else CreateDefaults.withinPlan(options.minutes, c), style = if (c.lookPicker != null) "auto" else options.style), c)
        waitingDeck?.let { if (c.deck != null) { waitingDeck = null; addDeck(it, true) } }
    }

    /** Anything entered that Cancel should ask about. */
    val hasDraft: Boolean get() = text.isNotBlank() || totalPhotos > 0 || deckState.attached || docState.attached || clips.isNotEmpty() || wholeItems.isNotEmpty()

    fun discardDraft() { handedFrom = null; epoch++; better.abandon(); text = ""; photos.clear(); photoQueue.clear(); library.clear(); libraryClipper.clear(); deck.cancel(); removeDoc(); clipper.discard(); discardWhole(); notice = null; confirm = null; short = null; reviewToken = null; cleanupIfIdle(); sheetKind = CreateSheetKind.None; cancelCheck() }

    /** Discarding the draft: every whole video of it stops uploading and a transient copy on the server goes. */
    private fun discardWhole() { for (id in draftWhole.toList()) wholeController?.queue?.remove(id); draftWhole.clear(); wholeHidden.clear(); wholeIdentities.reset(); refreshWhole() }

    private fun request(answers: List<Answer>): IntakeRequest {
        val wholeReady = wholeItems.mapNotNull { (com.videomk.app.core.WaitMapping.ofRaw(it) as? com.videomk.app.core.WaitState.Ready)?.let { r -> r.serverId to it } }
        val ids = MediaVideoRequests.briefVideoIds(library.toList()) + wholeReady.map { it.first }.filter { id -> library.none { it.id == id } }
        return IntakeRequest(text, effectiveOptions.let { com.videomk.app.core.CreateExtras.sendReady(it, caps, Txt.localeTag.take(2)).copy(v2 = v2Ready()) }, totalPhotos - library.count { it.isVideo }, answers, clipIds = if (deck.ready != null) emptyList() else clipper.readyIds, libraryVideoIds = ids,
            libraryChoices = libraryClipper.choices() + wholeReady.associate { (id, w) -> id to com.videomk.app.core.LibraryChoice(0.0, soundOfVideos && w.hasAudio) }, videosPending = videosPending(), creditsFor = quoteInputs()?.toJson())   // R340: the review prices the request in the same call
    }

    /** R315: phone videos picked a moment ago that are still being read (not a tile yet). Create holds for them and the request check counts them. */
    private val arrivals = com.videomk.app.core.Arrivals()

    /**
     * R315: the phone videos of the draft that have no id to send yet (a whole video still uploading or being prepared, a clip still being cut or sent, a pick still being read). The request check is told
     * how many (`videos_pending`), so it never answers "nothing attached" about a recording that is attached. The ready ones are sent by id as before.
     */
    private fun videosPending(): Int {
        if (deck.ready != null) return 0
        val sent = clipper.readyIds
        val notSent = clips.filter { !(it.ready && it.serverId != null && it.serverId in sent) }
        return com.videomk.app.core.CreateHold.videosPending(wholeItems.map { com.videomk.app.core.WaitMapping.ofRaw(it) } + notSent.map { com.videomk.app.core.WaitMapping.ofClip(it) }, arrivals.pending)
    }

    /**
     * Create was tapped: the request check (when this server has it), then [submit] with the brief. Questions, a kind refusal or a pause open their sheets instead.
     * A failed or slow check never blocks: it just proceeds without a brief.
     */
    fun create(intake: IntakeApi?, submitter: suspend (kotlinx.serialization.json.JsonObject?) -> SubmitOutcome, onAccepted: () -> Unit) {
        if (run.phase != CreateSubmit.Phase.Idle) return
        if (restoring) return   // R257: the request is still being brought back: never a words-only send while its photos and videos arrive
        dictation.stop()
        intakeApi = intake; submitFn = submitter; acceptedFn = onAccepted; inlineError = null; reReviews = 0; lastAnswers = emptyList(); reviewToken = null; confirm = null; short = null
        if (attachedTotal > VideoCap.MAX) { inlineError = VideoCap.message(); return }   // never reaches the server over the total
        // R253 (C3b): phone videos never hold Create back: the request waits for them on the device ("Uploading 2 of 5"), takes them as they get ready, and a video that did not upload is offered
        // "Try again" or "Skip them" on the Videos card. Nothing vanishes silently.
        // R192: a My media video never holds Create back: it is sent as `{id, start, sound}` and the server prepares the cut after it has accepted the request
        // R315: a video picked a moment ago that is still being read is not a tile yet: Create holds until it is one (never a send without it), then goes on by itself
        if (com.videomk.app.core.CreateHold.holds(arrivals.pending)) { holdForArrivals(intake); return }
        if (intake == null || !caps.intake || deckState.attached || !Brief.isValid(text)) { goOnWithoutReview(); return }   // no words (media only) or too few: nothing to classify, the server tells the story of the media   // the request check is about a description and photos: a presentation brings its own story
        fire(E.Tap(willCheck = true))
        checkJob = viewModelScope.launch {
            // the capsule on the screen says "Checking your request" and offers Cancel for as long as this takes (the check gives up by itself after a few seconds)
            val r = IntakeCheck(intake).run(request(emptyList()))
            handle(r)
        }
    }

    /** Whether this request is checked first: a server with the check, words enough to classify, no presentation (it brings its own story). */
    private fun willCheck(intake: IntakeApi?): Boolean = intake != null && caps.intake && !deckState.attached && Brief.isValid(text)

    /**
     * R315: Create was tapped while a picked video was still being read. The form is locked and the capsule says "Checking your request" (Cancel gives the form back; nothing exists on the server yet);
     * when every pick is a tile the request goes on exactly as a tap would have: the check where there is one, then the send, with the videos that are still uploading as waits of the request (R253).
     */
    private fun holdForArrivals(intake: IntakeApi?) {
        fire(E.Tap(willCheck = true))
        checkJob = viewModelScope.launch {
            val settled = arrivals.settle(com.videomk.app.core.CreateHold.ARRIVAL_WAIT_MILLIS)
            when (com.videomk.app.core.CreateHold.after(settled, attachedTotal > VideoCap.MAX, willCheck(intake))) {
                com.videomk.app.core.CreateHold.After.Check -> handle(IntakeCheck(intake).run(request(emptyList())))
                com.videomk.app.core.CreateHold.After.Send -> goOnWithoutReview()
                com.videomk.app.core.CreateHold.After.OverTotal -> { fire(E.Cancel); inlineError = VideoCap.message() }
                com.videomk.app.core.CreateHold.After.Restore -> { fire(E.Cancel); inlineError = Txt.s(R.string.mvid_create_preparing_wait) }   // the draft is intact; a tap on Create tries again
            }
        }
    }

    private fun handle(r: IntakeResult) {
        when (r) {
            is IntakeResult.Ok -> { sheetKind = CreateSheetKind.None; templateNote = r.template?.line; pendingLines = r.understood; goOn(r.brief, r.credits); pendingLines = emptyList() }
            is IntakeResult.NeedsCredits -> { sheetKind = CreateSheetKind.None; showShort(r.needed, r.balance) }
            is IntakeResult.TemplateError -> { sheetKind = CreateSheetKind.None; fire(E.Cancel); templateRefused(r.code, r.message) }
            is IntakeResult.Questions -> { fire(E.CheckAsks); flow = QuestionFlow(r.questions); flowVersion++; sheetKind = CreateSheetKind.Asking }
            else -> {
                stop = CreateErrors.fromCheck(r); sheetKind = if (stop != null) CreateSheetKind.Stop else CreateSheetKind.None
                if (stop == null) finish(null) else fire(E.CheckRefuses)
            }
        }
    }

    val submitting: Boolean get() = run.phase == CreateSubmit.Phase.Starting
    /** Shown inline on Create when the send failed for lack of a connection; the draft is intact. */
    var inlineError by mutableStateOf<String?>(null)
        private set
    private var acceptedFn: (() -> Unit)? = null

    /** Sends and waits for generate: closes (via onAccepted) only when it was accepted. */
    private fun finish(brief: kotlinx.serialization.json.JsonObject?) {
        if (com.videomk.app.DebugHooks.holdCountdown) { cancelCheck(); return }   // debug screenshots: nothing is ever sent (the form comes back intact)
        val send = submitFn ?: return
        if (submitting) return
        fire(if (checking) E.CheckDone else E.Tap(willCheck = false)); inlineError = null
        viewModelScope.launch {
            val r = try { send(brief) } catch (e: kotlinx.coroutines.CancellationException) { fire(E.SendFailed); throw e } catch (e: Exception) { SubmitOutcome.Offline(com.videomk.app.core.Txt.s(com.videomk.app.R.string.err_network_create)) }
            when (r) {
                is SubmitOutcome.Accepted -> { fire(E.Accepted); clearAfterSend(); sheetKind = CreateSheetKind.None; stop = null; acceptedFn?.invoke() }
                // every other end restores the form exactly as it was: the prompt, the photos and the options are untouched
                is SubmitOutcome.Stopped -> if (r.error is ApiError.Template) { fire(E.SendFailed); templateRefused(r.error.code, r.error.text) } else if (r.error is ApiError.MotionUnavailable) { fire(E.SendFailed); withdrawMotion(); inlineError = r.error.message.ifBlank { ApiError.Server.message } } else if (r.error is ApiError.PriceChanged) { fire(E.SendFailed); onPriceChanged() } else if (showStop(r.error)) fire(E.SendRefused) else { fire(E.SendFailed); inlineError = if (r.error is ApiError.LibraryClip) r.error.message else ApiError.Server.message }
                is SubmitOutcome.Offline -> { fire(E.SendFailed); sheetKind = CreateSheetKind.None; inlineError = r.message }
            }
        }
    }

    fun clearInlineError() { inlineError = null }

    /** generate itself answered blocked or paused (rare: the check already ran): the same kind sheets. */
    /** R549: set by the host; called when a request is refused for plan reasons (402/403) so the plan and the balance are read again from the server. */
    var onPlanRefused: (() -> Unit)? = null
    fun showStop(e: ApiError): Boolean { val s = CreateErrors.fromGenerate(e) ?: return false; if (s is CreateStop.Plan) onPlanRefused?.invoke(); stop = CreateErrors.withFix(s, caps, e); sheetKind = CreateSheetKind.Stop; return true }

    /** The one-tap fix of a "too long for your plan" refusal: that length, and the sheet closes on the form (the person taps Create when ready). */
    fun useShorter(minutes: Double) { setLength(minutes); dismissSheet() }

    /** The slow-check skeleton's "Make it now": stop waiting and go on without a brief. */
    fun skipCheck() { checkJob?.cancel(); sheetKind = CreateSheetKind.None; reviewToken = null; finish(null) }

    /** Closes whatever sheet is open; during the request check this is Cancel (the form comes back exactly as it was). */
    fun dismissSheet() { cancelCheck(); sheetKind = CreateSheetKind.None; stop = null }

    fun useSuggestion(s: String) { text = s; dismissSheet() }

    // questions
    fun choose(optionId: String) { flow?.choose(optionId); afterAnswer() }
    fun answerOther(t: String) { flow?.other(t); afterAnswer() }
    fun skipQuestion() { flow?.skip(); afterAnswer() }
    fun youDecide() { flow?.youDecide(); afterAnswer() }
    fun questionBack() { flow?.back(); flowVersion++ }
    fun makeItNow() { flow?.makeItNow(); afterAnswer() }
    fun editAnswer(questionId: String) { flow?.edit(questionId); summaryBrief = null; flowVersion++; sheetKind = CreateSheetKind.Asking }

    private fun afterAnswer() {
        flowVersion++
        val f = flow ?: return
        if (!f.inSummary) return
        lastAnswers = f.answerList()
        summaryCredits = null
        if (f.allSkipped()) { sheetKind = CreateSheetKind.None; goOnWithoutReview(); return }   // nothing to confirm: start at once
        sheetKind = CreateSheetKind.Summary
        summaryBrief = null; summaryLoading = true
        checkJob?.cancel()
        checkJob = viewModelScope.launch {
            val r = IntakeCheck(intakeApi).run(request(f.answerList()))
            summaryLoading = false
            when (r) { is IntakeResult.Ok -> { summaryBrief = r.brief; summaryCredits = r.credits }; is IntakeResult.NeedsCredits -> summaryCredits = r.credits ?: ReviewCredits(r.needed, r.needed, null, r.balance, false, false, null); else -> CreateErrors.fromCheck(r)?.let { stop = it; sheetKind = CreateSheetKind.Stop } }
        }
    }

    /** The summary's Create video. */
    fun confirmSummary() { sheetKind = CreateSheetKind.None; goOn(summaryBrief, summaryCredits) }
    private var summaryCredits: ReviewCredits? = null

    // ---- a presentation (PowerPoint or PDF): only where the server lists it; a video is made from photos or from a presentation, never both

    var deckState by mutableStateOf<DeckState>(DeckState.Idle)
        private set
    private var minutesBeforeDeck: Double? = null
    private val deckRoot = java.io.File(app.cacheDir, "deck").also { DeckJourney.cleanLeftovers(it) }   // an app start removes what a killed process left
    val deck = DeckJourney(viewModelScope, deckRoot, onState = { onDeckState(it) })
    private val attachment = DeckAttachment(deck, { totalPhotos }, { photos.clear(); photoQueue.clear(); library.clear(); libraryClipper.clear(); cleanupIfIdle(); notice = null })

    // ---- R407 / R408: the attached TEXT (a long paste turned into a file, a .txt/.md/.rtf/.docx, a PDF that reads as text): its own slot with the same journey as a presentation
    // (upload, the server reads it, a status). It never replaces photos and never asks a question, except a PDF that reads as slides while photos are attached.
    var docState by mutableStateOf<DeckState>(DeckState.Idle)
        private set
    private val docRoot = java.io.File(app.cacheDir, "doc").also { DeckJourney.cleanLeftovers(it) }
    val docs = DeckJourney(viewModelScope, docRoot, onState = { onDocState(it) }, check = com.videomk.app.core.Docs::check)
    /** What the person chose for the text (Script / Notes); Auto shows what the server decided in the quote. */
    var docMode by mutableStateOf(com.videomk.app.core.DocMode.Auto)
    /** The pasted text (kept in memory for the preview and the edit); null for a file the person chose. */
    var pastedText by mutableStateOf<String?>(null)
        private set
    /** The first part of a plain text file, for the chip's preview (read on the phone; never uploaded for this). */
    var docPreview by mutableStateOf<String?>(null)
        private set
    /** The person chose "use the text as the script" for a PDF the server read as slides. */
    var docScript by mutableStateOf(false)
        private set
    /** A PDF read as slides while photos are attached: the one question. */
    var mixedDoc by mutableStateOf(false)
        private set
    /** One quiet line about the text (pasted, replaced). */
    var docHint by mutableStateOf<String?>(null)
    val docReady: DeckState.Ready? get() = docState as? DeckState.Ready
    /** The text that goes with this request (a deck-looking PDF only after the person said so). */
    val activeDoc: DeckReady? get() = docReady?.info?.takeIf { it.kind == "document" || docScript }
    val docBusy: Boolean get() = docState is DeckState.Copying || docState is DeckState.Uploading || docState is DeckState.Processing
    /** The typed `documents` field of quote, review and Create. */
    val docRefs: List<com.videomk.app.core.DocRef> get() = (link as? com.videomk.app.core.LinkState.Ready)?.let { listOf(com.videomk.app.core.WebLink.docRef(it.ready)) } ?: com.videomk.app.core.Docs.refs(activeDoc?.id, docMode)
    private fun docTitle(): String? = activeDoc?.let { if (pastedText != null || docReady?.name == com.videomk.app.core.Docs.PASTED_NAME) Txt.s(R.string.deck_doc_pasted, "%,d".format(pastedText?.length ?: it.doc?.chars ?: 0)) else DeckOptions.title(docReady?.name) }
    val docCaps: com.videomk.app.core.DocCaps? get() = if (caps.fromServer) caps.documents else null
    val promptMax: Int get() = caps.promptMaxChars

    /** A picked file (or the pasted text, as a file) goes through the document journey. Photos stay. */
    fun addDoc(pick: DeckPick, pasted: String? = null): Boolean {
        val c = docCaps ?: return false
        dictation.stop()
        pastedText = pasted; docPreview = null; docScript = false; mixedDoc = false
        docs.start(pick, com.videomk.app.core.Docs.journeyCaps(c, caps.deck))
        if (pasted == null && com.videomk.app.core.Docs.hasLocalPreview(pick.name)) viewModelScope.launch(kotlinx.coroutines.Dispatchers.IO) {
            val head = runCatching { pick.open()?.use { ins -> String(ins.readNBytes(4096), Charsets.UTF_8) } }.getOrNull()
            if (docs.state.attached) docPreview = head
        }
        return true
    }

    /** A long paste: what the person typed stays, the pasted text becomes an attached `.txt` read by the server. */
    fun attachPasted(text: String) {
        val bytes = text.toByteArray(Charsets.UTF_8)
        docHint = if (docState.attached) Txt.s(R.string.deck_doc_replaced, Txt.s(R.string.deck_doc_pasted, "%,d".format(text.length))) else Txt.s(R.string.deck_doc_pasted_hint)
        addDoc(DeckPick(com.videomk.app.core.Docs.PASTED_NAME, "text/plain", bytes.size.toLong()) { java.io.ByteArrayInputStream(bytes) }, pasted = text)
    }

    /** The field changed: a paste longer than the server's threshold becomes the attached text and the box keeps the person's own words. True when it was a paste. */
    fun onTextEdited(new: String): Boolean {
        val paste = com.videomk.app.core.Docs.pasteOf(text, new, caps.pasteToFileChars, docCaps != null)
        if (paste == null) { text = new; return false }
        text = paste.rest
        attachPasted(paste.pasted)
        return true
    }

    // ---- R475 (docs/WEB_ADDRESS_INPUT.md section 10): a pasted web address becomes the "Use this page" card. The SERVER reads the page; the page is the one reference document.

    private val features: com.videomk.app.core.FeatureApi? get() = runCatching { (getApplication<Application>() as? com.videomk.app.VideoMkApp)?.container?.features }.getOrNull()
    var link by mutableStateOf<com.videomk.app.core.LinkState>(com.videomk.app.core.LinkState.Idle)
        private set
    /** "This page replaces the text you attached before." once, when a page replaced an attached text. */
    var linkReplaced by mutableStateOf(false)
        private set
    private var linkJob: kotlinx.coroutines.Job? = null
    /** Links are offered only where the server lists `web_address`, and never next to a presentation. */
    val linksOffered: Boolean get() = caps.webAddress && !deckState.attached

    /** The field changed by a paste of exactly one web address: the box keeps what was there and the page is read. True when it was taken. */
    fun onLinkPaste(old: String, new: String): Boolean {
        if (!linksOffered) return false
        val (rest, url) = com.videomk.app.core.WebLink.pastedLink(old, new) ?: return false
        text = rest
        startLink(url)
        return true
    }

    /** Reads [url] on the server (one call, up to about 30 s). A page and an attached text replace each other. */
    fun startLink(url: String) {
        val api = features ?: return
        linkJob?.cancel()
        dictation.stop()
        linkReplaced = docState.attached
        if (docState.attached) removeDoc()
        val site = com.videomk.app.core.WebLink.host(url)
        link = com.videomk.app.core.LinkState.Reading(url, site)
        linkJob = viewModelScope.launch {
            link = when (val r = api.readLink(url)) {
                is com.videomk.app.core.LinkReadResult.Ready -> com.videomk.app.core.LinkState.Ready(r.ready)
                is com.videomk.app.core.LinkReadResult.Failed -> if (r.code == "cancelled") com.videomk.app.core.LinkState.Idle else com.videomk.app.core.LinkState.Failed(url, site, r.code)
            }
        }
    }

    fun retryLink() { (link as? com.videomk.app.core.LinkState.Failed)?.let { startLink(it.url) } }
    fun removeLink() { linkJob?.cancel(); linkJob = null; link = com.videomk.app.core.LinkState.Idle; linkReplaced = false }
    /** Create waits while the page is read. */
    val linkReading: Boolean get() = link is com.videomk.app.core.LinkState.Reading

    /** Debug screenshots: the screen to open at start (DebugHooks.open). */
    var debugOpen: String? = null

    // ---- W2.3: "Filled in from your video" (Make another's shortcut)
    var fromVideoNote by mutableStateOf<String?>(null)

    /**
     * W2.3: a "Make another" chip opens Create filled from the finished video's WHOLE request (`GET videos/{id}/draft`): words, My media items that still exist, shape, length, look and cast,
     * ingredients, sketch style, music, motion, voice (dropped when the language changes), mood, track, pace; the chip's change on top; one calm line. Nothing is charged until Create.
     * Where the server has no draft, the chip does what it always did (the idea and the one change).
     */
    fun makeAnother(videoId: String, prompt: String, kind: com.videomk.app.core.RemixKind?, media: com.videomk.app.core.MediaApi?, loadDraft: suspend (String) -> com.videomk.app.core.VideoDraft?, loadChoices: suspend (String) -> com.videomk.app.core.DraftChoices?, aspect: String? = null) {
        text = prompt
        fun change(o: CreateOptions): CreateOptions {
            var n = o
            kind?.let { k -> com.videomk.app.core.Remix.apply(n, k, caps)?.let { n = it } }
            aspect?.let { a -> com.videomk.app.core.CreatePlatforms.chips(caps).firstOrNull { it.aspect == a && it.enabled }?.let { chip -> n = com.videomk.app.core.CreatePlatforms.select(n, chip, false, caps.presets) } ?: run { n = n.copy(aspect = a) } }
            return n
        }
        options = change(options); touched = true
        if (kind == com.videomk.app.core.RemixKind.Cut30) lengthChosen = true
        restoreAttachments(com.videomk.app.core.RestoreSnapshot(videoId = videoId), media, loadDraft, finishOptions = { o, draft ->
            val choices = runCatching { loadChoices(videoId) }.getOrNull()
            change(choices?.applyTo(o, kind?.let { com.videomk.app.core.Remix.languageOf(it) }, draft?.language) ?: o)
        }, fromVideo = true)
    }

    fun removeDoc() { docs.cancel(); pastedText = null; docPreview = null; docScript = false; mixedDoc = false; docHint = null }

    /** A PDF the server read as slides moves to the presentation slot without a second upload. */
    fun docToSlides() {
        val r = docReady ?: return
        if (r.info.slides <= 0) return
        adoptAsDeck(r)
    }

    private fun adoptAsDeck(r: DeckState.Ready) {
        deck.adopt(r.info.id, r.name, r.info)
        removeDoc()
        options = DeckOptions.landscape(options, caps); touched = true
    }

    /** The one question when a PDF reads as slides and photos are attached: the presentation, the photos, or the text as the script with the photos as pictures. */
    fun resolveMixedDoc(choice: MixedDoc) {
        mixedDoc = false
        val r = docReady ?: return
        when (choice) {
            MixedDoc.Script -> docScript = true
            MixedDoc.Media -> removeDoc()
            MixedDoc.Deck -> { photos.clear(); photoQueue.clear(); library.clear(); libraryClipper.clear(); cleanupIfIdle(); notice = null; adoptAsDeck(r) }
        }
    }
    enum class MixedDoc { Script, Deck, Media }

    private fun onDocState(s: DeckState) {
        val before = docState
        docState = s
        val beforeId = (before as? DeckState.Ready)?.info?.id
        val id = (s as? DeckState.Ready)?.info?.id
        if (id != beforeId) { docMode = com.videomk.app.core.DocMode.Auto; docScript = false; mixedDoc = false }   // a different text starts with the defaults
        if (s is DeckState.Ready && s.info.kind == "deck" && !docScript && before !is DeckState.Ready) {
            // a PDF the server read as slides: with nothing attached it simply becomes the presentation (today's card); with photos attached the person is asked
            if (attachedTotal == 0 && !deckState.attached) adoptAsDeck(s) else mixedDoc = true
        }
    }

    /** The real calls (or the debug fakes); the Create screen hands them over when it opens. */
    // ---- the person's own video clips (docs/VIDEO_UPLOAD_CLIENTS_2026-11-28.md)
    /** Every clip on the screen, in the order added (the strip draws them after the photos). */
    var clips by mutableStateOf<List<ClipEntry>>(emptyList())
        private set
    /** R253 (C3b): the clip pipeline lives in the app (it outlives this screen: a Create can be tapped while clips are still going up). Without an app container (previews) it is local. */
    val clipper: ClipController = (runCatching { container?.clipper }.getOrNull() ?: ClipController(viewModelScope, java.io.File(app.cacheDir, "clips").also { ClipController.cleanLeftovers(it) }, AndroidClipMedia(app))).also {
        it.onState = { list -> clips = list }; it.onDuplicate = { announceDuplicates() }; it.otherIdentities = { wholeIdentities.values(wholeLive()) }; it.defaultSound = { soundOfVideos }; it.network = uploadGate; it.useDates = { settings.useDates }   // R296: the Settings switch for dates covers videos too
        clips = it.visible
    }

    // ---- My media videos in this video (docs/MEDIA_VIDEOS_RAW_2026-11-29.md): once per video, which 5 seconds and whether to use its sound; the server prepares that cut
    var libraryClips by mutableStateOf<List<com.videomk.app.core.LibraryClip>>(emptyList())
        private set
    val libraryClipper: com.videomk.app.core.LibraryClipController = com.videomk.app.core.LibraryClipController(onState = { libraryClips = it }).also { it.defaultSound = { soundOfVideos } }

    /** "Use the sound of my videos" (Options, on by default; only drawn while a video is attached): one answer for every video, none of them is asked. */
    var soundOfVideos by mutableStateOf(true)
        private set
    fun chooseSoundOfVideos(on: Boolean) { soundOfVideos = on; clipper.setSound(on); libraryClipper.setSound(on) }
    fun attachClipApi(api: ClipApi?, uploader: ClipUploader?) { clipper.attach(api, uploader) }
    /** Pick answered: false when the video already holds all its clips (the caller says so). */
    fun addVideo(pick: VideoPick): Boolean = clipper.add(pick)
    /** A batch from the picker: how many were taken (fewer than given when the video or today's clips run out). */
    fun addVideos(picks: List<VideoPick>, order: List<Long>? = null): Int {
        // R269: a video is read by AI services as soon as it is added: ask first (once). Not now: nothing is read or sent.
        val gate = container?.aiConsent
        if (gate != null && !gate.isGranted) { viewModelScope.launch { if (gate.request()) addVideosNow(picks, order) }; return picks.take(remaining).size }
        return addVideosNow(picks, order)
    }

    private fun addVideosNow(picks: List<VideoPick>, order: List<Long>? = null): Int {
        val take = picks.take(remaining)
        val c = caps.videoUpload
        // R253: where the server says `whole_file`, a phone video longer than the light threshold is NOT cut: it goes up whole (understood by the producer); a short one keeps the clip path
        if (take.isEmpty() || c?.wholeFile != true || wholeController == null) return clipper.addAll(take, order)
        val places = order?.take(take.size) ?: reserveSeqs(take.size)
        arrivals.begin(take.size)   // R315: from here until each is a tile, Create holds for them
        viewModelScope.launch { try { routeVideos(take, places, c) } finally { arrivals.end(take.size) } }
        return take.size
    }

    private suspend fun routeVideos(take: List<VideoPick>, places: List<Long>, c: com.videomk.app.core.VideoUploadCaps) {
        val media = AndroidClipMedia(getApplication())
        val probes = withContext(Dispatchers.IO) { take.map { p -> runCatching { media.probe(p) }.getOrNull() } }
        // a video longer than the light threshold goes whole; a short one keeps the clip path, unless the clip pipeline has no room left (a short video then goes up whole too: it is never refused for that)
        var room = clipper.allowance
        val wholeIdx = take.indices.filter { i -> com.videomk.app.core.WholeRules.isWhole(c, probes[i]?.durationMs) || (room-- <= 0) }
        val shortIdx = take.indices.filter { it !in wholeIdx }
        if (shortIdx.isNotEmpty()) clipper.addAll(shortIdx.map { take[it] }, shortIdx.map { places[it] })
        if (wholeIdx.isEmpty()) return
        // R357: a recording already in the tray (a whole video of the draft, or a clip) is skipped silently, whatever URI the picker gave it; a draft video restored from the queue is read now (two chunks)
        val keys = withContext(Dispatchers.IO) { wholeIdx.map { i -> com.videomk.app.core.ContentIdentity.of(take[i].size, take[i].open) } }
        withContext(Dispatchers.IO) { ensureWholeIdentities() }
        val fresh = ArrayList<Int>(); val freshKeys = ArrayList<String?>()
        for ((n, i) in wholeIdx.withIndex()) {
            val key = keys[n]
            if (wholeIdentities.isRepeat(key, also = clipper.knownIdentities(), live = wholeLive()) || (key != null && key in freshKeys)) { wholeIdentities.skipOne(); announceDuplicates() }
            else { fresh += i; freshKeys += key }
        }
        if (fresh.isEmpty()) return
        val known = fresh.map { i -> com.videomk.app.data.RawVideoController.Known((take[i].handle as? Uri) ?: return@map null, probes[i]?.durationMs, probes[i]?.hasAudio != false, probes[i]?.thumb, probes[i]?.createdUtc) }
        val made = wholeController?.addKnown(known.filterNotNull()) ?: return
        var k = 0
        for ((n, i) in fresh.withIndex()) {
            if (known[n] == null) continue
            val item = made.getOrNull(k++) ?: continue
            seqs[item.id] = places[i]; draftWhole += item.id; wholeIdentities.remember(item.id, freshKeys[n])
        }
        refreshWhole()
    }
    fun addVideoNote(): String? = null
    /** "Keep in my media" for the ready clips of this draft: entry id -> state. A clip the server already holds in My media (`kept`) is kept from the start. */
    enum class KeepUi { Keeping, Kept, Failed }
    var keeps by mutableStateOf<Map<String, KeepUi>>(emptyMap()); private set
    fun keepUi(e: ClipEntry): KeepUi? = keeps[e.id] ?: if (e.info?.kept == true) KeepUi.Kept else null
    /** The ready clips not yet kept; the row says "Keep in my media" while any is left. */
    val keepable: List<ClipEntry> get() = clips.filter { it.ready && it.serverId != null && keepUi(it) != KeepUi.Kept }
    fun keepClips(api: com.videomk.app.core.MediaApi?) {
        val a = api ?: return
        for (e in clips.filter { it.ready && it.serverId != null && keepUi(it).let { s -> s == null || s == KeepUi.Failed } }) keepOne(a, e)
    }
    /** "Keep in VideoMK library" for one clip (the video sheet). */
    fun keepClip(api: com.videomk.app.core.MediaApi?, id: String) {
        val a = api ?: return
        clips.firstOrNull { it.id == id && it.ready && it.serverId != null && keepUi(it).let { s -> s == null || s == KeepUi.Failed } }?.let { keepOne(a, it) }
    }
    private fun keepOne(a: com.videomk.app.core.MediaApi, e: ClipEntry) {
        keeps = keeps + (e.id to KeepUi.Keeping)
        viewModelScope.launch {
            try { a.keep(e.serverId!!, e.captured?.taken); keeps = keeps + (e.id to KeepUi.Kept) }   // R296: the clip kept in My media carries the time its ORIGINAL was filmed
            catch (x: kotlinx.coroutines.CancellationException) { throw x }
            catch (x: Exception) { keeps = keeps + (e.id to KeepUi.Failed); notice = com.videomk.app.core.MediaVideoErrors.of(x).text() }
        }
    }

    /** Try again on one item of the strip or the grid: a phone video that failed goes up again (its sound follows the switch); anything else has nothing to retry. */
    fun retryItem(item: com.videomk.app.core.AttachedItem) {
        if (item.origin == com.videomk.app.core.ItemOrigin.PhonePhoto) { photoQueue.retry(item.id); return }   // R249: a photo that did not upload goes up again
        if (item.origin != com.videomk.app.core.ItemOrigin.PhoneVideo) return
        if (item.id in draftWhole) { wholeController?.queue?.retry(item.id); wholeController?.start(); return }   // R253: a whole video that did not upload carries on from the last part that arrived
        val stalled = (clips.firstOrNull { it.id == item.id }?.phase as? ClipPhase.Failed)?.failure?.problem == com.videomk.app.core.VideoProblem.Stalled
        if (stalled) clipper.keepWaiting(item.id) else clipper.retry(item.id)   // a slow one is looked at again; a failed one goes up again
    }

    /** The trim of a My media video: it starts at [start] seconds (the first seconds by default). */
    fun trimLibrary(id: String, start: Double) {
        val e = libraryClipper.entries.firstOrNull { it.id == id } ?: return
        libraryClipper.choose(id, e.choice.copy(start = start))
    }

    /** Debug and tests only (R253): puts whole phone videos on the real whole-video queue as the picker's route would (the fake server and the fake uploader take it from there). */
    fun debugAddWhole(items: List<com.videomk.app.core.RawItem>) {
        val c = wholeController ?: return
        c.addPrepared(items.map { it.copy(transient = true) })
        for (i in items) { seqs[i.id] = ++attachSeq; draftWhole += i.id }
        refreshWhole()
    }

    /** Debug and tests only: puts entries on screen as the journey would. */
    fun debugSetClips(list: List<ClipEntry>) { clips = list }


    /** Removes every photo of the draft (the grid's "Remove all"). */
    fun removeAllPhotos() { photos.clear(); photoQueue.clear(); library.clear(); libraryClipper.clear(); cleanupIfIdle() }

    fun attachDeckApi(api: DeckApi?, uploader: DeckUploader?) { deck.attach(api, uploader); docs.attach(api, uploader) }

    val deckVerticalWarning: Boolean get() = DeckOptions.verticalWarning(options, deckState.attached)

    /** A picked file. False when photos exist and [replacePhotos] is not set (nothing changed: the caller asks first). */
    fun addDeck(pick: DeckPick, replacePhotos: Boolean): Boolean {
        val c = caps.deck ?: return false
        dictation.stop()
        val ok = attachment.add(pick, c, replacePhotos)
        if (ok) { options = DeckOptions.landscape(options, caps); touched = true }   // slides are wide: 16:9 unless the person picks another shape later
        return ok
    }

    fun removeDeck() { deck.cancel() }

    /** Debug launches only: the pick waits for the capabilities (the feature exists only where the server lists it) and for the Create screen's api. */
    private var waitingDeck: DeckPick? = null
    fun addDeckWhenReady(pick: DeckPick) { if (caps.deck != null) addDeck(pick, true) else waitingDeck = pick }

    fun useSuggestedLength() { deck.ready?.let { options = DeckOptions.useSuggestion(options, it); touched = true; touchTemplate("length") } }

    fun useLandscape() { options = DeckOptions.landscape(options, caps); touched = true }

    private fun onDeckState(s: DeckState) {
        val before = deckState
        deckState = s
        if (s is DeckState.Ready) {
            if (before !is DeckState.Ready) { minutesBeforeDeck = options.minutes; options = DeckOptions.onReady(options, s.info) }
        } else if (before is DeckState.Ready || options.useSuggestedLength) {
            options = DeckOptions.onGone(options, minutesBeforeDeck); minutesBeforeDeck = null
        }
    }

    // started last, when every property above exists
    init { restoreDraft() }

    init {
        // R253: the whole videos of the draft follow the app's whole-video queue (progress, held, failed, ready)
        viewModelScope.launch { wholeController?.queue?.items?.collect { refreshWhole() } }
    }

    init {
        // R435: the copy of a video attached to one Create serves the output selected NOW; a later pick of a higher output is told once (the copy is made once; "Original" gives a full-size source)
        viewModelScope.launch {
            androidx.compose.runtime.snapshotFlow { options.resolution to caps }.collect { (res, c) ->
                wholeController?.setOptimise(c.uploadOptimise, com.videomk.app.core.UploadOptimise.profileResolution(res, c.resolutions.filter { it.available }.map { it.id }))
                if (com.videomk.app.core.UploadOptimise.outgrown(res, wholeItems.mapNotNull { it.opt?.profile })) showNotice(getApplication<Application>().getString(R.string.upload_opt_outgrown, res))
            }
        }
    }

    init {
        viewModelScope.launch {
            androidx.compose.runtime.snapshotFlow { quoteInputs() }.collect { inputs ->
                lastQuoteInputs = inputs
                quote.ask(inputs)
            }
        }
    }

    override fun onCleared() {
        photoQueue.close()   // the files stay; the journal brings the draft back
        quote.cancel()
        if (container?.clipper === clipper) { clipper.onState = {}; clipper.onDuplicate = {}; clipper.otherIdentities = { emptySet() }; clipper.defaultSound = { true } } else clipper.release()   // R253: the app's clip pipeline keeps going
        deck.release(); docs.release()
        cache.endSession()
        dictation.release()
    }
}
