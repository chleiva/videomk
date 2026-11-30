import Observation
import SwiftUI
import VideoMKCore

/// The Create screen's state: the form, what the server offers, and the steps after the button (check, questions, summary, kind answers).
@MainActor @Observable
final class CreateModel {
    enum Stage: Equatable {
        case form
        case questions(IntakeFlow)
        case summary(IntakeFlow, brief: [String: String]?)
        case notSupported(message: String?, suggestion: String?)
        case blocked(String?)
        case paused(message: String?, retryAfter: Int?)
    }

    var form = CreateForm()
    private(set) var caps = CreateCapabilities.fallback
    var stage: Stage = .form
    /// After the Create tap: the button becomes a live capsule ("Checking your request", then "Starting your video") and the form is locked.
    private(set) var capsule = CreateCapsule()
    /// One line under the button when the video could not be started: the form is back exactly as it was.
    var startError: String?
    /// An example chosen on the home screen: Create types it into the prompt when it opens.
    var typeIn: String?
    var showMore = false
    /// The Look sheet (tiles, cast, the board switch). Only when the server lists `looks.look`.
    var showLook = false
    var showCast = false           // the Characters sheet (a look with a cast)
    /// One line under the attachments when photos or a presentation sent the look back to Auto.
    private(set) var lookNotice: String?
    /// "My holiday in Thailand" opens Add photos straight away, on My media when the library has photos.
    var autoOpenPhotos: AutoOpen?
    struct AutoOpen: Equatable { var library: Bool }
    let photos = PhotoAttachments()
    /// One line under the attachments when "Edit and send again" could not bring everything back (an item that is gone was left out).
    var restoreNotice: String?
    func restorePhotos(_ list: [RestoredPhoto]) { restoreNotice = nil; if !list.isEmpty { photos.restore(list) } }
    /// What this request is made with, for "Edit and send again" if it is refused or fails: the library items (and the 5 seconds chosen for each video) and the ready clips.
    func restoreSnapshot(library: [LibraryPhoto]) -> RestoreSnapshot {
        RestoreSnapshot(library: library, libraryChoices: libraryClips.choices(), clips: deck.ready == nil ? clips.entries.filter { $0.isReady && $0.serverID != nil } : [])
    }
    /// "Add a presentation": the deck being uploaded and read. A video is made from a deck or from photos, never both.
    let deck: DeckJourney
    /// The person's own short video clips: picked, asked about their sound, uploaded and checked. Photos and clips share the strip.
    let clips: ClipsModel
    /// Videos of My media attached to the draft: once per video, which 5 seconds and whether to use the sound; the server prepares that cut (docs/MEDIA_VIDEOS_RAW_2026-11-29.md section 6).
    let libraryClips = LibraryClipsModel()
    private let api: (any CreateServing)?
    /// R196: does this person have a video making or finished (the app answers); with the server's `first_video` it decides the first-run Create.
    @ObservationIgnored var hasVideos: () -> Bool = { true }
    /// The starter ideas and the first-run defaults are on: the server lets this person make a first video here and none exists yet.
    var firstRun: Bool { FirstRun.active(caps, hasVideos: hasVideos()) }
    private func applyFirstRun() { if firstRun { FirstRun.apply(to: &form, caps: caps, appLanguage: Localization.shared.language.rawValue) } }
    private(set) var userID: String?
    private var loaded = false
    private var defaultsApplied = false      // the remembered platform, length and look are applied once real capabilities are known (a failed first request must not throw them away)
    private var openedMinutes: Double?     // a length chosen when the screen opened (an example's) survives the capabilities arriving

    init(api: (any CreateServing)?, deckUploader: (any DeckUploading)? = nil, deckStore: DeckTempStore = DeckTempStore()) {
        self.api = api
        let fake = api is FakeCreateAPI
        var timing = DeckTiming()
        if fake { timing.intervals = [(.infinity, 0.4)] }
        clips = ClipsModel(media: AVClipMedia(), directory: PickedMovie.directory)
        clips.wipe()      // an app start removes what a killed process left
        deck = DeckJourney(api: api as? any DeckServing, uploader: deckUploader ?? (fake ? FakeDeckUploader(Self.fakeScript) : DeckS3Uploader()), store: deckStore, timing: timing)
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
    @ObservationIgnored private var freshCaps = 0          // fresh server answers so far (the copy kept on the phone does not count)

    /// The line under the pills, or nil when there is nothing to say.
    var capsNotice: CapsNotice? { CapsNotice.make(phase: capsState, fromServer: caps.fromServer, problem: capsProblem) }

    /// Capabilities from the server. The last good answer is shown at once (kept per account and language); a failure keeps what is shown, says why (`capsNotice`) and the app goes on asking by
    /// itself (2, 5, 12 s, then 30 s x3, 60 s x3, 120 s x3) until one answer works. The loading runs in a task of the model, not of the screen that asked: leaving Create does not stop it.
    /// A new call (language change, Try again) starts over and ends the older load. Returns once the first try has ended (an answer or a failure). With neither an answer nor a saved
    /// one the app shows `fallback`: 16:9 and 1080p, no request check.
    func loadCapabilities(userID: String?) async {
        self.userID = userID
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
            apply: { self.caps = $0; self.freshCaps += 1; self.applyLoadedCaps() },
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
        let clipAPI = (api as? APIClient).flatMap { client in caps.videoUpload?.apiURL.map { ClipAPI(client: client, base: $0) } }
        clips.attach(api: clipAPI)
        if !defaultsApplied, caps.fromServer, stage == .form, !form.hasContent, !form.userTouched {
            defaultsApplied = true
            form = CreateDefaults.load(userID: userID).form(caps)
            applyFirstRun()      // R196: a first video is 30 seconds, vertical, a sketch, in the app's language
            if let m = openedMinutes { form.minutes = m }
            #if DEBUG
            if let m = ProcessInfo.processInfo.environment["VMK_DEBUG_DEFAULT_MINUTES"].flatMap(Double.init) { form.minutes = m }
            #endif
        } else { form.normalize(caps) }
    }

    /// A fresh Create screen with the last used choices (the prompt and the photos are never remembered).
    /// `platformChip` and `language`: "Make another" on a finished video opens the same sentence with one choice changed (a Short, another language, a shorter cut).
    func open(prefill: String? = nil, minutes: Double? = nil, platformChip: String? = nil, language: String? = nil) {
        stage = .form; showMore = false; showLook = false; showCast = false; capsule.reset(); startError = nil; typeIn = nil; checkRun = nil
        // A draft (a sentence, photos or a presentation left when Create was closed) is kept: closing never asks and never loses anything.
        // Anything that opens Create with its own content (an example, "Make another", Try again) starts fresh.
        if prefill == nil, minutes == nil, platformChip == nil, language == nil, hasEdits { return }
        form = CreateDefaults.load(userID: userID).form(caps); lookNotice = nil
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

    var hasEdits: Bool { form.hasContent || !photos.isEmpty || deck.isActive || !clips.isEmpty }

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
        case .idle: .none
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
        if let line = form.reconcileLook(caps, attached: attached) { lookNotice = line; UIAccessibility.post(notification: .announcement, argument: line) }
        else if !attached.any { lookNotice = nil }
    }

    // MARK: status

    func totalPhotos(library: Int) -> Int { ComposerPlan.photosTotal(phone: photos.items.count + photos.loading, library: library) }

    /// The bottom status line: price, reason and fix (the photo hint has its own place under the lengths).
    func status(balance: Int?, dictating: Bool) -> ComposerStatus {
        ComposerPlan.status(text: form.text, balance: balance, options: form.options, photos: 0, dictating: dictating, sending: capsule.isLocked, lengths: caps.lengthPresets, deck: deckComposer)
    }

    // MARK: Create

    @ObservationIgnored private var checkRun: UUID?               // which request check may still answer

    var checker: CreateChecker? { api.map { CreateChecker(api: $0) } }

    private func request(answers: [IntakeAnswer], mediaCount: Int, libraryMedia: [String]) -> BriefRequest { BriefRequest(prompt: form.text, options: form.options, mediaCount: mediaCount, answers: answers, videoAssets: deck.ready == nil ? clips.readyIDs : [], libraryMedia: libraryMedia, libraryChoices: libraryClips.choices()) }

    /// Taps Create: the form locks at once and the button becomes the capsule. The request check runs (skipped when the server has none), then it ends in
    /// exactly one of: questions, a kind refusal, the start of the video (`submit`), or, on Cancel, the form as it was.
    func create(mediaCount: Int, libraryMedia: [String] = [], submit: @escaping ([String: String]?) -> Void) {
        guard stage == .form, !capsule.isLocked else { return }
        startError = nil
        let needsCheck = caps.intake && !form.hasDeck && checker != nil       // a presentation skips the request check: its prompt is only a tone hint
        capsule.handle(.tapCreate(needsCheck: needsCheck))
        guard needsCheck, let checker else { submit(nil); return }
        let req = request(answers: [], mediaCount: mediaCount, libraryMedia: libraryMedia)
        let run = UUID(); checkRun = run                                      // a cancelled call's late answer must never start a video
        Task {
            let outcome = await checker.check(req) { Task { @MainActor in if self.checkRun == run { self.capsule.handle(.slow) } } }
            guard checkRun == run, capsule.canCancel else { return }          // cancelled meanwhile
            checkRun = nil
            switch outcome {
            case .proceed(let brief): capsule.handle(.checkPassed); submit(brief)
            case .questions(let q): capsule.handle(.needsQuestions); stage = .questions(IntakeFlow(q))
            case .notSupported(let m, let s): capsule.handle(.refused); stage = .notSupported(message: m, suggestion: s)
            case .blocked(let m): capsule.handle(.refused); stage = .blocked(m)
            case .paused(let m, let t): capsule.handle(.refused); stage = .paused(message: m, retryAfter: t)
            }
        }
    }

    /// Cancel while the request is checked: the call is dropped (a late answer starts nothing) and the form is back exactly as it was.
    func cancelCheck() { checkRun = nil; capsule.handle(.cancel) }

    /// The questions were answered or skipped (or there was nothing to check): the capsule says "Starting your video". False when it is already starting.
    func beginStart() -> Bool { capsule.handle(.confirmed); return capsule.phase == .starting && capsule.ending == nil }
    /// The server took the video (or the list took over while photos upload): the screen closes onto the Making card.
    func started() { capsule.handle(.started) }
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
        guard f.needsSummary else { stage = .form; submit(nil); return }             // everything skipped: nothing to confirm
        stage = .summary(f, brief: Self.localBrief(f))
        guard caps.intake, let checker else { return }
        let req = request(answers: f.payload, mediaCount: mediaCount, libraryMedia: libraryMedia)
        Task {                                                                         // the server's own brief (and its words for the chips)
            if case .proceed(let brief?) = await checker.check(req), case .summary(let cur, _) = stage, cur == f { stage = .summary(f, brief: brief) }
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
            case "ask": list.append(e(.askSound, audio: nil)); case "ask_short": list.append(e(.askSound, audio: nil, dur: 4)); case "ask_p": list.append(e(.askSound, portrait: true, audio: nil))
            case "prep": list.append(e(.preparing, audio: true)); case "queued": list.append(e(.queued, audio: false)); case "prep_p": list.append(e(.preparing, portrait: true, audio: false)); case "up_p": list.append(e(.uploading(0.61), portrait: true, audio: false)); case "check_p": list.append(e(.analysing(slow: false), portrait: true, audio: false)); case "slow_p": list.append(e(.analysing(slow: true), portrait: true, audio: false)); case "up": list.append(e(.uploading(0.43), audio: true)); case "check": list.append(e(.analysing(slow: false), audio: true)); case "slow": list.append(e(.analysing(slow: true), audio: true))
            case "ready": list.append(e(.ready, audio: true, info: info(true))); case "ready_p": list.append(e(.ready, portrait: true, audio: false, info: info(false, w: 1080, h: 1920)))
            case "dropped": list.append(e(.ready, audio: true, info: info(true, state: "unscreened", used: false)))
            case "rej": list.append(e(.failed(ClipFailure(.rejected)))); case "prepfail": list.append(e(.failed(ClipFailure(.prepFailed)))); case "offline": list.append(e(.failed(ClipFailure(.offline))))
            case "large": list.append(e(.failed(ClipFailure(.tooLarge)))); case "stalled": list.append(e(.failed(ClipFailure(.stalled)))); case "daily": list.append(e(.failed(ClipFailure(.dailyLimit))))
            default: break
            }
        }
        clips.debugSet(list)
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
        case "unsupported": stage = .notSupported(message: "This request is outside what VideoMK can make. Try describing the topic in a different way.", suggestion: "A calm story about a lighthouse keeper")
        case "blocked": stage = .blocked("We can’t make this one. Try describing something different.")
        case "paused": stage = .paused(message: "Creating videos is paused for this account for now.", retryAfter: 3600)
        default: break
        }
    }
    #endif
}
