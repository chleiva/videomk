import Observation
import SwiftUI
import VideoMKCore

/// The Create screen's state: the form, what the server offers, and the steps after the button (check, questions, summary, kind answers).
/// What the quote is asked, as one value, so the screen asks again exactly when it changes.
struct QuoteAsk: Equatable { var on: Bool; var inputs: QuoteInputs? }

@MainActor @Observable
final class CreateModel {
    enum Stage: Equatable {
        case form
        case questions(IntakeFlow)
        case summary(IntakeFlow, brief: [String: String]?)
        case notSupported(message: String?, suggestion: String?)
        /// R315: the request needs the person's own recording and nothing is attached: "Attach your recording".
        case needsMedia(message: String?)
        case blocked(String?)
        case paused(message: String?, retryAfter: Int?)
    }

    var form = CreateForm() { didSet { trackTemplate(from: oldValue) } }
    // Templates (R387, docs/TEMPLATES_R387.md): the gallery sheet, the server's one line about the template, a refusal, the suggestions turned down this session, and what "Remove template" puts back. See CreateModelTemplates.swift.
    var showTemplates = false
    /// "Change this" opens the settings sheet at this section (look, recording, size, sound, extras); the sheet reads it once.
    var settingsJump: String?
    var templateNote: String?
    var templateError: String?
    var templateDismissed: [String] = []
    @ObservationIgnored var templatePrev: CreateForm?
    @ObservationIgnored var templatePrevOwnMedia: Bool?
    @ObservationIgnored var templateInserted: String?
    @ObservationIgnored var templateApplying = false
    private(set) var caps = CreateCapabilities.fallback
    var stage: Stage = .form
    /// After the Create tap: the button becomes a live capsule ("Checking your request", then "Starting your video") and the form is locked.
    private(set) var capsule = CreateCapsule()
    /// R340: the credits confirmation (docs/CREDIT_CONFIRM_R340.md): after the review, "This video will use N credits" counts down and the video starts by itself. Nil outside that moment.
    private(set) var confirm: ConfirmSession?
    /// R340: the review said the balance cannot pay for this video: "You need N credits and have M" with Get credits / Edit request. Nothing was started.
    private(set) var short: ShortSession?
    /// R340: the token of the confirmed review: Create sends it, so the number shown is the number charged (nil: Create goes on without one).
    private(set) var reviewToken: String?
    /// R340: silent re-reviews already made for this tap (a 409 `price_changed`): at most `ReReviewBudget.max`.
    private(set) var reReviews = 0
    /// R340: the credits of the review that fed the summary sheet (questions answered): the confirmation comes after its Create.
    @ObservationIgnored private var lastSubmit: (([String: String]?) -> Void)?
    @ObservationIgnored private var lastReview: (mediaCount: Int, libraryMedia: [String])?
    /// `lines`: the review's "We understood" lines usable for this form (slice 5); `waiting`: a question is shown and the countdown waits for the answer (slice 7).
    struct ConfirmSession: Equatable { var credits: ReviewCredits; var brief: [String: String]?; var countdown: ConfirmCountdown; var assistive: Bool; var generation: Int; var lines: [UnderstoodLine] = []; var waiting = false }
    struct ShortSession: Equatable { var needed: Int; var balance: Int }
    @ObservationIgnored private var generation = 0

    /// One line under the button when the video could not be started: the form is back exactly as it was.
    var startError: String?
    /// An example chosen on the home screen: Create types it into the prompt when it opens.
    var typeIn: String?
    var showMore = false
    /// The Look sheet (tiles, cast, the board switch). Only when the server lists `looks.look`.
    var showLook = false
    var showCast = false           // the Characters sheet (a look with a cast)
    /// One line under the attachments when photos or a presentation sent the look back to Auto.
    var lookNotice: String?
    /// "My holiday in Thailand" opens Add photos straight away, on My media when the library has photos.
    var autoOpenPhotos: AutoOpen?
    struct AutoOpen: Equatable { var library: Bool }
    let photos = PhotoAttachments()
    /// R252: photos go up when they are attached (three at a time, in order, under the one network rule): the strip and the grid read their state here.
    let photoQueue: PhotoUploadQueue
    @ObservationIgnored private let ownerBox = QueueOwner()
    /// R252: the server quote (price, time, fit, limits, token): one answer for what is attached now.
    private(set) var quoteView = QuoteView()
    @ObservationIgnored private var quoteController: QuoteController?
    /// "That's a lot for 2 min" was dismissed (by choosing, changing or ignoring) at this length: it shows once per length choice.
    var fitDismissedFor: Double?
    /// The place of each My media item in the order attached (they come in through the library picker, not through this model).
    private(set) var librarySeq: [String: Int] = [:]
    func noteLibrary(_ ids: [String]) {
        for id in ids where librarySeq[id] == nil { librarySeq[id] = nextSeqs(1)[0] }
        for k in librarySeq.keys where !ids.contains(k) { librarySeq[k] = nil }
    }
    /// One counter for the order of attaching, across photos, My media items and videos.
    @ObservationIgnored private var seqCounter = 0
    func nextSeqs(_ n: Int) -> [Int] { defer { seqCounter += max(0, n) }; return (0..<max(0, n)).map { seqCounter + $0 } }
    /// R252: "Use the sound of my videos" (Options, default on): wired to the clips from the phone and the videos of My media.
    var soundOfVideos = true { didSet { guard soundOfVideos != oldValue else { return }; clips.setSound(soundOfVideos); libraryClips.setSound(soundOfVideos) } }
    /// One line under the attachments when "Edit and send again" could not bring everything back (an item that is gone was left out).
    var restoreNotice: String?
    /// The symbol of that line (W2.3 "Filled in from your video" is information, not a warning); nil: the warning mark.
    var restoreNoticeSymbol: String?
    func restorePhotos(_ list: [RestoredPhoto]) { restoreNotice = nil; restoreNoticeSymbol = nil; if !list.isEmpty { photos.restore(list) } }
    /// R287: the saved request Create replaces: it is deleted only when the new request is saved (`AppModel.submit(replacing:)`), never at the tap.
    var replacesPending: String?
    /// R287: the dictation clips of the restored request; the screen hands them to the dictation (their cost stays recorded on the video).
    var restoredDictationIDs: [String] = []
    /// R287: "Edit and send again": the options, the dictation clips and the photos of the saved request come back (the library items and clips are checked by `AppModel.restoreAttachments`).
    func restoreRequest(_ s: RestoreSnapshot) {
        replacesPending = s.pendingID
        if let o = s.options, o.deck == nil { form.restore(options: o, caps: caps) }
        restoredDictationIDs = s.dictationIDs
        restorePhotos(s.photos)
    }
    /// What this request is made with, for "Edit and send again" if it is refused or fails: the library items (and the 5 seconds chosen for each video) and the ready clips.
    func restoreSnapshot(library: [LibraryPhoto]) -> RestoreSnapshot {
        // R315: a whole phone video that is ready comes back as a library video (the server still holds its transient copy); the ones still on their way come back from the saved request (`whole`)
        let ready: [LibraryPhoto] = deck.ready == nil ? (whole?.items ?? []).compactMap { x in
            guard case .ready(let sid) = WaitMapping.ofRaw(x), !library.contains(where: { $0.id == sid }) else { return nil }
            return x.item ?? LibraryPhoto(id: sid, kind: "video", duration: x.duration, hasAudio: x.hasAudio)
        } : []
        return RestoreSnapshot(library: library + ready, libraryChoices: libraryWithWhole([]).choices, clips: deck.ready == nil ? clips.entries.filter { $0.isReady && $0.serverID != nil } : [])
    }
    /// "Add a presentation": the deck being uploaded and read. A video is made from a deck or from photos, never both.
    let deck: DeckJourney
    /// R407 / R408: the attached TEXT of the video (a long paste turned into a file, a .txt/.md/.rtf/.docx, a PDF that reads as text): its own journey, the same server flow as a presentation.
    let docs: DeckJourney
    /// What the person chose for the text ("Use as script" / "Use as notes"); `.auto` shows the server's reading from the quote.
    var docMode: DocMode = .auto
    /// The pasted text itself (kept in memory for the preview and the edit); nil for a file the person chose.
    var pastedText: String?
    /// The first part of a plain text file, read on the phone for the preview.
    var docPreview: String?
    /// The person chose "Use the text as the script" for a PDF the server read as slides.
    var docScript = false
    /// A PDF read as slides while photos are attached: the one question (three answers).
    var mixedDoc = false
    @ObservationIgnored var docID = ""
    /// R475: a pasted web address as the source text (`capabilities.web_address`): reading, ready (title, site, words) or a plain reason. The same slot as the attached text.
    var link: LinkState = .idle
    @ObservationIgnored var linkTask: Task<Void, Never>?
    @ObservationIgnored var debugAnswered = false
    /// The person's own short video clips: picked, asked about their sound, uploaded and checked. Photos and clips share the strip.
    let clips: ClipsModel
    /// Videos of My media attached to the draft: once per video, which 5 seconds and whether to use the sound; the server prepares that cut (docs/MEDIA_VIDEOS_RAW_2026-11-29.md section 6).
    let libraryClips = LibraryClipsModel()
    /// R315: phone videos that go up WHOLE (where the server says `whole_file`): their queue is app scoped, so the uploads outlive this screen. Nil without a real backend (fake runs keep the clip road).
    let whole: WholeVideosModel?
    let api: (any CreateServing)?
    /// R196: does this person have a video making or finished (the app answers); with the server's `first_video` it decides the first-run Create.
    @ObservationIgnored var hasVideos: () -> Bool = { true }
    /// The starter ideas and the first-run defaults are on: the server lets this person make a first video here and none exists yet.
    var firstRun: Bool { FirstRun.active(caps, hasVideos: hasVideos()) }
    private func applyFirstRun() { if firstRun { FirstRun.apply(to: &form, caps: caps, appLanguage: Localization.shared.language.rawValue) } }
    private(set) var userID: String?
    private var loaded = false
    private var draftRestored = false
    private var defaultsApplied = false      // the remembered platform, length and look are applied once real capabilities are known (a failed first request must not throw them away)
    private var openedMinutes: Double?     // a length chosen when the screen opened (an example's) survives the capabilities arriving

    init(api: (any CreateServing)?, deckUploader: (any DeckUploading)? = nil, deckStore: DeckTempStore = DeckTempStore()) {
        self.api = api
        let fake = api is FakeCreateAPI
        var timing = DeckTiming()
        if fake { timing.intervals = [(.infinity, 0.4)] }
        clips = ClipsModel(media: AVClipMedia(), directory: PickedMovie.directory)
        clips.wipe()      // an app start removes what a killed process left
        whole = (api as? APIClient).map { WholeVideosModel(api: LibraryClient(api: $0)) }
        clips.uploadGate = UploadCenter.shared.gate
        let sender: @Sendable (String, Data) async throws -> String
        if let client = api as? APIClient { let transport = AppQueueTransport(api: client); sender = { key, data in try await transport.uploadPhoto(key: key, data: data, waiting: {}) } }
        else { sender = Self.fakeSender }
        let owner = ownerBox
        photoQueue = PhotoUploadQueue(send: sender, gate: UploadCenter.shared.gate, journal: FilePhotoJournal(directory: DraftFiles.directory, owner: { owner.value }))
        photoQueue.onCancelled = { id in BackgroundPhotoUploader.shared.cancel(key: "draft/\(id)") }
        photos.queue = photoQueue
        deck = DeckJourney(api: api as? any DeckServing, uploader: deckUploader ?? (fake ? FakeDeckUploader(Self.fakeScript) : DeckS3Uploader()), store: deckStore, timing: timing)
        docs = DeckJourney(api: api as? any DeckServing, uploader: deckUploader ?? (fake ? FakeDeckUploader(Self.fakeScript) : DeckS3Uploader()), store: deckStore, timing: timing)
        wireDuplicateGuard()
    }

    /// Fake runs: a photo "goes up" after a moment. `VMK_DEBUG_UPLOAD=slow` never ends (the bars stay on screen), `part:N` lets the first N finish and holds the rest, `fail:N` makes the first N photos fail
    /// every try (they end as "didn't upload").
    nonisolated static var fakeSender: @Sendable (String, Data) async throws -> String {
        #if DEBUG
        let script = FakeUpload(ProcessInfo.processInfo.environment["VMK_DEBUG_UPLOAD"] ?? "")
        return { key, _ in
            try await Task.sleep(for: .milliseconds(script.fastFail ? 50 : 300))
            switch script.verdict(key) {
            case .ok: return "fake-" + key
            case .fail: throw APIError.server
            case .hold: try await Task.sleep(for: .seconds(3600)); throw CancellationError()
            }
        }
        #else
        return { _, _ in throw APIError.server }
        #endif
    }
    private final class FakeUpload: @unchecked Sendable {
        enum Verdict { case ok, fail, hold }
        private let lock = NSLock(); private var seen: [String] = []
        private let mode: String, n: Int
        init(_ spec: String) { let p = spec.split(separator: ":", maxSplits: 1).map(String.init); mode = p.first ?? ""; n = p.count > 1 ? Int(p[1]) ?? 0 : 0 }
        var fastFail: Bool { mode == "fail" }
        func verdict(_ key: String) -> Verdict {
            lock.withLock {
                if !seen.contains(key) { seen.append(key) }
                let index = seen.firstIndex(of: key) ?? 0
                switch mode {
                case "slow": return .hold
                case "part": return index < n ? .ok : .hold
                case "fail": return index < n ? .fail : .ok
                default: return .ok
                }
            }
        }
    }

    /// The fake server's script for the fake upload (debug runs only; production never reads it).
    nonisolated static var fakeScript: FakeDeckScript {
        #if DEBUG
        FakeDeckScript.parse(ProcessInfo.processInfo.environment["VMK_DEBUG_DECK"] ?? "ok")
        #else
        FakeDeckScript()
        #endif
    }

    /// R207/R218: what the person sees while the options are unknown. `loading`: the request is on its way; `failed`: it failed (offline, a 5xx, a refused session) and what is shown is the
    /// last answer kept on this phone, or the bare 16:9 fallback; Create says why in one line with Try again, and never calls a format "coming soon" on a guess.
    typealias CapsState = CapsPhase
    private(set) var capsState: CapsState = .loading
    /// Why the last try failed (nil before any failure and after a success): the sentence tells the truth about it (connection, server, sign-in).
    private(set) var capsProblem: CapsProblem?
    @ObservationIgnored var capsCache = CapsCache()
    @ObservationIgnored private let capsRunner = CapsRunner(loader: CreateModel.capsLoader())      // one load at a time: a newer call ends an older one without a word
    private static func capsLoader() -> CapsLoader {
        #if DEBUG
        // screenshot runs with `VMK_DEBUG_CAPS=fail`: the quick tries are short, so the failure line is on screen within a second
        if ProcessInfo.processInfo.environment["VMK_DEBUG_CAPS"] == "fail" { return CapsLoader(quick: [0.1, 0.1, 0.1], slow: [30], wait: { try await Task.sleep(for: .seconds($0)) }) }
        #endif
        return CapsLoader()
    }
    /// R269: called with every fresh capabilities answer (not the saved copy): the AI consent status rides along with the options.
    @ObservationIgnored var onFreshCapabilities: ((CreateCapabilities) -> Void)?
    @ObservationIgnored private var freshCaps = 0          // fresh server answers so far (the copy kept on the phone does not count)

    /// The line under the pills, or nil when there is nothing to say.
    var capsNotice: CapsNotice? { CapsNotice.make(phase: capsState, fromServer: caps.fromServer, problem: capsProblem) }

    /// Capabilities from the server. The last good answer is shown at once (kept per account and language); a failure keeps what is shown, says why (`capsNotice`) and the app goes on asking by
    /// itself (2, 5, 12 s, then 30 s x3, 60 s x3, 120 s x3) until one answer works. The loading runs in a task of the model, not of the screen that asked: leaving Create does not stop it.
    /// A new call (language change, Try again) starts over and ends the older load. Returns once the first try has ended (an answer or a failure). With neither an answer nor a saved
    /// one the app shows `fallback`: 16:9 and 1080p, no request check.
    func loadCapabilities(userID: String?) async {
        self.userID = userID
        ownerBox.set(userID)
        if userID != nil, !draftRestored { draftRestored = true; photos.restoreDraft() }      // a killed app finds its draft photos again (the ones that were up stay up)
        guard let api else { capsState = .ready; capsProblem = nil; loaded = true; applyLoadedCaps(); return }
        let first = !loaded
        let locale = Localization.shared.language.rawValue
        let io = CapsLoaderIO(
            cached: { [capsCache] in userID.flatMap { id in first || !self.caps.fromServer ? capsCache.load(userID: id, locale: locale) : nil } },
            fetch: { [capsCache] in
                let r = try await api.capabilitiesWithBody()
                if let body = r.body, let userID { capsCache.save(body, userID: userID, locale: locale) }
                return r.caps
            },
            hasAnswer: { self.caps.fromServer },
            showCached: { self.caps = $0; self.applyLoadedCaps() },
            apply: { self.caps = $0; self.freshCaps += 1; self.applyLoadedCaps(); self.onFreshCapabilities?($0) },
            setState: { self.capsState = $0 },
            setProblem: { self.capsProblem = $0 },
            freshAnswers: { self.freshCaps },
            firstTryDone: { self.loaded = true; self.applyLoadedCaps() })
        await capsRunner.start(io)
    }

    /// Stops the loading (sign-out): nothing of this account is asked for or kept any more.
    func stopCapsLoading() { capsRunner.stop() }

    /// Try again: starts the load over at once (the quiet tries begin again as well).
    func retryCapabilities(userID: String?) { Task { await loadCapabilities(userID: userID) } }

    /// What follows whenever the options on screen change: the clip rules, and the stored choices (applied once, when real capabilities first arrive; later only the form is kept inside
    /// what the server lists: a chip the person already tapped is never reset).
    private func applyLoadedCaps() {
        PhotoLimits.follow(maxPhotos: caps.maxPhotos, planMaxPhotos: caps.planMaxPhotos)   // R230: how many photos one video takes is the server's number for this account
        clips.setCaps(caps.videoUpload)
        if let v = caps.videoUpload, v.wholeFile { whole?.setLimits(v.whole) }
        if quoteController == nil { startQuote() }
        if !QuoteRules.on(caps) { quoteController?.ask(nil) }
        let clipAPI = (api as? APIClient).flatMap { client in caps.videoUpload?.apiURL.map { ClipAPI(client: client, base: $0) } }
        #if DEBUG
        if api is FakeCreateAPI, ProcessInfo.processInfo.environment["VMK_DEBUG_PICK_DIR"] != nil { clips.attach(api: DebugClipAPI(), uploader: DebugClipUploader()); return applyLoadedCapsRest() }      // R289 runs: no network for the clips
        #endif
        clips.attach(api: clipAPI)
        applyLoadedCapsRest()
    }

    private func applyLoadedCapsRest() {
        if !defaultsApplied, caps.fromServer, stage == .form, !form.hasContent, !form.userTouched {
            defaultsApplied = true
            form = CreateDefaults.load(userID: userID).form(caps)
            applyFirstRun()      // R196: a first video is 30 seconds, vertical, a sketch, in the app's language
            if let m = openedMinutes { form.minutes = m }
            #if DEBUG
            if let m = ProcessInfo.processInfo.environment["VMK_DEBUG_DEFAULT_MINUTES"].flatMap(Double.init) { form.minutes = m }
            #endif
        } else { withoutTouching { form.normalize(caps) } }
    }

    /// A fresh Create screen with the last used choices (the prompt and the photos are never remembered).
    /// `platformChip` and `language`: "Make another" on a finished video opens the same sentence with one choice changed (a Short, another language, a shorter cut).
    func open(prefill: String? = nil, minutes: Double? = nil, platformChip: String? = nil, language: String? = nil) {
        refreshV2(); stage = .form; showMore = false; showLook = false; showCast = false; showSettings = false; capsule.reset(); startError = nil; typeIn = nil; checkRun = nil; confirm = nil; short = nil; reviewToken = nil; reReviews = 0; summaryOutcome = nil
        // A draft (a sentence, photos or a presentation left when Create was closed) is kept: closing never asks and never loses anything.
        // Anything that opens Create with its own content (an example, "Make another", Try again) starts fresh.
        if prefill == nil, minutes == nil, platformChip == nil, language == nil, hasEdits { return }
        removeLink()      // R475: a fresh start has no page
        replacesPending = nil; restoredDictationIDs = []      // R287: a fresh start replaces nothing (a restore sets it again right after)
        form = CreateDefaults.load(userID: userID).form(caps); lookNotice = nil
        templatePrev = nil; templatePrevOwnMedia = nil; templateInserted = nil; templateNote = nil; templateError = nil; showTemplates = false      // a fresh start has no template
        applyFirstRun()
        if let prefill { form.text = prefill }
        if let platformChip, let chip = PlatformChips.make(caps).first(where: { $0.id == platformChip && $0.supported }) { form.select(chip) }
        if let language, caps.languages.contains(where: { $0.id == language }) { form.language = language }
        openedMinutes = minutes
        if let minutes { form.setMinutes(minutes) }          // an example's length counts as chosen
        #if DEBUG
        if let m = ProcessInfo.processInfo.environment["VMK_DEBUG_DEFAULT_MINUTES"].flatMap(Double.init) { form.minutes = m }
        #endif
    }

    func clearPhotos(library: inout [LibraryPhoto]) { photos.clear(); library = [] }

    var hasEdits: Bool { form.hasContent || link.isActive || !photos.isEmpty || deck.isActive || docs.isActive || !clips.isEmpty || !(whole?.isEmpty ?? true) }

    // MARK: whole phone videos (R315)

    /// The whole videos of the draft that are ready: each is a library entry `{id, start: 0, sound}` (a duplicate of a My media video uses that item's id).
    var wholeReady: [(id: String, choice: LibraryChoice)] {
        guard deck.ready == nil else { return [] }
        return (whole?.items ?? []).compactMap { x in if case .ready(let sid) = WaitMapping.ofRaw(x) { (sid, LibraryChoice(start: 0, sound: soundOfVideos && x.hasAudio)) } else { nil } }
    }
    /// `library_media` with the ready whole videos added (no repeats), and their choices.
    func libraryWithWhole(_ ids: [String]) -> (ids: [String], choices: [String: LibraryChoice]) {
        var out = ids, choices = libraryClips.choices()
        for w in wholeReady { if !out.contains(w.id) { out.append(w.id) }; choices[w.id] = w.choice }
        return (out, choices)
    }
    /// `videos_pending` of the request check: the attached phone videos that have no id to send yet (still uploading, being prepared or being read).
    var videosPending: Int {
        guard deck.ready == nil else { return 0 }
        return CreateHold.videosPending(whole?.states ?? [], clipsBusy: clips.entries.filter { $0.phase.isBusy }.count, arriving: whole?.arriving.count ?? 0)
    }
    /// What a tap on Create does now: go, wait on the screen (a video is still being read, or a short clip is on its way), or ask for a failed video to be removed first.
    var createDecision: CreateHold.Decision { CreateHold.decide(clips: clips.createGate, whole: whole?.states ?? [], arriving: whole?.arriving.count ?? 0) }
    /// R357: the tray never holds the same recording twice: clips and whole videos check each other's content identity, and each repeat is skipped silently with one small note ("N duplicates skipped").
    private func wireDuplicateGuard() {
        let say: @MainActor (Int) -> Void = { [weak self] _ in
            guard let self else { return }
            let total = self.clips.duplicatesSkipped + (self.whole?.duplicatesSkipped ?? 0)
            if let note = TrayIdentities.note(total) { self.photos.say(note); UIAccessibility.post(notification: .announcement, argument: note) }
        }
        clips.onDuplicateSkipped = say
        whole?.onDuplicateSkipped = say
        clips.otherIdentities = { [weak self] in self?.whole?.knownIdentities ?? [] }
        whole?.otherIdentities = { [weak self] in self?.clips.knownIdentities ?? [] }
    }

    func retryVideo(_ id: String) { if whole?.draft.contains(id) == true { whole?.retry(id) } else { clips.retry(id) } }
    func retryAllVideos() { for e in clips.entries { clips.retry(e.id) }; whole?.retryAll() }

    // MARK: presentation

    var deckAvailable: Bool { caps.deck != nil }

    /// A file from the Files app: any photos are dropped (the caller confirmed), 16:9 becomes the default, and the upload journey starts.
    func pickDeck(_ url: URL) {
        guard let d = caps.deck else { return }
        photos.clear()
        form.startDeck(caps)
        deck.pick(url, caps: d)
    }

    /// A file that could not even be read: shown as a problem card like any other.
    func rejectDeck(name: String, problem: DeckProblem) { photos.clear(); form.startDeck(caps); deck.reject(name: name, problem: problem) }

    func removeDeck() { deck.discard(); form.clearDeck() }

    /// Keeps the form in step with the journey: the deck's own length and price once it is ready.
    func syncDeck() {
        switch deck.state {
        case .ready(let r): form.deckReady(r.price)
        case .idle: if form.hasDeck { form.clearDeck() }
        default: break
        }
    }

    var deckComposer: DeckComposer {
        switch deck.state {
        case .idle: docs.isWorking || link.isReading ? .working : .none      // R475: a page being read holds Create too; R408: a text still being read holds Create like a presentation does
        case .uploading, .processing: .working
        case .failed: .problem
        case .ready: .ready
        }
    }

    /// The price line of the ready card: "4 credits for about 4 minutes", for the length chosen now.
    var deckCostText: String { tr("deck.cost", tr("credits.count", form.options.credits), LengthLabel.spoken(form.minutes)) }

    // MARK: the chosen look

    /// A tap on a look tile; the length moves when the look needs a longer video (the returned nudge says what was done).
    func pickLook(_ id: String, attached: LookRules.Attached) -> LookRules.LengthNudge? { lookNotice = nil; return form.selectLook(id, caps: caps, attached: attached) }

    /// The line was read: the next touch of the pill it sits above takes it away.
    func dismissLookNotice() { lookNotice = nil }

    /// Something about the look was changed for the person (the length a look needs): the one line above the pills says so.
    func sayAboutLook(_ line: String) { lookNotice = line; UIAccessibility.post(notification: .announcement, argument: line) }

    /// The chosen look has characters to choose (or a switch of its own): Create shows the Characters pill.
    var lookHasCast: Bool {
        guard let looks = caps.looks, let o = looks.option(form.lookChoice.look), !o.isAuto else { return false }
        return o.cast && looks.cast.map { $0.available && !$0.members.isEmpty } == true || o.extras.contains(where: \.available)
    }

    /// Photos or a presentation were attached or removed: a look that is not made from them goes back to Auto, with one line saying so.
    func syncLook(attached: LookRules.Attached) {
        var reconciled: String?
        withoutTouching { reconciled = form.reconcileLook(caps, attached: attached) }      // the app's own correction is not the person's choice (templates)
        if let line = reconciled { lookNotice = line; UIAccessibility.post(notification: .announcement, argument: line) }
        else if !attached.any { lookNotice = nil }
    }

    // MARK: Auto length (R283, docs/AUTO_LENGTH_2026-11-30.md)

    /// How many photos and videos are attached (the screen tells us: the library items live in the app model). Auto is the default once this is above zero.
    var attachedCount = 0
    /// Auto is the length choice now: offered by the server (and its quote), not a presentation (it has its own suggested length), and either picked or the default for a draft with media.
    var autoOn: Bool { !form.hasDeck && !deck.isActive && AutoLength.selected(offered: AutoLength.offered(caps), pick: form.autoPick, attached: attachedCount) }
    /// The length the screen works with: Auto's number from the quote (the last good one stays while a new one is on its way), else the chosen length.
    var effectiveMinutes: Double { AutoLength.minutes(on: autoOn, result: quoteView.result, fallback: form.minutes) }
    /// The options with Auto's number in `minutes` (the price, the status and the request check read these); `autoLength` is set only when Auto is chosen.
    /// R363: with the redesign on, `v2` is the send-ready choice of the Video settings sheet (a hidden or default choice is nil, so the request is byte for byte today's).
    var effectiveOptions: CreateOptions { var o = AutoLength.forRequest(form.options, on: autoOn, minutes: effectiveMinutes); o.v2 = sentV2; o.template = activeTemplate; o.extras = sentExtras; return o }

    /// The language the voice list is for (the form's narration language, else the app's).
    var voiceLanguage: String { SoundRules.voiceLanguage(formLanguage: form.language, appLanguage: Localization.shared.language.rawValue) }
    /// The new features' send-ready fields: the pickers only with the Video settings sheet (where they are drawn), the brand switch, the script answer, the read page.
    var sentExtras: CreateExtras? {
        CreateExtras.make(sound: v2On ? form.sound : SoundChoice(), soundCaps: caps.sound, language: voiceLanguage, musicOff: sentV2?.musicOff == true, brandOn: form.brandOn, brandCaps: caps.brand,
                          script: form.scriptAnswer, webAddress: linkAddress)
    }
    /// R475: the address of the read page (set by the link journey); nil without one.
    var linkAddress: String? { link.ready?.source.url }

    // MARK: the Video settings sheet (R362 / R363, docs/CREATE_UX_R362.md)

    /// The flag `create_settings_v2` (default OFF in release builds, ON in debug builds, hidden switch in Settings). Re-read whenever Create opens.
    var v2On = CreateV2App.isOn
    func refreshV2() { v2On = CreateV2App.isOn }
    /// The ONE Video settings sheet.
    var showSettings = false
    /// What is attached, as the screen sees it (set by the screen): the ingredient rules and the recording rows read it.
    struct V2Env: Equatable { var ownAttached = false; var video = false; var videos = 0; var items = 0 }
    var v2Env = V2Env()
    /// R341: the phone's Reduce Motion setting (kept in step by `watchReducedMotion`): a chosen Dynamic is then sent as `reduced_motion: true` instead (the server makes a calm video).
    var reducedMotion = UIAccessibility.isReduceMotionEnabled
    @ObservationIgnored private var reducedMotionWatch: NSObjectProtocol?
    func watchReducedMotion() {
        guard reducedMotionWatch == nil else { return }
        reducedMotionWatch = NotificationCenter.default.addObserver(forName: UIAccessibility.reduceMotionStatusDidChangeNotification, object: nil, queue: .main) { [weak self] _ in
            MainActor.assumeIsolated { self?.reducedMotion = UIAccessibility.isReduceMotionEnabled; self?.askQuote(libraryIDs: []) }
        }
    }

    /// The tile that describes the chosen look (a mix shows as Mix whichever way it was reached).
    var tile: V2Rules.Tile { V2Rules.tileOf(form.lookChoice, form.v2, caps: caps.v2, ownAttached: v2Env.ownAttached) }
    /// What the next request carries from the sheet: hidden choices dropped, values equal to the defaults dropped. nil when nothing was chosen or the redesign is off.
    var sentV2: V2Choice? {
        guard v2On else { return nil }
        let r = V2Rules.sendReady(form.v2, form.lookChoice, caps: caps.v2, ownAttached: v2Env.ownAttached, video: v2Env.video, soundKept: soundOfVideos, reducedMotion: reducedMotion)
        return r.isDefault ? nil : r
    }
    /// The words of the chip: "Shorts · about 30 s", "YouTube · 2 min · Sketch neon", "Shorts · about 30 s · Mix paper · 2 changed".
    var v2ChangedCount: Int {
        V2Rules.changedCount(captions: form.captions, coldOpen: form.coldOpen, resolution: form.resolution, language: form.language, ready: V2Rules.sendReady(form.v2, form.lookChoice, caps: caps.v2, ownAttached: v2Env.ownAttached, video: v2Env.video, soundKept: soundOfVideos, reducedMotion: reducedMotion),
                             defaultResolution: form.chip(caps)?.resolution ?? "1080p")
            + SoundRules.changed(form.sound, caps: caps.sound, language: voiceLanguage, musicOff: sentV2?.musicOff == true)
            + (caps.brand?.exists == true && !form.brandOn ? 1 : 0)
    }

    /// A tap on one of the five tiles. The length moves when the look needs a longer video (the returned nudge says what was done). Mix is the real look with the sketchboard among its ingredients.
    func pickTile(_ t: V2Rules.Tile, attached: LookRules.Attached) -> LookRules.LengthNudge? {
        let nudge = pickLook(V2Rules.lookID(t), attached: attached)
        form.setV2(V2Rules.afterTile(t, form.v2, caps: caps.v2))
        return nudge
    }

    /// A tap on an ingredient chip: the new look and set, or the reason nothing changed.
    @discardableResult func toggleIngredient(_ id: String) -> V2Rules.Blocked? {
        switch V2Rules.toggle(id, form.lookChoice, form.v2, caps: caps.v2, ownAttached: v2Env.ownAttached) {
        case .changed(let choice, let v2): form.setLook(choice, v2: v2); lookNotice = nil; return nil
        case .blocked(let why): return why
        }
    }

    func setV2(_ v: V2Choice) { form.setV2(v) }
    func resetSettings() {
        if activeTemplate != nil { resetToTemplate(); return }      // with a template the way back is the template's own values
        lookNotice = nil; form.resetSettings(caps); soundOfVideos = true
    }

    // MARK: status

    func totalPhotos(library: Int) -> Int { ComposerPlan.photosTotal(phone: photos.items.count + photos.loading, library: library) }

    /// The bottom status line: price, reason and fix (the photo hint has its own place under the lengths).
    func status(balance: Int?, dictating: Bool, hasMedia: Bool = false, price: Int? = nil) -> ComposerStatus {
        ComposerPlan.status(text: form.text, balance: balance.flatMap { $0 <= 0 ? $0 : nil }, options: effectiveOptions, photos: 0, dictating: dictating, sending: capsule.isLocked, lengths: caps.lengthPresets, deck: deckComposer, hasMedia: hasMedia, price: price)
    }

    // MARK: the server quote (R252)

    private func startQuote() {
        let api = self.api
        quoteController = QuoteController(fetch: { [weak self] inputs in
            guard let client = api as? APIClient else { if let fake = api as? FakeCreateAPI { return try await fake.quote(inputs, path: "videos/quote") }; throw APIError.server }
            let path = await MainActor.run { self?.caps.pricing?.quotePath } ?? "videos/quote"
            do { return try await client.quote(inputs, path: path) }
            catch let APIError.template(code, message) { await MainActor.run { self?.templateFailed(code: code, text: message) }; throw APIError.template(code: code, message: message) }      // the server refused the template: one plain line, the price falls back as for any failed quote
        }, onChange: { [weak self] v in self?.quoteView = v })
        #if DEBUG
        if let fake = api as? FakeCreateAPI { let script = ProcessInfo.processInfo.environment["VMK_DEBUG_QUOTE"]; Task { await fake.setQuoteScript(script) } }
        #endif
    }

    /// What the quote is asked now (nil when the server has no quote).
    func quoteInputs(libraryIDs: [String]) -> QuoteInputs? {
        guard QuoteRules.on(caps) else { return nil }
        if case .slot? = templateBlock { return nil }      // a template still missing its recording, photos or presentation asks nothing yet ("Nothing is charged until then")
        let pending: [Double?] = clips.entries.filter { e in switch e.phase { case .ready, .failed: false; default: true } }.map { $0.duration }
        let lib = libraryWithWhole(libraryIDs)
        let wholePending: [Double?] = deck.ready == nil ? (whole?.items ?? []).filter { CreateHold.pending(WaitMapping.ofRaw($0)) }.map(\.duration) : []
        var quoteOptions = form.options; quoteOptions.v2 = sentV2; quoteOptions.template = activeTemplate; quoteOptions.extras = sentExtras      // R364: the cut-out and the split layout are in the quote body, so the price token binds to the choice
        var inputs = QuoteRules.inputs(options: quoteOptions, libraryIDs: lib.ids, libraryChoices: lib.choices, readyClipIDs: clips.readyIDs, phonePhotos: photos.items.count, pendingVideoSeconds: pending, usedSeconds: VideoClipRules.usedSeconds, pendingWholeSeconds: wholePending)
        if autoOn { inputs.auto = true; inputs.prompt = Brief.normalized(form.text) }   // R283: the quote answers the length Auto picks (the request text can name one)
        let refs = docRefs
        if !refs.isEmpty { inputs.documents = refs; inputs.prompt = Brief.normalized(form.text) }      // R408: the attached text rides in the quote as the typed `documents` field; the words steer its mode
        return inputs
    }

    /// What is attached or chosen changed: ask the quote (400 ms after the last change). Off when the server has no quote.
    func askQuote(libraryIDs: [String]) { quoteController?.ask(quoteInputs(libraryIDs: libraryIDs)) }

    /// The retry line, and after a 409 `price_changed`: look at the price again at once.
    func refreshQuote() { quoteController?.refresh() }
    /// The token of the price on screen, only while that price is current (never one that is being refreshed or failed).
    var priceToken: String? { quoteView.loading || quoteView.failed ? nil : quoteView.result?.priceToken }
    func price(local: Int) -> QuoteRules.Price { QuoteRules.price(caps: caps, view: quoteView, local: local) }

    // MARK: Create

    @ObservationIgnored private var checkRun: UUID?               // which request check may still answer

    var checker: CreateChecker? { api.map { CreateChecker(api: $0) } }

    private func request(answers: [IntakeAnswer], mediaCount: Int, libraryMedia: [String]) -> BriefRequest {
        let lib = libraryWithWhole(libraryMedia)      // R315: a ready whole video is a library entry; the ones still on their way are counted in `videos_pending`
        var req = BriefRequest(prompt: form.text, options: effectiveOptions, mediaCount: mediaCount, answers: answers, videoAssets: deck.ready == nil ? clips.readyIDs : [], libraryMedia: lib.ids, libraryChoices: lib.choices, videosPending: videosPending)
        req.creditsFor = quoteInputs(libraryIDs: libraryMedia)      // R340: the review prices the request too, with the quote's own body
        return req
    }

    /// Taps Create: the form locks at once and the button becomes the capsule. The request check runs (skipped when the server has none), then it ends in
    /// exactly one of: questions, a kind refusal, the start of the video (`submit`), or, on Cancel, the form as it was.
    func create(mediaCount: Int, libraryMedia: [String] = [], submit: @escaping ([String: String]?) -> Void) {
        guard stage == .form, !capsule.isLocked else { return }
        startError = nil; short = nil; confirm = nil; reviewToken = nil; reReviews = 0
        lastSubmit = submit; lastReview = (mediaCount, libraryMedia)
        let needsCheck = caps.intake && !form.hasDeck && checker != nil && Brief.isValid(form.text)       // a presentation skips the request check: its prompt is only a tone hint; no words (media only) means nothing to check
        // R340 7.5: media with no words has no review; its credits are a quote asked fresh at the tap (an older server without the request check keeps the old way: no number)
        let needsQuote = !needsCheck && caps.intake && !form.hasDeck && !Brief.isValid(form.text) && fetchQuote != nil && quoteInputs(libraryIDs: libraryMedia) != nil
        lastAnswers = []
        capsule.handle(.tapCreate(needsCheck: needsCheck || needsQuote))
        if needsCheck, let checker { review(checker, answers: [], mediaCount: mediaCount, libraryMedia: libraryMedia, submit: submit) }
        else if needsQuote { startWithoutReview(mediaCount: mediaCount, libraryMedia: libraryMedia, submit: submit) }
        else { submit(nil) }
    }

    /// Runs the review (the request check, which also prices the request) and ends in exactly one of: questions, a kind refusal, the confirmation, the start of the video, or, on Cancel, the form as it was.
    private func review(_ checker: CreateChecker, answers: [IntakeAnswer], mediaCount: Int, libraryMedia: [String], submit: @escaping ([String: String]?) -> Void) {
        let req = request(answers: answers, mediaCount: mediaCount, libraryMedia: libraryMedia)
        let run = UUID(); checkRun = run                                      // a cancelled call's late answer must never start a video
        Task {
            let outcome = await checker.check(req) { Task { @MainActor in if self.checkRun == run { self.capsule.handle(.slow) } } }
            guard checkRun == run, capsule.canCancel else { return }          // cancelled meanwhile
            checkRun = nil
            switch outcome {
            case .proceed(let brief, let credits): offer(brief: brief, credits: credits, submit: submit)
            case .needsCredits(let needed, let balance): showShort(needed: needed, balance: balance)
            case .questions(let q): capsule.handle(.needsQuestions); stage = .questions(IntakeFlow(q))
            case .notSupported(let m, let s): capsule.handle(.refused); stage = .notSupported(message: m, suggestion: s)
            case .needsMedia(let m): capsule.handle(.refused); stage = .needsMedia(message: m)
            case .blocked(let m): capsule.handle(.refused); stage = .blocked(m)
            case .paused(let m, let t): capsule.handle(.refused); stage = .paused(message: m, retryAfter: t)
            }
        }
    }

    /// No request check (a presentation, or media with no words): a presentation goes on with its own known price; media alone has its credits from a quote asked fresh at the tap (R340 7.5), shown in the same confirmation.
    private func startWithoutReview(mediaCount: Int, libraryMedia: [String], submit: @escaping ([String: String]?) -> Void) {
        guard let ask = quoteInputs(libraryIDs: libraryMedia), let fetch = fetchQuote else { capsule.handle(.checkPassed); submit(nil); return }
        let run = UUID(); checkRun = run
        Task {
            let result = try? await fetch(ask)
            guard checkRun == run, capsule.canCancel else { return }
            checkRun = nil
            offer(brief: nil, credits: result.map { ReviewCredits(credits: $0.credits, balance: $0.balance, enough: $0.enough, unlimited: $0.unlimited, token: $0.priceToken) }, submit: submit)
        }
    }

    private var fetchQuote: (@Sendable (QuoteInputs) async throws -> QuoteResult)? {
        guard let api else { return nil }
        let path = caps.pricing?.quotePath ?? "videos/quote"
        return { inputs in
            guard let client = api as? APIClient else { if let fake = api as? FakeCreateAPI { return try await fake.quote(inputs, path: path) }; throw APIError.server }
            return try await client.quote(inputs, path: path)
        }
    }

    /// The review is done. No credits (an older server, a slow or failed review): the video goes on without a number, as it always did. Not enough credits: the short card. Otherwise the confirmation.
    func offer(brief: [String: String]?, credits: ReviewCredits?, submit: @escaping ([String: String]?) -> Void, assistive: Bool = UIAccessibility.isVoiceOverRunning || UIAccessibility.isSwitchControlRunning) {
        guard let credits else { reviewToken = nil; capsule.handle(.checkPassed); submit(brief); return }
        if credits.isShort { showShort(needed: credits.credits, balance: credits.balance ?? 0); return }
        generation += 1
        reviewToken = credits.token
        let lines = Understood.usable(credits.understood, form: form, caps: caps)      // slice 5: an offer whose tap would change nothing is dropped
        confirm = ConfirmSession(credits: credits, brief: brief, countdown: ConfirmCountdown(seconds: ConfirmCountdown.seconds(assistive: assistive, base: Understood.confirmSeconds(lines: lines.count))), assistive: assistive, generation: generation,
                                 lines: lines, waiting: Understood.waitsForAnswer(lines))
        lastSubmit = submit
        #if DEBUG
        // screenshots: `VMK_DEBUG_ANSWER=as_written|about` answers the question once; `VMK_DEBUG_USE_OFFER=1` taps Use once
        let env = ProcessInfo.processInfo.environment
        if !debugAnswered, let a = env["VMK_DEBUG_ANSWER"].flatMap(ScriptAnswer.init(rawValue:)), confirm?.waiting == true { debugAnswered = true; Task { try? await Task.sleep(for: .seconds(2)); answerScript(a) } }
        if !debugAnswered, env["VMK_DEBUG_USE_OFFER"] == "1", let o = lines.first(where: { $0.kind == .offer }) { debugAnswered = true; Task { try? await Task.sleep(for: .seconds(2)); useOffer(o) } }
        #endif
    }

    private func showShort(needed: Int, balance: Int) {
        confirm = nil; reviewToken = nil
        capsule.handle(.refused)      // the form is the person's again; nothing was started
        short = ShortSession(needed: needed, balance: balance)
    }

    /// Feeds the countdown elapsed time (the screen's clock); starts the video when it ends.
    func tickConfirm(_ dtMs: Int) {
        #if DEBUG
        if ProcessInfo.processInfo.environment["VMK_DEBUG_AUTOCREATE"] == "hold" { return }      // screenshots: the card stays, nothing starts
        #endif
        guard var c = confirm, !c.waiting else { return }; c.countdown.tick(dtMs); confirm = c; finishConfirmIfStarted() }
    func pauseConfirm(_ on: Bool) { guard var c = confirm else { return }; if on { c.countdown.pause() } else { c.countdown.resume() }; confirm = c }
    func startConfirmNow() { guard var c = confirm else { return }; c.countdown.startNow(); confirm = c; finishConfirmIfStarted() }
    /// The app went to the background (or the screen was left) while counting: the video starts right away, never lost.
    func leftAppDuringConfirm() {
        #if DEBUG
        if ProcessInfo.processInfo.environment["VMK_DEBUG_AUTOCREATE"] == "hold" { return }
        #endif
        guard var c = confirm, !c.waiting else { return }; c.countdown.leftApp(); confirm = c; finishConfirmIfStarted() }      // a question waits: leaving never answers it

    /// Slice 5: "Use" on an offer ("Make it for TikTok (9:16)?"): the platform and shape change in the form (length and quality stay), the request is reviewed again and the card comes
    /// back with the number for the new shape. Nothing starts by the tap.
    func useOffer(_ line: UnderstoodLine) {
        guard confirm != nil, let next = Understood.applyOffer(form, caps: caps, change: line.apply) else { return }
        form = next
        reviewAgain()
    }

    /// Slice 7: the answer to "Use your text as written?". As written: reviewed again with the answer (the price follows the text's length). Make a video about it: the question goes,
    /// the price stays and the countdown starts with the card's full time (no new review). Never starts the video by itself.
    func answerScript(_ a: ScriptAnswer) {
        guard var c = confirm else { return }
        form.scriptAnswer = a
        if a == .asWritten { reviewAgain(); return }
        c.lines.removeAll { !$0.answers.isEmpty }
        c.waiting = false
        generation += 1; c.generation = generation
        c.countdown = ConfirmCountdown(seconds: ConfirmCountdown.seconds(assistive: c.assistive, base: Understood.confirmSeconds(lines: c.lines.count)))
        confirm = c
    }

    /// The same request, reviewed again after a change made from the card (an offer, an answer): the card goes, "Checking your request" shows, the new card comes.
    private func reviewAgain() {
        guard let checker, let submit = lastSubmit, let r = lastReview else { cancelConfirm(); return }
        confirm = nil; reviewToken = nil
        review(checker, answers: lastAnswers, mediaCount: r.mediaCount, libraryMedia: r.libraryMedia, submit: submit)
    }
    /// Cancel (button, swipe-back): the form is back with the words, pictures and videos as they were. Nothing was charged.
    func cancelConfirm() { guard var c = confirm else { return }; c.countdown.cancel(); confirm = nil; reviewToken = nil; capsule.handle(.cancel) }
    func dismissShort() { short = nil }

    private func finishConfirmIfStarted() {
        guard let c = confirm, c.countdown.phase == .started else { return }
        confirm = nil; reviewToken = c.credits.token
        capsule.handle(.checkPassed)
        lastSubmit?(c.brief)
    }

    /// A 409 `price_changed` after Start: nothing was charged and no row exists. The same request is reviewed again by itself and the new number shows in the same confirmation (at most twice per tap).
    /// Returns false when the budget is spent (the caller then says the generic line on the form).
    @discardableResult func reReview() -> Bool {
        guard ReReviewBudget.allows(reReviews), let checker, let submit = lastSubmit, let r = lastReview else { return false }
        reReviews += 1; reviewToken = nil
        capsule.handle(.tapCreate(needsCheck: true))
        review(checker, answers: lastAnswers, mediaCount: r.mediaCount, libraryMedia: r.libraryMedia, submit: submit)
        return true
    }
    @ObservationIgnored private var lastAnswers: [IntakeAnswer] = []

    /// The token Create sends: the confirmed review's, or (a presentation only, which has no review) the quote's.
    var startToken: String? { reviewToken ?? (form.hasDeck ? priceToken : nil) }

    /// Cancel while the request is checked: the call is dropped (a late answer starts nothing) and the form is back exactly as it was.
    func cancelCheck() { checkRun = nil; capsule.handle(.cancel) }

    /// The questions were answered or skipped (or there was nothing to check): the capsule says "Starting your video". False when it is already starting.
    func beginStart() -> Bool { capsule.handle(.confirmed); return capsule.phase == .starting && capsule.ending == nil }
    /// The server took the video (or the list took over while photos upload): the screen closes onto the Making card.
    func started() { capsule.handle(.started); replacesPending = nil }
    /// The start did not work: everything is given back, with one line saying what happened.
    func startFailed(_ message: String) { capsule.handle(.failed); startError = message }
    /// The start was refused (the safety check, or a pause): the kind sheet explains; the form stays as it was underneath.
    func startRefused(message: String?, paused: Bool, retryAfter: Int?) {
        capsule.handle(.refused)
        stage = paused ? .paused(message: message, retryAfter: retryAfter) : .blocked(message)
    }

    // MARK: questions

    func answer(_ f: IntakeFlow, mediaCount: Int, libraryMedia: [String] = [], submit: @escaping ([String: String]?) -> Void) {
        guard f.isComplete else { stage = .questions(f); return }
        lastSubmit = submit; lastReview = (mediaCount, libraryMedia); lastAnswers = f.payload; reReviews = 0; summaryOutcome = nil; short = nil; confirm = nil
        guard f.needsSummary else {            // everything skipped: nothing to confirm in the sheet; the final request is reviewed (it prices it) and the confirmation follows
            stage = .form
            if caps.intake, !form.hasDeck, let checker { capsule.handle(.tapCreate(needsCheck: true)); review(checker, answers: f.payload, mediaCount: mediaCount, libraryMedia: libraryMedia, submit: submit) } else { submit(nil) }
            return
        }
        stage = .summary(f, brief: Self.localBrief(f))
        guard caps.intake, let checker else { return }
        let req = request(answers: f.payload, mediaCount: mediaCount, libraryMedia: libraryMedia)
        Task {                                                                         // the server's own brief (and its words for the chips) and, R340, the credits of this final request
            let outcome = await checker.check(req)
            guard case .summary(let cur, _) = stage, cur == f else { return }
            summaryOutcome = outcome
            if case .proceed(let brief?, _) = outcome { stage = .summary(f, brief: brief) }
        }
    }

    @ObservationIgnored private var summaryOutcome: CheckOutcome?

    /// The summary sheet's Create: the confirmation (or the short card) comes first when the review of the final request had credits; otherwise the video goes on without a number.
    func createFromSummary(_ brief: [String: String]?, submit: @escaping ([String: String]?) -> Void) {
        dismissOverlay()
        let outcome = summaryOutcome; summaryOutcome = nil
        lastSubmit = submit
        switch outcome {
        case .proceed(_, let credits?)?: capsule.handle(.tapCreate(needsCheck: true)); offer(brief: brief, credits: credits, submit: submit)
        case .needsCredits(let needed, let balance)?: capsule.handle(.tapCreate(needsCheck: true)); showShort(needed: needed, balance: balance)
        default: submit(brief)
        }
    }

    /// What goes in `brief` when the server did not send one: the answers, one short string each.
    static func localBrief(_ f: IntakeFlow) -> [String: String] {
        var out: [String: String] = [:]
        for a in f.realAnswers { out[a.id] = a.option ?? a.text ?? "" }
        out["summary"] = f.realAnswers.compactMap { $0.label ?? $0.text }.joined(separator: " · ")
        return out
    }

    func dismissOverlay() { stage = .form }

    // MARK: after Create

    func remember() { CreateDefaults(form).save(userID: userID); lookNotice = nil }

    #if DEBUG
    /// Screenshots: `VMK_DEBUG_CREATE=linkedin|x|shorts|overmax|shortphotos` picks that platform / length the way a tap would.
    func debugPick(_ name: String) {
        func pick(_ id: String) { if let c = PlatformChips.make(caps).first(where: { $0.members.contains(id) }) { form.select(c) } }
        switch name {
        case "linkedin": pick("linkedin")
        case "x": pick("x")
        case "shorts": pick("shorts")
        case "overmax": pick("x"); form.setMinutes(3)
        case "shortphotos": form.setMinutes(0.25)
        case "4k": pick("youtube"); form.setResolution("2160p"); showMore = true        // YouTube at 4K: the chip, its mark and the note, price at the 4K multiplier
        case "4ktiktok": pick("shorts"); form.setResolution("2160p")                    // 4K where it is not delivered: the recommendation and "Use 1080p"
        case "4klinkedin": pick("linkedin"); form.setResolution("2160p"); showMore = true
        case "4koff": pick("youtube"); showMore = true                                 // 4K listed but not chosen
        case "4ksummary": pick("youtube"); form.setResolution("2160p")
        default: break
        }
        // `VMK_DEBUG_LOOK=whiteboard|cartoon|cartoon:fox+bear|cartoon:fox+bear+cat:board[:sheet|:cast]` picks that look the way taps would (needs `VMK_DEBUG_LOOKS`); `sheet` opens the Look sheet, `cast` the Characters sheet.
        guard let spec = ProcessInfo.processInfo.environment["VMK_DEBUG_LOOK"] else { return }
        for (n, part) in spec.split(separator: ":").enumerated() {
            if part == "sheet" { showLook = true }
            else if part == "cast" { showCast = true }
            else if part == "board" { form.setLookExtra("board", on: true) }
            else if n == 0 { _ = pickLook(String(part), attached: .nothing) }
            else { for id in part.split(separator: "+") { _ = form.toggleCast(String(id), caps: caps) } }
        }
    }

    /// `VMK_DEBUG_CLIPS=ask,up,check,ready,...` puts clips in those states on the strip (no picker, no network): ask, ask_short, prep, up, check, slow, ready, ready_p (portrait, silent),
    /// dropped, rej, chkfail, offline, large, stalled, daily.
    func debugSeedClips(_ spec: String) {
        func poster(_ w: CGFloat, _ h: CGFloat, _ a: UIColor, _ b: UIColor) -> Data? {
            UIGraphicsImageRenderer(size: CGSize(width: w, height: h)).image { ctx in
                let g = CGGradient(colorsSpace: nil, colors: [a.cgColor, b.cgColor] as CFArray, locations: [0, 1])!
                ctx.cgContext.drawLinearGradient(g, start: .zero, end: CGPoint(x: w, y: h), options: [])
                UIColor(red: 1, green: 0.91, blue: 0.66, alpha: 1).setFill(); ctx.cgContext.fillEllipse(in: CGRect(x: w * 0.55, y: h * 0.18, width: h * 0.3, height: h * 0.3))
                UIColor.black.withAlphaComponent(0.35).setFill(); ctx.cgContext.fill(CGRect(x: 0, y: h * 0.72, width: w, height: h * 0.28))
            }.jpegData(compressionQuality: 0.85)
        }
        let land = poster(640, 360, UIColor(red: 0.18, green: 0.43, blue: 0.65, alpha: 1), UIColor(red: 0.56, green: 0.78, blue: 0.63, alpha: 1))
        let port = poster(360, 640, UIColor(red: 0.71, green: 0.33, blue: 0.24, alpha: 1), UIColor(red: 0.23, green: 0.16, blue: 0.36, alpha: 1))
        func info(_ audio: Bool, state: String? = nil, used: Bool? = nil, w: Int = 1920, h: Int = 1080) -> ClipInfo { ClipInfo(id: "c", status: "ready", useAudio: audio, duration: 5, sourceDuration: 18, trimmed: true, hasAudio: true, audioUsed: used ?? audio, audioState: state ?? (audio ? "speech" : "off"), width: w, height: h) }
        var list: [ClipEntry] = []
        for token in spec.split(separator: ",").map(String.init) {
            let id = "dbg\(list.count)"
            func e(_ phase: ClipPhase, portrait: Bool = false, audio: Bool? = false, info: ClipInfo? = nil, dur: Double = 18) -> ClipEntry {
                ClipEntry(id: id, name: "clip", phase: phase, useAudio: audio, hasAudio: true, duration: dur, width: portrait ? 1080 : 1920, height: portrait ? 1920 : 1080, thumbnail: portrait ? port : land, serverID: info == nil ? nil : id, info: info)
            }
            switch token {
            case "held_wifi": list.append(e(.held(wifi: true), audio: true)); case "held_offline": list.append(e(.held(wifi: false), audio: true))
            case "prep": list.append(e(.preparing, audio: true)); case "queued": list.append(e(.queued, audio: false)); case "prep_p": list.append(e(.preparing, portrait: true, audio: false)); case "up_p": list.append(e(.uploading(0.61), portrait: true, audio: false)); case "check_p": list.append(e(.analysing(slow: false), portrait: true, audio: false)); case "slow_p": list.append(e(.analysing(slow: true), portrait: true, audio: false)); case "up": list.append(e(.uploading(0.43), audio: true)); case "check": list.append(e(.analysing(slow: false), audio: true)); case "slow": list.append(e(.analysing(slow: true), audio: true))
            case "ready": list.append(e(.ready, audio: true, info: info(true))); case "ready_p": list.append(e(.ready, portrait: true, audio: false, info: info(false, w: 1080, h: 1920)))
            case "dropped": list.append(e(.ready, audio: true, info: info(true, state: "unscreened", used: false)))
            case "rej": list.append(e(.failed(ClipFailure(.rejected)))); case "prepfail": list.append(e(.failed(ClipFailure(.prepFailed)))); case "offline": list.append(e(.failed(ClipFailure(.offline))))
            case "large": list.append(e(.failed(ClipFailure(.tooLarge)))); case "stalled": list.append(e(.failed(ClipFailure(.stalled)))); case "daily": list.append(e(.failed(ClipFailure(.dailyLimit))))
            default: break
            }
        }
        for i in list.indices { list[i].seq = i * 3 + 2 }      // the videos sit between the photos, as a mixed pick would
        clips.debugSet(list)
    }

    /// R289: `VMK_DEBUG_PICK_DIR=/folder` feeds every .mp4/.mov of the folder through the real pick road (`PickedMovie.ingest`, `VideoPick.attach`, the real `AVClipMedia`), one after the other as the picker
    /// does, each from a throw-away copy (the system deletes the picker's file after the callback). With the fake Create backend the clips go to `DebugClipAPI` (nothing leaves the phone).
    func debugPickFolder(_ dir: String) async {
        let all = ((try? FileManager.default.contentsOfDirectory(atPath: dir)) ?? []).filter { ["mp4", "mov"].contains(($0 as NSString).pathExtension.lowercased()) }.sorted()
        let files = all.map { URL(fileURLWithPath: dir).appendingPathComponent($0) }
        let sources = files.map { DebugFileSource(file: $0) as any PickedMovieSource }
        await VideoPick.attach(sources, to: clips, seqs: (0..<sources.count).map { $0 }) { [photos] in photos.say($0) }
    }

    /// `VMK_DEBUG_DECK_FILE=Quarterly review.pptx[:megabytes]` picks that file the way the Files app would (a sparse file of that size, never any content).
    /// Needs `VMK_DEBUG_FAKE_LIBRARY=1`, `VMK_DEBUG_DECK=<script>` and `VMK_DEBUG_CREATE=<state>`.
    func debugPickDeck(_ spec: String) {
        let parts = spec.split(separator: ":", maxSplits: 1).map(String.init)
        guard let name = parts.first, !name.isEmpty else { return }
        let mb = parts.count > 1 ? Int(parts[1]) ?? 3 : 3
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent("VMKDebugDecks", isDirectory: true)
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        let url = dir.appendingPathComponent(name)
        FileManager.default.createFile(atPath: url.path, contents: Data("debug".utf8))
        if let h = try? FileHandle(forWritingTo: url) { try? h.truncate(atOffset: UInt64(mb) * 1024 * 1024); try? h.close() }
        if caps.deck == nil { return }
        pickDeck(url)
    }

    func debugStage(_ name: String) {
        let q = [IntakeQuestion(id: "audience", title: "Who is this for?", helper: "Helps us pick the right words and pace.", options: ["Kids", "Beginners", "Experts", "Everyone"].map { IntakeOption(id: $0.lowercased(), label: $0) }),
                 IntakeQuestion(id: "tone", title: "What tone?", helper: "One word is enough.", options: ["Calm", "Energetic", "Funny", "Serious"].map { IntakeOption(id: $0.lowercased(), label: $0) }),
                 IntakeQuestion(id: "focus", title: "What should it focus on?", helper: "Pick the part you care about most.", options: ["Making honey", "Life in the hive", "Pollination", "Fun facts"].map { IntakeOption(id: $0.lowercased(), label: $0) })]
        switch name {
        case "longlabels":      // the server's longest labels (36+ characters), in Spanish and English, in one question and in the summary
            let long = [IntakeQuestion(id: "focus", title: "¿Qué parte de la historia quieres destacar?", helper: "Elige la que más te interesa.", options: ["Evolución biológica y primeros homínidos", "Civilizaciones antiguas hasta la edad media", "From the first farms to the first cities and empires", "Arte", "Guerras"].map { IntakeOption(id: $0.lowercased(), label: $0) }, allowOther: true)]
            stage = .questions(IntakeFlow(long))
        case "longsummary":
            let long = [IntakeQuestion(id: "focus", title: "¿Qué parte?", helper: nil, options: ["Evolución biológica y primeros homínidos"].map { IntakeOption(id: $0.lowercased(), label: $0) }),
                        IntakeQuestion(id: "tone", title: "¿Tono?", helper: nil, options: ["Civilizaciones antiguas hasta la edad media"].map { IntakeOption(id: $0.lowercased(), label: $0) })]
            var f = IntakeFlow(long); f.choose(long[0].options[0]); f.choose(long[1].options[0])
            stage = .summary(f, brief: nil)
        case "q1": stage = .questions(IntakeFlow(q))
        case "q2": var f = IntakeFlow(q); f.choose(q[0].options[0]); stage = .questions(f)
        case "summary", "4ksummary":
            var f = IntakeFlow(q); f.choose(q[0].options[0]); f.choose(q[1].options[0]); f.choose(q[2].options[0])
            stage = .summary(f, brief: ["summary": "For kids · Calm · Focus: Making honey"])
        case "checking": capsule.handle(.tapCreate(needsCheck: true)); capsule.handle(.slow)      // a check that takes longer: the capsule says so
        case "checkingfast": capsule.handle(.tapCreate(needsCheck: true))                         // the first moments: the form is locked, the capsule says what happens
        case "starting": capsule.handle(.tapCreate(needsCheck: false))
        case "startfailed": startError = APIError.network.message
        case "needsmedia": stage = .needsMedia(message: "For this, VideoMK needs your recording. Attach it and tap Create again.")
        case "unsupported": stage = .notSupported(message: "This request is outside what VideoMK can make. Try describing the topic in a different way.", suggestion: "A calm story about a lighthouse keeper")
        case "blocked": stage = .blocked("We can’t make this one. Try describing something different.")
        case "paused": stage = .paused(message: "Creating videos is paused for this account for now.", retryAfter: 3600)
        default: break
        }
    }
    #endif
}
