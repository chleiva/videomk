import AVKit
import Photos
import CoreTransferable
import SwiftUI
import UniformTypeIdentifiers
import VideoMKCore

/// One video. While it is being made this is the Making screen (`phone_4_making`): the scene being built shown large, the film strip filling, one live
/// line, the narration line, one switch. Once it is ready it is the player (`phone_5_player`): Share is the one labelled primary; Save, Edit, Info and
/// More are quiet icons; the end card offers Replay and New video; "Make another" opens Create with the same sentence and one choice changed.
struct VideoDetailView: View {
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    @Environment(\.dynamicTypeSize) private var typeSize
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    let videoID: String
    @State private var player: AVPlayer?
    @State private var playbackURL: URL?
    @State private var videoDescription: String?
    @State private var showInfo = false
    @State private var ended = false
    @State private var playbackError: String?
    @State private var editing = false
    @State private var save = SaveState.idle
    @State private var watcher: PlaybackWatcher?
    @State private var showFeedback = false
    @State private var showReport = false          // R269: "Report this video"
    @State private var fixWord: FixWordModel?      // R406: "A word or name is wrong"
    @State private var fixStarted = false          // a fix was confirmed: the new version is read again when the sheet closes
    @State private var showShare = false           // R349: the share sheet (Share link, Share video file, Download)
    @State private var wasMaking = false          // this screen watched the video being made: when it is ready it starts by itself (the reveal)
    @State private var firstReveal = false        // R196: the first video of the person is being revealed (full screen, sound, a gentle haptic); once
    @State private var revealCover = false
    @State private var delivery: DeliveryView?     // slice 5: "What we did with your request" (nil: no record, no section)
    @State private var recordingLed = false        // R481: the server says this is a recording-led video (Make shorts may be offered)
    @State private var reuse: ReuseOffer?           // W3.2: the server's offer of the same video in another shape or language (nil: the chips stay the shortcut)
    @State private var shortsOn = false             // W3.3: the server offers "Make shorts" for this video
    @State private var reuseAsk: ReuseAsk?
    @State private var showShorts = false
    struct ReuseAsk: Identifiable { let kind: ReuseOffer.Kind; let wanted: String; var id: String { kind.rawValue + wanted } }

    enum SaveState { case idle, saving, saved, failed }

    private var video: VideoItem? { model.video(videoID) }
    private var isRunning: Bool { video?.status.isRunning == true }

    var body: some View {
        VStack(spacing: 0) {
            TopBar(title: nil, leading: { IconButton(symbol: "chevron.left", label: tr("common.back"), identifier: "backButton") { dismiss() } }, trailing: {
                // Making: More holds the way out. Cancel stops the video and gives the credits of this attempt back.
                if isRunning, let video {
                    Menu {
                        Button(role: .destructive) { model.cancelVideo(video) } label: { Label(tr("making.cancel_video"), systemImage: "xmark.circle") }.accessibilityIdentifier("cancelVideo")
                    } label: { IconButtonFace(symbol: "ellipsis") }
                        .disabled(model.cancelling.contains(video.id)).accessibilityLabel(tr("media.more")).accessibilityIdentifier("makingMore")
                }
            })
            ScrollView {
                if let video {
                    VStack(alignment: .leading, spacing: 0) {
                        switch video.status {
                        case .complete: playerSection(video).transition(.opacity)
                        case .running: makingSection(video).padding(.horizontal, Theme.gutter).transition(.opacity)
                        // the same card as in the list (the title says which video; one word for each idea), with Try again and Remove
                        case .failed:
                            FailedVideoCard(video: video, onPage: true, onRemove: { dismiss(); model.deleteVideo(video) })
                                .padding(.horizontal, Theme.gutter).padding(.top, Theme.Space.s).accessibilityIdentifier("failedPage")
                        case .cancelled:
                            FailedRow(title: model.cardInfo(video).title, message: tr("videos.credits_back"), retry: video.canRetry == false || model.retrying.contains(video.id) ? nil : { model.tryAgain(video) }, onRemove: { dismiss(); model.deleteVideo(video) }, cancelled: true, onPage: true)
                                .padding(.horizontal, Theme.gutter).padding(.top, Theme.Space.s).accessibilityIdentifier("cancelledPage")
                        case .rejected:
                            RejectedCard(video: video, onPage: true, onRemove: { dismiss(); model.deleteVideo(video) })
                                .padding(.horizontal, Theme.gutter).padding(.top, Theme.Space.s).accessibilityIdentifier("rejectedPage")
                        }
                    }
                    .frame(maxWidth: 640).frame(maxWidth: .infinity)
                    .animation(reduceMotion ? Theme.Motion.fade : Theme.Motion.reveal, value: video.status == .complete)
                } else {
                    VideosSkeleton().padding(.horizontal, Theme.gutter).padding(.top, Theme.Space.s)
                }
            }
            .scrollBounceBehavior(.basedOnSize)
        }
        // at the largest text sizes the switch is part of the page (it scrolls after the narration line instead of covering it)
        .safeAreaInset(edge: .bottom, spacing: 0) {
            VStack(spacing: 0) {
                UndoToastHost()         // "Cancelled · 2 credits back"
                if isRunning, !typeSize.isAccessibilitySize { NotifyCard().padding(.horizontal, Theme.gutter).padding(.bottom, Theme.Space.s).frame(maxWidth: 640).transition(.opacity) }
            }
        }
        .background(Theme.background.ignoresSafeArea())
        .toolbar(.hidden, for: .navigationBar)
        .task(id: video?.status) { await loadPlayerIfReady() }
        .task(id: "\(model.hasRunningVideos)-\(model.foregroundEpoch)") { await model.pollWhileRunning() }
        .task(id: "\(isRunning)-\(model.foregroundEpoch)") {            // the video's own status, while this screen watches it being made (asked again at once when the app comes back to the front)
            guard isRunning else { return }
            wasMaking = true
            while !Task.isCancelled { await model.refreshMaking(videoID); try? await Task.sleep(for: .seconds(3)) }
        }
        .onDisappear { player?.pause(); watcher?.stop(); watcher = nil; model.tabBarHidden = false }
        .onAppear { model.tabBarHidden = true }
        .onChange(of: model.isPlayingVideo) { _, playing in if playing { ended = false } }
        .sheet(isPresented: $showInfo) { VideoInfoSheet(description: videoDescription ?? "", look: model.appliedLook(for: videoID), looks: model.createModel.caps.looks, experimental: model.video(videoID)?.experimental == true ? model.createModel.caps.experimentalLooks : nil,
                                                  refund: model.video(videoID).flatMap { ExperimentalRefundRules.view(experimental: $0.experimental, caps: model.createModel.caps.experimentalLooks.refund, video: $0.experimentalRefund, local: model.refundUsed) },
                                                  refundBusy: model.refundBusy, onRefund: { if let v = model.video(videoID) { model.takeRefund(v) } }) }
        .sheet(isPresented: $showFeedback) { FeedbackSheet(composer: model.makeFeedback(.afterVideo)) }
        .sheet(isPresented: $showReport) { ReportSheet(composer: model.makeReport(videoID: videoID)) }
        .sheet(item: $fixWord, onDismiss: {
            guard fixStarted else { return }
            fixStarted = false
            watcher?.stop(); watcher = nil; player = nil; playbackURL = nil      // the fix makes a new version: read the list and the video again
            Task { await model.refresh(); await loadPlayerIfReady() }
        }) { m in FixWordSheet(model: m) }
        .sheet(isPresented: $showShare) {
            if let video {
                ShareSheet(model: model.makeShareLink(videoID: videoID), title: video.displayTitle, playbackURL: playbackURL, owner: video.editable, linkAvailable: model.shareLinkAvailable, saveState: save,
                           onSave: { if let playbackURL { Task { await saveToPhotos(playbackURL, name: video.displayTitle) } } }, onFileShared: { Haptics.play(.shareDone) })
            }
        }
        .fullScreenCover(isPresented: $revealCover, onDismiss: { player?.pause() }) {
            if let player, let video { FirstRevealCover(player: player, portrait: video.isPortrait) }
        }
        .fullScreenCover(isPresented: $editing, onDismiss: {
            watcher?.stop(); watcher = nil; player = nil; playbackURL = nil  // the edit may have published a new version
            Task { await model.refresh(); await loadPlayerIfReady() }
        }) { EditorView(videoID: videoID) }
    }

    // MARK: making

    private func makingSection(_ video: VideoItem) -> some View {
        TimelineView(.periodic(from: .now, by: 1)) { context in
            VStack(spacing: Theme.Space.xl) {
                MakingScreen(snapshot: model.makingSnapshot(for: video, now: context.date))
                if typeSize.isAccessibilitySize { NotifyCard().padding(.bottom, Theme.Space.l) }
            }
        }
    }

    // MARK: ready

    @ViewBuilder private func playerSection(_ video: VideoItem) -> some View {
        Group {
            if let player { InlinePlayer(player: player, landscape: video.aspectRatio >= 1.2).overlay { if ended { endCard(player) } } }
            else if let playbackError {
                VStack(spacing: Theme.Space.m) {
                    Image(systemName: "wifi.exclamationmark").font(.role(.title, weight: .regular)).foregroundStyle(Theme.onMedia.opacity(0.85)).accessibilityHidden(true)
                    Text(playbackError).font(.role(.subhead)).foregroundStyle(Theme.onMedia).multilineTextAlignment(.center)
                    Button(tr("common.try_again")) { Task { await loadPlayerIfReady() } }.buttonStyle(TonalButtonStyle(fullWidth: false)).accessibilityIdentifier("playbackRetry")
                }.frame(maxWidth: .infinity, maxHeight: .infinity).padding()
            } else { Poster(video: video, radius: 0).overlay { ProgressView().tint(Theme.onMedia) } }
        }
        .aspectRatio(video.aspectRatio, contentMode: .fit)
        .frame(maxHeight: video.isPortrait ? 520 : nil)
        .frame(maxWidth: .infinity)
        .background(Theme.mediaInk)
        .clipShape(RoundedRectangle(cornerRadius: Theme.Radii.hero, style: .continuous))
        .padding(.horizontal, Theme.Space.m).padding(.top, Theme.Space.s)
        .onReceive(NotificationCenter.default.publisher(for: .AVPlayerItemDidPlayToEndTime)) { n in
            if let item = n.object as? AVPlayerItem, item === player?.currentItem { withAnimation(Theme.Motion.reveal) { ended = true } }
        }

        VStack(alignment: .leading, spacing: 0) {
            if firstReveal { Text(tr("first.reveal_title")).font(.role(.headline)).foregroundStyle(Theme.primary).padding(.bottom, Theme.Space.xs).accessibilityAddTraits(.isHeader).accessibilityIdentifier("revealTitle") }
            Text(video.displayTitle).textRole(.title).foregroundStyle(Theme.text).fixedSize(horizontal: false, vertical: true).accessibilityAddTraits(.isHeader).accessibilityIdentifier("videoTitle")
            if let caption = caption(video) { Text(caption).font(.role(.footnote)).monospacedDigit().foregroundStyle(Theme.textSecondary).padding(.top, Theme.Space.xs).accessibilityIdentifier("videoCaption") }
            if let line = video.leftOutText { Text(line).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true).padding(.top, Theme.Space.xs).accessibilityIdentifier("leftOutLine") }      // R252: the server's line, once, quiet
            if video.skippedMedia > 0 { Text(tr("videos.made_without", video.skippedMedia)).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).padding(.top, 2).accessibilityIdentifier("madeWithoutDetail") }
            actions(video).padding(.top, 22)
            if let delivery { DeliverySection(view: delivery).padding(.top, Theme.Space.xxl) }
            if save == .failed { Label(tr("detail.save_failed"), systemImage: "exclamationmark.circle").labelStyle(DangerMarkLabel()).font(.role(.footnote)).foregroundStyle(Theme.text).fixedSize(horizontal: false, vertical: true).padding(.top, Theme.Space.m) }
            if let second = FirstRun.secondChip(video, caps: model.createModel.caps, firstIDs: model.firstVideoIDs, secondStarted: model.secondStartedIDs) {
                // R196: the one suggested next video of a first video: the same idea in the other look, one tap (`generate {"from_video"}`); it stands in place of the Make another chips
                SparkleChip(title: tr(second.titleKey), identifier: "secondVideo", hint: tr("first.second_hint")) { Haptics.play(.selection); player?.pause(); model.startSecond(video) { dismiss() } }
                    .opacity(model.startingSecond.contains(video.id) ? 0.5 : 1).padding(.top, Theme.Space.xxl)
            } else { remix(video) }
        }
        .padding(.horizontal, Theme.gutter).padding(.top, 22).padding(.bottom, Theme.Space.xxl)
    }

    /// "1:20 · 1080p": the only metadata under the title.
    private func caption(_ video: VideoItem) -> String? {
        let parts = [video.durationSeconds.map { VideoRow.duration($0) }, video.resolution].compactMap { $0 }
        return parts.isEmpty ? nil : parts.joined(separator: " · ")
    }

    /// The video is over: Replay, or a new video. A scrim over the last frame.
    private func endCard(_ player: AVPlayer) -> some View {
        ZStack {
            Theme.mediaInk.opacity(0.62)
            ViewThatFits(in: .horizontal) {
                HStack(spacing: 14) { replayButton(player); newVideoButton }
                VStack(spacing: Theme.Space.m) { newVideoButton; replayButton(player) }
            }
            .padding(Theme.Space.m)
        }
        .transition(.opacity)
    }

    private func replayButton(_ player: AVPlayer) -> some View {
        IconButton(symbol: "arrow.counterclockwise", label: tr("detail.replay"), style: .onMedia, size: 56, identifier: "replayButton") {
            withAnimation(Theme.Motion.fade) { ended = false }
            Task { await player.seek(to: .zero, toleranceBefore: .zero, toleranceAfter: .zero); player.play() }       // play only once it is back at the start: playing at the end ends it again at once
        }
    }

    private var newVideoButton: some View {
        Button { dismiss(); model.createRequested = true } label: {
            HStack(spacing: Theme.Space.s) {
                PlaySparkle(scale: 0.78).foregroundStyle(Color(hex: DesignTokens.primary.light))
                Text(tr("create.new_video")).font(.role(.headline)).foregroundStyle(Color(hex: DesignTokens.text.light)).lineLimit(1)
            }
            .padding(.horizontal, 22).frame(minHeight: 56).background(Theme.onMedia, in: Capsule()).contentShape(Capsule())
        }
        .buttonStyle(PressScale()).vmkOneLineCap().accessibilityIdentifier("endNewVideo")
    }

    /// Share is the ONE labelled primary. Save, Edit, Info and More are quiet icons, each with a spoken label.
    @ViewBuilder private func actions(_ video: VideoItem) -> some View {
        if typeSize.isAccessibilitySize {
            VStack(alignment: .leading, spacing: Theme.Space.m) { shareButton(video, compact: false); quietIcons(video) }
        } else {
            ViewThatFits(in: .horizontal) {         // one row when the word fits on one line (it never breaks); else Share on its own row
                HStack(spacing: Theme.Space.s) { shareButton(video, compact: true); quietIcons(video) }
                VStack(alignment: .leading, spacing: Theme.Space.m) { shareButton(video, compact: false); quietIcons(video) }
            }
        }
    }

    @ViewBuilder private func shareButton(_ video: VideoItem, compact: Bool) -> some View {
        if playbackURL != nil {
            Button { player?.pause(); showShare = true } label: { PrimaryLabel(title: tr("common.share"), symbol: "square.and.arrow.up").lineLimit(typeSize.isAccessibilitySize ? nil : 1) }
                .buttonStyle(PrimaryButtonStyle(compact: compact)).accessibilityIdentifier("shareButton")
        } else {
            PrimaryLabel(title: tr("common.share"), symbol: "square.and.arrow.up").lineLimit(1).modifier(PrimaryPlaceholder(compact: compact))
        }
    }

    private func openFixWord(_ video: VideoItem) {
        player?.pause()
        let m = model.makeFixWord(videoID: video.id)
        m.onStarted = { fixStarted = true }
        fixWord = m
    }

    private func quietIcons(_ video: VideoItem) -> some View {
        HStack(spacing: Theme.Space.s) {
            if let playbackURL {
                if save == .saving { ProgressView().frame(width: 46, height: 46).background(Theme.surfaceRaised, in: Circle()) }
                else { IconButton(symbol: save == .saved ? "checkmark" : "arrow.down.to.line", label: saveLabel, size: 46, identifier: "saveButton") { Task { await saveToPhotos(playbackURL, name: video.displayTitle) } } }
            }
            if video.editable { IconButton(symbol: "pencil", label: tr("common.edit"), size: 46, identifier: "editButton") { player?.pause(); editing = true } }
            if playbackURL != nil { IconButton(symbol: "info.circle", label: tr("detail.info"), size: 46, identifier: "infoButton") { showInfo = true } }
            Menu {
                Button { dismiss(); model.createRequested = true } label: { Label(tr("create.new_video"), systemImage: "play") }.accessibilityIdentifier("makeAnother")
                Button { showFeedback = true } label: { Label(tr("feedback.title"), systemImage: "bubble.left") }.accessibilityIdentifier("sendFeedbackLink")
                if video.canFixWord { Button { openFixWord(video) } label: { Label(tr("fix.menu"), systemImage: "character.cursor.ibeam") }.accessibilityIdentifier("fixWordEntry") }      // R406: only when the server says this video has a plan to fix
                Button { player?.pause(); showReport = true } label: { Label(tr("report.title"), systemImage: "flag") }.accessibilityIdentifier("reportVideo")
                Button(role: .destructive) { player?.pause(); dismiss(); model.deleteVideo(video) } label: { Label(tr("common.delete"), systemImage: "trash") }.accessibilityIdentifier("deleteVideo")
            } label: { IconButtonFace(symbol: "ellipsis", size: 46) }
            .accessibilityLabel(tr("media.more")).accessibilityIdentifier("moreButton")
        }
    }

    private var saveLabel: String { save == .saved ? tr("detail.saved") : tr("detail.save") }

    /// "Make another": the same sentence with one choice changed. Each chip opens Create filled in (nothing is sent until Create is tapped there), so it is
    /// only offered when the sentence is known and the server can make that variant.
    @ViewBuilder private func remix(_ video: VideoItem) -> some View {
        let options = remixOptions(video)
        if !options.isEmpty {
            VStack(alignment: .leading, spacing: Theme.Space.s) {
                WrapLayout(spacing: Theme.Space.s) {        // no header: the sparkle already says "a suggestion" (the video screen's budget is 8 words)
                    ForEach(options) { o in
                        SparkleChip(title: o.title, identifier: "remix-\(o.id)", hint: tr("detail.remix_hint")) { Haptics.play(.selection); player?.pause(); tapRemix(o, video) }
                    }
                }
                ForEach(reuseLines(video), id: \.self) { line in
                    Text(line).font(.role(.footnote)).monospacedDigit().foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true).accessibilityIdentifier("reuseLine")
                }
            }
            .padding(.top, Theme.Space.xxl).accessibilityElement(children: .contain).accessibilityLabel(tr("detail.make_another"))
            .sheet(item: $reuseAsk) { ask in
                if let reuse { ReuseSheet(video: video, offer: reuse, kind: ask.kind, wanted: ask.wanted, api: model.client, onStarted: { id in startedElsewhere(id) }, onInCreate: { shortcut(video, ask) }) }
            }
            .sheet(isPresented: $showShorts) {
                ShortsSheet(shorts: ShortsModel(videoID: video.id, api: model.client), playbackURL: playbackURL, onOpenVideos: { Task { await model.refresh() }; dismiss() })
            }
        }
    }

    /// The chips: "Make shorts" first when the server offers it (then "Make it a Short" of a wide video is hidden: a confusing twin); with the reuse offer a tall video gets "Landscape version".
    private func remixOptions(_ video: VideoItem) -> [RemixOption] {
        var out = RemixOption.make(video: video, sentence: model.brief(for: video.id) ?? video.title, caps: model.createModel.caps, appLanguage: Localization.shared.language)
        let sentence = out.first?.sentence ?? Brief.normalized(model.brief(for: video.id) ?? video.title ?? "")
        if video.isPortrait, reuse?.shape?.options.contains(where: { $0.id == "16:9" }) == true, Brief.isValid(sentence) {
            out.insert(RemixOption(id: "wide", title: tr("watch.another_wide"), sentence: sentence), at: 0)
        }
        if shortsOn {
            if !video.isPortrait { out.removeAll { $0.id == "short" } }
            out.insert(RemixOption(id: "shorts", title: tr("watch.shorts_chip"), sentence: sentence), at: 0)
        }
        return out
    }

    /// "Short: same pictures and script · 4 credits": one quiet line per reuse the server offers (none without the offer).
    private func reuseLines(_ video: VideoItem) -> [String] {
        guard let reuse else { return [] }
        var out: [String] = []
        if let s = reuse.shape {
            let target = ReuseOffer.shapeTarget(video.aspect)
            let name = ReuseSheet.shapeName(target.aspect, s.options.first?.label ?? target.aspect).components(separatedBy: " ").first ?? ""
            if !(shortsOn && !video.isPortrait) { out.append(tr("watch.reuse_shape_line", name, tr("credits.count", s.credits))) }
        }
        if let l = reuse.language {
            let lang = ReuseOffer.languageTarget(appLanguage: Localization.shared.language.rawValue, offer: reuse)
            out.append(tr("watch.reuse_language_line", l.options.first { $0.id == lang }?.label ?? lang, tr("credits.count", l.credits)))
        }
        return out
    }

    private func tapRemix(_ o: RemixOption, _ video: VideoItem) {
        switch o.id {
        case "shorts": showShorts = true
        case "short", "wide" where reuse?.shape != nil: reuseAsk = ReuseAsk(kind: .shape, wanted: ReuseOffer.shapeTarget(video.aspect).aspect)
        case "language" where reuse?.language != nil: reuseAsk = ReuseAsk(kind: .language, wanted: ReuseOffer.languageTarget(appLanguage: Localization.shared.language.rawValue, offer: reuse))
        default:
            model.createPrefill = AppModel.CreatePrefill(text: o.sentence, platformChip: o.platformChip, minutes: o.minutes, language: o.language, fromVideo: video.id, aspect: o.id == "wide" ? "16:9" : (o.id == "short" ? "9:16" : nil))
        }
    }

    /// "Make a new version in Create instead": the shortcut with the sheet's change.
    private func shortcut(_ video: VideoItem, _ ask: ReuseAsk) {
        let sentence = Brief.normalized(model.brief(for: video.id) ?? video.title ?? "")
        model.createPrefill = ask.kind == .shape ? AppModel.CreatePrefill(text: sentence, platformChip: nil, minutes: ask.wanted == "9:16" ? 0.5 : nil, language: nil, fromVideo: video.id, aspect: ask.wanted)
                                                 : AppModel.CreatePrefill(text: sentence, platformChip: nil, minutes: nil, language: ask.wanted, fromVideo: video.id)
    }

    /// A reuse was started: the list is read again and the new video opens (being made).
    private func startedElsewhere(_ id: String) { Task { await model.refresh(); model.openVideoID = id } }

    /// W3.2 / W3.3: one read-only quote each, once per screen: the reuse offer, and the shorts peek (no model call).
    private func loadOffers() async {
        #if DEBUG
        let env = ProcessInfo.processInfo.environment
        if env["VMK_DEBUG_SHORTS"] != nil { shortsOn = true }
        if env["VMK_DEBUG_REUSE"] == "1" {
            reuse = ReuseOffer.parse(["reuse": ["video_id": videoID, "seconds": 46, "shape": ["available": true, "credits": 4, "from": "16:9", "options": [["id": "9:16", "label": "Vertical"], ["id": "1:1", "label": "Square"], ["id": "4:5", "label": "Portrait"]]],
                                                "language": ["available": true, "credits": 8, "from": "en", "options": [["id": "es", "label": "Español"], ["id": "fr", "label": "Français"], ["id": "de", "label": "Deutsch"], ["id": "it", "label": "Italiano"], ["id": "pt", "label": "Português"], ["id": "nl", "label": "Nederlands"]]],
                                                "balance": 120]])
        }
        if env["VMK_DEBUG_REUSE"] == nil && env["VMK_DEBUG_SHORTS"] == nil { await fetchOffers() }
        if let chip = env["VMK_DEBUG_REMIX"], let v = model.video(videoID), let o = remixOptions(v).first(where: { $0.id == chip }) { try? await Task.sleep(for: .seconds(2)); tapRemix(o, v) }
        if let open = env["VMK_DEBUG_OPEN_SHEET"] { try? await Task.sleep(for: .seconds(2)); if open == "shorts" { showShorts = true } else if open == "shape", reuse?.shape != nil { reuseAsk = ReuseAsk(kind: .shape, wanted: "9:16") } else if open == "language", reuse != nil { reuseAsk = ReuseAsk(kind: .language, wanted: "es") } }
        #else
        await fetchOffers()
        #endif
    }

    private func fetchOffers() async {
        guard let api = model.client, model.video(videoID)?.status == .complete else { return }
        async let r = api.reuseOffer(videoID)
        async let s = try? api.shortsOffer(videoID, peek: true)
        let (offer, shorts) = await (r, s)
        reuse = offer; shortsOn = shorts?.offered == true
    }

    // MARK: loading and saving

    private func loadPlayerIfReady() async {
        guard model.video(videoID)?.status == .complete, player == nil else { return }
        playbackError = nil
        do {
            let info = try await model.playback(for: videoID)
            let url = info.url
            playbackURL = url
            videoDescription = info.description
            delivery = info.delivery; recordingLed = info.recordingLed
            #if DEBUG
            if ProcessInfo.processInfo.environment["VMK_DEBUG_DELIVERY"] == "adapted" {      // screenshots: the shape of the server's adapted record (docs/UNDERSTOOD_LINES.md fixture)
                let es = Localization.shared.language == .es
                delivery = DeliveryView.parse(["delivery": [
                    ["status": "applied", "title": es ? "Sin música" : "No music", "line": "x"],
                    ["status": "adapted", "title": es ? "Estilo pizarra" : "Whiteboard look", "line": es ? "El estilo que pediste aún no está disponible aquí." : "The look you asked for is not available here yet."],
                    ["status": "not_checked", "title": es ? "En formato de lista de 5" : "Made as a list of 5", "line": es ? "Pediste una lista de 5; se lo dijimos al guionista." : "You asked for a list of 5; the writer was told."],
                    ["status": "adapted", "title": es ? "Escenas" : "Scenes", "line": es ? "Una escena de tipo gráfico no se pudo dibujar bien y se muestra como tarjeta de texto." : "A chart scene could not be drawn correctly and is shown as a text card."]]])
            }
            #endif
            Task { await loadOffers() }
            let p = AVPlayer(url: url)
            player = p
            watcher?.stop()
            let id = videoID
            watcher = PlaybackWatcher(player: p, onPlaying: { model.isPlayingVideo = $0 }, onComplete: { model.rating.recordCompleted(id) })
            #if DEBUG
            if ProcessInfo.processInfo.environment["VMK_DEBUG_AUTOPLAY"] == "1" { p.play() }       // UI tests and screenshots: play to the end card without touching the system controls
            #endif
            // R196: a first video that is opened for the first time is revealed once: full screen, the sound follows the phone's volume, a gentle haptic; Share and the one suggested next video stand under it
            if let v = model.video(videoID), FirstRun.shouldReveal(v, firstIDs: model.firstVideoIDs, revealed: model.revealedIDs) {
                model.markRevealed(v.id); firstReveal = true; wasMaking = false
                if !reduceMotion { revealCover = true }
            }
            else if wasMaking, !reduceMotion { wasMaking = false; await revealPlay(p) }       // the reveal: it starts by itself, from silent to full in 300 ms (Reduce Motion: nothing autoplays)
        } catch let e as APIError where e == .unauthorized { await model.signOut()       // an expired session cannot be retried: the sign-in screen is the way on
        } catch let e as APIError { playbackError = e.message } catch { playbackError = APIError.server.message }
    }

    /// The first play after watching it being made: the sound comes up over 300 ms.
    private func revealPlay(_ p: AVPlayer) async {
        p.volume = 0; p.play()
        let steps = 10
        for i in 1...steps {
            try? await Task.sleep(for: .seconds(DesignTokens.Motion.reveal / Double(steps)))
            p.volume = Float(i) / Float(steps)
        }
    }

    /// Downloads the file, then adds it to the photo library (add-only permission, asked at this moment with a reason).
    private func saveToPhotos(_ url: URL, name: String) async {
        save = .saving
        do {
            let (tmp, _) = try await URLSession.shared.download(from: url)
            let dest = FileManager.default.temporaryDirectory.appendingPathComponent("\(UUID().uuidString).mp4")
            try FileManager.default.moveItem(at: tmp, to: dest)
            defer { try? FileManager.default.removeItem(at: dest) }
            guard await PHPhotoLibrary.requestAuthorization(for: .addOnly) == .authorized else { save = .failed; return }
            try await PHPhotoLibrary.shared().performChanges { _ = PHAssetChangeRequest.creationRequestForAssetFromVideo(atFileURL: dest) }
            save = .saved
        } catch { save = .failed }
    }
}

/// R196: the reveal of a person's first video: the player fills the screen and starts at once; the sound is on only where the phone's volume can be heard; one gentle haptic marks the moment.
/// A close button (named for VoiceOver) leaves it for the page, where Share and the suggested next video wait.
struct FirstRevealCover: View {
    let player: AVPlayer
    let portrait: Bool
    @Environment(\.dismiss) private var dismiss
    var body: some View {
        ZStack(alignment: .topLeading) {
            Theme.mediaInk.ignoresSafeArea()
            PlayerController(player: player, landscape: !portrait).ignoresSafeArea().accessibilityIdentifier("revealPlayer")
            IconButton(symbol: "xmark", label: tr("common.close"), style: .onMedia, size: 44, identifier: "revealClose") { dismiss() }.padding(Theme.Space.m)
        }
        .task {
            PlaybackAudio.prepare()
            player.volume = FirstRun.revealVolume(outputVolume: AVAudioSession.sharedInstance().outputVolume)
            Haptics.play(.selection)
            await player.seek(to: .zero)
            player.play()
        }
    }
}

/// Makes every URL in the text tappable (photographer and Unsplash links in the credits, Wikipedia sources).
enum Linkified {
    static func attributed(_ text: String) -> AttributedString {
        var out = AttributedString(text)
        guard let detector = try? NSDataDetector(types: NSTextCheckingResult.CheckingType.link.rawValue) else { return out }
        for m in detector.matches(in: text, range: NSRange(text.startIndex..., in: text)) {
            if let r = Range(m.range, in: text), let url = m.url, let lower = AttributedString.Index(r.lowerBound, within: out), let upper = AttributedString.Index(r.upperBound, within: out) {
                out[lower..<upper].link = url
            }
        }
        return out
    }
}

/// Downloads the MP4 only when the user actually shares it, then hands the file to the share sheet.
struct SharedVideo: Transferable {
    let remoteURL: URL
    let name: String
    /// The file was handed to the share sheet's destination (the share went through): the one success haptic of sharing.
    var onShared: (@Sendable () -> Void)?

    static var transferRepresentation: some TransferRepresentation {
        FileRepresentation(exportedContentType: .mpeg4Movie) { video in
            let (tmp, _) = try await URLSession.shared.download(from: video.remoteURL)
            let safe = video.name.replacingOccurrences(of: "/", with: "-")
            let dest = FileManager.default.temporaryDirectory.appendingPathComponent("\(safe).mp4")
            try? FileManager.default.removeItem(at: dest)
            try FileManager.default.moveItem(at: tmp, to: dest)
            video.onShared?()
            return SentTransferredFile(dest)
        }
    }
}

/// Info: what the video is (made with AI, captions burned in), then the server's description in its groups (chapters, sources, credits), one Copy button.
struct VideoInfoSheet: View {
    let description: String
    var look: AppliedLook?
    var looks: LookCapabilities?
    /// R275: set when the video record says its look is experimental (the server's words for the tag, or the bundled ones): a small tag beside the look.
    var experimental: ExperimentalCaps?
    /// R277: the quiet row of the one-time refund: the offer (one action, one confirmation) or the plain fact that it was used. nil: nothing.
    var refund: RefundView?
    var refundBusy = false
    var onRefund: () -> Void = {}
    @Environment(\.dismiss) private var dismiss
    @State private var copied = false
    @State private var confirmRefund = false
    var body: some View {
        FittedSheet {
            VStack(alignment: .leading, spacing: Theme.Space.xl) {
                SheetHeader(title: tr("detail.info"), closeID: "infoClose") { dismiss() }
                group(tr("info.about")) {
                    Label(tr("info.made_with_ai"), systemImage: "sparkle").font(.role(.subhead)).foregroundStyle(Theme.text)
                    Label(tr("info.captions_burned"), systemImage: "captions.bubble").font(.role(.subhead)).foregroundStyle(Theme.text)
                }
                .accessibilityIdentifier("infoAbout")
                if let look, let title = look.title(caps: looks) {       // the look the video was made in, and why when the director chose it
                    group(tr("create.look")) {
                        HStack(alignment: .firstTextBaseline, spacing: Theme.Space.s) {
                            Label(look.byAuto ? tr("looks.chosen_for_you", title) : title, systemImage: "paintbrush").font(.role(.subhead)).foregroundStyle(Theme.text).fixedSize(horizontal: false, vertical: true)
                            if let experimental { ExperimentalTag(experimental: experimental).accessibilityIdentifier("infoExperimental") }
                        }
                        if let why = look.why { Text(why).font(.role(.subhead)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true) }
                    }
                    .accessibilityElement(children: .combine).accessibilityIdentifier("infoLook")      // the tag is hidden on its own; its word is added below
                    .accessibilityLabel([look.byAuto ? tr("looks.chosen_for_you", title) : title, look.why, experimental.map { ExperimentalRules.label($0) }].compactMap { $0 }.joined(separator: ". "))
                }
                switch refund {
                case .offer(let credits, let text)?:
                    VStack(alignment: .leading, spacing: Theme.Space.s) {
                        Text(tr("xref.title")).font(.role(.headline)).foregroundStyle(Theme.text)
                        Text(text.body).font(.role(.subhead)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true)
                        Button { confirmRefund = true } label: { Text(tr("xref.action")).frame(maxWidth: .infinity) }
                            .buttonStyle(TonalButtonStyle()).disabled(refundBusy).accessibilityIdentifier("refundAction")
                    }
                    .accessibilityElement(children: .contain).accessibilityIdentifier("infoRefund")
                    .confirmationDialog(tr("xref.confirm_title", credits), isPresented: $confirmRefund, titleVisibility: .visible) {
                        Button(tr("xref.confirm")) { onRefund() }.accessibilityIdentifier("refundConfirm")
                        Button(tr("xref.keep"), role: .cancel) {}.accessibilityIdentifier("refundKeep")
                    } message: { Text(text.confirmBody) }
                case .used(let at)?:
                    Text(tr("xref.used", ExperimentalRefundRules.date(at))).font(.role(.subhead)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true).accessibilityIdentifier("infoRefundUsed")
                case nil: EmptyView()
                }
                ForEach(VideoInfoText.groups(description)) { g in
                    group(g.title) {
                        Text(Linkified.attributed(g.body)).font(.role(.subhead)).foregroundStyle(Theme.text).frame(maxWidth: .infinity, alignment: .leading).fixedSize(horizontal: false, vertical: true).textSelection(.enabled)
                    }
                }
                if !description.isEmpty {
                    Button { UIPasteboard.general.string = description; copied = true; Task { try? await Task.sleep(for: .seconds(2)); copied = false } } label: { Label(copied ? tr("common.copied") : tr("detail.copy_description"), systemImage: copied ? "checkmark" : "doc.on.doc") }
                        .buttonStyle(TonalButtonStyle()).accessibilityIdentifier("copyDescription")
                }
            }
        }
        .accessibilityIdentifier("descriptionGroup")
    }

    private func group<C: View>(_ title: String?, @ViewBuilder content: () -> C) -> some View {
        VStack(alignment: .leading, spacing: Theme.Space.s) {
            if let title { SectionLabel(title) }
            content()
        }
    }
}

/// The primary button's shape while its action is not ready yet (the link is still loading): same place, dimmed, not a control.
private struct PrimaryPlaceholder: ViewModifier {
    var compact = false
    func body(content: Content) -> some View {
        content.font(.role(.headline)).foregroundStyle(Theme.textSecondary).padding(.horizontal, compact ? Theme.Space.l : Theme.Space.xxl).frame(maxWidth: .infinity, minHeight: Theme.primaryHeight)
            .background(Theme.surface3, in: Capsule()).accessibilityHidden(true)
    }
}

/// One "Make another" chip: the same sentence with one choice changed. Built only from what the server can make today (`CreateCapabilities`).
struct RemixOption: Identifiable, Equatable {
    let id: String
    let title: String
    let sentence: String
    var platformChip: String?
    var minutes: Double?
    var language: String?

    static func make(video: VideoItem, sentence: String?, caps: CreateCapabilities, appLanguage: AppLanguage) -> [RemixOption] {
        guard let sentence = sentence.map(Brief.normalized), Brief.isValid(sentence) else { return [] }      // without a sentence there is nothing to open Create with
        var out: [RemixOption] = []
        if !video.isPortrait, let shorts = PlatformChips.make(caps).first(where: { $0.members.contains("shorts") }), shorts.supported {
            out.append(RemixOption(id: "short", title: tr("detail.remix_short"), sentence: sentence, platformChip: shorts.id))
        }
        let other = appLanguage == .es ? "en" : "es"
        if caps.languages.contains(where: { $0.id == other }) {
            out.append(RemixOption(id: "language", title: tr(other == "es" ? "detail.remix_spanish" : "detail.remix_english"), sentence: sentence, language: other))
        }
        if caps.lengthPresets.contains(0.5), (video.durationSeconds ?? 60) > 45 {
            out.append(RemixOption(id: "cut30", title: tr("detail.remix_30s"), sentence: sentence, minutes: 0.5))
        }
        return out
    }
}

/// Slice 5 (docs/UNDERSTOOD_LINES.md section 2): "What we did with your request" on the finished video. Made as asked: one calm line with a green check, closed (a tap opens the rows).
/// Made with a few changes: open by itself, what changed first, each with its reason. No record: the section is not drawn at all. The rows are the server's words.
struct DeliverySection: View {
    let view: DeliveryView
    @State private var open: Bool
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    init(view: DeliveryView) { self.view = view; _open = State(initialValue: view.state == .adapted) }

    var body: some View {
        VStack(alignment: .leading, spacing: Theme.Space.s) {
            SectionLabel(tr("watch.did_title"))
            Button { if reduceMotion { open.toggle() } else { withAnimation(Theme.Motion.select) { open.toggle() } }; Haptics.play(.selection) } label: {
                HStack(spacing: Theme.Space.m) {
                    Image(systemName: view.state == .asAsked ? "checkmark.circle.fill" : "arrow.left.arrow.right.circle.fill").font(.role(.title)).symbolRenderingMode(.hierarchical)
                        .foregroundStyle(view.state == .asAsked ? Theme.success : Theme.primary).accessibilityHidden(true)
                    Text(tr(view.state == .asAsked ? "watch.did_as_asked" : "watch.did_adapted")).font(.role(.body, weight: .medium)).foregroundStyle(Theme.text).multilineTextAlignment(.leading)
                        .fixedSize(horizontal: false, vertical: true)
                    Spacer(minLength: Theme.Space.s)
                    Image(systemName: "chevron.down").font(.role(.footnote, weight: .semibold)).foregroundStyle(Theme.textSecondary).rotationEffect(.degrees(open ? 180 : 0)).accessibilityHidden(true)
                }
                .frame(minHeight: Theme.minTouch).contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityValue(tr(open ? "common.expanded" : "common.collapsed")).accessibilityIdentifier("deliveryToggle")
            if open {
                VStack(alignment: .leading, spacing: Theme.Space.m) {
                    ForEach(view.rows) { row in rowView(row) }
                }
                .padding(Theme.Space.l).frame(maxWidth: .infinity, alignment: .leading)
                .background(Theme.surfaceRaised, in: RoundedRectangle(cornerRadius: Theme.Radii.card, style: .continuous))
                .transition(.opacity)
                .accessibilityIdentifier("deliveryRows")
            }
        }
        .accessibilityElement(children: .contain).accessibilityIdentifier("deliverySection")
    }

    private func rowView(_ row: DeliveryRow) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: Theme.Space.m) {
            Image(systemName: Self.symbol(row.status)).font(.role(.subhead, weight: .semibold)).foregroundStyle(Self.tint(row.status)).frame(width: 20).accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 2) {
                Text(row.title).font(.role(.subhead, weight: row.changed ? .medium : .regular)).foregroundStyle(Theme.text).fixedSize(horizontal: false, vertical: true)
                if let line = row.line { Text(line).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true) }
            }
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(Self.statusName(row.status) + ": " + row.title + (row.line.map { ". " + $0 } ?? ""))
    }

    static func statusName(_ s: DeliveryRow.Status) -> String {
        switch s { case .applied: tr("watch.did_st.applied"); case .adapted: tr("watch.did_st.adapted"); case .notAvailable: tr("watch.did_st.not_available"); case .notChecked: tr("watch.did_st.not_checked"); case .ignored: tr("watch.did_st.ignored") }
    }
    static func symbol(_ s: DeliveryRow.Status) -> String {
        switch s { case .applied: "checkmark"; case .adapted: "arrow.left.arrow.right"; case .notAvailable: "minus.circle"; case .notChecked, .ignored: "info.circle" }
    }
    static func tint(_ s: DeliveryRow.Status) -> Color {
        switch s { case .applied: Theme.success; case .adapted: Theme.primary; default: Theme.textSecondary }
    }
}
