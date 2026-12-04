import PhotosUI
import SwiftUI
import UniformTypeIdentifiers
import VideoMKCore

/// Create is one sentence (docs/DESIGN_BAR_2026.md, signatures 1 and 2): a caret and "A video about…", examples that type themselves in (until the first
/// video), then ONE dock: a row of pills (platform, length, look, and Characters only for a look with a cast: never a fifth control, the rest is in
/// Options) and ONE tool row: photos, mic, Options on the left, the compact Create pill with its price at the trailing end. After the tap the form
/// dims and locks, the pill springs into the live capsule ("Checking your request", then "Starting your video") and Cancel is the only control.
/// (docs/design_bar/CREATE_SCREEN_REDESIGN_BRIEF.md)
struct CreateView: View {
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.dynamicTypeSize) private var typeSize
    @Environment(\.colorScheme) private var scheme
    @Bindable var create: CreateModel
    @State private var dictation = BetterDictation()
    @State private var showingLibrary = false          // "Media": the person's own library, as a picker
    @State private var showingPhonePicker = false      // "From your phone": the system picker, directly
    @State private var board = AttachBoard()
    @State private var showingGrid = false
    @State private var gridAnchor: String?
    @State private var proxyTap: (() -> Void)?
    // R290: the description follows live dictation (rules in VideoMKCore `DictationFollow`)
    @State private var follow = DictationFollow()
    @State private var endY = 0.0                 // where the end of the text sits on screen (global y)
    @State private var barTopY = Double.infinity  // the top of the bottom dock (keyboard and dictation panel are under it)
    @State private var fingerOnPage = false       // the person is (or a moment ago was) moving the page by hand
    @State private var fingerTask: Task<Void, Never>?
    @State private var waitingForClips = false         // Create was tapped while videos were still being prepared: it goes by itself when they are ready
    @State private var phoneItems: [PhotosPickerItem] = []
    @State private var importerAny = false             // R371: the Files picker of the attach menu (pictures, videos, presentations) rather than the deck-only one ("Choose a different file")
    @State private var mixedPick: MixedPick?           // R371: a presentation was picked together with photos or videos: which should we use?
    @State private var pendingSource: PhotoSource?     // what to open once a presentation was replaced (after asking)
    @State private var keyboardUp = false
    @State private var keyboardTopY: Double?      // R327: where the keyboard starts (screen points); nil while it is down
    @State private var topBarBottom = 0.0
    @ScaledMetric(relativeTo: .title) private var promptLine = 34.0      // one line of the sentence (the prompt role is the title size)
    @State private var explaining = false              // a tap on the inactive Create: the line says what is missing, for a few seconds
    enum PhotoSource { case phone, library }
    struct MixedPick: Equatable { let deck: URL; let media: [URL] }
    @State private var flash = false
    @State private var shake: CGFloat = 0
    @State private var showingImporter = false
    @State private var confirmDeckReplace = false      // a presentation was chosen while photos are attached
    @State private var confirmPhotosReplace = false    // photos were chosen while a presentation is attached
    @State private var pendingDeckPick = false
    @State private var typing: Task<Void, Never>?      // an example typing itself into the prompt
    @State private var typingTarget: String?
    @State private var coachSeen = CreateV2Flag.coachSeen()      // R363: the one-time line under the chip
    @State private var dupVisible = false                       // R363: "N duplicates skipped" for a few seconds
    @State private var dupTask: Task<Void, Never>?
    @State private var lastCapsAnnouncement: String?   // R218: the options sentence already spoken aloud (a failure is announced once, not on every quiet try)
    @FocusState private var focused: Bool
    @Namespace private var morph

    private var balance: Int? { model.wallet.flatMap { $0.unlimited ? nil : $0.balance } }
    /// Library photos and videos are items like any other: ONE total with the phone's photos and videos.
    private var libraryCount: Int { model.composerLibrary.filter { !$0.isVideo }.count }
    private var libraryVideoCount: Int { model.composerLibrary.filter(\.isVideo).count }
    private var totalPhotos: Int { create.totalPhotos(library: libraryCount) }
    /// R194: something of the person's own is attached (photos, clips, library photos or videos): "Only use my media" is on the Options sheet.
    private var ownMediaAttached: Bool { totalPhotos > 0 || libraryVideoCount > 0 || !create.clips.isEmpty || wholeCount > 0 }
    /// R315: phone videos that go up whole (and the picks still being handed over): they share the one total with everything else.
    private var wholeCount: Int { create.whole?.counted ?? 0 }
    private var capsule: CreateCapsule { create.capsule }
    private var locked: Bool { capsule.isLocked }
    private var status: ComposerStatus { create.status(balance: balance, dictating: dictation.isListening, hasMedia: mediaAttached || create.docActive, price: price.credits) }      // R408: an attached text is enough, like media
    /// Photos or videos are attached (from the phone or from VideoMK): the words become optional.
    private var mediaAttached: Bool { totalPhotos > 0 || create.photos.loading > 0 || attachedTotal > 0 }
    private var attachItems: [AttachedItem] { board.items(create: create, library: model.composerLibrary) }
    /// R252: ONE price, from the server's quote when it has one (the phone's own number otherwise or while it is on its way).
    private var price: QuoteRules.Price { create.price(local: create.effectiveOptions.credits) }
    private var capNumber: Int { PhotoLimits.maxPhotos }
    private var unaffordable: Bool { status.kind == .notAffordable || status.kind == .noCredits }
    private var form: CreateForm { create.form }
    /// Chips are the first-run accelerator: only an empty prompt, and only until the account has made its first video.
    private var showsExamples: Bool { !create.firstRun && !locked && !model.hasFinishedVideo && form.text.isEmpty && typingTarget == nil && !mediaAttached && !form.hasDeck && !create.deck.isActive }
    /// R252: with photos or videos attached and the field empty: up to three prompts that type themselves in (never send).
    private var showsMediaExamples: Bool { !form.hasDeck && !create.deck.isActive && CreateAttach.showMediaExamples(mediaAttached: mediaAttached, textEmpty: form.text.isEmpty, typing: typingTarget != nil, listening: dictation.isListening, locked: locked) }

    /// R196: a person's first video: five starter ideas (a tap fills the field, one more tap creates) in place of the example chips.
    private var showsStarters: Bool {
        FirstRun.showStarters(active: create.firstRun, textEmpty: form.text.isEmpty, typing: typingTarget != nil, attached: mediaAttached || form.hasDeck || create.deck.isActive,
                              listening: dictation.isListening, locked: locked)
    }

    /// R363: the redesign is on (the flag, read when Create opened).
    private var v2: Bool { create.v2On }
    /// R357: repeats skipped so far (clips and whole videos check each other's content identity).
    private var duplicatesTotal: Int { create.clips.duplicatesSkipped + (create.whole?.duplicatesSkipped ?? 0) }

    var body: some View {
        NavigationStack {
            ScrollViewReader { proxy in
                ScrollView {
                    VStack(alignment: .leading, spacing: Theme.Space.l) {
                        #if DEBUG
                        debugTapper(proxy)
                        #endif
                        Group {         // locked and dimmed while the request is checked and started: nothing can change under the call
                            promptField.id("prompt")
                            if !v2 && showsExamples { examples.transition(.opacity) }      // R363: with the redesign the suggestions are ONE row in the dock, between the tray and the chip
                            if !v2 && showsMediaExamples { mediaExamples.transition(.opacity) }
                            if showsStarters { starters.transition(.opacity) }
                            if form.hasDeck { Text(tr("deck.prompt_hint")).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true).accessibilityIdentifier("deckPromptHint") }
                            attachNotices
                            libraryHint
                            deckSection
                            docSection
                            if locked { chosen.transition(.opacity) }
                            notice
                        }
                        .disabled(locked).opacity(locked ? 0.5 : 1).saturation(locked ? 0.8 : 1)
                    }
                    .padding(.horizontal, Theme.gutter).padding(.top, Theme.Space.l).padding(.bottom, Theme.Space.xxl)
                    .animation(reduceMotion ? Theme.Motion.fade : Theme.Motion.spring, value: locked)
                    .animation(reduceMotion ? nil : Theme.Motion.select, value: showsExamples || showsStarters)
                }
                .scrollDismissesKeyboard(.interactively)
                .simultaneousGesture(DragGesture(minimumDistance: 6).onChanged { _ in fingerTask?.cancel(); fingerOnPage = true }.onEnded { _ in
                    fingerTask = Task { try? await Task.sleep(for: .milliseconds(900)); if !Task.isCancelled { fingerOnPage = false } }      // the page may still be gliding
                })
                .onChange(of: create.form.text) { old, new in
                    create.textChanged(old: old, new: new)      // R407: a long paste becomes an attached text
                    guard follow.shouldScroll(textChanged: old != new, active: followActive) else { return }
                    Task { try? await Task.sleep(for: .milliseconds(30)); proxy.scrollTo("promptEnd", anchor: .bottom) }      // after the field has grown
                }
                .onChange(of: dictation.isListening) { _, on in
                    guard on else { return }
                    follow.dictationStarted()
                    Task { try? await Task.sleep(for: .milliseconds(60)); proxy.scrollTo("promptEnd", anchor: .bottom) }
                }
                .onChange(of: barTopY) { _, y in follow.endMoved(distance: endY - y, byUser: fingerOnPage) }
                .onChange(of: keyboardTopY) { _, y in      // R327: the keyboard came up: the whole sentence field is brought into the room above the bar
                    guard y != nil else { return }
                    Task { try? await Task.sleep(for: .milliseconds(350)); withAnimation(reduceMotion ? nil : Theme.Motion.select) { proxy.scrollTo("prompt", anchor: .top) } }
                }
                #if DEBUG
                .task {      // screenshots: `VMK_DEBUG_AUTOCREATE=hold` taps Create once the screen is ready; the card's countdown is frozen (nothing starts, nothing is charged). `go` lets it run.
                    guard ProcessInfo.processInfo.environment["VMK_DEBUG_AUTOCREATE"] != nil else { return }
                    try? await Task.sleep(for: .seconds(4)); tapCreate(status, proxy)
                }
                #endif
                .onChange(of: create.link) { _, state in
                    switch state { case .ready, .failed: withAnimation(reduceMotion ? nil : Theme.Motion.spring) { proxy.scrollTo("doc", anchor: .bottom) }; default: break }
                }
                .onChange(of: create.docs.state) { _, state in
                    switch state { case .ready, .failed: withAnimation(reduceMotion ? nil : Theme.Motion.spring) { proxy.scrollTo("doc", anchor: .bottom) }; default: break }
                }
                .onChange(of: create.deck.state) { _, state in
                    // a result (ready or a problem) is brought fully into view: on a small phone its buttons start under the bottom bar
                    switch state { case .ready, .failed: withAnimation(reduceMotion ? nil : Theme.Motion.spring) { proxy.scrollTo("deck", anchor: .bottom) }; default: break }
                }
                .safeAreaInset(edge: .top, spacing: 0) {
                    TopBar(leading: { IconButton(symbol: "xmark", label: capsule.canCancel ? tr("common.cancel") : tr("common.close"), identifier: "createCancel") { cancel() }.disabled(capsule.phase == .starting).opacity(locked ? 0.5 : 1) })
                        .onGeometryChange(for: Double.self) { Double($0.frame(in: .global).maxY) } action: { topBarBottom = $0 }
                        // the bar is the page colour up to the status bar, with a short fade under it: the sentence never scrolls under the X or the clock
                        .background(alignment: .top) {
                            VStack(spacing: 0) {
                                Theme.background.ignoresSafeArea(edges: .top)
                                LinearGradient(colors: [Theme.background, Theme.background.opacity(0)], startPoint: .top, endPoint: .bottom).frame(height: Theme.Space.l).offset(y: Theme.Space.l)
                            }
                            .opacity(locked ? 0 : 1).allowsHitTesting(false)
                        }
                }
                .safeAreaInset(edge: .bottom, spacing: 0) { bottomBar(proxy).onGeometryChange(for: Double.self) { Double($0.frame(in: .global).minY) } action: { barTopY = $0 } }
                .background { ZStack(alignment: .bottom) { Theme.background; if locked { Aura().transition(.opacity) } }.ignoresSafeArea().animation(Theme.Motion.reveal, value: locked) }
            }
            .toolbar(.hidden, for: .navigationBar)
        }
        .task {
            await create.loadCapabilities(userID: model.userID)
            if let auto = create.autoOpenPhotos { create.autoOpenPhotos = nil; try? await Task.sleep(for: .milliseconds(350)); open(auto.library ? .library : .phone) }
            else if let text = create.typeIn { create.typeIn = nil; try? await Task.sleep(for: .milliseconds(350)); typeIn(text) }
            else if !create.form.hasContent && !create.form.hasDeck && !create.deck.isActive && create.stage == .form && !locked {      // the caret is there at once on an empty prompt: type, then Create
                try? await Task.sleep(for: .milliseconds(450)); if !create.form.hasContent, typingTarget == nil { focused = true }
            }
        }
        .onAppear { create.refreshV2(); dictation.onText = { create.form.text = $0 }; dictation.textProvider = { create.form.text }; dictation.onKeyboardFallback = { focused = true }; dictation.announce = { UIAccessibility.post(notification: .announcement, argument: $0) }; dictation.configure(service: model.dictationService, caps: create.caps.dictation); dictation.consent = { await model.requestAIConsent() } }
        .task { debugDictation() }
        .task { await debugDictateLong() }
        .onChange(of: create.caps.dictation) { _, d in dictation.configure(service: model.dictationService, caps: d) }
        .onChange(of: create.restoredDictationIDs, initial: true) { _, list in if !list.isEmpty { dictation.restoreIDs(list); create.restoredDictationIDs = [] } }
        .onDisappear { dictation.stop(); typing?.cancel() }
        .onChange(of: focused) { _, f in if f { finishTyping() } }
        .sheet(isPresented: $showingLibrary) {
            LibraryPickerSheet(attached: attachedTotal) { library in
                let known = Set(model.composerLibrary.map(\.id))
                model.composerLibrary += library.filter { !known.contains($0.id) }
                create.photos.libraryCount = libraryCount
            }
        }
        // "Photo library" is the system picker itself: no sheet of ours in between. It only lets through what still fits in one video.
        // R252: photos AND videos together, no limit asked of the system (it has no 100-item ceiling: selectionLimit 0): what does not fit the one total is left out after the pick, with one calm line.
        // `.current`: no transcoding of a big video (it is cut straight from the file the system hands over).
        .photosPicker(isPresented: $showingPhonePicker, selection: $phoneItems, maxSelectionCount: nil, selectionBehavior: .ordered, matching: phonePickerFilter, preferredItemEncoding: .current, photoLibrary: .shared())
        .modifier(ClipAttachments(create: create))
        .onChange(of: libraryVideoCount + wholeCount, initial: true) { _, n in create.clips.libraryVideos = n; create.photos.videosAttached = n + create.clips.counted }
        .onChange(of: create.clips.counted, initial: true) { _, n in create.photos.videosAttached = libraryVideoCount + wholeCount + n }
        .onChange(of: totalPhotos, initial: true) { _, n in create.clips.photosAttached = n }
        // videos of My media: ready at once (the one Options switch decides their sound); the server prepares the cut after Create
        .onChange(of: model.composerLibrary, initial: true) { _, list in create.libraryClips.sync(list); create.noteLibrary(list.map(\.id)) }
        .sheet(isPresented: $showingGrid, onDismiss: { gridAnchor = nil }) { AttachGridSheet(create: create, board: board, cap: capNumber, scrollTo: gridAnchor) }
        .onChange(of: attachedTotal, initial: true) { _, n in create.attachedCount = n }      // R283: Auto is the default once something is attached
        .onChange(of: QuoteAsk(on: create.caps.quote, inputs: create.quoteInputs(libraryIDs: LibraryAttach.mediaIDs(model.composerLibrary))), initial: true) { _, _ in create.askQuote(libraryIDs: LibraryAttach.mediaIDs(model.composerLibrary)) }
        .onChange(of: create.createDecision) { _, decision in if waitingForClips { resumeWaiting(decision) } }
        .onChange(of: phoneItems) { _, items in
            guard !items.isEmpty else { return }
            let picked = items; phoneItems = []
            create.photos.clearNotice()
            // "From your phone" brings photos AND videos in one pick, in the order the person chose: each gets its place, what does not fit the ONE total is left out (said once, calmly),
            // the photos go the photo way and the videos the clip way (cut to the server's first seconds, uploaded, no question).
            let room = VideoCap.room(attached: attachedTotal)
            let seqs = create.nextSeqs(picked.count)
            let kept = Array(zip(picked, seqs).prefix(room))
            let (photos, videos) = AttachMenu.split(kept) { $0.0.supportedContentTypes.contains { $0.conforms(to: .movie) } }
            if !photos.isEmpty { Task { await model.askPhotoMetaFirstTime(); create.photos.add(photos.map(\.0), seqs: photos.map { $0.1 }); Haptics.play(.selection) } }      // R351: time and place are asked once before the first photo is read
            if !videos.isEmpty {
                // a video the plan cannot take (off, paused, today's clips used) is answered in one plain sentence; the photos picked with it are already in
                let entry = VideoClipRules.entry(create.caps.videoUpload, leftToday: create.clips.leftToday)
                if entry != .enabled || create.deck.isActive { let m = VideoClipRules.refusal(entry); Haptics.play(.warning); UIAccessibility.post(notification: .announcement, argument: m); create.photos.say(m) }
                else {      // R269: a video is read by AI services as soon as it is added: ask first (once)
                    let clips = videos.map(\.0), places = videos.map { $0.1 }
                    Task { await model.askPhotoMetaFirstTime(); if await model.requestAIConsent() { attachPickedVideos(clips, to: create, seqs: places) } }      // R351: time and place asked once before the file is read
                }
            }
            if let note = CreateAttach.pickNote(picked: picked.count, room: room, platformMax: 0, cap: capNumber, planName: capNumber < PhotoLimits.defaultMaxPhotos ? create.quoteView.result?.limits?.plan : nil) {
                create.photos.sayBriefly(note); UIAccessibility.post(notification: .announcement, argument: note)
            } else if !kept.isEmpty {
                let words = [photos.isEmpty ? nil : tr("cx.count.photos", photos.count), videos.isEmpty ? nil : tr("cx.count.videos", videos.count)].compactMap { $0 }.joined(separator: ", ")
                UIAccessibility.post(notification: .announcement, argument: tr("cx.announce.added", words))
            }
        }
        .onReceive(NotificationCenter.default.publisher(for: UIResponder.keyboardWillShowNotification)) { _ in keyboardUp = true }
        .onReceive(NotificationCenter.default.publisher(for: UIResponder.keyboardWillHideNotification)) { _ in keyboardUp = false }
        .onReceive(NotificationCenter.default.publisher(for: UIResponder.keyboardWillChangeFrameNotification)) { note in
            guard let end = (note.userInfo?[UIResponder.keyboardFrameEndUserInfoKey] as? NSValue)?.cgRectValue else { return }
            let screen = (UIApplication.shared.connectedScenes.first as? UIWindowScene)?.screen.bounds.height ?? 0
            keyboardTopY = end.minY < screen - 1 ? Double(end.minY) : nil
        }
        .modifier(FilesDoor(showing: $showingImporter, any: $importerAny, mixed: $mixedPick, types: importerAny ? filesContentTypes : deckContentTypes(create.caps.deck),
                            onFiles: filesPicked, onDeck: { create.pickDeck($0); Haptics.play(.selection) }, onFailure: { any in if any { create.photos.say(tr("attach.unreadable", 1)) } else { create.rejectDeck(name: "", problem: .corrupt) } },
                            useDeck: { useDeck($0, replaced: create.deck.isActive) }, useMedia: attachFiles))
        .alert(tr("deck.replace_photos.title"), isPresented: $confirmDeckReplace) {      // an alert, not a dialog: on iOS 26 a dialog opened from a sheet showed no way to say no
            Button(tr("deck.replace_photos.confirm"), role: .destructive) { clearAttachedPhotos(); showingImporter = true }
            Button(tr("deck.replace_photos.keep"), role: .cancel) {}
        } message: { Text(tr("deck.replace_photos.message", totalPhotos)) }
        .alert(tr("deck.replace_deck.title"), isPresented: $confirmPhotosReplace) {
            Button(tr("deck.replace_deck.confirm"), role: .destructive) { create.removeDeck(); if let s = pendingSource { pendingSource = nil; present(s) } }
            Button(tr("deck.replace_deck.keep"), role: .cancel) {}
        } message: { Text(tr("deck.replace_deck.message")) }
        .onChange(of: create.deck.state, initial: true) { _, _ in create.syncDeck() }
        .onChange(of: create.docs.state, initial: true) { _, _ in create.syncDocs() }
        .alert(tr("deck.one_mixed"), isPresented: $create.mixedDoc) {      // R408: a PDF that reads as slides, together with photos: the one question, three answers
            if create.docReady?.doc?.hasText == true { Button(tr("deck.doc.one_script")) { create.resolveMixedDoc(.script, clearPhotos: {}) } }
            Button(tr("deck.one_use_deck")) { create.resolveMixedDoc(.deck, clearPhotos: { clearAttachedPhotos() }) }
            Button(tr("deck.one_use_media")) { create.resolveMixedDoc(.media, clearPhotos: {}) }
        }
        .sheet(isPresented: $create.showMore) {
            CreateOptionsSheet(create: create, ownMediaAttached: ownMediaAttached, attached: attached, videosAttached: videoCount > 0)
        }
        .modifier(V2Hooks(create: create, attached: attached, ownMediaAttached: ownMediaAttached, env: V2Env(own: mediaAttached, video: videoCount > 0, videos: videoCount, items: attachedTotal), duplicates: duplicatesTotal, showDuplicates: showDuplicates))
        .sheet(isPresented: $create.showLook) { LookSheet(create: create, attached: attached) }
        .sheet(isPresented: $create.showCast) { CharactersSheet(create: create) }
        .onChange(of: attached, initial: true) { _, a in create.syncLook(attached: a) }
        .onChange(of: create.caps.looks) { _, _ in create.syncLook(attached: attached) }
        .sheet(isPresented: Binding(get: { create.stage != .form }, set: { if !$0 { create.dismissOverlay() } })) {
            CreateStageSheet(create: create, balance: balance, mediaCount: totalPhotos, libraryMedia: LibraryAttach.mediaIDs(model.composerLibrary), onSubmit: start, onEdit: { create.dismissOverlay(); focused = true })
        }
        .onChange(of: libraryCount, initial: true) { _, n in create.photos.libraryCount = n }
        .onChange(of: capsule.ending) { _, ending in if ending == .refusal { Haptics.play(.warning) } }
    }

    #if DEBUG
    /// R289 (fake backend only): `VMK_DEBUG_TAP_CREATE=1` taps Create by itself once the videos picked from `VMK_DEBUG_PICK_DIR` are all settled (a real finger does the same through `tapCreate`).
    private func debugTapper(_ proxy: ScrollViewProxy) -> some View {
        Color.clear.frame(width: 0, height: 0).task {
            guard ProcessInfo.processInfo.environment["VMK_DEBUG_TAP_CREATE"] != nil, ProcessInfo.processInfo.environment["VMK_DEBUG_PICK_DIR"] != nil else { return }
            for _ in 0..<1200 {
                try? await Task.sleep(for: .milliseconds(500))
                if !create.clips.isEmpty, !create.clips.isBusy, create.quoteView.result != nil { break }
            }
            let line = "R289 tap: clips=\(create.clips.entries.count) ready=\(create.clips.readyCount) failed=\(create.clips.entries.count - create.clips.counted) quote=\(create.quoteView.result.map { "\($0.credits)cr auto=\($0.auto?.minutes ?? -1)" } ?? "none") auto=\(create.autoOn)\n"
            try? line.write(toFile: "/tmp/vmk_r289_tap.txt", atomically: true, encoding: .utf8)
            tapCreate(status, proxy)
        }
    }
    #endif

    /// R290 (debug): `VMK_DEBUG_DICTATE_LONG=<words per second>` feeds a long invented text into the field one word at a time through `dictation.onText` (what the recognizer does), then the "better" text
    /// replaces it at Stop. `VMK_DEBUG_DICTATE_FOLLOW=off` turns the following off, for the "before" picture.
    private func debugDictateLong() async {
        #if DEBUG
        guard let rate = ProcessInfo.processInfo.environment["VMK_DEBUG_DICTATE_LONG"].flatMap(Double.init), rate > 0 else { return }
        try? await Task.sleep(for: .seconds(2))
        let words = "the lighthouse keeper walked along the quiet harbour wall while small boats rocked beside the old stone steps and gulls circled over baskets of silver fish near the market clock".split(separator: " ").map(String.init)
        dictation.debugShow("recording"); dictation.setDebugLive(true)
        var text = ""
        for i in 0..<260 { text += (text.isEmpty ? "" : " ") + words[i % words.count] + (i % 23 == 22 ? "." : ""); dictation.onText?(text); try? await Task.sleep(for: .milliseconds(Int(1000 / rate))) }
        dictation.setDebugLive(false); dictation.debugInserted()
        dictation.onText?(text + " and then the evening bell rang across the water, one slow note after another, until the last boat was home.")
        #endif
    }

    private func debugDictation() {
        #if DEBUG
        if let name = ProcessInfo.processInfo.environment["VMK_DEBUG_DICTATION"] { dictation.debugShow(name) }
        #endif
    }

    // MARK: the sentence

    /// The prompt: a caret and "A video about…", large and borderless. Nothing else competes with it.
    private var promptField: some View {
        TextField("", text: $create.form.text, prompt: Text(form.hasDeck ? tr("deck.placeholder") : tr("create.describe_your_video_for_example")).foregroundStyle(Theme.textTertiary), axis: .vertical)
            .focused($focused).lineLimit(1...(followActive ? DictationFollow.lineLimit(active: true) : promptLines)).textRole(.prompt).tint(Theme.primary)
            .textInputAutocapitalization(.sentences)
            .foregroundStyle(dictation.isListening ? Theme.textSecondary : Theme.text)
            .frame(maxWidth: .infinity, minHeight: 44, alignment: .topLeading)
            .background(dictation.inserted ? Theme.primaryContainer : Color.clear, in: RoundedRectangle(cornerRadius: 8, style: .continuous))      // the text that just arrived, for a moment
            .animation(reduceMotion ? Theme.Motion.fade : Theme.Motion.select, value: dictation.inserted)
            .accessibilityIdentifier("composerField")
            .overlay(alignment: .top) { dictationHint }
            .overlay(alignment: .bottom) {      // R290: the end of the text, a place the page can scroll to and measure
                Color.clear.frame(height: 1).id("promptEnd").allowsHitTesting(false).accessibilityHidden(true)
                    .onGeometryChange(for: Double.self) { Double($0.frame(in: .global).maxY) } action: { endY = $0; follow.endMoved(distance: $0 - barTopY, byUser: fingerOnPage) }
            }
    }

    /// Dictation is running, or has just handed over its text: the page follows the end of the description (R290).
    private var followActive: Bool {
        #if DEBUG
        if ProcessInfo.processInfo.environment["VMK_DEBUG_DICTATE_FOLLOW"] == "off" { return false }      // the "before" picture
        #endif
        return dictation.isListening || dictation.isWorking || dictation.inserted
    }

    /// Three examples. A tap types the sentence into the prompt (Reduce Motion and VoiceOver: it is simply there).
    private var examples: some View {
        WrapLayout(spacing: Theme.Space.s) {
            ForEach(ExamplePrompt.all.prefix(shortScreen ? 2 : 3)) { e in
                SparkleChip(title: e.label, identifier: "createExample", hint: tr("videos.fills_in_the_description_it")) { Haptics.play(.selection); typeIn(e.text) }
            }
        }
        .padding(.top, Theme.Space.xs)
    }

    /// R252: with photos or videos attached and an empty field: three prompts that type themselves in (editable; never sent by themselves).
    private var mediaExamples: some View {
        WrapLayout(spacing: Theme.Space.s) {
            ForEach(CreateAttach.exampleKeys.prefix(shortScreen ? 2 : 3), id: \.self) { key in
                SparkleChip(title: tr(key), identifier: "createExample", hint: tr("videos.fills_in_the_description_it")) { Haptics.play(.selection); typeIn(tr(key)) }
            }
        }
        .padding(.top, Theme.Space.xs)
    }

    /// The five starter ideas of a first video, with one welcome line. A tap types the idea into the prompt (Reduce Motion and VoiceOver: it is simply there); Create is one more tap.
    private var starters: some View {
        let height = Double((UIApplication.shared.connectedScenes.first as? UIWindowScene)?.screen.bounds.height ?? 800)
        let list = create.caps.firstVideo?.starters ?? []
        return VStack(alignment: .leading, spacing: Theme.Space.s) {
            Text(tr("first.welcome")).font(.role(.subhead)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true).accessibilityIdentifier("firstWelcome")
            WrapLayout(spacing: Theme.Space.s) {
                ForEach(list.prefix(FirstRun.starterCount(screenHeight: height, available: list.count, accessibilitySize: typeSize.isAccessibilitySize))) { st in
                    SparkleChip(title: st.title, identifier: "starter-\(st.id)", hint: tr("videos.fills_in_the_description_it"), spoken: st.tag.map { tr("first.starter_a11y", st.title, $0) }) { Haptics.play(.selection); typeIn(st.prompt) }
                }
            }
        }
        .padding(.top, Theme.Space.xs).accessibilityIdentifier("firstRunStarters")
    }

    /// A short screen (iPhone SE, any large text size) shows two examples, not three.
    private var shortScreen: Bool {
        typeSize.isAccessibilitySize || ((UIApplication.shared.connectedScenes.first as? UIWindowScene)?.screen.bounds.height ?? 800) < 700
    }

    private func typeIn(_ text: String) {
        typing?.cancel(); focused = false
        guard !reduceMotion, !UIAccessibility.isVoiceOverRunning else { create.form.text = text; typingTarget = nil; return }
        typingTarget = text; create.form.text = ""
        typing = Task {
            for ch in text {
                try? await Task.sleep(for: .milliseconds(16))
                if Task.isCancelled { return }
                create.form.text.append(ch)
            }
            typingTarget = nil
        }
    }

    /// The person took over (tapped the prompt) while an example was still typing: the whole sentence is there at once.
    private func finishTyping() {
        guard let target = typingTarget else { return }
        typing?.cancel(); typing = nil; typingTarget = nil; create.form.text = target
    }

    @ViewBuilder private var dictationHint: some View {
        if case .unavailable(let message) = dictation.state {
            Label(message, systemImage: "mic.slash").font(.role(.footnote)).foregroundStyle(Theme.text).padding(Theme.Space.m)
                .background(Theme.warningContainer, in: RoundedRectangle(cornerRadius: Theme.Radii.field, style: .continuous)).offset(y: -52)
                .accessibilityIdentifier("dictationUnavailable")
                .task(id: message) { try? await Task.sleep(for: .seconds(12)); dictation.clearHint() }
        } else if case .keyboardHint(let message) = dictation.state {
            Label(message, systemImage: "keyboard").font(.role(.footnote)).foregroundStyle(Theme.textSecondary).padding(Theme.Space.m)
                .background(Theme.surface, in: RoundedRectangle(cornerRadius: Theme.Radii.field, style: .continuous)).offset(y: -52)
                .accessibilityIdentifier("dictationKeyboardHint")
                .task { try? await Task.sleep(for: .seconds(8)); dictation.clearHint() }
        } else if let notice = dictation.notice, dictation.isListening {
            Label(notice, systemImage: "globe").font(.role(.footnote)).foregroundStyle(Theme.textSecondary).padding(Theme.Space.m)
                .background(Theme.surface, in: RoundedRectangle(cornerRadius: Theme.Radii.field, style: .continuous)).offset(y: -52)
                .accessibilityIdentifier("dictationLanguageNotice")
        } else if let note = dictation.note {
            Label(note, systemImage: "waveform").font(.role(.footnote)).foregroundStyle(Theme.textSecondary).padding(Theme.Space.m)
                .background(Theme.surface, in: RoundedRectangle(cornerRadius: Theme.Radii.field, style: .continuous)).offset(y: -52)
                .accessibilityIdentifier("betterDictationNote")
                .task(id: note) { try? await Task.sleep(for: .seconds(8)); dictation.clearNote() }
        }
    }

    private var mic: some View {
        Button {
            Task { await dictation.toggle(currentText: create.form.text) }
            Haptics.play(.selection)
        } label: {
            if dictation.isListening {
                Image(systemName: "stop.fill").font(.role(.body, weight: .semibold)).dynamicTypeSize(...DynamicTypeSize.xxxLarge).foregroundStyle(Theme.onPrimary)
                    .frame(width: Theme.iconButton, height: Theme.iconButton).background(Theme.dangerSolid, in: Circle())
                    .frame(minWidth: Theme.minTouch, minHeight: Theme.minTouch).contentShape(Circle())
            } else { IconButtonFace(symbol: "mic") }
        }
        .buttonStyle(.plain).disabled(dictation.isWorking)
        .accessibilityLabel(dictation.isListening ? tr("create.stop_dictation") : tr("create.dictate")).accessibilityHint(tr("create.say_what_video_you_want"))
        .accessibilityAddTraits(.isToggle).accessibilityIdentifier("micButton")
    }

    // photos

    /// One attach icon ("Add photos, videos or documents"). A native menu (spec 3.3, R511 names): "Photos and videos" opens the system photo picker (photos and videos together),
    /// "My VideoMK media" opens the person's library (photos and videos together). Offline the library row says "Needs a connection"; at the total both rows say "Full: 500 of 500". A row is never hidden.
    /// R371/R511: the middle row, "Documents" (only where presentations or texts are offered), is the one door for a presentation or a text; photos and videos picked there still go in.
    private var photoButton: some View {
        Menu { photoMenuItems } label: { IconButtonFace(symbol: "photo.badge.plus") }
            .menuOrder(.fixed)
            .accessibilityLabel(tr("create.add_any")).accessibilityValue(CreateAttach.counterText(CreateAttach.counts(attachItems)) ?? "").accessibilityIdentifier("photoButton")
    }

    @ViewBuilder private var photoMenuItems: some View {
        ForEach(AttachMenu.items(documentsOffered: create.deckAvailable || create.docsAvailable), id: \.self) { item in
            switch item {
            case .fromPhone:
                Button { open(.phone) } label: {
                    Label(tr(item.titleKey), systemImage: "photo.on.rectangle")
                    if let why = phoneReason { Text(why) }
                }
                .disabled(phoneKinds == .nothing).accessibilityIdentifier(item.identifier)
            case .fromFiles:
                Button { openFiles() } label: {
                    Label(tr(item.titleKey), systemImage: "doc.text")
                    if let hint = AttachMenu.docsHintKey(deck: create.deckAvailable, docs: create.docsAvailable) { Text(tr(hint)) }
                }
                .accessibilityIdentifier(item.identifier)
            case .fromVideoMK:
                Button { open(.library) } label: {
                    Label(tr(item.titleKey), systemImage: "photo.stack")
                    if let why = libraryReason { Text(why) }
                }
                .disabled(model.media == nil || attachedTotal >= VideoCap.max || !UploadCenter.shared.gate.current().online).accessibilityIdentifier(item.identifier)
            }
        }
    }

    /// Videos in this video: clips from the phone (not the failed ones) and videos from the library. The one number the cap and the counter read.
    private var videoCount: Int { create.clips.counted + libraryVideoCount + wholeCount }
    /// Photos AND videos in this video: ONE total (R230).
    private var attachedTotal: Int { totalPhotos + videoCount }
    /// R203: the picker always shows photos AND videos while there is room. The plan only decides what is done with a video after the pick.
    private var phoneKinds: AttachMenu.PhoneKinds { AttachMenu.phoneKinds(photoRoom: create.photos.remaining, videoRoom: VideoCap.room(attached: attachedTotal)) }
    private var phonePickerFilter: PHPickerFilter {
        switch phoneKinds { case .photosAndVideos: .any(of: [.images, .videos]); case .videosOnly: .videos; default: .images }
    }
    /// Under "From your phone": why it cannot take everything right now ("Full: 500 of 500"; a video the plan cannot take). Where the server does not offer clips: nothing.
    private var phoneReason: String? {
        if attachedTotal >= VideoCap.max { return VideoCap.fullMessage(attached: attachedTotal) }
        return videoReason(VideoClipRules.entry(create.caps.videoUpload, leftToday: create.clips.leftToday))
    }
    /// Under "From VideoMK library": full, or no connection.
    private var libraryReason: String? {
        if attachedTotal >= VideoCap.max { return VideoCap.fullMessage(attached: attachedTotal) }
        return UploadCenter.shared.gate.current().online ? nil : tr("cx.menu.offline")
    }

    private func videoReason(_ e: VideoEntry) -> String? {
        guard case .disabled(let reason, let plan) = e else { return nil }
        switch reason {
        case .paused: return tr("vclip.reason.paused")
        case .dailyLimit: return tr("vclip.reason.daily")
        case .requiresPlan: return tr("vclip.reason.plan", (plan ?? "").capitalized)
        }
    }

    /// Choosing photos while a presentation is attached replaces it (after asking).
    private func open(_ source: PhotoSource) {
        focused = false
        if AttachRule.photos(deckActive: create.deck.isActive) == .confirm { pendingSource = source; confirmPhotosReplace = true } else { present(source) }
    }

    // R371: Files (photos, videos, presentations)

    /// Pictures, videos and, where the server offers them, the presentation types (pptx, pdf).
    private var filesContentTypes: [UTType] {
        var types: [UTType] = [.image, .movie]
        for t in (create.deckAvailable ? deckContentTypes(create.caps.deck) : []) + documentContentTypes(create.caps.documents) where !types.contains(t) { types.append(t) }      // R408: .txt .md .rtf .docx and text PDFs
        return types
    }

    private func openFiles() { focused = false; create.photos.clearNotice(); importerAny = true; showingImporter = true }

    private func isMovie(_ url: URL) -> Bool { UTType(filenameExtension: url.pathExtension)?.conforms(to: .movie) == true }

    /// Each picked file goes where its TYPE says (`AttachRoute.plan`, the same rules as web and Android). Never silent: every refusal is one plain line, shown and announced.
    private func filesPicked(_ urls: [URL]) {
        guard !urls.isEmpty else { return }
        let plan = AttachRoute.plan(urls, caps: create.deckAvailable ? create.caps.deck : nil, docs: create.caps.documents, attached: attachedTotal + create.photos.loading, deckActive: create.deck.isActive, docActive: create.docs.isActive,
                                    name: { $0.lastPathComponent }, mime: { UTType(filenameExtension: $0.pathExtension)?.preferredMIMEType })
        switch plan {
        case .media(let files): attachFiles(files)
        case .deck(let url, let replaced): useDeck(url, replaced: replaced)
        case .ask(let url, let media): mixedPick = MixedPick(deck: url, media: media)
        case .blockedByMedia: tell(tr("deck.one_needs_empty"))
        case .deckBlocksMedia: tell(tr("deck.one_media_with_deck"))
        case .doc(let url, let media, let replaced):      // R408: a text: never a question; the photos of the same selection go in as usual
            useDocument(url, replaced: replaced)
            if !media.isEmpty { attachFiles(media) }
        case .docBlockedByDeck(let media):
            tell(tr("deck.doc.with_deck"))
            if !media.isEmpty { attachFiles(media) }
        }
    }

    private func tell(_ line: String) { Haptics.play(.warning); UIAccessibility.post(notification: .announcement, argument: line); create.photos.sayBriefly(line) }

    /// A text from Files: its own journey; a second one replaces the first.
    private func useDocument(_ url: URL, replaced: Bool) {
        create.pickDocument(url); Haptics.play(.selection)
        let name = DeckFileCheck.displayName(url.lastPathComponent)
        UIAccessibility.post(notification: .announcement, argument: tr("deck.doc.a11y_attached", name))
        if replaced { create.photos.sayBriefly(tr("deck.doc.replaced", name)) }
    }

    /// A presentation from Files: the deck flow as before (`pickDeck`), a second one replaces the first.
    private func useDeck(_ url: URL, replaced: Bool) {
        create.pickDeck(url); Haptics.play(.selection)
        let name = DeckFileCheck.displayName(url.lastPathComponent)
        UIAccessibility.post(notification: .announcement, argument: tr("deck.one_recognised_a11y", name))
        if replaced { create.photos.sayBriefly(tr("deck.one_replaced", name)) }
    }

    /// Pictures and videos chosen in Files take the SAME intake as the photo picker: one total (what does not fit is left out, said once), pictures prepared like photos, videos by the whole or clip road
    /// with the R357 de-duplication, the same plan rules and consents.
    private func attachFiles(_ files: [URL]) {
        let room = VideoCap.room(attached: attachedTotal)
        let seqs = create.nextSeqs(files.count)
        let kept = Array(zip(files, seqs).prefix(room))
        let (photos, videos) = AttachMenu.split(kept) { isMovie($0.0) }
        if !photos.isEmpty { Task { await model.askPhotoMetaFirstTime(); create.photos.add(files: photos.map(\.0), seqs: photos.map { $0.1 }); Haptics.play(.selection) } }
        if !videos.isEmpty {
            let entry = VideoClipRules.entry(create.caps.videoUpload, leftToday: create.clips.leftToday)
            if entry != .enabled || create.deck.isActive { let m = VideoClipRules.refusal(entry); Haptics.play(.warning); UIAccessibility.post(notification: .announcement, argument: m); create.photos.say(m) }
            else {
                let clips = videos.map(\.0), places = videos.map { $0.1 }
                Task { await model.askPhotoMetaFirstTime(); if await model.requestAIConsent() { attachFileVideos(clips, to: create, seqs: places) } }
            }
        }
        if let note = CreateAttach.pickNote(picked: files.count, room: room, platformMax: 0, cap: capNumber, planName: capNumber < PhotoLimits.defaultMaxPhotos ? create.quoteView.result?.limits?.plan : nil) {
            create.photos.sayBriefly(note); UIAccessibility.post(notification: .announcement, argument: note)
        } else if !kept.isEmpty {
            let words = [photos.isEmpty ? nil : tr("cx.count.photos", photos.count), videos.isEmpty ? nil : tr("cx.count.videos", videos.count)].compactMap { $0 }.joined(separator: ", ")
            UIAccessibility.post(notification: .announcement, argument: tr("cx.announce.added", words))
        }
    }

    private func present(_ source: PhotoSource) { switch source { case .phone: showingPhonePicker = true; case .library: showingLibrary = true } }

    /// What did not go in, in one plain sentence. Shown with the strip AND without it: a pick that brought nothing (three videos the plan cannot take) must never end in silence (R207).
    @ViewBuilder private var attachNotices: some View {
        if let n = create.photos.notice, !(v2 && n == TrayIdentities.note(duplicatesTotal)) { Label(n, systemImage: "exclamationmark.circle").font(.role(.footnote)).foregroundStyle(Theme.text).fixedSize(horizontal: false, vertical: true).accessibilityIdentifier("photosNotice") }
        if let n = create.restoreNotice { Label(n, systemImage: create.restoreNoticeSymbol ?? "exclamationmark.circle").font(.role(.footnote)).foregroundStyle(Theme.text).fixedSize(horizontal: false, vertical: true).accessibilityIdentifier("restoreNotice") }
    }

    /// Create was opened from the Media tab with nothing ticked: the library is one tap away.
    @ViewBuilder private var libraryHint: some View {
        if !mediaAttached, model.selectedTab == 1, !form.hasDeck, !create.deck.isActive, !locked {
            Button { open(.library) } label: { Label(tr("create.use_library"), systemImage: "photo.stack") }
                .buttonStyle(TonalButtonStyle(fullWidth: false)).accessibilityIdentifier("useLibrary")
        }
    }

    // presentation


    /// Choosing a presentation while photos are attached replaces them (after asking).
    private func startDeckPick() {
        focused = false
        if AttachRule.deck(photos: totalPhotos + create.photos.loading) == .confirm { confirmDeckReplace = true } else { showingImporter = true }
    }

    private func clearAttachedPhotos() { create.clearPhotos(library: &model.composerLibrary) }

    @ViewBuilder private var deckSection: some View {
        if create.deck.isActive { DeckCard(create: create) { startDeckPick() }.id("deck") }
    }

    /// R408: the attached text. Not drawn while a PDF read as slides waits for its question or is being adopted as the presentation.
    @ViewBuilder private var docSection: some View {
        if create.link.isActive { LinkCard(create: create) { focused = true }.id("doc") }      // R475: a page is the source text (the same slot)
        else if create.docs.isActive, !(create.mixedDoc && create.docReady != nil), !(create.docReady?.kind == .deck && !create.docScript) { DocCard(create: create) { openFiles() }.id("doc") }
    }

    // three choices already made: platform, length, look. Values only, no key labels.

    /// With a look that has characters there is a fourth pill, and the row is laid out by what fits, never in more than two rows: all four in one row,
    /// or Characters under the three, or two and two, or two and two with the Characters pill reduced to its faces (large text, small phones).
    @ViewBuilder private var pills: some View {
        let s = Theme.Space.s
        if create.lookHasCast {
            ViewThatFits(in: .horizontal) {
                HStack(spacing: s) { forPill; lengthPill; lookPill; castPill(compact: false) }
                VStack(alignment: .leading, spacing: s) { HStack(spacing: s) { forPill; lengthPill; lookPill }; castPill(compact: false) }
                VStack(alignment: .leading, spacing: s) { HStack(spacing: s) { forPill; lengthPill }; HStack(spacing: s) { lookPill; castPill(compact: false) } }
                VStack(alignment: .leading, spacing: s) { HStack(spacing: s) { forPill; lengthPill }; HStack(spacing: s) { lookPill; castPill(compact: true) } }
                WrapLayout(spacing: s) { forPill; lengthPill; lookPill; castPill(compact: true) }
            }
            .accessibilityElement(children: .contain)
        } else {
            WrapLayout(spacing: s) { forPill; lengthPill; lookPill }.accessibilityElement(children: .contain)
        }
    }

    /// The same three, as plain words, while the screen is locked.
    private var chosen: some View {
        WrapLayout(spacing: Theme.Space.s) { StaticPill(value: forValue); StaticPill(value: create.autoOn ? AutoLength.pill(create.quoteView.result) : LengthLabel.chip(form.minutes)); StaticPill(value: lookValue) }
            .accessibilityElement(children: .combine).accessibilityIdentifier("chosenPills")
    }

    /// Short words only (a pill is 12 characters at most); the menu rows carry the long names.
    private func shortName(_ chip: PlatformChip) -> String {
        switch chip.id { case "other": tr("pill.video"); case "shorts": tr("pill.shorts"); default: chip.label }
    }

    private var forValue: String { form.isCustom(create.caps) ? tr("create.custom") : (form.chip(create.caps).map(shortName) ?? tr("pill.video")) }
    private var lookValue: String { create.caps.looks.map { LookRules.pillLabel(form.lookChoice, caps: $0) } ?? tr("look.auto") }
    /// What is attached decides which looks can be made (the person's own photos or slides are the pictures of the video).
    private var attached: LookRules.Attached { LookRules.Attached(photos: mediaAttached, deck: form.hasDeck || create.deck.isActive) }

    private var forPill: some View {
        let current = form.chip(create.caps)
        return Pill(value: forValue, spoken: tr("create.what_is_it_for"), identifier: "forPill", glyph: PillGlyph(symbol: form.isCustom(create.caps) ? "rectangle" : nil, aspect: form.isCustom(create.caps) ? nil : form.aspect)) {
            // a format the server does not offer is left out (never a dimmed "coming soon" row); while the options are still unknown every chip shows its loading state
            ForEach(PlatformChips.make(create.caps).filter { $0.supported || !create.caps.fromServer }) { chip in
                let selected = current?.id == chip.id && !form.isCustom(create.caps)
                // the same word as on the pill ("Video"), so the menu and the pill never name one thing twice
                let name = chip.id == "other" ? shortName(chip) : chip.label
                Button {
                    if chip.supported { create.form.select(chip); Haptics.play(.selection) } else { Haptics.play(.warning); if create.capsState == .failed { Task { await create.loadCapabilities(userID: model.userID) } } }
                } label: {
                    if selected { Label(name, systemImage: "checkmark") }
                    else if chip.supported {
                        Text(name)
                    } else {
                        Text(name); Text(tr(create.capsState == .failed ? "create.caps_unavailable" : "create.caps_loading"))      // not known yet
                    }
                }
                .disabled(!chip.supported)
                .accessibilityLabel(chip.supported ? name : tr(create.capsState == .failed ? "create.caps_unavailable_a11y" : "create.caps_loading_a11y", name))
                .accessibilityIdentifier("platform-\(chip.id)")
            }
        }
    }

    private var lengthPill: some View {
        let max = form.chip(create.caps)?.maxMinutes
        let auto = create.autoOn, result = create.quoteView.result
        return Pill(value: auto ? AutoLength.pill(result) : LengthLabel.chip(form.minutes), spoken: tr("create.length"), identifier: "lengthPill", glyph: PillGlyph(symbol: "clock")) {
            if AutoLength.offered(create.caps) && !form.hasDeck {      // R283: Auto first; its price and number are known once the quote has answered
                Button { create.form.setAuto(); Haptics.play(.selection) } label: {
                    let title = [tr("len.auto"), auto ? AutoLength.menuDetail(result) : nil].compactMap { $0 }.joined(separator: "  ·  ")      // R340: no credits before the review
                    if auto { Label(title, systemImage: "checkmark") } else { Text(title) }
                }
                .accessibilityIdentifier("length-auto")
            }
            ForEach(create.caps.lengthPresets, id: \.self) { m in
                let local = ComposerPlan.credits(forMinutes: m, multiplier: form.creditsMultiplier)
                let credits = form.hasDeck ? QuoteRules.lengthRowCredits(caps: create.caps, localCredits: local, attached: mediaAttached) : nil      // R340: no credits before the review (a presentation keeps its own known number)
                let over = max.map { m > $0 + 1e-9 } ?? false
                Button { create.form.setMinutes(m); Haptics.play(.selection) } label: {
                    let title = credits.map { "\(LengthLabel.chip(m))  ·  \(tr("credits.count", $0))" } ?? LengthLabel.chip(m)
                    if !auto && form.minutes == m { Label(title, systemImage: "checkmark") } else { Text(title) }
                }
                .disabled(over)
                .accessibilityLabel(credits.map { tr("create.length_a11y", LengthLabel.spoken(m), tr("credits.count", $0)) } ?? LengthLabel.spoken(m))
                .accessibilityIdentifier("length-\(m < 1 ? "\(Int((m * 60).rounded()))s" : "\(Int(m))")")
            }
            if let chip = form.chip(create.caps), let max { Text(tr("create.max_length", chip.label, LengthLabel.clock(max))) }
        }
    }

    /// The pill says the look only (Auto, Real, Whiteboard, Cartoon) and opens the sheet of four tiles (the characters have their own pill). The colour themes (Midnight, Paper, Sunrise) are
    /// not looks: they are "Colors" in Options (R207). Where the looks are not known yet the pill stays and a tap tries again; an older server without them has no pill.
    @ViewBuilder private var lookPill: some View {
        if create.caps.looks != nil {
            PillButton(value: lookValue, spoken: tr("create.look"), identifier: "lookPill", glyph: PillGlyph(symbol: "sparkle")) { focused = false; create.dismissLookNotice(); create.showLook = true }
        } else if !create.caps.fromServer {
            PillButton(value: tr("look.auto"), spoken: tr("create.look"), identifier: "lookPill", glyph: PillGlyph(symbol: "sparkle")) { Haptics.play(.warning); Task { await create.loadCapabilities(userID: model.userID) } }
        }
    }

    /// Only for a look with characters: who explains it. The chosen faces (or the sparkle of "we choose") sit in the pill; it opens the Characters sheet.
    /// `compact`: where the word does not fit in two rows of pills, the faces alone (none chosen: two figures and the sparkle); VoiceOver still hears "Characters".
    private func castPill(compact: Bool) -> some View {
        let looks = create.caps.looks, choice = form.lookChoice
        let faces = choice.cast.compactMap { looks?.cast?.member($0) }
        let extras = choice.extras.compactMap { id in looks?.option(choice.look)?.extras.first { $0.id == id }?.label }
        let spoken = ([faces.isEmpty ? tr("look.auto") : Localization.shared.list(faces.map(\.name))] + extras).joined(separator: ", ")
        return PillButton(value: compact ? "" : tr("looks.cast"), spoken: tr("looks.cast"), spokenValue: spoken, identifier: "castPill") { focused = false; create.dismissLookNotice(); create.showCast = true } accessory: {
            if compact, faces.isEmpty { Image(systemName: "person.2.fill").font(.role(.subhead, weight: .semibold)).foregroundStyle(Theme.text).accessibilityHidden(true) }
            if faces.isEmpty { Image(systemName: "sparkle").font(.role(.footnote, weight: .semibold)).foregroundStyle(Theme.primary).accessibilityHidden(true) }
            else { PillFaces(members: faces) }
        }
    }

    // notices: at most one, only when something needs a decision

    @ViewBuilder private var notice: some View {
        if let n = create.capsNotice {
            // R207/R218: the options are loading again or could not be loaded: said once, with the true reason and the way to try again (the last answer kept on this phone, or the
            // basics, is what is shown meanwhile). The model keeps asking by itself; the line ends the moment one try works.
            capsRow(n)
        } else if form.deckVerticalWarning {
            noticeRow(tr("deck.vertical_warning"), id: "deckVerticalWarning", fix: tr("create.use", "16:9"), fixID: "deckUse169") { create.form.aspect = "16:9"; create.form.normalize(create.caps); Haptics.play(.selection) }
        } else if let advice = form.fourKAdvice(create.caps) {
            noticeRow(advice.text, id: "fourKAdvice", fix: tr("create.use", create.caps.resolutionLabel(advice.useResolution)), fixID: "use1080p") { create.form.setResolution(advice.useResolution); Haptics.play(.selection) }
        } else if let hint = form.maxLengthHint(create.caps) {
            noticeRow(hint.text, id: "maxLengthHint", fix: tr("create.use", LengthLabel.chip(hint.fixMinutes)), fixID: "maxFixChip") { create.form.setMinutes(hint.fixMinutes); Haptics.play(.selection) }
        } else if !form.hasDeck, let nudge = form.lookLengthNudge(create.caps) {
            // the length was shortened after the look was chosen: the video would still be made (one character presents), so this only offers the way back
            noticeRow(LookWords.needs(nudge, form: form, caps: create.caps), id: "lookLengthHint", fix: tr("create.use", LengthLabel.chip(nudge.minutes)), fixID: "lookLengthFix") { create.form.setMinutes(nudge.minutes); Haptics.play(.selection) }
        }
    }

    /// The options line (R218). One element for VoiceOver (the sentence, announced politely when a failure first appears), then Try again as its own button, 44 pt high.
    private func capsRow(_ n: CapsNotice) -> some View {
        HStack(alignment: .center, spacing: Theme.Space.m) {
            if n.phase == .loading { ProgressView().controlSize(.small).accessibilityHidden(true) }
            else { Image(systemName: "info.circle").font(.role(.subhead)).foregroundStyle(Theme.warning).accessibilityHidden(true) }
            Text(tr(n.stringKey)).font(.role(.subhead)).foregroundStyle(Theme.text).fixedSize(horizontal: false, vertical: true).accessibilityIdentifier(n.phase == .loading ? "capsLoading" : "capsFailed")
            Spacer(minLength: Theme.Space.xs)
            if n.offersTryAgain { FixChip(title: tr("create.caps_try_again")) { create.retryCapabilities(userID: model.userID) }.accessibilityIdentifier("capsRetry") }
        }
        .padding(Theme.Space.m).background(n.phase == .loading ? Theme.surface : Theme.warningContainer, in: RoundedRectangle(cornerRadius: Theme.Radii.field, style: .continuous))
        .onAppear { announceCaps(n) }
        .onChange(of: n.stringKey) { _, _ in announceCaps(n) }
        .onDisappear { lastCapsAnnouncement = nil }
    }

    /// A failure is said aloud once when it appears (and again only when the reason changes), never on every quiet try: the line flips between the sentence and "Loading options…" by itself.
    private func announceCaps(_ n: CapsNotice) {
        guard n.phase == .failed else { return }
        let text = tr(n.stringKey)
        guard text != lastCapsAnnouncement else { return }
        lastCapsAnnouncement = text
        UIAccessibility.post(notification: .announcement, argument: text)
    }

    private func noticeRow(_ text: String, id: String, fix: String, fixID: String, action: @escaping () -> Void) -> some View {
        HStack(alignment: .center, spacing: Theme.Space.m) {
            Image(systemName: "info.circle").font(.role(.subhead)).foregroundStyle(Theme.warning).accessibilityHidden(true)
            Text(text).font(.role(.subhead)).foregroundStyle(Theme.text).fixedSize(horizontal: false, vertical: true).accessibilityIdentifier(id)
            Spacer(minLength: Theme.Space.xs)
            FixChip(title: fix, action: action).accessibilityIdentifier(fixID)
        }
        .padding(Theme.Space.m).background(Theme.warningContainer, in: RoundedRectangle(cornerRadius: Theme.Radii.field, style: .continuous))
    }

    // MARK: bottom bar

    /// Editing: ONE dock. A row of pills (what it is for, how long, which look; Characters only for a look with a cast), then ONE tool row: photos, mic and
    /// Options on the left, the compact Create pill and its price at the trailing end. Nothing else is there unless it has something to say (a status line
    /// above the pills; before the first video, one caption under the tool row). After the tap: the live capsule and Cancel.
    private func bottomBar(_ proxy: ScrollViewProxy) -> some View {
        let s = status
        return VStack(spacing: 0) {
            if let session = create.confirm { CreditConfirmCard(create: create, session: session).transition(.opacity).padding(.bottom, Theme.Space.s) }      // R340: after the review, in the capsule's place
            else if locked { waiting.transition(.opacity) }
            else if let short = create.short { CreditShortCard(session: short, onGetCredits: { create.dismissShort(); model.requestCredits = true }, onEdit: { create.dismissShort(); focused = true }).transition(.opacity) }
            else if dictation.showsPanel { DictationPanelView(dictation: dictation).transition(.opacity.combined(with: .scale(scale: 0.96, anchor: .bottomLeading))) }
            else {
                dockContent(s, proxy)
                .accessibilityElement(children: .contain).accessibilityIdentifier("createDock")
                .transition(.opacity)
            }
        }
        .padding(.horizontal, Theme.gutter).padding(.top, Theme.Space.s).padding(.bottom, Theme.Space.m)
        .dynamicTypeSize(...DynamicTypeSize.accessibility1)      // the bar that is always visible stays compact; the sentence above scrolls at full size
        .background { if !locked { Theme.background.ignoresSafeArea(edges: .bottom) } }
        .animation(reduceMotion ? Theme.Motion.fade : Theme.Motion.spring, value: capsule.phase)
        .animation(reduceMotion ? Theme.Motion.fade : Theme.Motion.insert, value: create.confirm?.generation)
        .animation(reduceMotion ? Theme.Motion.fade : Theme.Motion.spring, value: dictation.showsPanel)
        .animation(reduceMotion ? nil : Theme.Motion.select, value: statusText(s))
    }

    /// R327: what the bar holds while the keyboard is up depends on the room. The prompt is guaranteed `promptRoom` points above the bar; the bar drops its extras from the least
    /// important down until it fits: 1 everything, 2 no hint lines and no price caption, 3 also no pills, 4 also no attached strip. Create and the tools never go. Layout decides (ViewThatFits),
    /// so every phone size and every text size gets the right level without a table. Without the keyboard the bar is always complete.
    @ViewBuilder private func dockContent(_ s: ComposerStatus, _ proxy: ScrollViewProxy) -> some View {
        if let budget = barBudget {
            ViewThatFits(in: .vertical) {
                ForEach(1...4, id: \.self) { level in dockLevel(level, s, proxy) }
            }
            .frame(maxHeight: max(budget, 0), alignment: .bottom)
        } else {
            dockLevel(1, s, proxy)
        }
    }

    @ViewBuilder private func dockLevel(_ level: Int, _ s: ComposerStatus, _ proxy: ScrollViewProxy) -> some View {
        if v2 { dockLevelV2(level, s, proxy) } else { dockLevelV1(level, s, proxy) }
    }

    /// R363: tray, suggestions, the ONE summary chip, tools: one column in the layout flow, nothing overlays anything. With the keyboard open the tray is ONE row of 36 pt thumbnails and the
    /// duplicates line is dropped (the count stays); the levels drop the least important lines first (never the chip, never the tools).
    private func dockLevelV2(_ level: Int, _ s: ComposerStatus, _ proxy: ScrollViewProxy) -> some View {
        VStack(spacing: Theme.Space.s) {
            if level <= 3, !attachItems.isEmpty { dock }
            if level <= 2, dupVisible, V2Layout.tray(keyboardOpen: keyboardUp).showDuplicates, let note = TrayIdentities.note(duplicatesTotal) {
                Text(note).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).frame(maxWidth: .infinity, alignment: .leading).accessibilityAddTraits(.updatesFrequently).accessibilityIdentifier("duplicatesNote").transition(.opacity)
            }
            if level <= 3, showsSuggestionRow { suggestionRow }
            TemplateDock(level: level, create: create, offeredLink: !locked && !form.hasDeck && !create.deck.isActive, uploading: attachBusy, onAdd: addForSlot, onChange: changeThis)      // Templates (R387): nothing is drawn unless the server lists them; the strip and what is missing stay at every level
            if level <= 1 { calmLine; estimateLine }
            statusLine(s)
            VStack(alignment: .leading, spacing: Theme.Space.s) {
                if level <= 1, let line = create.lookNotice {
                    Text(line).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true).accessibilityIdentifier("lookNotice").transition(.opacity)
                }
                if level <= 1, !coachSeen, create.caps.fromServer, !keyboardUp {      // the one-time line under the suggestions (dismissible; nothing moves)
                    HStack(spacing: Theme.Space.s) {
                        Text(tr("v2.coach")).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true)
                        Spacer(minLength: Theme.Space.xs)
                        Button(tr("v2.coach_dismiss")) { CreateV2Flag.markCoachSeen(); coachSeen = true }.buttonStyle(TextButtonStyle()).accessibilityIdentifier("v2CoachDismiss")
                    }
                    .accessibilityIdentifier("v2Coach")
                }
                V2SummaryChip(summary: create.v2SummaryText, enabled: !dictation.isListening) { openSettings() }
                if level <= 1 {
                    ExperimentalLine(look: form.lookChoice.look, looks: create.caps.looks, experimental: create.caps.experimentalLooks)      // R275: one calm line while an experimental look is chosen
                    RefundUsedLine(look: form.lookChoice.look, experimental: create.caps.experimentalLooks, local: model.refundUsed)      // R277
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            toolRow(s, proxy)
            if level <= 1 { costCaption(s) }
        }
    }

    /// Photos or a clip are still being prepared or going up: no template is suggested meanwhile.
    private var attachBusy: Bool { create.photos.loading > 0 || create.clips.entries.contains { switch $0.phase { case .ready, .failed: false; default: true } } }

    /// A dashed slot tile ("A video of you talking"): the one attach control opens, a presentation through Files.
    private func addForSlot(_ slot: TplSlot) {
        focused = false; Haptics.play(.selection)
        if slot.kind == "deck" { openFiles() } else { create.photos.clearNotice(); showingPhonePicker = true }
    }

    /// A "Change this" row of the template strip: the settings sheet opens at that setting's section.
    private func changeThis(_ field: String) { create.settingsJump = TemplateRules.sectionOf(field); openSettings() }

    private func openSettings() {
        focused = false; Haptics.play(.selection)
        CreateV2Flag.markCoachSeen(); coachSeen = true
        guard create.caps.fromServer else { Haptics.play(.warning); Task { await create.loadCapabilities(userID: model.userID) }; return }
        create.dismissLookNotice(); create.showSettings = true
    }

    /// R363: "N duplicates skipped" shows for a few seconds after a repeat was skipped, never while the keyboard is open (the count stays on the tray).
    private func showDuplicates(_ more: Bool) {
        guard v2, more else { return }
        dupVisible = true; dupTask?.cancel()
        dupTask = Task { try? await Task.sleep(for: .seconds(V2Layout.duplicatesSeconds)); if !Task.isCancelled { withAnimation(reduceMotion ? nil : Theme.Motion.select) { dupVisible = false } } }
    }

    /// The suggestion chips as ONE row (44 pt chips), only while the prompt is empty (the same rule as the examples before): in the dock, between the tray and the chip, so nothing hides behind the thumbnails.
    private var showsSuggestionRow: Bool { (showsExamples || showsMediaExamples) && V2Layout.showSuggestions(promptEmpty: form.text.isEmpty, typing: typingTarget != nil, listening: dictation.isListening, locked: locked) }

    private var suggestionRow: some View {
        let chips: [(title: String, text: String)] = showsMediaExamples ? CreateAttach.exampleKeys.prefix(3).map { (tr($0), tr($0)) } : ExamplePrompt.all.prefix(3).map { ($0.label, $0.text) }
        return ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: Theme.Space.s) {
                ForEach(Array(chips.enumerated()), id: \.offset) { _, c in
                    SparkleChip(title: c.title, identifier: "createExample", hint: tr("videos.fills_in_the_description_it")) { Haptics.play(.selection); typeIn(c.text) }
                }
            }
        }
        .scrollClipDisabled()
        .accessibilityElement(children: .contain).accessibilityLabel(tr("v2.suggestions")).accessibilityIdentifier("v2Suggestions").transition(.opacity)
    }

    private func dockLevelV1(_ level: Int, _ s: ComposerStatus, _ proxy: ScrollViewProxy) -> some View {
        VStack(spacing: Theme.Space.s) {
            if level <= 3, !attachItems.isEmpty { dock }
            if level <= 1 { calmLine; estimateLine }
            statusLine(s)
            if level <= 2 {
                VStack(alignment: .leading, spacing: Theme.Space.s) {
                    if level <= 1, let line = create.lookNotice {      // the look was changed for the person (photos sent it back to Auto): said right above the pill it is about
                        Text(line).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true).accessibilityIdentifier("lookNotice").transition(.opacity)
                    }
                    pills
                    if level <= 1 {
                        ExperimentalLine(look: form.lookChoice.look, looks: create.caps.looks, experimental: create.caps.experimentalLooks)      // R275: one calm line while an experimental look is chosen
                        RefundUsedLine(look: form.lookChoice.look, experimental: create.caps.experimentalLooks, local: model.refundUsed)      // R277: after the one-time refund is used, said the first few times (never asked)
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
            }
            toolRow(s, proxy)
            if level <= 1 { costCaption(s) }
        }
    }

    /// Points the prompt must keep above the bar while typing: three lines at the current text size, plus the page's own padding.
    /// R357: the suggestion chips sit under the prompt: with them on screen the room also holds one row of them, so the bar's levels drop their extras (the thumbnails row first) instead of covering the chip.
    private var promptRoom: Double { promptLine * 3 + Theme.Space.l * 2 + (!v2 && (showsExamples || showsMediaExamples) ? Theme.minTouch + Theme.Space.xs + Theme.Space.l : 0) }
    /// The most the bar may take while the keyboard is up (nil: no keyboard, no limit). Its own padding is taken off.
    private var barBudget: Double? { keyboardTopY.map { $0 - topBarBottom - promptRoom - Theme.Space.s - Theme.Space.m } }
    /// Lines the field shows before it scrolls inside itself, so the caret line is always inside the page above the bar (never fewer than three).
    private var promptLines: Int {
        guard keyboardTopY != nil, barTopY.isFinite else { return DictationFollow.usualLines }
        return min(DictationFollow.usualLines, max(3, Int((barTopY - topBarBottom - Theme.Space.l * 2) / promptLine)))
    }

    // MARK: the attached area, the one calm line and the time (R252)

    private var dock: some View {
        AttachDock(items: attachItems, create: create, library: Dictionary(model.composerLibrary.map { ($0.id, $0) }, uniquingKeysWith: { a, _ in a }), cap: capNumber, locked: locked,
                   onOpenGrid: { id in focused = false; gridAnchor = id; showingGrid = true },
                   onRetry: { item in if item.origin == .phonePhoto { create.photoQueue.retry(item.id) } else if item.origin == .phoneVideo { create.retryVideo(item.id) } },
                   onUseMobileData: { Haptics.play(.selection); UploadCenter.shared.gate.useMobileData() },
                   onRetryAll: { create.photoQueue.retryAll(); create.retryAllVideos() },
                   thumb: v2 ? V2Layout.tray(keyboardOpen: keyboardUp).thumb : 64,
                   menu: { photoMenuItems })
    }

    /// ONE calm line at most, never red or yellow, never blocking Create: the price could not be had (where the server needs it), a plan limit, or "That's a lot for 2 min. Some won't make it in." with its one tap.
    @ViewBuilder private var calmLine: some View {
        if let text = QuoteRules.limitText(limit), limitIsPlan {      // R340: a plan limit only; "you need N credits" is never said before the review
            calm(text, id: "limitLine", action: limitCanUpgrade ? tr("cx.see_plans") : nil, actionID: "seePlans") { model.requestCredits = true }
        } else if case .tooMuch(let m, let use) = fit {
            calm(QuoteRules.fitText(forMinutes: m), id: "fitLine", action: use.map { QuoteRules.fitUseLabel($0) }, actionID: "fitUse") { if let use { create.form.setMinutes(use); Haptics.play(.selection) } }
                .onAppear { UIAccessibility.post(notification: .announcement, argument: QuoteRules.fitText(forMinutes: m)) }
        } else if create.autoOn {      // R283: only when there is nothing else to say (one calm line at most): what Auto does, or the one thing that held it back
            Text(AutoLength.note(create.quoteView.result, planMaxMinutes: create.quoteView.result?.limits?.maxMinutes)).font(.role(.subhead)).foregroundStyle(Theme.textSecondary)
                .fixedSize(horizontal: false, vertical: true).accessibilityIdentifier("autoNote")
        }
    }

    private var limit: QuoteRules.Limit { QuoteRules.limit(price, balanceLocal: balance) }
    private var limitIsPlan: Bool { if case .planItems = limit { true } else if case .message = limit { true } else { false } }
    private var limitCanUpgrade: Bool { switch limit { case .planItems(_, _, let u): u; case .message(_, let u): u; default: false } }
    private var fit: QuoteRules.Fit {
        guard !form.hasDeck else { return .none }
        let dismissed = create.fitDismissedFor
        let allowed: (Double) -> Bool = { m in create.caps.lengthPresets.contains { abs($0 - m) < 1e-9 } }
        return QuoteRules.fit(price, minutes: create.effectiveMinutes, dismissedFor: dismissed, lengthAllowed: allowed)
    }

    private func calm(_ text: String, id: String, action: String?, actionID: String, perform: @escaping () -> Void) -> some View {
        HStack(alignment: .center, spacing: Theme.Space.m) {
            Text(text).font(.role(.subhead)).foregroundStyle(Theme.text).fixedSize(horizontal: false, vertical: true).accessibilityIdentifier(id)
            Spacer(minLength: Theme.Space.xs)
            if let action { FixChip(title: action, action: perform).accessibilityIdentifier(actionID) }
        }
        .padding(Theme.Space.m).frame(maxWidth: .infinity, alignment: .leading)
        .background(Theme.surface, in: RoundedRectangle(cornerRadius: Theme.Radii.field, style: .continuous))
        .accessibilityElement(children: .contain)
    }

    /// "Takes about 12 min. You can leave the app." One value from the server's `eta.high`, only from 3 minutes.
    @ViewBuilder private var estimateLine: some View {
        if let line = CreateAttach.estimateLine(maxSeconds: QuoteRules.etaSeconds(price)) {
            Text(line).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).frame(maxWidth: .infinity, alignment: .leading).fixedSize(horizontal: false, vertical: true)
                .accessibilityIdentifier("etaLine")
        }
    }

    /// The tools (48 pt high) and Create. One row while it fits: photos, mic, Options on the left, Create at the trailing end (mic stays far from Create: a
    /// mis-tap next to it would spend credits). At accessibility text sizes, or where the row does not fit, Create drops to its own full-width row.
    @ViewBuilder private func toolRow(_ s: ComposerStatus, _ proxy: ScrollViewProxy) -> some View {
        if typeSize.isAccessibilitySize { twoRows(s, proxy) }
        else { ViewThatFits(in: .horizontal) { oneRow(s, proxy); twoRows(s, proxy) } }
    }

    private func oneRow(_ s: ComposerStatus, _ proxy: ScrollViewProxy) -> some View {
        HStack(spacing: Theme.Space.xs) { tools; middle; createButton(s, proxy, full: false) }
    }

    private func twoRows(_ s: ComposerStatus, _ proxy: ScrollViewProxy) -> some View {
        VStack(spacing: Theme.Space.s) {
            HStack(spacing: Theme.Space.xs) { tools; middle }
            createButton(s, proxy, full: true)
        }
    }

    /// Photos, mic, Options. While listening the mic is a filled Stop and the other two are off; Options keeps only its icon to leave room for "Listening…".
    private var tools: some View {
        HStack(spacing: Theme.Space.xs) {
            photoButton.disabled(dictation.isListening)
            mic
            if !v2 { optionsButton(labelled: !dictation.isListening).disabled(dictation.isListening) }
        }
    }

    /// The flexible middle of the tool row: empty, or "Listening…" centred between the tools and Create.
    @ViewBuilder private var middle: some View {
        Spacer(minLength: Theme.Space.xs)
        if dictation.isWorking {
            Text(tr("better.working")).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).lineLimit(1).minimumScaleFactor(0.8).layoutPriority(-1).accessibilityIdentifier("betterWorkingHint").transition(.opacity)
            Spacer(minLength: Theme.Space.xs)
        } else if dictation.isListening {
            Text(tr("composer.listening")).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).lineLimit(1).minimumScaleFactor(0.8).layoutPriority(-1).accessibilityIdentifier("listeningHint").transition(.opacity)
            Spacer(minLength: Theme.Space.xs)
        }
    }

    /// The sliders icon with its word: quality, subtitles, language and the format tiles (the platform and the look are pills).
    private func optionsButton(labelled: Bool) -> some View {
        Button { focused = false; create.showMore = true } label: {
            HStack(spacing: 2) {
                IconButtonFace(symbol: "slider.horizontal.3")
                if labelled { Text(tr("create.options")).font(.role(.subhead, weight: .medium)).foregroundStyle(Theme.text).lineLimit(1).padding(.trailing, Theme.Space.s) }
            }
        }
        .buttonStyle(.plain)
        .accessibilityLabel(tr("create.options")).accessibilityIdentifier("moreOptions")
    }

    /// The ONE primary action: a compact pill, 48 pt high (52 on its own row), 112 pt wide at least, "Create", a bolt and the price as one unit.
    /// Inactive (nothing to send yet): an opaque fill, the secondary label, no shadow; it still takes the tap and says what is missing.
    private func createButton(_ s: ComposerStatus, _ proxy: ScrollViewProxy, full: Bool) -> some View {
        // R340: Create shows no credit number and never guesses one: the credits come from the first review (the confirmation card). Only a balance of zero turns the button into "Get credits".
        let needsCredits = status.kind == .noCredits
        let inactive = !s.canSend && !needsCredits
        return Button {
            if needsCredits { Haptics.play(.selection); model.requestCredits = true; return }
            tapCreate(status, proxy)
        } label: {
            HStack(spacing: 6) {
                Text(needsCredits ? tr("cx.get_credits") : tr("create.create_video")).lineLimit(1).fixedSize()
                if waitingForClips, !needsCredits { ProgressView().controlSize(.small).tint(Theme.onPrimary).accessibilityHidden(true) }
            }
        }
        .buttonStyle(PrimaryButtonStyle(fullWidth: full, looksDisabled: inactive, height: full ? 52 : 48, minWidth: full ? nil : 112, calm: true))
        .modifier(Morph(on: !reduceMotion, namespace: morph))
        .accessibilityLabel(needsCredits ? tr("cx.get_credits") : tr("create.create_video"))
        .accessibilityValue(!inactive ? tr("create.confirm.ready") : tr("create.not_ready", explanation(s)))
        .accessibilityHint(!inactive ? tr("create.starts_video") : tr("create.tells_missing"))
        .accessibilityIdentifier("sendButton")
    }

    /// What is missing, in words (the empty prompt has no line of its own until it is asked for).
    private func explanation(_ s: ComposerStatus) -> String { s.kind == .price ? tr("create.describe_to_continue") : s.message }

    /// The live capsule: what is happening in three words, a turning ring, and Cancel as the only control (while cancelling is still honest).
    private var waiting: some View {
        VStack(spacing: Theme.Space.s) {
            HStack(spacing: Theme.Space.m) {
                Image(systemName: "sparkle").font(.role(.headline)).foregroundStyle(scheme == .dark ? Theme.live : Theme.gradientEnd).accessibilityHidden(true)
                VStack(alignment: .leading, spacing: 1) {
                    Text(capsuleTitle).font(.role(.headline)).foregroundStyle(Theme.text).accessibilityIdentifier("capsuleTitle")
                    Text(capsuleSub).font(.role(.caption)).foregroundStyle(Theme.textSecondary)
                }
                .fixedSize(horizontal: false, vertical: true)
                Spacer(minLength: Theme.Space.s)
                LiveSpinner()
            }
            .padding(.horizontal, 22).padding(.vertical, Theme.Space.s).frame(maxWidth: .infinity, minHeight: 64)
            .background(Theme.surface, in: Capsule())
            .overlay(LiveRing(shape: Capsule(), lineWidth: 2))
            .modifier(Morph(on: !reduceMotion, namespace: morph))
            .elevation(3)
            .accessibilityElement(children: .combine).accessibilityLabel(capsuleTitle).accessibilityValue(capsuleSub).accessibilityAddTraits(.updatesFrequently).accessibilityIdentifier("createCapsule")
            Button { stopChecking() } label: {       // the text colour on an opaque capsule: readable on the aura in both appearances
                Text(tr("common.cancel")).font(.role(.headline, weight: .medium)).foregroundStyle(Theme.text).padding(.horizontal, Theme.Space.xxl).frame(minWidth: 120, minHeight: Theme.minTouch)
                    .background(Theme.surface, in: Capsule()).contentShape(Capsule())
            }
            .buttonStyle(.plain)
            .opacity(capsule.canCancel ? 1 : 0).disabled(!capsule.canCancel).accessibilityHidden(!capsule.canCancel)
            .accessibilityIdentifier("checkingCancel")
        }
        .padding(.bottom, Theme.Space.s)
    }

    private var capsuleTitle: String { capsule.phase == .starting ? tr("create.starting_your_video") : tr("create.checking_your_request") }
    private var capsuleSub: String { capsule.phase == .starting ? tr("create.starting_sub") : capsule.isSlow ? tr("create.checking_slow") : tr("create.checking_sub") }

    /// What the status line says, or nil while the screen is quiet: only a real problem, or (for a few seconds) what a tap on the inactive Create asked for.
    private func statusText(_ s: ComposerStatus) -> String? {
        if let error = create.startError, s.canSend { return error }
        switch s.kind {
        case .ready, .sending: return nil
        case .price: return explaining ? tr("create.describe_to_continue") : nil
        case .dictating: return explaining ? s.announcement : nil
        default: return s.message
        }
    }

    /// One line above the pills, only when it says something: what is missing, what went wrong (with its one-tap fix). Never a standing helper.
    @ViewBuilder private func statusLine(_ s: ComposerStatus) -> some View {
        if let text = statusText(s) {
            Group {
                if let error = create.startError, s.canSend {
                    Label(error, systemImage: "exclamationmark.circle").font(.role(.footnote, weight: .medium)).foregroundStyle(Theme.text).multilineTextAlignment(.leading).fixedSize(horizontal: false, vertical: true)
                        .labelStyle(DangerMarkLabel()).accessibilityIdentifier("startError")
                } else {
                    HStack(spacing: Theme.Space.s) {
                        Image(systemName: s.isProblem && s.kind != .tooShort ? "exclamationmark.circle" : "info.circle").font(.role(.footnote, weight: .semibold)).foregroundStyle(tint(s)).accessibilityHidden(true)
                        Text(text).font(.role(.footnote, weight: .medium)).foregroundStyle(Theme.text).fixedSize(horizontal: false, vertical: true)
                            .modifier(Shake(travel: reduceMotion ? 0 : 4, value: shake))
                            .accessibilityIdentifier(unaffordable ? "notEnoughCredits" : s.kind == .photoHint ? "photoCapacityHint" : "costLine")
                        Spacer(minLength: Theme.Space.xs)
                        if let fix = s.fix { FixChip(title: fix.title) { applyFix(fix) }.accessibilityIdentifier("fixChip") }
                    }
                    .padding(.horizontal, flash ? 6 : 0).background(flash ? Theme.warningContainer : .clear, in: RoundedRectangle(cornerRadius: 10, style: .continuous))
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading).frame(minHeight: 18)
            .accessibilityElement(children: .contain).accessibilityIdentifier("statusLine")
            .transition(.opacity)
        }
    }

    /// R340: a fact about the wallet, never about this video: "N credits left" only when the balance is 2 or less. (No guessed number, no first-run "2 credits. You have 11.")
    @ViewBuilder private func costCaption(_ s: ComposerStatus) -> some View {
        let calm = s.kind == .ready || s.kind == .price || (s.kind == .tooShort && !form.hasContent)
        if calm, let balance, balance > 0, balance <= 2 {
            HStack(spacing: 3) {
                Image(systemName: "bolt.fill").font(.role(.caption)).accessibilityHidden(true)
                Text(tr("create.credits_left", balance)).font(.role(.caption)).monospacedDigit()
            }
            .foregroundStyle(Theme.textSecondary).frame(maxWidth: .infinity, alignment: .trailing)
            .accessibilityElement(children: .ignore).accessibilityLabel(tr("create.credits_left", balance)).accessibilityIdentifier("costCaption")
            .transition(.opacity)
        }
    }

    private var showsPrice: Bool { create.deckComposer == .none || create.deckComposer == .ready }

    private func tint(_ s: ComposerStatus) -> Color { s.kind == .tooLong ? Theme.danger : (s.isProblem && s.kind != .tooShort) ? Theme.warning : Theme.textSecondary }

    private func applyFix(_ fix: ComposerStatus.Fix) {
        switch fix {
        case .useMinutes(let m, _): create.form.setMinutes(m); Haptics.play(.selection)
        case .addCredits: model.requestCredits = true
        }
    }

    /// Create was tapped while videos were still being prepared: when they are ready it goes by itself (nothing is asked, nothing is lost); a video that failed ends the wait and says so.
    private func resumeWaiting(_ decision: CreateHold.Decision) {
        switch decision {
        case .hold: break
        case .go: waitingForClips = false; if let proxyTap { proxyTap() }
        case .remove: waitingForClips = false; Haptics.play(.warning); create.startError = tr("vclip.remove_to_create"); UIAccessibility.post(notification: .announcement, argument: tr("vclip.remove_to_create"))
        }
    }

    private func tapCreate(_ s: ComposerStatus, _ proxy: ScrollViewProxy) {
        proxyTap = { tapCreate(self.status, proxy) }
        if locked { return }
        finishTyping()
        guard s.canSend else {
            Haptics.play(.warning)
            withAnimation(.linear(duration: 0.28)) { shake += 1 }
            withAnimation(Theme.Motion.press) { flash = true; explaining = true }
            Task { try? await Task.sleep(for: .milliseconds(450)); withAnimation(Theme.Motion.select) { flash = false } }
            Task { try? await Task.sleep(for: .seconds(4)); withAnimation(Theme.Motion.select) { explaining = false } }
            UIAccessibility.post(notification: .announcement, argument: s.kind == .tooShort || s.kind == .price ? tr("create.describe_to_continue") : s.announcement)
            if s.kind == .tooShort || s.kind == .price { withAnimation { proxy.scrollTo("prompt", anchor: .top) }; focused = true }
            return
        }
        // Templates (R387): a chosen template still missing its recording, photos or presentation, or holding an unreplaced [blank], asks nothing and charges nothing: its one line is already on screen
        if let block = create.templateBlock { Haptics.play(.warning); UIAccessibility.post(notification: .announcement, argument: TemplateWords.blockLine(block)); return }
        if waitingForClips { waitingForClips = false; Haptics.play(.selection); return }      // a second tap while it waits for the videos: not now after all
        // Only ready clips are sent: one that is not must never vanish from the video silently. Create waits (it goes by itself when they are ready) or asks, nothing is lost.
        // R315: the same holds while a picked video is still being handed over by the system. A WHOLE video that is still uploading does not hold the screen: it goes with the saved request, which
        // sends generate when the video is ready.
        switch create.createDecision {
        case .hold: Haptics.play(.selection); waitingForClips = true; return
        case .remove: Haptics.play(.warning); create.startError = tr("vclip.remove_to_create"); UIAccessibility.post(notification: .announcement, argument: tr("vclip.remove_to_create")); return
        case .go: break
        }
        // R269: the first Create asks permission to send the request to AI services (once; docs/AI_CONSENT_AND_REPORT_2026-11-30.md). Not now: nothing is sent and Create stays as it is; it asks again next time.
        guard model.aiConsent.isGranted else {
            Task { if await model.requestAIConsent() { tapCreate(self.status, proxy) } }
            return
        }
        // R192: a My media video never holds Create back: it is sent as {id, start, sound} and the server prepares the cut after it has accepted the request
        dictation.cancel(); focused = false; explaining = false      // R340: the tap itself is silent; the "send" feeling comes when the work really starts
        create.create(mediaCount: totalPhotos, libraryMedia: LibraryAttach.mediaIDs(model.composerLibrary), submit: start)
        if capsule.canCancel { UIAccessibility.post(notification: .announcement, argument: tr("create.checking_your_request")) }
    }

    /// The request is cleared (or confirmed): the capsule says "Starting your video" and the request goes out. The screen closes onto the Making card when the
    /// server has taken it (or when photos still have to go up: the card shows that); if it could not be started, the form is back with everything in it.
    private func start(_ brief: [String: String]?) {
        create.stage = .form
        guard create.beginStart() else { return }
        Haptics.play(.send)
        UIAccessibility.post(notification: .announcement, argument: tr("create.starting_your_video"))
        board.commit(create: create)      // a removal still in its Undo window is final now
        let waits = create.deck.ready == nil ? (create.whole?.waits(sound: create.soundOfVideos) ?? []) : []      // R315: every whole phone video of the draft; the saved request sends generate when all are ready
        let uploads = !create.photos.items.isEmpty || !waits.isEmpty
        // R197 / R194: the request carries only what applies to the chosen look; the toggle is explicit (true or false) when it was shown
        let options = OptionsRules.forRequest(create.effectiveOptions, caps: create.caps.looks, attached: attached, ownMediaAttached: ownMediaAttached, ownMediaOnly: OwnMediaPreference.isOn())
        let id = model.submit(brief: form.text, options: options, photos: create.photos.items.map(\.data), meta: create.photos.items.map(\.meta), photoServerIDs: create.photos.items.map { create.photoQueue.readyID($0.id) }, priceToken: create.startToken, libraryMedia: model.composerLibrary.map(\.id), libraryChoices: create.libraryClips.choices(), intake: brief,
                              deckID: create.deck.ready == nil ? nil : create.deck.deckID, deckName: create.deck.fileName, sendsMinutes: form.sendsDeckMinutes, held: true, dictationIDs: dictation.ids.list, clipIDs: create.deck.ready == nil ? create.clips.readyIDs : [], documents: create.docRefs, documentName: create.docActive ? create.docTitleName : nil, restore: create.restoreSnapshot(library: model.composerLibrary), replacing: create.replacesPending, waits: waits)
        Task {
            switch await model.startOutcome(id, wait: uploads ? .milliseconds(900) : .seconds(8), minimum: .milliseconds(900)) {
            case .accepted, .handedOff:
                model.releaseStart(id); dictation.clearIDs()      // those clips now belong to this video
                create.started(); create.remember()
                create.photos.clearAfterSend(); model.composerLibrary = []; create.clips.clearAfterSend(); create.libraryClips.clear(); create.whole?.clearAfterSend()
                create.deck.consume(); create.form.clearDeck(); create.consumeDoc()
                create.form.text = ""
                dismiss()
            case .failed(let message):
                if model.heldPriceChanged.removeValue(forKey: id) != nil {      // 409 price_changed (R340 3.8): nothing was charged and no row exists. Review again silently; the new number shows in the same confirmation. Never an error text with the number.
                    model.abandonStart(id)
                    create.refreshQuote()
                    if create.reReview() { return }
                    create.startFailed(tr("create.confirm.recheck_failed")); Haptics.play(.warning)
                    UIAccessibility.post(notification: .announcement, argument: tr("create.confirm.recheck_failed"))
                    return
                }
                model.abandonStart(id)
                if let t = model.heldTemplate.removeValue(forKey: id) { create.templateFailed(code: t.code, text: t.message, showLine: false) }      // the server refused the template (the sentence below is its own); a choice that cannot be used is dropped
                create.startFailed(message); Haptics.play(.warning)
                UIAccessibility.post(notification: .announcement, argument: message)
            case .refused(let problem):
                model.abandonStart(id)
                create.startRefused(message: problem.message, paused: problem.paused, retryAfter: problem.retryAfter)
            }
        }
    }

    /// The X: nothing typed (library photos do not count: they are still ticked in Media) closes at once and the next Create starts empty.
    private func cancel() {
        if capsule.canCancel { stopChecking(); return }
        if locked { return }
        finishTyping()
        // Closing never asks: a sentence, photos or a presentation stay as a draft and are there when Create opens again.
        // Nothing typed (library photos alone do not count: they are still ticked in Media): the next Create starts empty.
        dictation.cancel(); typing?.cancel(); create.cancelCheck()
        if !create.hasEdits { model.composerLibrary = [] }
        dismiss()
    }
    /// Cancel during the request check: the call is dropped (a late answer is ignored, nothing is sent) and the form is back exactly as it was.
    private func stopChecking() {
        create.cancelCheck(); Haptics.play(.selection)
        UIAccessibility.post(notification: .announcement, argument: tr("create.check_cancelled"))
    }

}

/// R363: what the redesign adds around the screen, as one modifier (the screen's `body` is already as big as the compiler takes): the ONE Video settings sheet, what is attached told to the model, and the
/// short "N duplicates skipped" line.
struct V2Env: Equatable { var own: Bool; var video: Bool; var videos = 0; var items = 0 }
private struct V2Hooks: ViewModifier {
    @Bindable var create: CreateModel
    let attached: LookRules.Attached
    let ownMediaAttached: Bool
    let env: V2Env
    let duplicates: Int
    let showDuplicates: (Bool) -> Void

    func body(content: Content) -> some View {
        content
            .sheet(isPresented: $create.showSettings) {
                VideoSettingsSheet(create: create, attached: attached, ownMediaAttached: ownMediaAttached)
            }
            .sheet(isPresented: $create.showTemplates) { TemplateGallerySheet(create: create) }
            .onChange(of: env, initial: true) { _, e in create.v2Env = CreateModel.V2Env(ownAttached: e.own, video: e.video, videos: e.videos, items: e.items) }
            .onChange(of: duplicates) { old, new in showDuplicates(new > old) }
    }
}

/// The soft light behind the live capsule (decoration only).
struct Aura: View {
    @Environment(\.colorScheme) private var scheme
    var body: some View {
        ZStack {
            Circle().fill(Theme.gradientEnd.opacity(0.42)).frame(width: 340, height: 340).offset(x: -110, y: 40)
            Circle().fill(Theme.live.opacity(0.26)).frame(width: 300, height: 300).offset(x: 120, y: 10)
            Circle().fill(Theme.gradientStart.opacity(0.5)).frame(width: 380, height: 380).offset(y: 170)
        }
        .blur(radius: 60).opacity(scheme == .dark ? 0.55 : 0.8)
        .frame(maxWidth: .infinity, maxHeight: 420, alignment: .bottom).clipped()
        .allowsHitTesting(false).accessibilityHidden(true)
    }
}

/// A line that went wrong: the mark is in the danger colour, the words stay in the text colour (state is never colour alone).
struct DangerMarkLabel: LabelStyle {
    func makeBody(configuration: Configuration) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: 6) { configuration.icon.foregroundStyle(Theme.danger); configuration.title }
    }
}

/// The Create pill and the live capsule are one shape that springs from one to the other. Reduce Motion: no travel, the two simply cross-fade.
private struct Morph: ViewModifier {
    let on: Bool
    let namespace: Namespace.ID
    func body(content: Content) -> some View {
        if on { content.matchedGeometryEffect(id: "cta", in: namespace) } else { content }
    }
}


/// R371: the ONE Files picker of Create and the "which should we use?" question. ONE `.fileImporter` for both doors (two on one view clash): "Files (photos, videos, presentations)" of the attach menu takes
/// pictures, videos and the presentation types and routes each file BY TYPE (`AttachRoute`); "Choose a different file" on the presentation card takes presentations only.
private struct FilesDoor: ViewModifier {
    @Binding var showing: Bool
    @Binding var any: Bool
    @Binding var mixed: CreateView.MixedPick?
    let types: [UTType]
    let onFiles: ([URL]) -> Void
    let onDeck: (URL) -> Void
    let onFailure: (Bool) -> Void
    let useDeck: (URL) -> Void
    let useMedia: ([URL]) -> Void

    func body(content: Content) -> some View {
        content
            .fileImporter(isPresented: $showing, allowedContentTypes: types, allowsMultipleSelection: any) { result in
                let wasAny = any; any = false
                switch result {
                case .success(let urls): if wasAny { onFiles(urls) } else if let url = urls.first { onDeck(url) }
                case .failure(let e): if (e as? CocoaError)?.code != .userCancelled { onFailure(wasAny) }
                }
            }
            .alert(tr("deck.one_mixed"), isPresented: Binding(get: { mixed != nil }, set: { if !$0 { mixed = nil } })) {      // an alert, not a dialog: two plain choices
                Button(tr("deck.one_use_deck")) { if let m = mixed { mixed = nil; useDeck(m.deck) } }
                Button(tr("deck.one_use_media")) { if let m = mixed { mixed = nil; useMedia(m.media) } }
            }
    }
}
