import AVFoundation
import SwiftUI
import VideoMKCore

// W3.2 "the same video in another shape or language" (docs/MAKE_ANOTHER.md section 7) and W3.3 "Make shorts" (docs/CLIP_SHORTS.md section 8). Both sheets end in the same calm credit card as
// Create ("This video will use 4 credits", the countdown, Cancel, Pause, Start now; a choice touched pauses it). Nothing starts before the countdown ends or Start now; the server's price
// is the one shown (409 price_changed: the card again with the new number). Rules: VideoMKCore/MakeAnother.swift.

/// The countdown card both sheets end in. `title` is the sentence with the number; `onStart` runs once when the countdown ends or on Start now.
struct StartCountdownCard: View {
    let title: String
    let onCancel: () -> Void
    let onStart: () -> Void
    @Binding var paused: Bool
    var starting = false
    @State private var countdown = ConfirmCountdown(seconds: ConfirmCountdown.seconds(assistive: UIAccessibility.isVoiceOverRunning || UIAccessibility.isSwitchControlRunning))
    @State private var fired = false
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.dynamicTypeSize) private var typeSize
    @Environment(\.scenePhase) private var scenePhase

    var body: some View {
        let stacked = typeSize >= .accessibility1
        VStack(alignment: .leading, spacing: Theme.Space.s) {
            Text(title).font(.role(.title, weight: .semibold)).monospacedDigit().foregroundStyle(Theme.text).fixedSize(horizontal: false, vertical: true).accessibilityIdentifier("startCardTitle")
            Text(starting ? tr("watch.reuse_starting") : countdown.phase == .paused ? tr("create.confirm.paused") : tr("create.confirm.starts_in", countdown.secondsLeft))
                .font(.role(.subhead)).monospacedDigit().foregroundStyle(Theme.textSecondary).accessibilityHidden(!starting)
            if !reduceMotion, !starting {
                GeometryReader { g in ZStack(alignment: .leading) { Capsule().fill(Theme.surface3); Capsule().fill(Theme.gradient).frame(width: g.size.width * countdown.drained) } }.frame(height: 4).accessibilityHidden(true)
            }
            let cancel = Button { Haptics.play(.selection); countdown.cancel(); onCancel() } label: {
                Text(tr("create.confirm.cancel")).font(.role(.headline, weight: .medium)).foregroundStyle(Theme.text).padding(.horizontal, Theme.Space.l).frame(maxWidth: stacked ? .infinity : nil, minHeight: Theme.minTouch).overlay(Capsule().stroke(Theme.outline, lineWidth: 1))
            }.buttonStyle(.plain).accessibilityIdentifier("startCardCancel")
            let pause = Button { paused.toggle() } label: { Text(countdown.phase == .paused ? tr("create.confirm.resume") : tr("create.confirm.pause")) }
                .buttonStyle(TextButtonStyle(tint: Theme.textSecondary)).accessibilityAddTraits(.isToggle).accessibilityIdentifier("startCardPause")
            let start = Button { Haptics.play(.send); go() } label: { Text(tr("create.confirm.start_now")).frame(maxWidth: stacked ? .infinity : nil) }
                .buttonStyle(PrimaryButtonStyle(fullWidth: stacked, compact: true, height: Theme.minTouch)).accessibilityIdentifier("startCardStart")
            Group { if stacked { VStack(spacing: Theme.Space.s) { start; cancel; pause } } else { HStack(spacing: Theme.Space.s) { cancel; pause; Spacer(minLength: Theme.Space.xs); start } } }
                .disabled(starting).opacity(starting ? 0.5 : 1)
        }
        .padding(Theme.Space.l).frame(maxWidth: .infinity, alignment: .leading)
        .background(Theme.surfaceRaised, in: RoundedRectangle(cornerRadius: Theme.Radii.card, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: Theme.Radii.card, style: .continuous).stroke(Theme.outline, lineWidth: 1))
        .accessibilityElement(children: .contain).accessibilityIdentifier("startCard")
        .onAppear { UIAccessibility.post(notification: .announcement, argument: title) }
        .onChange(of: paused) { _, p in if p { countdown.pause() } else { countdown.resume() } }
        .task(id: title) {
            countdown = ConfirmCountdown(seconds: countdown.totalMs > 0 ? Double(countdown.totalMs) / 1000 : 5); fired = false
            if paused { countdown.pause() }
            while !Task.isCancelled {
                try? await Task.sleep(for: reduceMotion ? .seconds(1) : .milliseconds(100))
                if Task.isCancelled || starting { return }
                #if DEBUG
                if ProcessInfo.processInfo.environment["VMK_DEBUG_AUTOCREATE"] == "hold" { continue }      // screenshots: the card stays, nothing starts
                #endif
                countdown.tick(reduceMotion ? 1000 : 100)
                if countdown.phase == .started { go(); return }
            }
        }
    }

    private func go() { guard !fired else { return }; fired = true; countdown.startNow(); onStart() }
}

/// "Same video, new shape" / "Same video, new language": what stays in one sentence, the choices (a touch pauses the countdown), the card, and the way to a full new version in Create.
struct ReuseSheet: View {
    let video: VideoItem
    let offer: ReuseOffer
    let kind: ReuseOffer.Kind
    let wanted: String
    let api: (any MakeAnotherServing)?
    let onStarted: (String) -> Void
    let onInCreate: () -> Void
    @Environment(\.dismiss) private var dismiss
    @State private var choice = ""
    @State private var paused = false
    @State private var starting = false
    @State private var credits = 0
    @State private var problem: String?
    @State private var short: (needed: Int, balance: Int)?
    @State private var showAll = false
    @State private var requestID = UUID().uuidString

    private var part: ReusePart? { offer.part(kind) }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: Theme.Space.l) {
                Text(tr(kind == .shape ? "watch.reuse_title_shape" : "watch.reuse_title_language")).textRole(.title).foregroundStyle(Theme.text).accessibilityAddTraits(.isHeader)
                Text(kind == .shape ? tr("watch.reuse_shape_lead") : tr("watch.reuse_language_lead", label(choice))).font(.role(.subhead)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true)
                if let part {
                    VStack(alignment: .leading, spacing: Theme.Space.s) {
                        SectionLabel(tr(kind == .shape ? "watch.reuse_pick_shape" : "watch.reuse_pick_language"))
                        let all = part.options, shown = kind == .language && !showAll && all.count > 4 ? Array(all.prefix(4)) : all
                        WrapLayout(spacing: Theme.Space.s) {
                            ForEach(shown) { o in
                                ChoicePill(title: kind == .shape ? Self.shapeName(o.id, o.label) : o.label, symbol: kind == .shape ? Self.shapeSymbol(o.id) : nil, selected: choice == o.id, identifier: "reuse_\(o.id)") {
                                    choice = o.id; paused = true; Haptics.play(.selection)
                                }
                            }
                            if shown.count < all.count {
                                Button { showAll = true } label: { Text(tr("watch.reuse_more_languages", all.count - shown.count)).font(.role(.subhead, weight: .semibold)).foregroundStyle(Theme.primary).frame(minHeight: Theme.minTouch) }
                                    .buttonStyle(.plain).accessibilityIdentifier("reuseMore")
                            }
                        }
                    }
                    if let s = short {
                        VStack(alignment: .leading, spacing: Theme.Space.s) {
                            Text(tr("create.confirm.short_title", tr("credits.count", s.needed), s.balance)).font(.role(.title, weight: .semibold)).foregroundStyle(Theme.text).fixedSize(horizontal: false, vertical: true)
                            Text(tr("watch.reuse_short_body")).font(.role(.subhead)).foregroundStyle(Theme.textSecondary)
                            Button(tr("watch.reuse_not_now")) { dismiss() }.buttonStyle(TonalButtonStyle())
                        }
                        .padding(Theme.Space.l).background(Theme.warningContainer, in: RoundedRectangle(cornerRadius: Theme.Radii.card, style: .continuous))
                    } else {
                        StartCountdownCard(title: tr("create.confirm.title", credits), onCancel: { dismiss() }, onStart: { Task { await start() } }, paused: $paused, starting: starting)
                    }
                    if let problem { Label(problem, systemImage: "exclamationmark.circle").font(.role(.footnote)).foregroundStyle(Theme.danger).fixedSize(horizontal: false, vertical: true).accessibilityIdentifier("reuseProblem") }
                    if short == nil {
                        Button { dismiss(); onInCreate() } label: { Text(tr("watch.reuse_in_create")).frame(maxWidth: .infinity) }.buttonStyle(TextButtonStyle()).accessibilityIdentifier("reuseInCreate")
                    }
                }
            }
            .padding(.horizontal, Theme.gutter).padding(.top, Theme.Space.xl).padding(.bottom, Theme.Space.xxl)
        }
        .presentationDetents([.medium, .large]).presentationDragIndicator(.visible).presentationBackground(Theme.surface)
        .onAppear { choice = part?.initial(wanted) ?? ""; credits = part?.credits ?? 0 }
        .accessibilityIdentifier("reuseSheet")
    }

    private func label(_ id: String) -> String { part?.options.first { $0.id == id }?.label ?? id }

    private func start() async {
        guard let api, !starting, !choice.isEmpty else { return }
        starting = true; problem = nil
        let answer = await api.startReuse(ReuseRules.body(from: offer.videoID, kind: kind, to: choice, credits: credits, requestID: requestID))
        starting = false
        switch answer {
        case .started(let ids, _, _): Haptics.play(.send); dismiss(); if let id = ids.first { onStarted(id) }
        case .priceChanged(let n): credits = n; requestID = UUID().uuidString; problem = tr("watch.reuse_price_changed", n); paused = true
        case .needsCredits(let n, let b): short = (n, b)
        case .gone: problem = tr("watch.reuse_gone")
        case .error: problem = tr("watch.reuse_error"); requestID = UUID().uuidString; paused = true
        }
    }

    static func shapeName(_ id: String, _ fallback: String) -> String {
        switch id { case "16:9": tr("watch.shape_wide"); case "9:16": tr("watch.shape_tall"); case "1:1": tr("watch.shape_square"); case "4:5": tr("watch.shape_portrait"); default: fallback }
    }
    static func shapeSymbol(_ id: String) -> String {
        switch id { case "16:9": "rectangle"; case "9:16": "rectangle.portrait"; case "1:1": "square"; default: "rectangle.portrait" }
    }
}

/// One choice among a few: a pill, chosen = tonal fill + tick (never colour alone).
struct ChoicePill: View {
    let title: String
    var symbol: String?
    let selected: Bool
    var identifier = ""
    let action: () -> Void
    var body: some View {
        let shape = RoundedRectangle(cornerRadius: Theme.minTouch / 2, style: .continuous)
        Button(action: action) {
            HStack(spacing: 6) {
                if selected { Image(systemName: "checkmark").font(.role(.footnote, weight: .bold)).accessibilityHidden(true) }
                else if let symbol { Image(systemName: symbol).font(.role(.footnote, weight: .semibold)).accessibilityHidden(true) }
                Text(title).font(.role(.subhead, weight: .semibold)).fixedSize(horizontal: false, vertical: true)
            }
            .foregroundStyle(selected ? Theme.primary : Theme.text).padding(.horizontal, Theme.Space.l).frame(minHeight: Theme.minTouch)
            .background(selected ? Theme.primaryContainer : Theme.surfaceRaised, in: shape).contentShape(shape)
        }
        .buttonStyle(.plain).accessibilityAddTraits(selected ? [.isButton, .isSelected] : .isButton).accessibilityIdentifier(identifier)
    }
}

// MARK: Make shorts

@MainActor @Observable
final class ShortsModel {
    enum Phase: Equatable { case finding, list, confirm, started(Int, partial: Bool), none, error, gone }
    var phase = Phase.finding
    private(set) var clips: [ShortClip] = []
    private(set) var selectCredits = 0
    var ticked: Set<String> = []
    var captions = true
    var titleCard = false
    var credits = 0
    var short: (needed: Int, balance: Int)?
    var priceLine: String?
    var starting = false
    @ObservationIgnored private var requestID = UUID().uuidString
    let videoID: String
    private let api: (any MakeAnotherServing)?
    init(videoID: String, api: (any MakeAnotherServing)?) { self.videoID = videoID; self.api = api }

    var total: Int { ShortsRules.total(clips, selectCredits: selectCredits, ticked: ticked) }

    func find() async {
        phase = .finding
        #if DEBUG
        if let spec = ProcessInfo.processInfo.environment["VMK_DEBUG_SHORTS"] { try? await Task.sleep(for: .seconds(1)); adopt(Self.fake(spec)); return }
        #endif
        guard let api else { phase = .error; return }
        do { adopt(try await api.shortsOffer(videoID, peek: false)) } catch { phase = .error }
    }

    private func adopt(_ o: ShortsOffer?) {
        switch o {
        case .ready(let c, let sel, _, _)?: clips = c; selectCredits = sel; ticked = Set(ShortsRules.defaultTicked(c)); phase = .list
        case .none?: phase = .none
        default: phase = .error
        }
    }

    func toggle(_ id: String) { if ticked.contains(id) { ticked.remove(id) } else { ticked.insert(id) }; Haptics.play(.selection) }
    func review() { credits = total; priceLine = nil; short = nil; phase = .confirm }

    func make() async {
        guard let api, !starting else { return }
        starting = true; defer { starting = false }
        let ids = ShortsRules.ordered(clips, ticked: ticked)
        switch await api.makeShorts(ShortsRules.body(from: videoID, clips: ids, captions: captions, titleCard: titleCard, credits: credits, requestID: requestID)) {
        case .started(let v, _, let stopped): Haptics.play(.send); phase = .started(v.count, partial: stopped != nil)
        case .priceChanged(let n): credits = n; requestID = UUID().uuidString; priceLine = tr("watch.reuse_price_changed", n)
        case .needsCredits(let n, let b): short = (n, b)
        case .gone: phase = .gone
        case .error: priceLine = tr("watch.reuse_error"); requestID = UUID().uuidString
        }
    }

    #if DEBUG
    nonisolated static func fake(_ spec: String) -> ShortsOffer? {
        if spec == "none" { return .none(reason: "not_found") }
        if spec == "error" { return nil }
        let t = [("Why sleep starts in the morning", "A clear opening and one practical tip", 92.0, 18.0, 52.0), ("The light trick nobody tries", "A surprising fact, told in one breath", 81.0, 64.0, 101.0),
                 ("Your bedroom is too warm", "A short, concrete point that stands on its own", 55.0, 120.0, 148.0)]
        return .ready(clips: t.enumerated().map { i, x in ShortClip(id: "c\(i + 1)", start: x.3, end: x.4, seconds: x.4 - x.3, title: x.0, why: x.1, hook: x.2, credits: 3, previewT: x.3 + 0.5) }, selectCredits: 2, balance: 120, unlimited: false)
    }
    #endif
}

struct ShortsSheet: View {
    @State var shorts: ShortsModel
    let playbackURL: URL?
    let onOpenVideos: () -> Void
    @Environment(\.dismiss) private var dismiss
    @State private var paused = false

    var body: some View {
        VStack(spacing: 0) {
            HStack {
                Text(tr("watch.shorts_title")).textRole(.title).foregroundStyle(Theme.text).accessibilityAddTraits(.isHeader)
                Spacer()
                Button(tr("common.close")) { dismiss() }.buttonStyle(TextButtonStyle()).accessibilityIdentifier("shortsClose")
            }
            .padding(.horizontal, Theme.gutter).padding(.top, Theme.Space.xl)
            ScrollView {
                VStack(alignment: .leading, spacing: Theme.Space.l) { content }
                    .padding(.horizontal, Theme.gutter).padding(.top, Theme.Space.m).padding(.bottom, Theme.Space.xxl)
            }
            if shorts.phase == .list { bar }
        }
        .presentationDetents([.large]).presentationDragIndicator(.visible).presentationBackground(Theme.surface)
        .task { if shorts.phase == .finding { await shorts.find() } }
        .accessibilityIdentifier("shortsSheet")
    }

    @ViewBuilder private var content: some View {
        switch shorts.phase {
        case .finding:
            Text(tr("watch.shorts_lead")).font(.role(.subhead)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true)
            HStack(spacing: Theme.Space.m) { ProgressView(); VStack(alignment: .leading, spacing: 2) { Text(tr("watch.shorts_finding")).font(.role(.headline)).foregroundStyle(Theme.text); Text(tr("watch.shorts_finding_sub")).font(.role(.footnote)).foregroundStyle(Theme.textSecondary) } }
                .accessibilityElement(children: .combine).accessibilityIdentifier("shortsFinding")
            ForEach(0..<3, id: \.self) { _ in RoundedRectangle(cornerRadius: Theme.Radii.card, style: .continuous).fill(Theme.surfaceRaised).frame(height: 112).accessibilityHidden(true) }
        case .list:
            Text(tr("watch.shorts_lead")).font(.role(.subhead)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true)
            SectionLabel(tr("watch.shorts_pick"))
            ForEach(shorts.clips) { c in ShortRow(clip: c, ticked: shorts.ticked.contains(c.id), playbackURL: playbackURL) { shorts.toggle(c.id) } }
            SettingsCard {
                Toggle(isOn: $shorts.captions) { VStack(alignment: .leading, spacing: 2) { Text(tr("watch.shorts_captions")).font(.role(.body)).foregroundStyle(Theme.text); Text(tr("watch.shorts_captions_hint")).font(.role(.footnote)).foregroundStyle(Theme.textSecondary) } }
                    .tint(Theme.primary).padding(.horizontal, Theme.Space.l).padding(.vertical, Theme.Space.s).frame(minHeight: 52).accessibilityIdentifier("shortsCaptions")
                SettingsDivider()
                Toggle(isOn: $shorts.titleCard) { VStack(alignment: .leading, spacing: 2) { Text(tr("watch.shorts_title_card")).font(.role(.body)).foregroundStyle(Theme.text); Text(tr("watch.shorts_title_card_hint")).font(.role(.footnote)).foregroundStyle(Theme.textSecondary) } }
                    .tint(Theme.primary).padding(.horizontal, Theme.Space.l).padding(.vertical, Theme.Space.s).frame(minHeight: 52).accessibilityIdentifier("shortsTitleCard")
            }
        case .confirm:
            if let s = shorts.short {
                VStack(alignment: .leading, spacing: Theme.Space.s) {
                    Text(tr("create.confirm.short_title", tr("credits.count", s.needed), s.balance)).font(.role(.title, weight: .semibold)).foregroundStyle(Theme.text).fixedSize(horizontal: false, vertical: true)
                    Text(tr("watch.reuse_short_body")).font(.role(.subhead)).foregroundStyle(Theme.textSecondary)
                    Button(tr("watch.reuse_not_now")) { shorts.phase = .list; shorts.short = nil }.buttonStyle(TonalButtonStyle())
                }
                .padding(Theme.Space.l).background(Theme.warningContainer, in: RoundedRectangle(cornerRadius: Theme.Radii.card, style: .continuous))
            } else {
                StartCountdownCard(title: tr("watch.shorts_confirm", shorts.credits), onCancel: { shorts.phase = .list }, onStart: { Task { await shorts.make() } }, paused: $paused, starting: shorts.starting)
                if let line = shorts.priceLine { Label(line, systemImage: "exclamationmark.circle").font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true) }
            }
        case .started(let n, let partial):
            EmptyStateBlock(symbol: "checkmark.circle.fill", tint: Theme.success, title: tr("watch.shorts_started_title", n), body: partial ? tr("watch.shorts_partial", n) : tr("watch.shorts_started_body"))
            Button { dismiss(); onOpenVideos() } label: { Text(tr("watch.shorts_open_videos")).frame(maxWidth: .infinity) }.buttonStyle(PrimaryButtonStyle()).accessibilityIdentifier("shortsOpenVideos")
            Button(tr("watch.shorts_done")) { dismiss() }.buttonStyle(TextButtonStyle()).frame(maxWidth: .infinity)
        case .none:
            EmptyStateBlock(symbol: "scissors", tint: Theme.textSecondary, title: tr("watch.shorts_none_title"), body: tr("watch.shorts_none_body"))
        case .error:
            EmptyStateBlock(symbol: "wifi.exclamationmark", tint: Theme.warning, title: tr("watch.shorts_error"), body: nil)
            Button(tr("watch.shorts_try_again")) { Task { await shorts.find() } }.buttonStyle(TonalButtonStyle()).accessibilityIdentifier("shortsRetry")
        case .gone:
            EmptyStateBlock(symbol: "scissors", tint: Theme.textSecondary, title: tr("watch.shorts_gone"), body: nil)
        }
    }

    private var bar: some View {
        let n = shorts.ticked.count
        return VStack(spacing: Theme.Space.xs) {
            Button { Haptics.play(.selection); shorts.review() } label: {
                HStack { Text(tr("watch.shorts_make", n)); Spacer(minLength: Theme.Space.s); Text(tr("credits.count", shorts.total)).monospacedDigit() }
            }
            .buttonStyle(PrimaryButtonStyle(looksDisabled: n == 0)).disabled(n == 0).accessibilityIdentifier("shortsMake")
            Text(tr("watch.shorts_price_note")).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).multilineTextAlignment(.center).fixedSize(horizontal: false, vertical: true)
        }
        .padding(.horizontal, Theme.gutter).padding(.vertical, Theme.Space.s)
        .background(Theme.surface.opacity(0.97).ignoresSafeArea(edges: .bottom))
        .overlay(alignment: .top) { Rectangle().fill(Theme.outline).frame(height: 0.5) }
    }
}

/// A calm state: a symbol, a title, one line.
struct EmptyStateBlock: View {
    let symbol: String
    let tint: Color
    let title: String
    let body_: String?
    init(symbol: String, tint: Color, title: String, body: String?) { self.symbol = symbol; self.tint = tint; self.title = title; self.body_ = body }
    var body: some View {
        VStack(alignment: .leading, spacing: Theme.Space.s) {
            Image(systemName: symbol).font(.role(.largeTitle)).foregroundStyle(tint).accessibilityHidden(true)
            Text(title).font(.role(.headline)).foregroundStyle(Theme.text).fixedSize(horizontal: false, vertical: true)
            if let body_ { Text(body_).font(.role(.subhead)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true) }
        }
        .frame(maxWidth: .infinity, alignment: .leading).padding(.vertical, Theme.Space.l)
        .accessibilityElement(children: .combine).accessibilityIdentifier("shortsState")
    }
}

/// One moment: a 9:16 frame of the finished video at that moment shown whole over its own blur (what the short will look like), the length, the title, the why, where it starts and its price.
private struct ShortRow: View {
    let clip: ShortClip
    let ticked: Bool
    let playbackURL: URL?
    let action: () -> Void
    @State private var frame: UIImage?

    var body: some View {
        Button(action: action) {
            HStack(alignment: .top, spacing: Theme.Space.m) {
                ZStack(alignment: .bottomTrailing) {
                    ZStack {
                        Theme.mediaInk
                        if let frame {
                            Image(uiImage: frame).resizable().scaledToFill().frame(width: 63, height: 112).blur(radius: 8).overlay(Theme.mediaInk.opacity(0.45)).clipped()
                            Image(uiImage: frame).resizable().scaledToFit().frame(width: 63, height: 112)
                        } else { Image(systemName: "scissors").font(.role(.title)).foregroundStyle(Theme.onMedia.opacity(0.6)) }
                    }
                    .frame(width: 63, height: 112).clipShape(RoundedRectangle(cornerRadius: Theme.Radii.thumb, style: .continuous))
                    Text(ShortsRules.clock(clip.seconds)).font(.role(.caption, weight: .semibold)).monospacedDigit().foregroundStyle(Theme.onMedia)
                        .padding(.horizontal, 5).padding(.vertical, 2).background(Theme.mediaInk.opacity(0.75), in: Capsule()).padding(4)
                }
                .accessibilityHidden(true)
                VStack(alignment: .leading, spacing: 3) {
                    Text(clip.title).font(.role(.body, weight: .semibold)).foregroundStyle(Theme.text).lineLimit(3).fixedSize(horizontal: false, vertical: true)
                    if !clip.why.isEmpty { Text(clip.why).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).lineLimit(3).fixedSize(horizontal: false, vertical: true) }
                    Text(tr("watch.shorts_clip_meta", ShortsRules.clock(clip.seconds), ShortsRules.clock(clip.start)) + " · " + tr("credits.count", clip.credits)).font(.role(.footnote)).monospacedDigit().foregroundStyle(Theme.textSecondary)
                }
                Spacer(minLength: 0)
                Image(systemName: ticked ? "checkmark.circle.fill" : "circle").font(.role(.title)).foregroundStyle(ticked ? Theme.primary : Theme.textSecondary).accessibilityHidden(true)
            }
            .padding(Theme.Space.m)
            .background(ticked ? Theme.primaryContainer.opacity(0.5) : Theme.surfaceRaised, in: RoundedRectangle(cornerRadius: Theme.Radii.card, style: .continuous))
            .contentShape(RoundedRectangle(cornerRadius: Theme.Radii.card, style: .continuous))
        }
        .buttonStyle(.plain)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel([clip.title, clip.why, tr("watch.shorts_clip_meta", ShortsRules.clock(clip.seconds), ShortsRules.clock(clip.start)), tr("credits.count", clip.credits)].filter { !$0.isEmpty }.joined(separator: ", "))
        .accessibilityAddTraits(ticked ? [.isButton, .isSelected] : .isButton).accessibilityIdentifier("short_\(clip.id)")
        .task(id: clip.id) { await loadFrame() }
    }

    private func loadFrame() async {
        guard frame == nil, let url = playbackURL, let t = clip.previewT else { return }
        let gen = AVAssetImageGenerator(asset: AVURLAsset(url: url))
        gen.appliesPreferredTrackTransform = true; gen.maximumSize = CGSize(width: 360, height: 360)
        if let img = try? await gen.image(at: CMTime(seconds: t, preferredTimescale: 600)).image { frame = UIImage(cgImage: img) }
    }
}
