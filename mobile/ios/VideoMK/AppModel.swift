import Foundation
import Network
import Observation
import UIKit
import VideoMKCore

@MainActor @Observable
final class AppModel {
    enum Phase: Equatable { case launching, notConfigured, signedOut, signedIn(email: String?) }
    enum LoadState: Equatable { case idle, loading, loaded, failed(String) }

    private(set) var phase: Phase = .launching
    private(set) var videos: [VideoItem] = []
    private(set) var loadState: LoadState = .idle
    private(set) var pending: [PendingVideo] = []
    private(set) var wallet: WalletInfo?
    /// R282: Apple in-app purchase. nil until the server says `purchases.apple` is on (the bundled default is off): then there is no StoreKit object, no listener and no product request, and the app is exactly as before.
    private(set) var plans: PlansController?
    @ObservationIgnored private var plansBase: URL?
    private(set) var completions = 0                       // bumps when a video finishes: drives the success haptic
    private var stageSince: [String: (stage: VideoStatus.Stage, since: Date)] = [:]
    private var briefs: [String: String] = [:]             // what the user asked for, shown while the server has no title yet
    private var minutes: [String: Double] = [:]
    private var photoData: [String: [Data]] = [:]          // photos waiting to be uploaded, kept until the video is accepted (so a retry needs no new selection)
    private var photoMeta: [String: [PhotoMeta?]] = [:]       // capture time / approximate place per photo, same order as photoData
    private var uploadedMedia: [String: [Int: String]] = [:]   // photos already uploaded per pending request, so a retry sends only the rest
    private var libraryIDs: [String: [String]] = [:]      // library photo ids per pending request (kept for a retry)
    /// R194 client: what a request was made with (library items, ready clips), kept in memory so "Edit and send again" brings the attachments back; by request id, then by video id (at most 20).
    private var restoreData: [String: RestoreSnapshot] = [:]
    private var restoreOrder: [String] = []
    private var libraryChoices: [String: [String: LibraryChoice]] = [:]      // the 5 seconds and the sound chosen for each library video, per pending request
    /// R205: the durable queue every Create goes through (saved on the phone, photos by a background transfer, resumed after a kill). Nil only in fake-library debug runs and where the app has no server.
    @ObservationIgnored private let queueStore: any CreateQueueStore = FileCreateQueueStore(directory: CreateQueueFiles.directory)
    @ObservationIgnored private let queueOwner = QueueOwner()
    @ObservationIgnored private(set) var runner: CreateQueueRunner?
    @ObservationIgnored private var pathMonitor: NWPathMonitor?
    @ObservationIgnored private var queueBackground: UIBackgroundTaskIdentifier = .invalid
    private(set) var media: MediaModel?
    private(set) var createModel: CreateModel                                 // the Create screen's state
    private(set) var userID: String? { didSet { aiConsent.userID = userID; consents.userID = userID } }
    /// R269: the AI data consent (docs/AI_CONSENT_AND_REPORT_2026-11-30.md). Every entry point that would send the person's content asks `requestAIConsent()` first.
    let aiConsent = AIConsentModel(appVersion: Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? "0")
    @ObservationIgnored private var consentWaiters: [CheckedContinuation<Bool, Never>] = []
    /// R351 (docs/R351_CODE_NOTES.md): photo and video time and place (OFF until the person says yes), news and offers by email (OFF until chosen), and the Terms/age line at sign-in (proof only).
    let consents = ConsentsModel(appVersion: Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? "0")
    /// R474: Settings > Brand. Made on first use (a fake-library run never reaches the real service).
    @ObservationIgnored private var brandModel: BrandModel?
    var brand: BrandModel {
        if let b = brandModel { return b }
        var service: (any BrandServing)? = api
        #if DEBUG
        if media?.isFake == true { service = nil }
        #endif
        let b = BrandModel(api: service)
        b.onChanged = { [weak self] in guard let self else { return }; self.createModel.retryCapabilities(userID: self.userID) }      // "Use my brand" shows only for a saved brand
        brandModel = b
        return b
    }
    /// The signed-in client for the new screens (link reading, Make another, Make shorts); nil on fake-library runs.
    var client: APIClient? {
        #if DEBUG
        if media?.isFake == true { return nil }
        #endif
        return api
    }
    @ObservationIgnored private var photoMetaWaiters: [CheckedContinuation<Bool, Never>] = []
    let rating = RatingPrompt(version: Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? "0")   // on-device rating logic (docs/FEEDBACK.md)
    var isPlayingVideo = false                             // a video is playing right now: the rating question never opens over it
    var requestCredits = false                              // "Add credits" in Create asks the home screen to show the wallet
    var createRequested = false                             // "Make a video from this" in Media opens Create on the home screen
    var createProblem: CreateProblem?                       // generate answered blocked or paused after Create closed
    private var linkStamp: [String: Date] = [:]            // when each video's picture links were last taken (they are swapped quietly before they expire)
    private var intakeBriefs: [String: [String: String]] = [:]
    private var deckIDs: [String: String] = [:]            // the ready presentation per pending request (kept for a retry; the server deletes it when the video starts)
    private var deckPrompts: [String: String] = [:]       // what the person typed (who it is for); the row's title may be the file name instead
    private var deckMinutes: [String: Bool] = [:]          // whether the person chose a length (only then `target_minutes` is sent)
    private var deckVideos: Set<String> = []               // videos made from a presentation: "Try again" cannot reuse the (deleted) deck
    private var heldStarts: Set<String> = []               // requests the Create screen is still waiting on ("Starting your video"): their outcome goes back to it
    private var heldProblems: [String: CreateProblem] = [:]
    /// R252: a held start the server refused with 409 `price_changed`: Create is still on screen and shows the new price in place.
    var heldPriceChanged: [String: Int] = [:]
    /// Templates (R387): the server refused the template of a held start (400 `template_*`): the code and its sentence, read by Create.
    var heldTemplate: [String: (code: String, message: String)] = [:]
    private var liveMaking: [String: MakingInfo] = [:]     // the freshest "making" of a video whose screen is open (the list answer may lag behind)
    private var lookNotes: [String: String] = [:]          // the server's one sentence when the chosen look had to be adapted (shown on Making)
    private var startedLooks: [String: AppliedLook] = [:]  // what the start answer said the video gets, until the video record says it itself
    private(set) var revealing: String?                    // the video that has just become ready while its Making screen or card was showing
    // R196: the person's first video (the server said so when it took the request), whether its reveal was shown, whether its second video was started (a small defaults suite; ids only)
    @ObservationIgnored private let firstRun: any FirstRunStoring = DefaultsFirstRunStore()
    private(set) var firstVideoIDs: Set<String> = DefaultsFirstRunStore().firstIDs()
    private(set) var revealedIDs: Set<String> = DefaultsFirstRunStore().revealed()
    private(set) var secondStartedIDs: Set<String> = DefaultsFirstRunStore().secondStarted()
    private(set) var startingSecond: Set<String> = []          // the one-tap second video is being sent for these first videos (the chip waits)
    private(set) var retryRefused: Set<String> = []            // R199: failed videos whose Try again or Continue the server refused with a friendly sentence: their card offers only Remove
    var createPrefill: CreatePrefill?                      // "Make another" on a finished video: Create opens with the same sentence and one choice changed
    struct CreatePrefill: Equatable { var text: String; var platformChip: String?; var minutes: Double?; var language: String?; var restore: RestoreSnapshot? = nil
        /// W2.3: "Make another" fills Create from the finished video's whole request (`GET videos/{id}/draft`), with the chip's change (`aspect`, `minutes`, `language`) on top.
        var fromVideo: String? = nil; var aspect: String? = nil }
    /// W3.2 / W3.3: a video started from the video screen (a reuse, a short): the list opens it.
    var openVideoID: String?

    /// How a held start ended (see `startOutcome`).
    enum StartOutcome: Equatable { case accepted, handedOff, failed(String), refused(CreateProblem) }

    struct CreateProblem: Identifiable, Equatable { let id = UUID(); let message: String; let retryAfter: Int?; let paused: Bool; let prompt: String }
    var selectedTab = 0                                    // 0 videos, 1 media
    var tabBarHidden = false                               // a video is open: the floating bar steps aside
    var composerDraft: String?                             // text to put in the composer (Try again on a failed video)
    var retryNotice: RetryNotice?                          // why "Try again" or Remove could not be done (shown once)
    private(set) var retrying: Set<String> = []            // failed videos whose Try again (or Continue) is on its way
    private(set) var resumeRefused: Set<String> = []       // failed videos the server said cannot continue (`not_resumable`, `resume_limit`): Start again is offered instead
    private var attachments: [String: Int] = [:]           // videos made in this session: how many photos and presentations they were made with (an older server's fallback never drops them)
    struct RetryNotice: Identifiable, Equatable { let id = UUID(); var title: String = tr("retry.notice_title"); let message: String }
    /// The Better dictation clips behind a start that is under way (sent as `dictation_ids`).
    private var dictationIDsByStart: [String: [String]] = [:]
    /// The ready video clips behind a start (sent as `video_assets`).
    private var clipIDsByStart: [String: [String]] = [:]
    /// The call that turns a recording into text (nil when signed out or not configured).
    var dictationService: (any DictationServing)? { api }
    var composerLibrary: [LibraryPhoto] = []               // library photos chosen for the next video
    var mediaSelection: [LibraryPhoto] = []                // what is ticked on the Media tab right now (the round (+) attaches it to a new video)
    var mediaPushed = false                                // a collection page is open in Media: the tab bar steps aside there too
    var mediaSelecting = false                             // Select mode is on in Media: the tab bar steps aside so the action bar is never covered
    private(set) var submitted = 0                         // counts videos sent from Create: Media clears its selection when it grows
    var signInError: String?
    var isSigningIn = false
    var signingInWith: SignInChoice?                        // which button shows the spinner
    let authOptions: AuthOptions
    /// Set once a deletion was accepted: the signed-out app shows "Your account is being deleted" first. Never persisted.
    private(set) var deletionNotice: DeletionNotice?

    struct DeletionNotice: Equatable {
        var apple: AppleLink
        var assumed: Bool
        fileprivate(set) var revokeToken: String?     // memory only, for the Apple step; dropped when the screen is dismissed
    }

    private let auth: AuthService?
    private let api: APIClient?
    private var account: (any AccountAPI)?
    private var deletionAuth: (any DeletionAuth)?
    private var fakeRevokeStatus: AppleRevoke.Status?  // debug fixtures only
    private let web = WebAuthenticator()
    let config: AppConfig?

    init(config: AppConfig? = AppConfig.fromBundle(), store: any TokenStore = KeychainTokenStore()) {
        self.config = config
        var options = AuthOptions.fromBundle()
        #if DEBUG
        let env = ProcessInfo.processInfo.environment   // screenshots and UI tests: show the buttons without changing the build settings
        if env["VMK_DEBUG_AUTH_APPLE"] == "1" { options.apple = true }
        if env["VMK_DEBUG_AUTH_GOOGLE"] == "1" { options.google = true }
        #endif
        authOptions = options
        guard let config else { auth = nil; api = nil; createModel = CreateModel(api: nil); return }
        defer { wireCreate(); wireQueue() }
        let a = AuthService(config: config, store: store)
        auth = a
        let version = Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? "0"
        account = AccountClient(config: config, appVersion: version)
        deletionAuth = LiveDeletionAuth(auth: a, web: web, config: config)
        api = APIClient(config: config, auth: a, appVersion: Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? "0")
        aiConsent.attach(api: api)
        consents.attach(api: api)
        media = api.map { MediaModel(api: LibraryClient(api: $0)) }
        createModel = CreateModel(api: api)
        if let api {
            let owner = queueOwner
            // R315: a request may wait for whole phone videos that are still uploading: the runner asks the whole-video queue what became of each
            let whole = createModel.whole
            let source = whole.map { w in RawQueueMediaSource(queue: w.queue) { Task { @MainActor in w.kick() } } }
            runner = CreateQueueRunner(store: queueStore, transport: AppQueueTransport(api: api), owner: { owner.value }, scheduler: AppQueueScheduler(), notifier: AppQueueNotifier(), media: source)
        }
        #if DEBUG
        if ProcessInfo.processInfo.environment["VMK_DEBUG_FAKE_LIBRARY"] == "1" {
            if ProcessInfo.processInfo.environment["VMK_DEBUG_FORGET_CREATE"] == "1" { CreateDefaults.forget(userID: "demo-user") }      // a first run: no remembered platform, length or look
            media = MediaModel(api: Self.debugLibrary(), fake: true); createModel = CreateModel(api: Self.debugCreateAPI()); userID = "demo-user"
            aiConsent.attach(api: FakeAIConsentAPI(consented: ProcessInfo.processInfo.environment["VMK_DEBUG_CONSENT"] == "agreed"))      // a fake server in memory: the sheet works without the backend
            runner = nil      // fake runs never reach the backend: the old in-memory send shows the same cards
        }
        selectedTab = Int(ProcessInfo.processInfo.environment["VMK_DEBUG_TAB"] ?? "") ?? 0
        seedDebugScreens()
        configureDebugDeletion()
        #endif
    }

    /// R205: what the queue says about a request becomes its card, and the app is woken for it (finished background transfers, a background refresh).
    private func wireQueue() {
        guard let runner else { return }
        Task { await runner.setListener { [weak self] e in Task { @MainActor in self?.onQueue(e) } } }
        CreateQueueWake.register { [weak self] in Task { await self?.queueBackgroundRun() } }
        createModel.whole?.onChange = { [weak self] in Task { await self?.runner?.resumeAll(ignoreWait: true) } }      // R315: a whole video became ready (or failed): the request that waits for it looks at once
    }

    /// R196: Create asks the app whether anything is making or finished (the first-run Create is for a person with nothing yet).
    /// R282: a fresh answer from the server says what can be bought. On: make the controller, listen to `Transaction.updates` from now on and check what the store holds (quietly). Off, or no pay address:
    /// nothing is made, StoreKit is never touched; a controller that exists is stopped and dropped.
    func purchasesChanged(_ p: PurchasesInfo) {
        #if DEBUG
        if media?.isFake == true { return }      // fake-library runs never call a real service
        #endif
        guard let api, p.appleOn, let base = p.apiBase else {
            if let plans { plans.stopListening(); self.plans = nil; plansBase = nil }
            return
        }
        if plans == nil || plansBase != base {
            plans?.stopListening()
            plans = PlansController(store: StoreKitGateway(), pay: ApplePayAPI(client: api, base: base), kept: UserDefaultsPendingTransactions(), onPlanChanged: { [weak self] in await self?.refreshWallet() })
            plansBase = base
        }
        plans?.startListening()
        Task { await plans?.syncQuiet() }
    }

    private func wireCreate() {
        createModel.hasVideos = { [weak self] in self?.hasAnyVideo ?? true }
        createModel.onFreshCapabilities = { [weak self] caps in self?.aiConsent.adoptIfUnknown(caps.aiConsent); self?.consents.adoptIfUnknown(caps.consents); self?.purchasesChanged(caps.purchases) }      // R269: the consent status rides along with the options: no extra call at start. R282: so does `purchases`
        media?.consent = { [weak self] in await self?.requestAIConsent() ?? false }
        media?.photoMeta = { [weak self] in await self?.askPhotoMetaFirstTime() }      // R351: the first upload with time or place data asks about them (once); the upload goes on whatever the answer
    }

    // MARK: R269 AI data consent

    /// The one question every entry point asks before it sends anything of the person's to an AI provider (Create, Better dictation, adding photos or videos to My media, Create with a video):
    /// true when the person has agreed (now or before). When not, the sheet opens over whatever is on screen; "Not now" (or swiping it away) answers false and nothing is sent.
    func requestAIConsent() async -> Bool {
        aiConsent.adoptIfUnknown(createModel.caps.fromServer ? createModel.caps.aiConsent : nil)
        await aiConsent.ensureKnown()
        if aiConsent.isGranted { return true }
        return await withCheckedContinuation { (c: CheckedContinuation<Bool, Never>) in
            consentWaiters.append(c)
            guard consentWaiters.count == 1 else { return }      // the sheet is already open: this asker waits for the same answer
            AIConsentPresenter.present(model: self) { [weak self] agreed in
                guard let self else { return }
                let waiting = self.consentWaiters; self.consentWaiters = []
                waiting.forEach { $0.resume(returning: agreed) }
            }
        }
    }

    /// R351: asked before the first upload that holds a photo or video (they carry when and where they were taken). Asks ONCE; "Not now" is remembered and the app works fully without it.
    func askPhotoMetaFirstTime() async {
        guard await consents.needsFirstAsk() else { return }
        _ = await withCheckedContinuation { (c: CheckedContinuation<Bool, Never>) in
            photoMetaWaiters.append(c)
            guard photoMetaWaiters.count == 1 else { return }
            PhotoMetaPresenter.present(model: self) { [weak self] allowed in
                guard let self else { return }
                let waiting = self.photoMetaWaiters; self.photoMetaWaiters = []
                waiting.forEach { $0.resume(returning: allowed) }
            }
        }
    }

    /// Settings: the status as the server has it now.
    func refreshAIConsent() async { await aiConsent.refresh() }

    /// A request the server refused for the consent (403 `ai_consent_required`): the phone's belief was stale; the next action asks.
    func consentWasRefused() { aiConsent.serverRefused() }

    /// A fresh "Report this video" form for a video of this account. Fake-library runs (screenshots, UI tests) never reach the real backend.
    /// R406: the sheet "A word or name is wrong" for a finished video (a fake server on fake runs).
    func makeFixWord(videoID: String) -> FixWordModel {
        var service: (any FixWordServing)? = api
        #if DEBUG
        if media?.isFake == true { service = FakeFixWordAPI(saved: [SavedSpelling(wrong: "Matías", right: "Mattia")]) }
        #endif
        return FixWordModel(videoID: videoID, api: service)
    }

    func makeReport(videoID: String) -> ReportComposer {
        let version = Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? "0"
        var feedbackAPI: (any FeedbackAPI)? = api
        #if DEBUG
        if media?.isFake == true { feedbackAPI = FakeFeedbackAPI() }
        #endif
        return ReportComposer(videoID: videoID, api: feedbackAPI, version: version)
    }

    /// R349: where the share-link service is configured (the Info.plist's VMKShareApiBase) the Share sheet offers "Share link"; elsewhere it offers the file and Download only.
    var shareLinkAvailable: Bool {
        #if DEBUG
        if media?.isFake == true { return true }
        #endif
        return shareLinks != nil
    }
    private var shareLinks: (any ShareLinkAPI)? { ShareLinkClient(api: api, base: config?.shareBase) }

    /// A fresh link model for the Share sheet of one video. Fake-library runs (screenshots, UI tests) never reach the real service.
    func makeShareLink(videoID: String) -> ShareLinkModel {
        var service: (any ShareLinkAPI)? = shareLinks
        #if DEBUG
        if media?.isFake == true { service = FakeShareLinkAPI() }
        #endif
        return ShareLinkModel(videoID: videoID, api: service)
    }

    /// A fresh "Send feedback" form. Fake-library runs (screenshots, UI tests) never reach the real backend.
    func makeFeedback(_ context: FeedbackContext) -> FeedbackComposer {
        let version = Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? "0"
        var feedbackAPI: (any FeedbackAPI)? = api
        #if DEBUG
        if media?.isFake == true { feedbackAPI = FakeFeedbackAPI() }
        #endif
        return FeedbackComposer(context: context, api: feedbackAPI, version: version)
    }

    /// The account has made a video (or the list is not known yet, which counts the same: nothing first-time is shown to someone who may be a regular).
    /// Create's example chips and its "2 credits. You have 11." caption are for the first video only.
    var hasFinishedVideo: Bool { loadState != .loaded || videos.contains { $0.status == .complete } }

    /// R196: something is being made or finished (or on its way): with the server's `first_video` it decides whether Create is the first-run Create.
    var hasAnyVideo: Bool { !pending.isEmpty || videos.contains { $0.status.isRunning || $0.status == .complete } }
    /// R196: the first-run Create is on: the server says this person may make a first video here, and nothing exists yet.
    var firstRunActive: Bool { FirstRun.active(createModel.caps, hasVideos: hasAnyVideo) }
    func isFirstVideo(_ video: VideoItem) -> Bool { FirstRun.isFirst(video, firstIDs: firstVideoIDs) }

    var hasRunningVideos: Bool { videos.contains { $0.status.isRunning } || pending.contains { $0.state == .sending } }
    /// Videos that are being deleted (the Undo toast is still up): hidden everywhere, not yet removed on the server.
    var entries: [LibraryEntry] { LibraryMerge.entries(pending: pending, server: videos.filter { !deleting.contains($0.id) }) }
    private(set) var deleting: Set<String> = []
    /// "Deleted · Undo": one pending delete at a time, for videos, photos and collections.
    let undo = UndoCenter()

    func refreshWallet() async {
        guard let api else { return }
        #if DEBUG
        if media?.isFake == true { return }
        #endif
        if let w = try? await api.wallet(), w != wallet { wallet = w }
        scheduleFreeCredit()
    }

    @ObservationIgnored private var freeCreditTask: Task<Void, Never>?
    /// The free credit is not pushed: the server adds it the first time the wallet is read at or after `next_free_credit_at`. So the wallet is read
    /// again at that moment (while the app is running; coming back to the front reads it anyway).
    private func scheduleFreeCredit() {
        freeCreditTask?.cancel()
        guard let at = wallet?.nextFree?.at else { return }
        let wait = at.timeIntervalSinceNow + 2
        guard wait > 0, wait < 36 * 3600 else { return }
        freeCreditTask = Task { [weak self] in
            try? await Task.sleep(for: .seconds(wait))
            guard !Task.isCancelled else { return }
            await self?.refreshWallet()
        }
    }

    /// What the server says about a video being made: the screen's own fresher answer when there is one, else what came with the list.
    func making(for video: VideoItem) -> MakingInfo? { liveMaking[video.id] ?? video.making }

    /// The Making screen asks for the video's own status while it is open (every few seconds): scenes and lines arrive sooner than with the list.
    /// Any failure, and a server that does not send "making" yet, leaves what is on screen.
    func refreshMaking(_ id: String) async {
        guard let api else { return }
        #if DEBUG
        if media?.isFake == true { return }
        #endif
        if let info = try? await api.makingInfo(videoID: id), liveMaking[id].map({ !$0.visiblyEqual(info) }) ?? true { liveMaking[id] = info }
    }

    func brief(for id: String) -> String? { briefs[id] }
    /// "Made from your photos: the Cartoon look is not used with your own photos.": only when the server adapted the chosen look.
    func lookNote(for id: String) -> String? { lookNotes[id] }
    /// The look the video was made in: the video record's own, else what the start answer said.
    func appliedLook(for id: String) -> AppliedLook? { video(id)?.look ?? startedLooks[id] }
    private func remember(_ started: StartedVideo) {
        if started.firstVideo { firstRun.addFirst(started.videoID); firstVideoIDs.insert(started.videoID) }      // R196: the reveal and the second-video chip belong to this video
        if let note = started.note { lookNotes[started.videoID] = note }
        if let look = started.look { startedLooks[started.videoID] = look }
    }
    func stage(for id: String) -> (stage: VideoStatus.Stage, since: Date)? { stageSince[id] }
    func requestedMinutes(for id: String) -> Double { minutes[id] ?? CreateOptions.defaultMinutes }
    func video(_ id: String) -> VideoItem? { videos.first { $0.id == id } }

    // MARK: session

    private var started = false

    /// Once per launch. The root view's `.task` can run again (a rotation or a full-screen presentation can rebuild it); a second start must
    /// never re-run the session setup (in debug builds that includes the test sign-out).
    func start() async {
        guard let auth else { phase = .notConfigured; return }
        guard !started else { return }
        started = true
        #if DEBUG
        await seedDebugSession(auth)
        #endif
        phase = await auth.isSignedIn ? .signedIn(email: await auth.email) : .signedOut
        if userID == nil { userID = (try? await auth.authorization())?.userID }
        queueOwner.set(phase == .signedOut ? nil : userID)
        if case .signedIn = phase { Task { await consents.refresh(); await consents.flushTerms() }; Task { await media?.raw.start() }; Task { await createModel.whole?.start() }; await restoreQueue(); watchConnection() }          // videos that were on their way into My media when the app closed carry on, and so do the requests saved on the phone
    }

    private static let signedOutKey = "vmk.explicitSignOut"

    /// `provider` nil is the hosted page with email and password. Social providers go straight to Apple or Google through the same
    /// authorize request (code + PKCE + state); the one-off Cognito account-link error is retried once, see `SignInFlow`.
    func signIn(_ provider: SocialProvider? = nil) async {
        guard let auth, let config, !isSigningIn else { return }
        isSigningIn = true; signInError = nil
        consents.termsLineShown()      // R351: continuing under the line "you confirm you are 18 or older and accept the Terms and Privacy Policy" IS the acceptance; recorded after sign-in
        signingInWith = provider.map { $0 == .apple ? .apple : .google } ?? .email
        defer { isSigningIn = false; signingInWith = nil }
        let ephemeral = SignInFlow.useEphemeralSession(afterExplicitSignOut: UserDefaults.standard.bool(forKey: Self.signedOutKey))
        do {
            try await SignInFlow.run {
                let callback = try await web.authenticate(url: await auth.beginSignIn(provider: provider, language: Localization.shared.language.rawValue), callbackScheme: config.callbackScheme, ephemeral: ephemeral)
                try await auth.completeSignIn(callback: callback)
            }
            UserDefaults.standard.removeObject(forKey: Self.signedOutKey)
            phase = .signedIn(email: await auth.email)
            userID = (try? await auth.authorization())?.userID
            queueOwner.set(userID)
            Task { await consents.refresh(); await consents.flushTerms() }
            await restoreQueue(); watchConnection()
        } catch {
            signInError = SignInFlow.message(for: error)   // nil when the person just closed the sheet
        }
    }

    /// The language row in Settings: applied at once (no restart). The server's capability labels are fetched again in the new language.
    func setLanguage(_ choice: LanguageChoice) {
        Localization.shared.setChoice(choice)
        Task { await createModel.loadCapabilities(userID: userID); syncVideoAdding() }
    }

    func signOut() async {
        UserDefaults.standard.set(true, forKey: Self.signedOutKey)
        await auth?.signOut()
        plans?.reset(); plans = nil; plansBase = nil      // R282: no transaction, token or plan of this account stays (the store still holds its unfinished transactions)
        await media?.wipe()      // another account must never see this one's cached photos or queued uploads
        createModel.stopCapsLoading()      // R218: the quiet tries of this account's options stop with the session
        CapsCache().clear()      // the saved Create options are per account too
        createModel.deck.wipe(); createModel.docs.wipe()  // a presentation copy left in the temp folder
        await createModel.whole?.wipe()      // R315: whole videos on their way for a Create of this account
        composerLibrary = []; libraryIDs = [:]; libraryChoices = [:]; createModel.libraryClips.clear()
        lookNotes = [:]; startedLooks = [:]
        aiConsent.reset()      // R269: nothing about this account's consent stays in memory
        consents.reset()       // R351: nor the time-and-place choice (the phone's mirror is switched off)
        brandModel = nil       // R474: nor the brand of this account
        queueOwner.set(nil); pathMonitor?.cancel(); pathMonitor = nil      // the saved requests stay on the phone for their own account: they go on after its next sign-in
        wallet = nil; videos = []; pending = []; deckIDs = [:]; deckMinutes = [:]; deckPrompts = [:]; deckVideos = []; photoData = [:]; photoMeta = [:]; stageSince = [:]; briefs = [:]; minutes = [:]; loadState = .idle
        phase = .signedOut
    }

    // MARK: account deletion (docs/ACCOUNT_DELETION.md)

    func makeDeletionFlow() -> AccountDeletionFlow? {
        guard let account, let deletionAuth else { return nil }
        return AccountDeletionFlow(auth: deletionAuth, api: account)
    }

    /// The deletion was accepted (202). Clears everything on this device, signs out through the normal path (so the next web sign-in is private, never silent)
    /// and shows the confirmation. Nothing here can fail the deletion: it is already under way on the server.
    func finishDeletion(_ accepted: DeletionAccepted) async {
        await signOut()                                   // tokens, explicit-sign-out flag, Media caches and queue, in-memory lists
        let fm = FileManager.default
        let caches = fm.urls(for: .cachesDirectory, in: .userDomainMask)[0], support = fm.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
        LocalWipe.clearContents(of: [caches.appendingPathComponent("VideoMKMedia"), caches.appendingPathComponent("VideoMKVideoImages"), CapsCache.defaultDirectory,
                                     support.appendingPathComponent("VideoMKUploadQueue"), DeckTempStore.defaultDirectory, fm.temporaryDirectory])
        await media?.wipe()                               // again: recreates the empty folders its stores expect
        StableImageStore.shared.removeAll()
        URLCache.shared.removeAllCachedResponses()
        HTTPCookieStorage.shared.removeCookies(since: .distantPast)
        LocalWipe.resetDefaults(.standard, domain: Bundle.main.bundleIdentifier ?? "com.videomk.app", then: [Self.signedOutKey: true])
        createModel = CreateModel(api: api); wireCreate()   // drafts and remembered choices
        BackgroundPhotoUploader.shared.cancelAll()
        LocalWipe.clearContents(of: [CreateQueueFiles.directory])      // the requests saved for sending, their photos and their transfers
        composerDraft = nil; createProblem = nil; requestCredits = false; createRequested = false; selectedTab = 0; mediaSelection = []; mediaSelecting = false; userID = nil; signInError = nil
        deletionNotice = DeletionNotice(apple: accepted.apple, assumed: accepted.assumed, revokeToken: accepted.idToken)
    }

    func dismissDeletionNotice() { deletionNotice = nil }

    /// The optional Apple step, only offered when the server said `revoke_available`. Never blocks anything; every failure ends in the manual steps.
    func revokeApple() async -> AppleRevoke.Status {
        guard let config, let account, let token = deletionNotice?.revokeToken else { return .failed }
        #if DEBUG
        if let fake = fakeRevokeStatus { try? await Task.sleep(for: .seconds(1)); return fake }
        #endif
        do {
            let url = try await account.appleRevokeURL(idToken: token)
            let back = try await web.authenticate(url: url, callbackScheme: config.callbackScheme, ephemeral: false)
            return AppleRevoke.status(of: back, scheme: config.callbackScheme)
        } catch AuthError.cancelled { return .cancelled }
        catch { return .failed }
    }

    // MARK: library

    /// Bumps each time the app comes back to the front: the screens' polling tasks carry it in their id, so SwiftUI cancels the old ones (and with
    /// them any request left hanging from before the app was suspended) and starts fresh ones.
    private(set) var foregroundEpoch = 0
    @ObservationIgnored private var wasInBackground = false
    @ObservationIgnored private var lastForegroundRefresh = Date.distantPast

    func appWentToBackground() {
        wasInBackground = true
        protectQueueInBackground()
        #if DEBUG
        // `VMK_DEBUG_FINISH_IN_BACKGROUND=1` (fake runs): the fake server finishes every running video while the app is away
        if media?.isFake == true, ProcessInfo.processInfo.environment["VMK_DEBUG_FINISH_IN_BACKGROUND"] == "1" {
            fakeServerVideos = videos.map { v in v.status.isRunning ? VideoItem(id: v.id, status: .complete, title: v.title, durationSeconds: 62, createdAt: v.createdAt, videoURL: nil, previewGifURL: URL(string: "fake://landscape/clip_05"), rejectReason: nil, editable: true, aspect: "16:9", resolution: "1080p", deckStage: nil, canRetry: nil) : v }
        }
        #endif
    }

    /// The app is in front again (from another app or from the lock screen): the list is read NOW, not at the next poll, whatever was in flight
    /// before. A video that finished while the app was away shows as finished at once; polling restarts if anything is still being made; an
    /// expired token is refreshed inside the call (`APIClient.perform`).
    func appBecameActive() async {
        guard case .signedIn = phase else { return }
        Task { await media?.raw.start() }          // (idempotent) carries on with any video still on its way into My media
        Task { await createModel.whole?.start() }  // R315: and with the whole videos of a Create
        Task { await plans?.syncQuiet() }          // R282: what the App Store holds, checked quietly (at most every 30 seconds): a purchase made on another device, an approval, a renewal
        endQueueBackground()
        Task { await runner?.resumeAll(ignoreWait: true) }      // R205: the person is looking: a paused request goes on now
        let away = wasInBackground; wasInBackground = false
        guard away || Date().timeIntervalSince(lastForegroundRefresh) > 10 else { return }       // Control Centre or a banner: not every flicker asks the server
        lastForegroundRefresh = .now
        foregroundEpoch += 1
        await refresh()
    }

    #if DEBUG
    @ObservationIgnored private var fakeServerVideos: [VideoItem]?
    #endif

    func refresh() async {
        guard let api else { return }
        #if DEBUG
        if media?.isFake == true {          // fake-library runs never call the real backend (its 401 would sign the demo session out)
            if let fresh = fakeServerVideos { fakeServerVideos = nil; track(old: videos, new: fresh); videos = fresh }
            loadState = .loaded; return
        }
        #endif
        if videos.isEmpty { loadState = .loading }
        do {
            Task { await refreshWallet() }  // credits load alongside the list
            let fresh = try await api.listVideos()
            track(old: videos, new: fresh)
            // Every list call brings freshly signed picture links for every video: nothing is replaced unless something visible changed.
            let merged = VideoListMerge.merge(old: videos, fresh: fresh, linkStamp: &linkStamp)
            if merged.changed { videos = merged.items }
            let stillPending = LibraryMerge.stillPending(pending, server: fresh)
            if stillPending != pending {
                // the server lists the video of a request the queue had accepted: the saved record has done its job
                for p in pending where p.acceptedVideoID != nil && !stillPending.contains(where: { $0.id == p.id }) { if let runner { Task { await runner.forget(p.id) } } }
                pending = stillPending
            }
            if loadState != .loaded { loadState = .loaded }
        } catch is CancellationError {
        } catch let e as APIError where e == .unauthorized {
            await signOut()
        } catch let e as AuthError where e == .signedOut {
            await signOut()
        } catch {
            // keep what we have on screen; only a first load shows a full-screen error
            if videos.isEmpty { loadState = .failed((error as? APIError)?.message ?? tr("videos.load_failed")) } else { loadState = .loaded }
        }
    }

    /// Remembers when each running video entered its current stage (for the progress estimate) and notices completions.
    private func track(old: [VideoItem], new: [VideoItem]) {
        let before = Dictionary(uniqueKeysWithValues: old.map { ($0.id, $0.status) })
        for v in new {
            if case .running(let s) = v.status {
                if stageSince[v.id]?.stage != s { stageSince[v.id] = (s, .now) }
            } else {
                stageSince[v.id] = nil; liveMaking[v.id] = nil
                if let b = before[v.id], b.isRunning, v.status == .complete { completions += 1; reveal(v.id, title: v.displayTitle) }
            }
        }
    }

    /// iOS gave the app a moment in the background ("Tell me when it's ready"): look once; if something is still being made, ask for another look.
    func backgroundCheck() async {
        await refresh()
        ReadyNotifier.shared.appDidEnterBackground(hasRunning: hasRunningVideos)
    }

    /// A video has just become ready: its poster takes the place of the Making card (the reveal), and the first play fades in.
    private func reveal(_ id: String, title: String) {
        ReadyNotifier.shared.videoReady(title: title)
        revealing = id
        Task { try? await Task.sleep(for: .seconds(4)); if revealing == id { revealing = nil } }
    }

    // MARK: R196 the reveal and the one-tap second video

    /// The reveal of a first video was shown: never again.
    func markRevealed(_ id: String) { firstRun.markRevealed(id); revealedIDs.insert(id) }

    /// "See it as real footage" / "See it as a sketch" on a finished first video: `POST generate {"from_video": id}`. The new video appears on Videos like any other; `onStarted` runs when the
    /// server took it. A refusal (today's first-video budget spent, a plain 403, a video that is gone) is said once in plain words and the chip stays for another try.
    func startSecond(_ video: VideoItem, onStarted: @escaping () -> Void = {}) {
        guard let api, !startingSecond.contains(video.id), !secondStartedIDs.contains(video.id) else { return }
        startingSecond.insert(video.id)
        Task {
            defer { startingSecond.remove(video.id) }
            do {
                let started = try await api.startFollowUp(videoID: video.id)
                firstRun.markSecondStarted(video.id); secondStartedIDs.insert(video.id)
                briefs[started.videoID] = briefs[video.id] ?? video.displayTitle
                await refresh()
                onStarted()
            } catch let e as AuthError where e == .signedOut { await signOut()
            } catch let e as APIError where e == .unauthorized { await signOut()
            } catch let e as APIError {
                if case .insufficientCredits = e { await refreshWallet() }
                retryNotice = RetryNotice(message: FirstRun.friendly(e))
            } catch { retryNotice = RetryNotice(message: APIError.server.message) }
        }
    }

    // MARK: ask for a video without leaving the home screen

    /// Adds a placeholder row immediately and sends the request in the background; the user can keep browsing or ask for more.
    /// `held`: the Create screen stays open on "Starting your video" until the outcome is known (`startOutcome`), then calls `releaseStart` or `abandonStart`.
    @discardableResult func submit(brief: String, options: CreateOptions, photos: [Data] = [], meta: [PhotoMeta?] = [], photoServerIDs: [String?] = [], priceToken: String? = nil, libraryMedia: [String] = [], libraryChoices: [String: LibraryChoice] = [:], intake: [String: String]? = nil, deckID: String? = nil, deckName: String? = nil, sendsMinutes: Bool = true, held: Bool = false, dictationIDs: [String] = [], clipIDs: [String] = [], documents: [DocRef] = [], documentName: String? = nil, restore: RestoreSnapshot? = nil, replacing: String? = nil, waits: [MediaWait] = []) -> String {
        let title = Brief.normalized(brief).isEmpty && deckID != nil ? tr("deck.video_title", deckName ?? "") : Brief.normalized(brief).isEmpty && !documents.isEmpty ? (documentName ?? "") : Brief.normalized(brief)
        let p = PendingVideo(brief: title, options: options, photoCount: photos.count, state: photos.isEmpty ? .sending : .uploading(done: 0, total: photos.count))
        if !photos.isEmpty { photoData[p.id] = photos; photoMeta[p.id] = meta }
        if !libraryMedia.isEmpty { libraryIDs[p.id] = libraryMedia }
        if !libraryChoices.isEmpty { self.libraryChoices[p.id] = libraryChoices }
        if let restore, !restore.isEmpty { restoreData[p.id] = restore }
        if let intake, !intake.isEmpty { intakeBriefs[p.id] = intake }
        if !dictationIDs.isEmpty { dictationIDsByStart[p.id] = dictationIDs }
        if !clipIDs.isEmpty { clipIDsByStart[p.id] = clipIDs }
        if let deckID { deckIDs[p.id] = deckID; deckMinutes[p.id] = sendsMinutes; deckPrompts[p.id] = Brief.normalized(brief) }
        pending.insert(p, at: 0)
        if held { heldStarts.insert(p.id) } else { submitted += 1; selectedTab = 0 }      // the new video is on the Videos tab: go and see it making
        if runner != nil {
            // R205: the request is saved on the phone at once (photos as files), then sent through the durable queue; the card is already on screen
            var job = QueuedCreate(id: p.id, owner: queueOwner.value, brief: Brief.normalized(brief), shownTitle: title, options: options, library: libraryMedia, choices: libraryChoices, intake: intake,
                                   deckID: deckID, deckPrompt: deckID != nil ? Brief.normalized(brief) : nil, deckSendsMinutes: sendsMinutes, dictation: dictationIDs, clips: clipIDs, priceToken: priceToken, documents: documents)
            if held { job.holdOnPriceChange = true }      // R340: the Create screen is open on this request: a 409 gives the new number back to its confirmation card
            if !waits.isEmpty { job.waits = waits }      // R315: whole phone videos of the request; generate is sent when every one of them is ready
            if photos.isEmpty { pending[0].state = .waiting }
            photoData[p.id] = nil; photoMeta[p.id] = nil; libraryIDs[p.id] = nil; self.libraryChoices[p.id] = nil; intakeBriefs[p.id] = nil; dictationIDsByStart[p.id] = nil; clipIDsByStart[p.id] = nil
            deckIDs[p.id] = nil; deckMinutes[p.id] = nil; deckPrompts[p.id] = nil
            Task { await sendQueued(job, photos: photos, metas: meta, serverIDs: photoServerIDs, replacing: replacing) }
            return p.id
        }
        Task { await send(p.id) }
        return p.id
    }

    /// Waits for a held start to be accepted or to fail, at most `wait` (then the list takes over: `.handedOff`) and at least `minimum` (so the words can be read).
    func startOutcome(_ id: String, wait: Duration, minimum: Duration) async -> StartOutcome {
        let clock = ContinuousClock(), began = clock.now
        var result = StartOutcome.handedOff
        while clock.now - began < wait {
            guard let p = pending.first(where: { $0.id == id }) else { result = .accepted; break }       // the server's own row has already replaced it
            if case .accepted = p.state { result = .accepted; break }
            if case .failed(let m) = p.state { try? await Task.sleep(for: .milliseconds(40)); result = heldProblems[id].map(StartOutcome.refused) ?? .failed(m); break }      // (the kind sheet's words are set a moment after the card)
            try? await Task.sleep(for: .milliseconds(80))
        }
        let spent = clock.now - began
        if spent < minimum { try? await Task.sleep(for: minimum - spent) }
        return result
    }

    /// The held start went through (or is left to the list): Media clears its selection and the Videos tab shows the Making card.
    func releaseStart(_ id: String) { heldStarts.remove(id); heldProblems[id] = nil; submitted += 1; selectedTab = 0 }

    /// The held start failed while Create was still open: its placeholder goes; Create still has everything (sentence, photos, options).
    func abandonStart(_ id: String) { heldStarts.remove(id); heldProblems[id] = nil; dismissPending(id, keepVideos: true) }      // (the draft still has its whole videos)

    /// "Make a video" from Media (selection bar, viewer, a collection, the round (+)): Create opens over the tab the person is on, with these photos attached.
    /// Closing Create brings them back to where they were; a selection in Media stays ticked until the video is sent.
    func startVideo(with photos: [LibraryPhoto]) {
        composerLibrary = librarySelection(photos)
        createRequested = true
    }

    /// What one video can hold of a choice from Media: photos and videos together, up to the one total (the server's number).
    private func librarySelection(_ items: [LibraryPhoto]) -> [LibraryPhoto] {
        LibraryAttach.limited(items)
    }

    /// The round (+): on the Media tab, with photos ticked, the video starts with them (when nothing else is attached yet).
    func requestCreate() {
        if selectedTab == 1, composerLibrary.isEmpty, !mediaSelection.isEmpty { composerLibrary = librarySelection(mediaSelection) }
        createRequested = true
    }

    /// "Add a video" in Media uses the clip capabilities and the clip API of Create (same kill switch, same daily count): hand them over whenever either changes.
    func syncVideoAdding() {
        media?.configureVideos(caps: createModel.caps.videoUpload, client: api)
    }

    /// "Try again" on a request that could not be sent: the SAME saved request goes on from where it stopped (what is already up is not sent again; nothing is chosen again).
    func retry(_ id: String) {
        guard let i = pending.firstIndex(where: { $0.id == id }) else { return }
        if let runner {
            pending[i].state = pending[i].photoCount > 0 ? .uploading(done: queueStore.load(id)?.filesDone ?? 0, total: pending[i].photoCount) : .sending
            pending[i].editable = false
            Task { handle(await runner.retryNow(id), id: id) }
            return
        }
        pending[i].state = pending[i].photoCount > 0 ? .uploading(done: uploadedMedia[id]?.count ?? 0, total: pending[i].photoCount) : .sending
        Task { await send(id) }
    }

    /// "Try again" on a video the server could not finish: the SAME video starts again on the server with everything it was made with (every photo, option, language, watermark):
    /// no new row, nothing resent from the phone. An older server without the route: only a video known to have had no attachments is asked for again the old way; any other is
    /// never rebuilt without its photos (that is how a 60-photo video once came back with none): the person is told instead.
    func tryAgain(_ video: VideoItem) {
        guard let api, !retrying.contains(video.id) else { return }
        #if DEBUG
        if media?.isFake == true { fakeTryAgain(video); return }     // fake-library runs never call the real backend
        #endif
        retrying.insert(video.id)
        Task {
            defer { retrying.remove(video.id) }
            do {
                switch try await api.retryVideo(videoID: video.id) {
                case .started(_, let unusable):
                    markRunning(video.id)                    // the row turns into the making card at once
                    await refresh()
                    if unusable > 0 { retryNotice = RetryNotice(message: tr("retry.photos_unusable", unusable)) }
                case .alreadyRunning:
                    markRunning(video.id); await refresh()
                case .unsupported:
                    if let brief = briefs[video.id], RetryRules.mayResendFromPrompt(attachments: attachments[video.id], briefIsValid: Brief.isValid(brief), fromPresentation: deckVideos.contains(video.id)) {
                        submit(brief: brief, options: CreateOptions(minutes: minutes[video.id] ?? CreateOptions.defaultMinutes))
                    } else { retryNotice = RetryNotice(message: tr("retry.unavailable")) }
                case .refused("ai_consent_required", _, _):      // R269: the server wants the consent first: ask, and go on when the person agrees
                    aiConsent.serverRefused()
                    Task { if await requestAIConsent() { tryAgain(video) } }      // after this call has ended (its guard against a second tap is lifted by then)
                case .refused(_, let message, let friendly):
                    if friendly || video.retryKind != nil { retryRefused.insert(video.id) }      // R199: a refusal with its friendly sentence ends the retry: the card keeps only Remove
                    retryNotice = RetryNotice(message: message); await refresh()
                }
            } catch let e as AuthError where e == .signedOut { await signOut()
            } catch let e as APIError where e == .unauthorized { await signOut()
            } catch let e as APIError {
                if case .insufficientCredits = e { await refreshWallet() }
                retryNotice = RetryNotice(message: e.message)
            } catch { retryNotice = RetryNotice(message: APIError.server.message) }
        }
    }

    /// Is "Continue from where it stopped" offered at all (`capabilities.video_recovery.available`); false on an older server.
    var recoveryAvailable: Bool { createModel.caps.videoRecovery?.available == true }

    /// What a failed card says and offers (the pure rules are `FailedCardPresentation`).
    func failedCard(_ video: VideoItem) -> FailedCardPresentation {
        FailedCardPresentation.make(video, recoveryAvailable: recoveryAvailable, resumeRefused: resumeRefused.contains(video.id), localBrief: briefs[video.id], localMinutes: minutes[video.id], retryRefused: retryRefused.contains(video.id))
    }

    /// The name and small facts of any card (failed, cancelled, being made).
    func cardInfo(_ video: VideoItem, now: Date = .now) -> VideoCardInfo {
        VideoCardInfo.make(video, localBrief: briefs[video.id], localMinutes: minutes[video.id], now: now)
    }

    /// The failed card's main button: Continue (the same video goes on from what is already made, free) or Start again (the old retry route, charged like a new video).
    func primaryAction(_ video: VideoItem) {
        switch failedCard(video).primary {
        case .resume: resume(video)
        case .startAgain: tryAgain(video)
        case .edit, .none: break      // Edit opens Create from the card itself
        }
    }

    /// "Continue from where it stopped": the SAME video, no charge. The row turns into the making card at once and the usual polling carries on. If the server says it
    /// cannot continue (nothing stored to continue from, or it was continued as many times as allowed) its words are shown and the card offers Start again.
    func resume(_ video: VideoItem) {
        guard let api, !retrying.contains(video.id) else { return }
        #if DEBUG
        if media?.isFake == true { fakeResume(video); return }     // fake-library runs never call the real backend
        #endif
        retrying.insert(video.id)
        Task {
            defer { retrying.remove(video.id) }
            do {
                switch try await api.resumeVideo(videoID: video.id) {
                case .resumed, .alreadyRunning:
                    markRunning(video.id); Haptics.play(.selection); await refresh()
                case .cannotContinue(let message, let friendly):
                    resumeRefused.insert(video.id)
                    if friendly || video.retryKind != nil { retryRefused.insert(video.id) }
                    retryNotice = RetryNotice(message: message); await refresh()
                case .refused("ai_consent_required", _, _):      // R269: the same for "Continue from where it stopped"
                    aiConsent.serverRefused()
                    Task { if await requestAIConsent() { resume(video) } }
                case .refused(_, let message, let friendly):
                    if friendly || video.retryKind != nil { retryRefused.insert(video.id) }
                    retryNotice = RetryNotice(message: message); await refresh()
                case .unsupported:
                    resumeRefused.insert(video.id)
                    retryNotice = RetryNotice(message: tr("failed.resume_unavailable"))
                }
            } catch let e as AuthError where e == .signedOut { await signOut()
            } catch let e as APIError where e == .unauthorized { await signOut()
            } catch let e as APIError { retryNotice = RetryNotice(message: e.message)
            } catch { retryNotice = RetryNotice(message: APIError.server.message) }
        }
    }

    private func markRunning(_ id: String) {
        guard let i = videos.firstIndex(where: { $0.id == id }) else { return }
        let v = videos[i]
        videos[i] = VideoItem(id: v.id, status: .running(.starting), title: v.title, durationSeconds: nil, createdAt: v.createdAt, videoURL: nil, previewGifURL: nil, rejectReason: nil, editable: false, aspect: v.aspect, resolution: v.resolution, deckStage: nil, canRetry: nil,
                              titleOrPreview: v.titleOrPreview, requestedMinutes: v.requestedMinutes ?? (v.durationSeconds.map { $0 / 60 }), requestedAspect: v.requestedAspect ?? v.aspect)
        stageSince[id] = (.starting, .now)
    }

    #if DEBUG
    /// Fake-library runs: what the server would answer to Continue. `VMK_DEBUG_FAKE_RESUME=refused|unsupported` (default: the video goes on).
    private func fakeResume(_ video: VideoItem) {
        switch ProcessInfo.processInfo.environment["VMK_DEBUG_FAKE_RESUME"] {
        case "refused": resumeRefused.insert(video.id); retryNotice = RetryNotice(message: "This video can’t continue any more. You can start it again.")
        case "unsupported": resumeRefused.insert(video.id); retryNotice = RetryNotice(message: tr("failed.resume_unavailable"))
        default: markRunning(video.id)
        }
    }

    /// Fake-library runs: what the server would answer to Try again. `VMK_DEBUG_FAKE_RETRY=unusable|unsupported|refused` (default: the video starts again).
    private func fakeTryAgain(_ video: VideoItem) {
        switch ProcessInfo.processInfo.environment["VMK_DEBUG_FAKE_RETRY"] {
        case "unsupported":
            if let brief = briefs[video.id], RetryRules.mayResendFromPrompt(attachments: attachments[video.id], briefIsValid: Brief.isValid(brief), fromPresentation: deckVideos.contains(video.id)) {
                submit(brief: brief, options: CreateOptions(minutes: minutes[video.id] ?? CreateOptions.defaultMinutes))
            } else { retryNotice = RetryNotice(message: tr("retry.unavailable")) }
        case "refused": retryNotice = RetryNotice(message: "These photos are no longer available. Start a new video with them.")
        case "unusable": markRunning(video.id); retryNotice = RetryNotice(message: tr("retry.photos_unusable", 1))
        default: markRunning(video.id)
        }
    }
    #endif

    /// Deletes a video (one that did not finish, or a finished one from the player's More menu): it leaves the list at once and "Deleted · Undo" shows
    /// for six seconds; the DELETE is only sent when that time is up, because the server has no undo and no bin (rule 8: undo over confirm).
    /// If the server says no (an edit of it is still rendering, or it is being made), the video comes back and one line says why.
    func deleteVideo(_ video: VideoItem) {
        let id = video.id
        deleting.insert(id)
        Haptics.play(.selection)
        undo.offer(tr("undo.deleted"), undo: { [weak self] in self?.deleting.remove(id) }, commit: { [weak self] in await self?.commitDelete(id) })
    }

    // MARK: cancel a video that is being made

    /// One line that needs no answer ("Cancelled · 2 credits back"): shown where the Undo toast shows, for a few seconds.
    private(set) var infoToast: InfoToast?
    struct InfoToast: Identifiable, Equatable { let id = UUID(); let text: String }
    func say(_ text: String) {
        let t = InfoToast(text: text); infoToast = t
        Task { try? await Task.sleep(for: UndoCenter.window); if infoToast?.id == t.id { infoToast = nil } }
    }
    private(set) var cancelling: Set<String> = []

    /// "Cancel video" on a video that is being made. The server stops it and gives the credits of this attempt back; the card becomes a cancelled one
    /// (Try again, Remove). If it finished in the meantime, nothing is refunded and the finished video is simply there.
    func cancelVideo(_ video: VideoItem) {
        guard !cancelling.contains(video.id) else { return }
        let id = video.id
        #if DEBUG
        if media?.isFake == true {
            if ProcessInfo.processInfo.environment["VMK_DEBUG_FAKE_CANCEL"] == "finished" { retryNotice = RetryNotice(title: tr("making.not_cancelled"), message: "This video is already made."); return }
            markCancelled(id); say(tr("making.cancelled_refund", max(1, Int((minutes[id] ?? 1).rounded(.up))))); Haptics.play(.selection); return
        }
        #endif
        guard let api else { return }
        cancelling.insert(id)
        Task {
            defer { cancelling.remove(id) }
            do {
                switch try await api.cancelVideo(videoID: id) {
                case .cancelled(let refunded):
                    markCancelled(id); Haptics.play(.selection)
                    say(refunded > 0 ? tr("making.cancelled_refund", refunded) : tr("making.cancelled"))
                    await refresh()          // the server's own item (can_retry) and the credits that came back
                case .notCancellable(let message): await refresh(); if self.video(id)?.status.isRunning == true { retryNotice = RetryNotice(title: tr("making.not_cancelled"), message: message) }
                case .tryAgain, .unsupported: retryNotice = RetryNotice(title: tr("making.not_cancelled"), message: tr("making.cancel_unavailable"))
                }
            } catch let e as AuthError where e == .signedOut { await signOut()
            } catch let e as APIError where e == .unauthorized { await signOut()
            } catch let e as APIError { retryNotice = RetryNotice(title: tr("making.not_cancelled"), message: e.message)
            } catch { retryNotice = RetryNotice(title: tr("making.not_cancelled"), message: APIError.server.message) }
        }
    }

    // MARK: R277: the one-time goodwill refund of an experimental video (docs/EXPERIMENTAL_REFUND_ONCE_2026-11-30.md)
    private(set) var refundBusy = false
    /// What this phone just did (the capabilities are cached for a minute): the Info row and the Create line follow at once.
    private(set) var refundUsed: RefundUsed?

    /// "Get my credits back" for a finished experimental video, once per account (the server decides). One call; the answer is said once ("Done. 3 credits are back..." or the server's own sentence), the
    /// video's offer turns into the refunded one and the balance is read again. A second tap, a second device or a repeat after a lost answer is harmless: the server answers the same numbers.
    func takeRefund(_ video: VideoItem) {
        guard !refundBusy else { return }
        let id = video.id
        #if DEBUG
        if media?.isFake == true {
            let at = ISO8601DateFormatter().string(from: Date()); refundUsed = RefundUsed(at: at, credits: 3)
            if let i = videos.firstIndex(where: { $0.id == id }) { videos[i].experimentalRefund = .refunded(credits: 3, at: at) }
            say(tr("xref.done", 3)); Haptics.play(.selection); return
        }
        #endif
        guard let api else { return }
        refundBusy = true
        Task {
            defer { refundBusy = false }
            do {
                switch try await api.experimentalRefund(videoID: id) {
                case .done(let credits, let at, let message):
                    let when = at ?? ISO8601DateFormatter().string(from: Date())
                    refundUsed = RefundUsed(at: when, credits: credits)
                    if let i = videos.firstIndex(where: { $0.id == id }) { videos[i].experimentalRefund = .refunded(credits: credits, at: when) }
                    Haptics.play(.selection); say(message ?? tr("xref.done", credits))      // R412: the server's sentence (it names the features), else the plain one
                    await refresh()          // the server's own item and the credits that came back
                case .refused(let message, _):
                    if let i = videos.firstIndex(where: { $0.id == id }) { videos[i].experimentalRefund = nil }      // not on offer any more: the row goes
                    say(message)
                case .unsupported: say(tr("xref.error"))
                }
            } catch let e as AuthError where e == .signedOut { await signOut()
            } catch let e as APIError where e == .unauthorized { await signOut()
            } catch let e as APIError { say(e.message)
            } catch { say(tr("xref.error")) }
        }
    }

    private func markCancelled(_ id: String) {
        guard let i = videos.firstIndex(where: { $0.id == id }) else { return }
        let v = videos[i]
        videos[i] = VideoItem(id: v.id, status: .cancelled, title: v.title, durationSeconds: nil, createdAt: v.createdAt, videoURL: nil, previewGifURL: nil, rejectReason: nil, editable: false, aspect: v.aspect, resolution: v.resolution, deckStage: nil, canRetry: !deckVideos.contains(id))
        stageSince[id] = nil; liveMaking[id] = nil
    }

    private func commitDelete(_ id: String) async {
        defer { deleting.remove(id) }
        #if DEBUG
        if media?.isFake == true {
            if ProcessInfo.processInfo.environment["VMK_DEBUG_FAKE_DELETE_VIDEO"] == "busy", video(id)?.status == .complete { retryNotice = RetryNotice(title: tr("undo.not_deleted"), message: "An edit of this video is still rendering. Try again when it is done."); return }
            videos.removeAll { $0.id == id }; return
        }
        #endif
        guard let api else { return }
        do {
            if try await api.deleteVideo(videoID: id) { videos.removeAll { $0.id == id } }
            else { retryNotice = RetryNotice(title: tr("undo.not_deleted"), message: tr("retry.remove_unavailable")) }
        } catch let e as AuthError where e == .signedOut { await signOut()
        } catch let e as APIError where e == .unauthorized { await signOut()
        } catch let e as APIError { retryNotice = RetryNotice(title: tr("undo.not_deleted"), message: e.message); await refresh()
        } catch { retryNotice = RetryNotice(title: tr("undo.not_deleted"), message: APIError.server.message) }
    }

    /// R315: `keepVideos`: the whole phone videos the request was waiting for are NOT stopped (the draft, or the edited request that replaces this one, has them now).
    func dismissPending(_ id: String, keepVideos: Bool = false) {
        if let runner { BackgroundPhotoUploader.shared.cancel(jobID: id); Task { await runner.remove(id, cancelWaits: !keepVideos) } }      // the saved request, its photos and its transfers go
        dismissLegacyPending(id)
    }

    private func dismissLegacyPending(_ id: String) { restoreData[id] = nil; pending.removeAll { $0.id == id }; deckIDs[id] = nil; deckMinutes[id] = nil; deckPrompts[id] = nil; photoData[id] = nil; photoMeta[id] = nil; uploadedMedia[id] = nil; libraryIDs[id] = nil; libraryChoices[id] = nil }

    /// "Edit and send again" on a card that failed before the server took the request (R287): the words and the WHOLE request go back to Create, built from the request SAVED on the phone (so also after the app
    /// was closed or updated): its options (Auto length included), My media items with their choices, clips, dictation and phone photos. Nothing is deleted at the tap: the card and the saved request stay until the
    /// new request has been saved (`submit(replacing:)`), so closing Create loses nothing.
    func editPending(_ id: String) -> CreatePrefill? {
        guard let p = pending.first(where: { $0.id == id }) else { return nil }
        let memory = restoreData[id]
        let snapshot: RestoreSnapshot
        if runner != nil, let job = queueStore.load(id) {
            let photos = job.files.compactMap { f in queueStore.readFile(f.ref).map { RestoredPhoto(data: $0, meta: f.meta) } }      // saved on the phone: the request never got past the upload
            snapshot = SavedRequest.snapshot(job: job, photos: photos, memory: memory)
            return CreatePrefill(text: job.brief.isEmpty ? p.brief : job.brief, platformChip: nil, minutes: nil, language: nil, restore: snapshot)
        }
        let photos = (photoData[id] ?? []).enumerated().map { RestoredPhoto(data: $0.element, meta: (photoMeta[id] ?? []).indices.contains($0.offset) ? photoMeta[id]?[$0.offset] : nil) }
        snapshot = SavedRequest.fromMemory(id: id, memory: memory, options: p.options, photos: photos)
        return CreatePrefill(text: p.brief, platformChip: nil, minutes: nil, language: nil, restore: snapshot)
    }

    /// "Edit and send again" on a video the server refused or failed: what its request was made with, while this app session remembers it (empty otherwise).
    func restoreFor(_ videoID: String) -> RestoreSnapshot { restoreData[videoID] ?? RestoreSnapshot() }

    /// The person's draft gets the whole request back: the options (R287), the dictation clips, the photos, and each library item and clip is asked about (a few at a time, under a limit that grows with the count);
    /// one that is gone is left out and one line says so, one that could not be checked is kept (Create asks the server again anyway).
    func restoreAttachments(_ snapshot: RestoreSnapshot) {
        guard !snapshot.isEmpty else { return }
        let create = createModel
        create.restoreRequest(snapshot)
        create.whole?.adopt(snapshot.whole)      // R315: the whole videos the saved request was still waiting for are the draft's again (their uploads never stopped)
        Task {
            var gone = 0
            if !snapshot.library.isEmpty {
                let library = self.media?.api
                let r = await AttachRestore.library(snapshot.library) { id in
                    guard let library else { return .unknown }
                    return await AttachRestore.ask { try await library.item(id: id) }
                }
                gone += r.gone
                let known = Set(composerLibrary.map(\.id))
                composerLibrary += librarySelection(r.items.filter { !known.contains($0.id) })
            }
            if !snapshot.clips.isEmpty { gone += await create.clips.restore(snapshot.clips) }
            if gone > 0 { create.restoreNotice = tr("restore.left_out") }
        }
    }

    private func setProgress(_ id: String, done: Int, total: Int) {
        if let i = pending.firstIndex(where: { $0.id == id }), case .uploading = pending[i].state { pending[i].state = .uploading(done: done, total: total) }
    }

    // MARK: R205 the durable queue

    /// Saves a new request (photos as files), then sends it through the queue.
    private func sendQueued(_ job: QueuedCreate, photos: [Data], metas: [PhotoMeta?], serverIDs: [String?] = [], replacing: String? = nil) async {
        guard let runner else { return }
        do { _ = try await runner.enqueue(job, photos: photos, metas: metas, serverIDs: serverIDs) }
        catch {      // the phone is full: the request could not even be saved
            if let i = pending.firstIndex(where: { $0.id == job.id }) { pending[i].state = .failed(tr("queue.not_saved")); pending[i].editable = false }
            return
        }
        if let old = replacing, old != job.id { dismissPending(old, keepVideos: true) }      // R287: "Edit and send again": the old saved request goes only now that the new one is safely saved
        handle(await runner.run(job.id), id: job.id)
    }

    /// How a run ended, for what only the app can do: the kind sheet of a refusal Create may still be waiting on, the credits, a session that ended.
    private func handle(_ result: QueueRunResult, id: String) {
        switch result {
        case .terminal(let job, let error):
            if case .insufficientCredits? = error { Task { await refreshWallet() } }
            if let e = error {
                var isKind = false, retryAfter: Int? = nil, isPaused = false
                switch e {
                case .blocked: isKind = true
                case .paused(_, let t): isKind = true; isPaused = true; retryAfter = t
                case .consentRequired: aiConsent.serverRefused()      // R269: the server wants the consent: the phone asks at the next Create (the line says so)
                case .template(let code, let m): heldTemplate[id] = (code, m)      // Templates (R387): the server refused the template of this request: Create is still on screen and says so
                case .priceChanged: heldPriceChanged[id] = 1      // 409 price_changed (R340): Create is still on screen: it reviews again silently and shows the new number in its confirmation
                case .firstVideoBudget: isKind = true; isPaused = true      // R196: today's first-video budget is spent: the calm "paused" sheet with the app's plain sentence
                default: break
                }
                if isKind {      // the safety check (or a pause) stopped it at the last step: nothing was charged; the kind sheet explains and offers Edit request
                    let problem = CreateProblem(message: e.message, retryAfter: retryAfter, paused: isPaused, prompt: job.brief)
                    if heldStarts.contains(id) { heldProblems[id] = problem } else { createProblem = problem }
                }
            }
        case .signedOut: Task { await signOut() }
        case .accepted, .retry, .gone: break
        }
    }

    /// What the queue says about a request becomes its card.
    private func onQueue(_ event: QueueEvent) {
        switch event {
        case .changed(let job):
            if job.status == .accepted { return }      // the accepted event carries the rest
            let card = job.toPending()
            if let i = pending.firstIndex(where: { $0.id == job.id }) { if pending[i].state != card.state || pending[i].editable != card.editable { pending[i].state = card.state; pending[i].editable = card.editable } }
            else { pending.insert(card, at: 0) }
        case .accepted(let job, let started):
            guard let videoID = job.videoID else { return }
            if let started { remember(started) } else if job.firstVideo { firstRun.addFirst(videoID); firstVideoIDs.insert(videoID) }
            if job.deckID != nil { deckVideos.insert(videoID) }
            attachments[videoID] = job.files.count + job.library.count + (job.deckID != nil ? 1 : 0)
            if let held = restoreData.removeValue(forKey: job.id) { restoreData[videoID] = held; restoreOrder.append(videoID); while restoreOrder.count > 20 { restoreData[restoreOrder.removeFirst()] = nil } }
            briefs[videoID] = job.shownTitle; minutes[videoID] = job.options.minutes
            if let i = pending.firstIndex(where: { $0.id == job.id }) { pending[i].state = .accepted(videoID: videoID); pending[i].editable = false }
            else { pending.insert(job.toPending(), at: 0) }
            Task { await refresh() }      // also re-reads the credits the video just used
        case .removed(let id):
            pending.removeAll { $0.id == id }
        }
    }

    /// Brings the saved requests back on screen (after a start, a kill, a restart, a sign-in) and sends the ones that were not finished.
    /// A request the server accepted long ago whose video never showed up in the list is forgotten after a week.
    func restoreQueue() async {
        guard let runner else { return }
        let week: TimeInterval = 7 * 24 * 3600
        for j in await runner.jobs() {
            if j.status == .accepted, Date().timeIntervalSince(j.createdAt) > week { await runner.forget(j.id); continue }
            guard !pending.contains(where: { $0.id == j.id }) else { continue }
            var card = j.toPending()
            if j.status == .sending, case .sending = card.state, !j.files.isEmpty { card.state = .uploading(done: j.filesDone, total: j.files.count) }
            pending.append(card)
            if j.status == .accepted, let v = j.videoID { briefs[v] = j.shownTitle; minutes[v] = j.options.minutes }
        }
        pending.sort { $0.createdAt > $1.createdAt }
        // R315: whole phone videos that survived a killed app and that no saved request is waiting for are the draft's again
        await createModel.whole?.restoreDraft(taken: await runner.waitingVideoIDs(except: createModel.replacesPending))
        if await runner.hasUnfinished() { await runner.resumeAll(ignoreWait: true) }
    }

    /// iOS woke the app for a finished background transfer or a background refresh: carry on with what is waiting, and ask for another look if anything still is.
    func queueBackgroundRun() async {
        await start()
        guard let runner else { return }
        await restoreQueue()
        if await runner.hasUnfinished() { AppQueueScheduler().schedule(after: 15 * 60) }
    }

    /// A connection came back: a paused request goes on at once instead of at its next planned time.
    private func watchConnection() {
        guard runner != nil, pathMonitor == nil else { return }
        let monitor = NWPathMonitor()
        monitor.pathUpdateHandler = { [weak self] path in
            guard path.status == .satisfied else { return }
            Task { @MainActor in await self?.runner?.resumeAll(ignoreWait: true) }
        }
        monitor.start(queue: DispatchQueue(label: "com.videomk.app.createqueue.path"))
        pathMonitor = monitor
    }

    /// The app is going away: ask the system for the time to finish what is being sent, and iOS for a later look at the rest.
    private func protectQueueInBackground() {
        guard let runner else { return }
        if queueBackground == .invalid {
            queueBackground = UIApplication.shared.beginBackgroundTask(withName: "videomk.createqueue") { [weak self] in Task { @MainActor in self?.endQueueBackground() } }
        }
        Task {
            await runner.resumeAll(ignoreWait: false)      // joins the runs in progress
            if await runner.hasUnfinished() { AppQueueScheduler().schedule(after: 60) }
            endQueueBackground()
        }
    }

    private func endQueueBackground() {
        guard queueBackground != .invalid else { return }
        UIApplication.shared.endBackgroundTask(queueBackground); queueBackground = .invalid
    }

    private func send(_ id: String) async {
        guard let p = pending.first(where: { $0.id == id }) else { return }
        do {
            var media: [String] = []
            if let photos = photoData[id] {
                guard let api else { throw APIError.server }
                media = try await PhotoUploader(api: api).upload(photos, already: uploadedMedia[id] ?? [:]) { [weak self] done, total in
                    Task { @MainActor in self?.setProgress(id, done: done, total: total) }
                }
                if let i = pending.firstIndex(where: { $0.id == id }) { pending[i].state = .sending }
            }
            #if DEBUG
            if self.media?.isFake == true, deckIDs[id] != nil { acceptFakeDeck(p); return }        // fake runs never reach the backend
            if self.media?.isFake == true { try await acceptFake(p); return }
            #endif
            let started = try await create(brief: deckIDs[id] != nil ? (deckPrompts[id] ?? "") : p.brief, requestID: p.id, options: p.options, media: media, mediaMeta: PhotoMetaReader.mediaMeta(ids: media, metas: photoMeta[id] ?? []), libraryMedia: libraryIDs[id] ?? [], libraryChoices: libraryChoices[id] ?? [:], intake: intakeBriefs[id], deck: deckIDs[id], sendMinutes: deckMinutes[id] ?? true, dictationIDs: dictationIDsByStart[id] ?? [], videoAssets: clipIDsByStart[id] ?? [])
            dictationIDsByStart[id] = nil; clipIDsByStart[id] = nil
            let videoID = started.videoID
            remember(started)
            if deckIDs[id] != nil { deckVideos.insert(videoID) }
            attachments[videoID] = media.count + (libraryIDs[id] ?? []).count + (deckIDs[id] != nil ? 1 : 0)
            if let held = restoreData.removeValue(forKey: id) { restoreData[videoID] = held; restoreOrder.append(videoID); while restoreOrder.count > 20 { restoreData[restoreOrder.removeFirst()] = nil } }
            deckIDs[id] = nil; deckMinutes[id] = nil; deckPrompts[id] = nil
            photoData[id] = nil; photoMeta[id] = nil; uploadedMedia[id] = nil; libraryIDs[id] = nil; libraryChoices[id] = nil
            briefs[videoID] = p.brief; minutes[videoID] = p.options.minutes
            if let i = pending.firstIndex(where: { $0.id == id }) { pending[i].state = .accepted(videoID: videoID) }
            await refresh()  // also re-reads the credits the video just used
        } catch let e as PhotoUploadFailure {
            uploadedMedia[id] = e.uploaded
            if let i = pending.firstIndex(where: { $0.id == id }) { pending[i].state = .failed(e.message) }
        } catch let e as APIError where { if case .blocked = e { return true }; if case .paused = e { return true }; if case .firstVideoBudget = e { return true }; return false }() {
            // the safety check (or a pause) stopped it at the last step: nothing was charged; the kind sheet explains and offers Edit request
            if let i = pending.firstIndex(where: { $0.id == id }) { pending[i].state = .failed(e.message) }
            var retry: Int? = nil; var isPaused = false
            if case .paused(_, let t) = e { retry = t; isPaused = true }
            if case .firstVideoBudget = e { isPaused = true }      // R196: today's first-video budget is spent: the calm "paused" sheet with the app's plain sentence
            let problem = CreateProblem(message: e.message, retryAfter: retry, paused: isPaused, prompt: p.brief)
            if heldStarts.contains(id) { heldProblems[id] = problem } else { createProblem = problem }      // Create is still open: it shows the kind sheet itself
        } catch let e as APIError {
            if case .insufficientCredits = e { await refreshWallet() }
            if let i = pending.firstIndex(where: { $0.id == id }) {
                // R192: a refusal of the request itself (a clip count, a validation) is read in plain words and edited, never sent again as it was; a lost connection or a hiccup offers Try again
                let plain = RejectText.plain(e.message)
                var tooMany = false
                if case .tooManyVideos = e { tooMany = true }
                pending[i].state = .failed(plain.editable ? (plain.text ?? e.message) : e.message)
                pending[i].editable = plain.editable || tooMany
            }
        } catch {
            if let i = pending.firstIndex(where: { $0.id == id }) { pending[i].state = .failed(APIError.server.message) }
        }
    }

    /// Polls while anything is running; ends when the view disappears (task cancelled) or everything has settled.
    func pollWhileRunning() async {
        while !Task.isCancelled, hasRunningVideos {
            try? await Task.sleep(for: .seconds(4))
            if Task.isCancelled { break }
            await refresh()
        }
    }

    // MARK: create / play

    func create(brief: String, requestID: String, options: CreateOptions, media: [String] = [], mediaMeta: [String: PhotoMeta] = [:], libraryMedia: [String] = [], libraryChoices: [String: LibraryChoice] = [:], intake: [String: String]? = nil, deck: String? = nil, sendMinutes: Bool = true, dictationIDs: [String] = [], videoAssets: [String] = []) async throws -> StartedVideo {
        guard let api else { throw APIError.server }
        do {
            return try await StartReplay.once { try await api.startVideo(prompt: brief, clientRequestID: requestID, options: options, media: media, mediaMeta: mediaMeta, libraryMedia: libraryMedia, libraryChoices: libraryChoices, brief: intake, deck: deck, sendMinutes: sendMinutes, dictationIDs: dictationIDs, videoAssets: videoAssets) }
        }
        catch let e as AuthError where e == .signedOut { await signOut(); throw APIError.unauthorized }
    }

    func editorSnapshot(_ id: String) async throws -> EditorSnapshot {
        guard let api else { throw APIError.server }
        do { return try await api.editorSnapshot(videoID: id) }
        catch let e as AuthError where e == .signedOut { await signOut(); throw APIError.unauthorized }
    }

    func applyEdits(_ id: String, baseRev: Int, ops: [EditOp], mode: RenderMode) async throws -> Int {
        guard let api else { throw APIError.server }
        do { return try await api.applyEdits(videoID: id, baseRev: baseRev, ops: ops, mode: mode) }
        catch let e as AuthError where e == .signedOut { await signOut(); throw APIError.unauthorized }
    }

    func playback(for id: String) async throws -> PlaybackInfo {
        #if DEBUG
        if media?.isFake == true, let file = ProcessInfo.processInfo.environment["VMK_DEBUG_PLAYBACK_FILE"] { return PlaybackInfo(url: URL(fileURLWithPath: file), description: "Chapters\n0:00 Intro\n\nPhoto credits: Example Photographer on Unsplash") }
        #endif
        #if DEBUG
        if media?.isFake == true { throw APIError.network }       // fake-library runs never reach the backend (its 401 would sign the demo session out)
        #endif
        guard let api else { throw APIError.server }
        return try await api.playback(videoID: id)
    }

    #if DEBUG
    /// The fake library of screenshot runs. `VMK_DEBUG_VIDEOS`: none (default: a library of photos, an older server), `mixed` (photos and 9 videos), `few`, `empty` (videos on, none yet),
    /// `paused`, `full`, `storage`, `off` (videos exist, adding is not offered).
    static func debugLibrary() -> FakeLibraryAPI {
        typealias V = VideoLibraryStatus
        switch ProcessInfo.processInfo.environment["VMK_DEBUG_VIDEOS"] ?? "" {
        case "": return FakeLibraryAPI.demo()
        case "empty": return FakeLibraryAPI.demo(videos: 0, status: V(enabled: true, limitItems: 10, usedItems: 0, canAdd: true))
        case "few": return FakeLibraryAPI.demo(videos: 3)
        case "paused": return FakeLibraryAPI.demo(videos: 9, status: V(enabled: true, paused: true, limitItems: 10, usedItems: 9, canAdd: false), fixedCanAdd: true)
        case "full": return FakeLibraryAPI.demo(videos: 10, status: V(enabled: true, limitItems: 10, usedItems: 10, canAdd: false), fixedCanAdd: true)
        case "storage": return FakeLibraryAPI.demo(videos: 4, status: V(enabled: true, limitItems: 10, usedItems: 4, limitBytes: 12_800_000, usedBytes: 12_800_000, canAdd: false), fixedCanAdd: true)
        case "off": return FakeLibraryAPI.demo(videos: 5, status: V(enabled: false, limitItems: 10, usedItems: 5, canAdd: false), fixedCanAdd: true)
        default: return FakeLibraryAPI.demo(videos: 9)
        }
    }

    /// The fake Create backend of screenshot runs: `VMK_DEBUG_DECK` (any value) switches the presentation feature on in its capabilities, and says how the fake server treats the deck.
    static func debugCreateAPI() -> FakeCreateAPI {
        let env = ProcessInfo.processInfo.environment
        var caps = env["VMK_DEBUG_CREATE"]?.hasPrefix("4k") == true ? FakeCreateAPI.fourKCapabilities : FakeCreateAPI.richCapabilities
        var script = FakeDeckScript()
        if let spec = env["VMK_DEBUG_DECK"] { caps = caps.withDeck(); script = FakeDeckScript.parse(spec) }
        // `VMK_DEBUG_CLIPCAPS=on|paused|daily|plan|off`: the fake server offers video clips (default on when VMK_DEBUG_CLIPS is set).
        if let spec = env["VMK_DEBUG_CLIPCAPS"] ?? (env["VMK_DEBUG_CLIPS"] != nil ? "on" : nil) {
            let url = URL(string: "https://fake.invalid")
            switch spec {
            case "paused": caps = caps.withVideoUpload(VideoUploadCapabilities(available: false, paused: true, apiURL: url))
            case "daily": caps = caps.withVideoUpload(VideoUploadCapabilities(clipsLeftToday: 0, apiURL: url))
            case "plan": caps = caps.withVideoUpload(VideoUploadCapabilities(available: false, clipsPerDay: 0, clipsLeftToday: 0, apiURL: url, requiresPlan: "pro"))
            case "off": break
            case "many": caps = caps.withVideoUpload(VideoUploadCapabilities(clipsPerDay: 0, clipsLeftToday: 1000, maxBytes: 150 * 1024 * 1024, apiURL: url))      // R289: no daily number, 150 MB a clip
            default: caps = caps.withVideoUpload(VideoUploadCapabilities(apiURL: url))
            }
        }
        // R289: `VMK_DEBUG_AUTO=1` offers the Auto length in the fake capabilities (the fake quote then answers an `auto`)
        if env["VMK_DEBUG_AUTO"] != nil { caps.lengths = CreateCapabilities.Lengths(minMinutes: caps.lengths.minMinutes, maxMinutes: caps.lengths.maxMinutes, presets: caps.lengths.presets, auto: true) }
        // `VMK_DEBUG_RECOVERY=1`: the fake server offers "Continue from where it stopped" (also on for `VMK_DEBUG_FAKE_VIDEOS=failed`); `off` forces the older server
        if env["VMK_DEBUG_RECOVERY"] == "1" || (env["VMK_DEBUG_FAKE_VIDEOS"] == "failed" && env["VMK_DEBUG_RECOVERY"] != "off") { caps = caps.withVideoRecovery() }
        // `VMK_DEBUG_LOOKS=1|locked|lockedplain|soon|noboard|short` (comma list): the fake server lists the look picker. `VMK_DEBUG_LOOKS_FILE=/path/looks.json` is a saved
        // capabilities answer with the real pictures (VideoMKUITests/Fixtures); without it tiles and faces draw their placeholders.
        if let spec = env["VMK_DEBUG_LOOKS"] { caps = caps.withLooks((env["VMK_DEBUG_LOOKS_FILE"].flatMap(LookCapabilities.from(file:)) ?? .fake).variant(spec)) }
        // R252: `VMK_DEBUG_QUOTE=ok|eta|fit|plan|credits|fail|slow` switches the server quote on in the fake capabilities and scripts its answers; `VMK_DEBUG_LOOKS_MEDIA=1` is `looks_with_media: true`
        if env["VMK_DEBUG_QUOTE"] != nil { caps = caps.withQuote() }
        if env["VMK_DEBUG_LOOKS_MEDIA"] == "1" { caps = caps.withLooksWithMedia() }
        #if DEBUG
        // Templates (R387): `VMK_DEBUG_TEMPLATES_FILE=/path/templates_en.json` is a saved `capabilities.templates` answer (VideoMKUITests/Fixtures, made from the real catalog); it also lists Polish my voice (with Trim pauses
        // and fillers) and Soften skin, as the QA server does. Without it the fake server has none of these and nothing about templates is drawn.
        if let path = env["VMK_DEBUG_TEMPLATES_FILE"], let data = FileManager.default.contents(atPath: path), let json = try? JSONDecoder().decode(AnyJSON.self, from: data) {
            caps.templates = TemplateParse.fromJSON(json)
            caps.v2.polish = PolishCaps(available: true, tightenAvailable: true)
            caps.v2.soften = SoftenCaps(available: true)
        }
        #endif
        // `VMK_DEBUG_CAPS=fail`: the capabilities request fails (offline, a 5xx): the state in which the Create pills fall back to 16:9 only (R207).
        if env["VMK_DEBUG_CAPS"] == "fail" { return FakeCreateAPI(capabilities: .failure(APIError.network), deck: script) }
        return FakeCreateAPI(capabilities: .success(caps), deck: script)
    }

    /// A fake video made from a presentation: first reading the slides, then writing the narration (what the server reports while it plans).
    private func acceptFakeDeck(_ p: PendingVideo) {
        let videoID = "fakedeckvideo-\(p.id.prefix(6))"
        deckVideos.insert(videoID); briefs[videoID] = p.brief; minutes[videoID] = p.options.minutes
        videos.insert(VideoItem(id: videoID, status: .running(.writing), title: p.brief, createdAt: .now, deckStage: .reading), at: 0)
        stageSince[videoID] = (.writing, .now)
        if let i = pending.firstIndex(where: { $0.id == p.id }) { pending[i].state = .accepted(videoID: videoID) }
        deckIDs[p.id] = nil; deckMinutes[p.id] = nil; deckPrompts[p.id] = nil
        Task { @MainActor in
            try? await Task.sleep(for: .seconds(6))
            if let i = videos.firstIndex(where: { $0.id == videoID }) { videos[i] = VideoItem(id: videoID, status: .running(.writing), title: p.brief, createdAt: videos[i].createdAt, deckStage: .writing) }
        }
    }

    /// Fake-library runs: what the server would do with a new video. `VMK_DEBUG_FAKE_START=fail|blocked|paused|slow` (default: accepted after a moment);
    /// the fake video then finishes its scenes one by one (`VMK_DEBUG_MAKING` picks what the fake server reports) and becomes ready.
    private func acceptFake(_ p: PendingVideo) async throws {
        let script = ProcessInfo.processInfo.environment["VMK_DEBUG_FAKE_START"] ?? ""
        try? await Task.sleep(for: script == "slow" ? .seconds(12) : .milliseconds(1200))
        switch script {
        case "fail": throw APIError.network
        case "blocked": throw APIError.blocked("We can’t make this one. Try describing something different.")
        case "paused": throw APIError.paused("Creating videos is paused for this account for now.", retryAfter: 3600)
        default: break
        }
        let videoID = "fakevideo-\(p.id.prefix(6))"
        briefs[videoID] = p.brief; minutes[videoID] = p.options.minutes
        remember(FakeLook.started(videoID: videoID, options: p.options, photos: p.photoCount > 0 || libraryIDs[p.id] != nil, caps: createModel.caps.looks, spanish: Localization.shared.language == .es))
        videos.insert(VideoItem(id: videoID, status: .running(.starting), title: p.brief, createdAt: .now, aspect: p.options.aspect, resolution: p.options.resolution), at: 0)
        stageSince[videoID] = (.starting, .now)
        if let i = pending.firstIndex(where: { $0.id == p.id }) { pending[i].state = .accepted(videoID: videoID) }
        photoData[p.id] = nil; photoMeta[p.id] = nil; libraryIDs[p.id] = nil
        Task { @MainActor in await runFakeMaking(videoID, title: p.brief, aspect: p.options.aspect, resolution: p.options.resolution) }
    }

    /// The fake server's "making": scenes finish one by one, then the video is ready (so the film strip, the live lines and the reveal can be seen and tested).
    private func runFakeMaking(_ id: String, title: String, aspect: String, resolution: String) async {
        let mode = ProcessInfo.processInfo.environment["VMK_DEBUG_MAKING"] ?? "thumbs"
        let total = 6
        func set(_ status: VideoStatus, _ making: MakingInfo?, done: Bool = false) {
            guard let i = videos.firstIndex(where: { $0.id == id }) else { return }
            videos[i] = VideoItem(id: id, status: status, title: title, durationSeconds: done ? 62 : nil, createdAt: videos[i].createdAt, previewGifURL: done ? URL(string: "fake://\(aspect == "9:16" ? "portrait" : "landscape")/clip_01") : nil, aspect: aspect, resolution: resolution, making: making, look: done ? startedLooks[id] : nil)
        }
        try? await Task.sleep(for: .seconds(2))
        stageSince[id] = (.voiceAndVisuals, .now)
        for done in 0...total {
            set(.running(done == total ? .rendering : .voiceAndVisuals), mode == "none" ? nil : Self.fakeMaking(done: done, total: total, thumbs: mode == "thumbs"))
            try? await Task.sleep(for: .milliseconds(2200))
        }
        set(.complete, nil, done: true)
        stageSince[id] = nil; completions += 1; reveal(id, title: title)
    }

    static func fakeMaking(done: Int, total: Int, thumbs: Bool) -> MakingInfo {
        let lines = ["Finding the right footage", "Adding footage of sunlit canopies", "Recording the narration", "Choosing the music", "Timing the captions", "Adding the last scene"]
        let narration = ["Sunlight pours through the canopy, and the forest breathes.", "Every leaf is a small green lung.", "Roots trade water for sugar, underground.", "At night the whole forest exhales.", "One tree can cool a street.", "That is why forests matter."]
        let clips = ["clip_01", "clip_03", "clip_08", "clip_10", "clip_05", "clip_07", "s_forest", "p08", "p09"]
        let scenes = (1...total).map { i in MakingInfo.Scene(index: i, thumbURL: thumbs && i <= done + 1 ? URL(string: "fake://landscape/\(clips[(i - 1) % clips.count])") : nil, done: i <= done) }
        return MakingInfo(sceneTotal: total, sceneDone: done, liveLine: done >= total ? "Putting it all together" : lines[done % lines.count], narrationLine: done >= total ? nil : narration[done % narration.count], scenes: scenes)
    }

    /// Screenshots with `VMK_DEBUG_FAKE_LIBRARY=1`: a wallet (`VMK_DEBUG_BALANCE`), a few videos (`VMK_DEBUG_FAKE_VIDEOS=1`) and an upload moment.
    private func seedDebugScreens() {
        guard media?.isFake == true else { return }
        let env = ProcessInfo.processInfo.environment
        if let b = env["VMK_DEBUG_BALANCE"].flatMap(Int.init) {
            // `VMK_DEBUG_WALLET=buckets` lists where the credits came from; `nodate` is a server that sends no date for the next free credit
            let tomorrow = Calendar.current.startOfDay(for: .now.addingTimeInterval(86400))
            let buckets = env["VMK_DEBUG_WALLET"] == "buckets" ? [WalletBucket(kind: "daily", remaining: 1, expiresAt: tomorrow), WalletBucket(kind: "signup", remaining: max(0, b - 1), expiresAt: .now.addingTimeInterval(20 * 86400))] : []
            wallet = env["VMK_DEBUG_WALLET"] == "dailyoff" ? WalletInfo(balance: b, nextFreeCredits: 0, dailyCredits: 0) : WalletInfo(balance: b, buckets: buckets, nextFreeAt: env["VMK_DEBUG_WALLET"] == "nodate" ? nil : tomorrow, nextFreeCredits: env["VMK_DEBUG_WALLET"] == "nodate" ? nil : 1)
        }
        if env["VMK_DEBUG_FAKE_VIDEOS"] == "many" {
            // 40 videos, every fifth one vertical, one still being made: a long list to flick through
            videos = (0..<40).map { n in
                let vertical = n % 5 == 2
                return VideoItem(id: "v\(n)", status: n == 0 ? .running(.voiceAndVisuals) : n == 7 ? .failed : .complete, title: "Video number \(n)", durationSeconds: 60 + Double(n), createdAt: .now.addingTimeInterval(-Double(n) * 3600),
                                 previewGifURL: URL(string: "fake://\(vertical ? "portrait" : "landscape")/v\(n)"), aspect: vertical ? "9:16" : "16:9", resolution: "1080p")
            }
            briefs["v0"] = "Making a long list"; minutes["v0"] = 3
            stageSince["v0"] = (.voiceAndVisuals, Date().addingTimeInterval(-40))
        }
        if env["VMK_DEBUG_FAKE_VIDEOS"] == "deck" {
            // two videos made from presentations: reading the slides, then writing the narration
            videos = [VideoItem(id: "d1", status: .running(.writing), title: "Presentation: Quarterly review", createdAt: .now, deckStage: .reading),
                      VideoItem(id: "d2", status: .running(.writing), title: "Presentation: Onboarding for new teachers", createdAt: .now.addingTimeInterval(-60), deckStage: .writing)]
            for id in ["d1", "d2"] { briefs[id] = videos.first { $0.id == id }?.title; minutes[id] = 4; deckVideos.insert(id); stageSince[id] = (.writing, Date().addingTimeInterval(-20)) }
        }
        if env["VMK_DEBUG_FAKE_VIDEOS"] == "bar" {
            // the videos of the design-bar mockups: one being made (what the fake server reports about it: `VMK_DEBUG_MAKING=thumbs|tiles|none`), a large first poster, then a
            // landscape and a vertical one side by side, one that did not finish
            let mode = env["VMK_DEBUG_MAKING"] ?? "thumbs"
            let making = mode == "none" ? nil : Self.fakeMaking(done: 4, total: 9, thumbs: mode == "thumbs")
            func pic(_ kind: String, _ name: String) -> URL? { URL(string: "fake://\(kind)/\(name)") }
            videos = [
                VideoItem(id: "v1", status: .running(.voiceAndVisuals), title: "How honey is made", createdAt: .now, making: making),
                VideoItem(id: "v3", status: .complete, title: "How a forest breathes", durationSeconds: 91, createdAt: .now.addingTimeInterval(-1800), previewGifURL: pic("landscape", "clip_01"), editable: true, aspect: "16:9", resolution: "1080p",
                          look: env["VMK_DEBUG_LOOKS"] == nil ? nil : AppliedLook(chosen: "auto", applied: "whiteboard", why: Localization.shared.language == .es ? "Un proceso paso a paso se entiende mejor dibujado." : "A step-by-step process is clearest drawn.", byAuto: true)),
                VideoItem(id: "v4", status: .complete, title: "How bees make honey", durationSeconds: 124, createdAt: .now.addingTimeInterval(-7200), previewGifURL: pic("landscape", "s_bees"), aspect: "16:9", resolution: "1080p"),
                VideoItem(id: "v5", status: .complete, title: "3 focus tips", durationSeconds: 30, createdAt: .now.addingTimeInterval(-86400), previewGifURL: pic("portrait", "s_focus"), aspect: "9:16", resolution: "1080p"),
                VideoItem(id: "v2", status: .failed, title: "Thailand highlights", createdAt: .now.addingTimeInterval(-90000)),
                VideoItem(id: "v6", status: .complete, title: "Why octopuses are so clever", durationSeconds: 75, createdAt: .now.addingTimeInterval(-172800), previewGifURL: pic("landscape", "s_pulpo"), aspect: "16:9", resolution: "1080p"),
                VideoItem(id: "v7", status: .complete, title: "The jobs of tomorrow", durationSeconds: 58, createdAt: .now.addingTimeInterval(-272800), previewGifURL: pic("landscape", "s_jobs"), aspect: "16:9", resolution: "1080p"),
            ]
            briefs["v1"] = "How honey is made"; minutes["v1"] = 2
            if env["VMK_DEBUG_LOOK_NOTE"] == "1" { lookNotes["v1"] = Localization.shared.language == .es ? "Presenta un solo personaje. Una conversación necesita 20 s o más." : "One character presents. A conversation needs 20 s or more." }
            stageSince["v1"] = (.voiceAndVisuals, Date().addingTimeInterval(-40))
        }
        if env["VMK_DEBUG_FAKE_VIDEOS"] == "failed" {
            // the failed and in-progress cards of docs/VIDEO_RECOVERY_2026-11-29.md: what each one is, what stopped, and what the main button does
            videos = [
                VideoItem(id: "f1", status: .running(.voiceAndVisuals), title: nil, createdAt: .now.addingTimeInterval(-300), titleOrPreview: "A calm tour of the old town in Lisbon, with fado at sunset and the tram", requestedMinutes: 2, requestedAspect: "16:9"),
                VideoItem(id: "f2", status: .failed, title: nil, createdAt: .now.addingTimeInterval(-3 * 3600), canRetry: true, titleOrPreview: "Why octopuses are so clever", charged: false, requestedMinutes: 3, requestedAspect: "16:9", resumable: true, failedStage: .finishing, resumesLeft: 3),
                VideoItem(id: "f3", status: .failed, title: nil, createdAt: .now.addingTimeInterval(-26 * 3600), canRetry: true, titleOrPreview: "Three focus tips for students before exams", charged: false, requestedMinutes: 1, requestedAspect: "9:16", resumable: false, failedStage: .planning, resumesLeft: 3),
                VideoItem(id: "f4", status: .failed, title: "How honey is made", createdAt: .now.addingTimeInterval(-50 * 3600), canRetry: true, titleOrPreview: "How honey is made", charged: true, requestedMinutes: 2, requestedAspect: "1:1", resumable: true, failedStage: .producing, resumesLeft: 1),
                VideoItem(id: "f5", status: .failed, title: nil, createdAt: .now.addingTimeInterval(-80 * 3600), canRetry: true, titleOrPreview: "Make a video about my grandmother’s recipes", resumable: false),
            ]
            if let only = env["VMK_DEBUG_FAILED_SHOW"] { let ids = only.split(separator: ",").map(String.init); videos = videos.filter { ids.contains($0.id) } }     // screenshots: only these cards
            briefs["f1"] = "A calm tour of the old town in Lisbon, with fado at sunset and the tram"; minutes["f1"] = 2
            stageSince["f1"] = (.voiceAndVisuals, Date().addingTimeInterval(-40))
        }
        if env["VMK_DEBUG_FAKE_VIDEOS"] == "1" {
            videos = [
                VideoItem(id: "v1", status: .running(.voiceAndVisuals), title: "Golden retriever's first summer", createdAt: .now),
                VideoItem(id: "v2", status: .failed, title: "Thailand highlights", createdAt: .now.addingTimeInterval(-3600)),
                VideoItem(id: "v3", status: .complete, title: "Sunset over Lisbon", durationSeconds: 80, createdAt: .now.addingTimeInterval(-86400)),
            ]
            briefs["v1"] = "Golden retriever's first summer"; minutes["v1"] = 3
            stageSince["v1"] = (.voiceAndVisuals, Date().addingTimeInterval(-40))
        }
        UserDefaults.standard.set(true, forKey: "mediaPrivacyNoteSeen")
        if let scene = env["VMK_DEBUG_UPLOAD_SCENE"] { media?.loadDebugScene(scene) }
        if let scene = env["VMK_DEBUG_VIDEO_SCENE"] { media?.loadDebugVideoScene(scene) }
        if let scene = env["VMK_DEBUG_ORGANIZE"] { media?.loadDebugOrganize(scene) }
    }

    /// Fake deletion backend. `VMK_DEBUG_FAKE_DELETE` is a comma list: `notlinked|available|off|unknown` (the answer's `apple`), `stale` (sign-in older than 10 minutes),
    /// `offline` (first request lost, retry works), `forbidden`, `server`, `stuck` (server always says sign-in too old), `cancel` (re-auth cancelled), `slow` (3 s pauses).
    /// Fake-library runs always get the fake: a test on the shared QA accounts must never reach the real endpoint.
    /// `VMK_DEBUG_DELETE_DONE=notlinked|available|off|unknown|assumed` opens the confirmation screen directly; `VMK_DEBUG_REVOKE=ok|cancelled|mismatch|failed` is the Apple step's result.
    private func configureDebugDeletion() {
        let env = ProcessInfo.processInfo.environment
        let spec = env["VMK_DEBUG_FAKE_DELETE"] ?? (media?.isFake == true ? "notlinked" : nil)
        if let spec {
            let f = Set(spec.split(separator: ",").map { $0.trimmingCharacters(in: .whitespaces) })
            let apple: AppleLink = f.contains("available") ? .revokeAvailable : f.contains("off") ? .revokeOff : f.contains("unknown") ? .unknown : .notLinked
            let delay: Duration? = f.contains("slow") ? .seconds(3) : nil
            let script: [Result<AppleLink, AccountError>] =
                f.contains("offline") ? [.failure(.uncertain), .success(apple)] : f.contains("forbidden") ? [.failure(.forbidden)] :
                f.contains("server") ? [.failure(.server)] : f.contains("stuck") ? [.failure(.reauthRequired)] : [.success(apple)]
            let fakeAuth = FakeDeletionAuth(sub: userID ?? "demo-user", authAge: f.contains("stale") || f.contains("cancel") ? 3600 : 30,
                                            reauthError: f.contains("cancel") ? AuthError.cancelled : nil, delay: delay)
            account = FakeAccountAPI(script, delay: delay); deletionAuth = fakeAuth
            fakeRevokeStatus = AppleRevoke.Status(rawValue: env["VMK_DEBUG_REVOKE"] ?? "ok") ?? .ok
        }
        if let d = env["VMK_DEBUG_DELETE_DONE"] {
            let apple: AppleLink = d == "available" ? .revokeAvailable : d == "off" ? .revokeOff : d == "unknown" || d == "assumed" ? .unknown : .notLinked
            deletionNotice = DeletionNotice(apple: apple, assumed: d == "assumed", revokeToken: d == "available" ? "fake" : nil)
            fakeRevokeStatus = AppleRevoke.Status(rawValue: env["VMK_DEBUG_REVOKE"] ?? "ok") ?? .ok
        }
    }

    /// QA/automation only (compiled out of Release): `SIMCTL_CHILD_VMK_DEBUG_ID_TOKEN` / `_REFRESH_TOKEN` start a signed-in session; `VMK_DEBUG_RESET=1` signs out first.
    private func seedDebugSession(_ auth: AuthService) async {
        let env = ProcessInfo.processInfo.environment
        if env["VMK_DEBUG_RESET"] == "1" { await auth.signOut(); try? FileManager.default.removeItem(at: DraftFiles.directory) }      // a signed-out start also forgets the draft photos of an earlier run
        guard let id = env["VMK_DEBUG_ID_TOKEN"], !id.isEmpty else { return }
        let exp = (JWT.claims(id)?["exp"] as? Double).map(Date.init(timeIntervalSince1970:)) ?? Date().addingTimeInterval(3000)
        await auth.seed(Tokens(idToken: id, accessToken: "", refreshToken: env["VMK_DEBUG_REFRESH_TOKEN"], expiresAt: exp))
    }
    #endif
}

#if DEBUG
/// Screenshots and UI tests: sending always works, after a short wait.
/// Fake-library runs: the consent server in memory (no network). `VMK_DEBUG_CONSENT=agreed` starts as agreed.
actor FakeAIConsentState { var consented: Bool; var at: String?; init(_ c: Bool) { consented = c; at = c ? "2026-11-30T10:00:00Z" : nil }
    func set(_ c: Bool) -> AIConsentStatus { consented = c; at = c ? "2026-11-30T10:00:00Z" : nil; return AIConsentStatus(required: false, version: 1, consented: c, consentedAt: at, providers: [], privacyURL: nil) }
    func status() -> AIConsentStatus { AIConsentStatus(required: false, version: 1, consented: consented, consentedAt: at, providers: [], privacyURL: nil) } }
struct FakeAIConsentAPI: AIConsentAPI {
    let state: FakeAIConsentState
    init(consented: Bool) { state = FakeAIConsentState(consented) }
    func consentStatus() async throws -> AIConsentStatus { await state.status() }
    func giveConsent(version: Int, appVersion: String) async throws -> AIConsentStatus { try? await Task.sleep(for: .milliseconds(300)); return await state.set(true) }
    func withdrawConsent() async throws -> AIConsentStatus { await state.set(false) }
}

struct FakeFeedbackAPI: FeedbackAPI {
    func sendFeedback(_ request: FeedbackRequest) async throws { try? await Task.sleep(for: .milliseconds(500)) }
}

/// R349: a share link that lives in memory (screenshots and UI tests never reach the real service). Invented address.
actor FakeShareLinkAPI: ShareLinkAPI {
    private var live: ShareLinkInfo?
    func state(videoID: String) async throws -> ShareLinkInfo? { live }
    func create(videoID: String, replace: Bool) async throws -> ShareLinkInfo { try? await Task.sleep(for: .milliseconds(300)); let i = ShareLinkInfo(url: URL(string: "https://share.videomk.example/AbCdEfGhIjKlMnOpQrSt_-")!); live = i; return i }
    func revoke(videoID: String) async throws { try? await Task.sleep(for: .milliseconds(300)); live = nil }
}
#endif
