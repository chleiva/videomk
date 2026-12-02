import SwiftUI
import VideoMKCore

// R252: the attached area of Create (docs/CREATE_EXPERIENCE_DESIGN_2026-11-30.md sections 3.5, 3.6 and 4): a strip of 64 pt tiles with a "+" at its end, ONE counter row ("75 photos · 22 videos ›")
// that opens the grid sheet, at most ONE status ("Uploading 61%", "Waiting for Wi-Fi", "2 didn't upload") and at most ONE trailing action ("Use mobile data", "Try again"). The grid sheet lists every
// item with its state: filter, select, "Remove N" with Undo. The rules are in VideoMKCore (`CreateAttach`, `GridSelection`); this file only draws them.

extension PhotoUp {
    /// How a photo's upload reads on its tile.
    var itemState: ItemState {
        switch self {
        case .queued: .waiting
        case .waiting(let hold): hold == .none ? .waiting : .held(wifi: hold == .wifi)
        case .uploading: .sending(percent: -1)         // a photo is one small file: no honest percent
        case .done: .ready
        case .failed(let canRetry): .failed(canRetry: canRetry)
        }
    }
}

extension ClipEntry {
    var itemState: ItemState {
        switch phase {
        case .inspecting, .preparing, .queued: .waiting
        case .uploading, .analysing: .sending(percent: CreateAttach.clipPercent(phase))
        case .held(let wifi): .held(wifi: wifi)
        case .ready: .ready
        case .failed(let f): f.problem == .stalled ? .sending(percent: 92) : .failed(canRetry: f.problem.canRetry)      // a clip that is only slow is never an error
        }
    }
}

/// The list Create shows, and removal with Undo: one list over the three places items live (photos from the phone, My media items, videos from the phone).
@MainActor @Observable
final class AttachBoard {
    /// What the Undo window can bring back.
    struct Pending: Equatable { var photoIDs: [String]; var clipIDs: [String]; var libraryIDs: [String]; var count: Int { photoIDs.count + clipIDs.count + libraryIDs.count } }
    private(set) var pending: Pending?
    @ObservationIgnored private var libraryStash: [(Int, LibraryPhoto)] = []
    @ObservationIgnored private var timer: Task<Void, Never>?

    func items(create: CreateModel, library: [LibraryPhoto]) -> [AttachedItem] {
        var out: [AttachedItem] = []
        for p in create.photos.items { out.append(AttachedItem(id: p.id, kind: .photo, origin: .phonePhoto, state: create.photos.up(p.id)?.itemState ?? .ready, seq: p.seq)) }
        for l in library { out.append(AttachedItem(id: l.id, kind: l.isVideo ? .video : .photo, origin: l.isVideo ? .libraryVideo : .libraryPhoto, seconds: l.isVideo ? l.duration : nil, seq: create.librarySeq[l.id])) }
        for c in create.clips.entries { out.append(AttachedItem(id: c.id, kind: .video, origin: .phoneVideo, state: c.itemState, seconds: c.duration, seq: c.seq)) }
        // R315: whole phone videos ("Uploading 42%" is the real share of the bytes that are up), and the picks the system is still handing over (a quiet tile each)
        for w in create.whole?.items ?? [] { out.append(AttachedItem(id: w.id, kind: .video, origin: .phoneVideo, state: WaitMapping.itemState(w), seconds: w.duration, seq: w.seq)) }
        for a in create.whole?.arriving ?? [] { out.append(AttachedItem(id: a.id, kind: .video, origin: .phoneVideo, state: .waiting, seq: a.seq)) }
        return CreateAttach.inAttachOrder(out)
    }

    /// "Remove 4": gone from the screen at once; nothing is deleted and no upload stopped for six seconds (Undo). A second removal makes the first final.
    func remove(_ ids: [String], create: CreateModel, model: AppModel, items: [AttachedItem]) {
        commit(create: create)
        let chosen = Set(ids)
        let photoIDs = items.filter { chosen.contains($0.id) && $0.origin == .phonePhoto }.map(\.id)
        let clipIDs = items.filter { chosen.contains($0.id) && $0.origin == .phoneVideo }.map(\.id)
        let libraryIDs = items.filter { chosen.contains($0.id) && ($0.origin == .libraryPhoto || $0.origin == .libraryVideo) }.map(\.id)
        create.photos.hide(photoIDs); create.clips.hide(clipIDs); create.whole?.hide(clipIDs)
        libraryStash = libraryIDs.compactMap { id in model.composerLibrary.firstIndex { $0.id == id }.map { ($0, model.composerLibrary[$0]) } }
        model.composerLibrary.removeAll { libraryIDs.contains($0.id) }
        let p = Pending(photoIDs: photoIDs, clipIDs: clipIDs, libraryIDs: libraryIDs)
        guard p.count > 0 else { return }
        pending = p
        UIAccessibility.post(notification: .announcement, argument: tr("cx.announce.removed", p.count))
        timer?.cancel()
        timer = Task { [weak self] in try? await Task.sleep(for: .seconds(6)); if !Task.isCancelled { self?.commit(create: create) } }
    }

    func undo(create: CreateModel, model: AppModel) {
        guard let p = pending else { return }
        timer?.cancel(); pending = nil
        create.photos.unhide(p.photoIDs); create.clips.unhide(p.clipIDs); create.whole?.unhide(p.clipIDs)
        model.composerLibrary = reinsert(model.composerLibrary, libraryStash)
        libraryStash = []
    }

    /// The window ended, a new removal started, or the draft was sent or discarded: the removal is final (uploads cancelled, files deleted).
    func commit(create: CreateModel) {
        guard let p = pending else { return }
        timer?.cancel(); pending = nil; libraryStash = []
        create.photos.commitRemove(p.photoIDs); create.clips.commitRemove(p.clipIDs); create.whole?.commitRemove(p.clipIDs)
    }
}

// MARK: tiles

/// One item as the strip and the grid draw it: the picture, the duration of a video, and its state (a bar while it goes up, a dim hourglass in line, a Wi-Fi or cloud mark while held, a red ring and "!" when it failed).
/// Never colour alone: every state also has its glyph and words (VoiceOver).
struct AttachTile: View {
    let item: AttachedItem
    let image: UIImage?
    /// nil: no select mark (the strip and the grid outside selection); true or false: the grid's select circle.
    var selected: Bool?
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    private var dim: Double {
        switch item.state { case .waiting: 0.38; case .held: 0.5; case .failed: 0.5; default: 0 }
    }

    var body: some View {
        Color.clear.overlay {      // the tile is exactly as big as the room it is given: a wide picture never pushes its neighbours
            ZStack {
                Color.clear.overlay { if let image { Image(uiImage: image).resizable().scaledToFill() } else { Theme.surfaceRaised } }.clipped()
                if dim > 0 { Color.black.opacity(dim) }
                stateMark
                if item.isVideo { videoBadge }
                if case .sending(let p) = item.state { bar(p) }
                if let selected { select(selected) }
            }
        }
        .clipShape(RoundedRectangle(cornerRadius: Theme.Radii.thumb, style: .continuous))
        .overlay { if case .failed = item.state { RoundedRectangle(cornerRadius: Theme.Radii.thumb, style: .continuous).strokeBorder(Theme.danger, lineWidth: 2) } }
        .accessibilityHidden(true)
    }

    @ViewBuilder private var stateMark: some View {
        switch item.state {
        case .waiting: Image(systemName: "hourglass").font(.vmk(16, weight: .semibold)).foregroundStyle(Theme.onMedia.opacity(0.92))
        case .held(let wifi): Image(systemName: wifi ? "wifi.slash" : "icloud.slash").font(.vmk(18, weight: .semibold)).foregroundStyle(Theme.onMedia)
        case .failed: Image(systemName: "exclamationmark").font(.vmk(14, weight: .heavy)).foregroundStyle(.white).frame(width: 26, height: 26).background(Theme.dangerSolid, in: Circle())
        default: EmptyView()
        }
    }

    private var videoBadge: some View {
        VStack { Spacer(minLength: 0)
            HStack(spacing: 3) {
                Image(systemName: "play.fill").font(.vmk(8, weight: .bold))
                Text(DurationFormat.clock(item.seconds)).font(.vmk(10, weight: .semibold).monospacedDigit()).lineLimit(1).minimumScaleFactor(0.7)
                Spacer(minLength: 0)
            }
            .foregroundStyle(Theme.onMedia).padding(.horizontal, 4).padding(.vertical, 2)
            .background(Theme.mediaInk.opacity(0.62), in: Capsule()).dynamicTypeSize(...DynamicTypeSize.large)      // a 64 pt tile cannot hold a bigger badge.padding(3).padding(.bottom, { if case .sending = item.state { 4 } else { 0 } }())
        }
    }

    private func bar(_ percent: Int) -> some View {
        VStack { Spacer(minLength: 0)
            GeometryReader { g in
                ZStack(alignment: .leading) {
                    Rectangle().fill(Color.black.opacity(0.45))
                    Rectangle().fill(Theme.live).frame(width: g.size.width * (percent < 0 ? 1 : CGFloat(min(100, percent)) / 100))
                        .animation(reduceMotion ? nil : .linear(duration: 0.25), value: percent)
                }
            }.frame(height: 4)
        }
    }

    private func select(_ on: Bool) -> some View {
        VStack { HStack { Spacer(minLength: 0)
            Image(systemName: on ? "checkmark.circle.fill" : "circle").font(.vmk(20, weight: .semibold)).foregroundStyle(on ? Theme.primary : Theme.onMedia)
                .background(Circle().fill(on ? Color.white : Color.black.opacity(0.25)).padding(2)).padding(4) }
            Spacer(minLength: 0)
        }
    }
}

/// A tile with its picture: a phone photo and a phone video have it already, a My media item loads its thumbnail.
struct AttachTileView: View {
    @Environment(AppModel.self) private var model
    let item: AttachedItem
    let create: CreateModel
    let library: [String: LibraryPhoto]
    var selected: Bool?
    @State private var libraryImage: UIImage?

    private var image: UIImage? {
        switch item.origin {
        case .phonePhoto: create.photos.items.first { $0.id == item.id }?.thumbnail
        case .phoneVideo: create.whole?.poster(for: item.id) ?? create.clips.entries.first { $0.id == item.id }?.thumbnail.flatMap { ClipThumbCache.image(id: item.id, data: $0) }
        case .libraryPhoto, .libraryVideo: libraryImage
        }
    }

    var body: some View {
        AttachTile(item: item, image: image, selected: selected)
            .task(id: item.id) { if item.origin == .libraryPhoto || item.origin == .libraryVideo, libraryImage == nil, let p = library[item.id] { libraryImage = await model.media?.thumbnail(for: p) } }
    }
}

// MARK: the dock

/// The strip and the counter row. `menu` is the attach menu (the "+" at the end of the strip). Nothing else is ever added to the counter row.
struct AttachDock<MenuContent: View>: View {
    @Environment(\.dynamicTypeSize) private var typeSize
    let items: [AttachedItem]
    let create: CreateModel
    let library: [String: LibraryPhoto]
    let cap: Int
    let locked: Bool
    var onOpenGrid: (String?) -> Void
    var onRetry: (AttachedItem) -> Void
    var onUseMobileData: () -> Void
    var onRetryAll: () -> Void
    /// The size of a tile: 64 pt; R363 (the redesign): 56 pt, and 36 pt with the keyboard open (one row, nothing covers the suggestions).
    var thumb: CGFloat = 64
    @ViewBuilder var menu: () -> MenuContent

    private var counts: CreateAttach.Counts { CreateAttach.counts(items) }
    private var counter: String { CreateAttach.capText(total: counts.total, cap: cap) ?? CreateAttach.counterText(counts) ?? "" }
    private var status: CreateAttach.Status {
        let p = create.photos.preparing
        return CreateAttach.status(items, preparingDone: p?.done ?? 0, preparingTotal: p?.total ?? 0)
    }
    private var trailing: CreateAttach.Trailing { CreateAttach.trailing(items) }

    var body: some View {
        VStack(alignment: .leading, spacing: Theme.Space.xs) {
            strip
            counterRow
        }
        .accessibilityElement(children: .contain).accessibilityIdentifier("attachDock")
    }

    private var strip: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            LazyHStack(spacing: 8) {
                ForEach(Array(items.enumerated()), id: \.element.id) { index, item in
                    Button {
                        if case .failed(true) = item.state { onRetry(item) } else { onOpenGrid(item.id) }
                    } label: {
                        AttachTileView(item: item, create: create, library: library).frame(width: thumb, height: thumb)
                    }
                    .buttonStyle(.plain).frame(minWidth: 44, minHeight: 44)
                    .accessibilityElement(children: .ignore)
                    .accessibilityLabel(CreateAttach.describe(item, index: index, total: items.count))
                    .accessibilityAddTraits(.isButton).accessibilityIdentifier("attachedTile")
                }
                if create.photos.loading > 0 { ProgressView().frame(width: thumb, height: thumb).accessibilityHidden(true) }
                if !locked {
                    Menu { menu() } label: {
                        Image(systemName: "plus").font(.role(.headline)).foregroundStyle(Theme.primary).frame(width: thumb, height: thumb)
                            .background(Theme.primaryContainer, in: RoundedRectangle(cornerRadius: Theme.Radii.thumb, style: .continuous))
                    }
                    .menuOrder(.fixed).accessibilityLabel(tr("media.add_photos")).accessibilityIdentifier("editPhotos")
                }
            }
            .padding(.vertical, 2)
        }
        .frame(height: max(thumb + 6, Theme.minTouch))      // the strip is one row: it never takes the room of the prompt
        .scrollClipDisabled()
        .accessibilityElement(children: .contain)
        .accessibilityLabel(CreateAttach.counterText(counts) ?? "").accessibilityIdentifier("attachStrip")
    }

    private var counterRow: some View {
        WrapLayout(spacing: Theme.Space.s) {
            Button { onOpenGrid(nil) } label: {
                HStack(spacing: 4) {
                    Text(counter).font(.role(.subhead, weight: .semibold)).monospacedDigit().foregroundStyle(Theme.primary)
                    Image(systemName: "chevron.right").font(.vmk(12, weight: .bold)).foregroundStyle(Theme.primary).flipsForRightToLeftLayoutDirection(true)
                }
                .frame(minHeight: Theme.minTouch).contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel(tr("cx.count.a11y", CreateAttach.counterText(counts) ?? counter)).accessibilityIdentifier("attachCounter")
            if let text = status.text {
                Text("· " + text).font(.role(.subhead)).foregroundStyle(Theme.textSecondary).monospacedDigit().frame(minHeight: Theme.minTouch)
                    .accessibilityLabel(text).accessibilityIdentifier("attachStatus")
            }
            if let title = CreateAttach.trailingTitle(trailing) {
                Button { trailing == .useMobileData ? onUseMobileData() : onRetryAll() } label: { Text(title).font(.role(.subhead, weight: .semibold)).foregroundStyle(Theme.primary).frame(minHeight: Theme.minTouch).contentShape(Rectangle()) }
                    .buttonStyle(.plain).accessibilityIdentifier(trailing == .useMobileData ? "useMobileData" : "attachRetry")
            }
        }
        .onChange(of: statusAnnouncement) { _, text in if let text { UIAccessibility.post(notification: .announcement, argument: text) } }
    }

    /// Upload progress is read out politely at 25, 50, 75 and 100 percent and on every change of state, never every percent.
    private var statusAnnouncement: String? {
        switch status {
        case .none: nil
        case .uploading(let p): tr("cx.up.progress", p >= 100 ? 100 : (p / 25) * 25)
        default: status.text
        }
    }
}

// MARK: the grid sheet

/// Every item with its state, however many: All | Photos | Videos, Select, "Select all N", "Remove N" with Undo. Removing never touches the originals on the phone or in the library.
struct AttachGridSheet: View {
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    @Environment(\.dynamicTypeSize) private var typeSize
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    let create: CreateModel
    let board: AttachBoard
    let cap: Int
    var scrollTo: String?
    @State private var filter = CreateAttach.GridFilter.all
    @State private var selection = GridSelection()

    private var items: [AttachedItem] { board.items(create: create, library: model.composerLibrary) }
    private var library: [String: LibraryPhoto] { Dictionary(model.composerLibrary.map { ($0.id, $0) }, uniquingKeysWith: { a, _ in a }) }
    private var shown: [AttachedItem] { CreateAttach.filter(items, filter) }
    private var failed: Int { items.filter { if case .failed = $0.state { true } else { false } }.count }
    private var columns: [GridItem] { Array(repeating: GridItem(.flexible(), spacing: 8), count: CreateAttach.gridColumns(accessibilitySize: typeSize.isAccessibilitySize)) }

    var body: some View {
        NavigationStack {
            VStack(spacing: Theme.Space.s) {
                Picker("", selection: $filter) {
                    ForEach(CreateAttach.GridFilter.allCases, id: \.self) { f in Text(CreateAttach.filterTitle(f, count: CreateAttach.filterCount(items, f))).tag(f) }
                }
                .pickerStyle(.segmented).padding(.horizontal, Theme.gutter).accessibilityIdentifier("gridFilter")
                if failed > 0 {
                    HStack {
                        Label(tr("cx.grid.failed_line", failed), systemImage: "exclamationmark.circle").font(.role(.subhead)).foregroundStyle(Theme.text).labelStyle(DangerMarkLabel())
                        Spacer(minLength: Theme.Space.s)
                        Button(tr("cx.up.retry")) { retryAll() }.buttonStyle(TextButtonStyle()).accessibilityIdentifier("gridRetry")
                    }
                    .padding(.horizontal, Theme.gutter)
                }
                if !create.clips.isEmpty, let m = model.media, m.videoEntry.allowsKeep { KeepInMediaRow(clips: create.clips, keeper: m.keeper).padding(.horizontal, Theme.gutter) }
                grid
            }
            .background(Theme.surface)
            .safeAreaInset(edge: .bottom, spacing: 0) { bottomBar }
            .navigationTitle("").navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .principal) {
                    VStack(spacing: 0) {
                        Text(selection.active ? tr("cx.grid.selected", selection.count) : tr("cx.grid.title")).font(.role(.headline)).foregroundStyle(Theme.text).accessibilityAddTraits(.isHeader).accessibilityIdentifier("gridTitle")
                        Text(tr("cx.grid.sub", items.count, cap)).font(.role(.caption)).monospacedDigit().foregroundStyle(Theme.textSecondary).accessibilityIdentifier("gridSub")
                    }
                    .accessibilityElement(children: .combine)
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button(selection.active ? tr("cx.grid.done") : tr("cx.grid.select")) {
                        Haptics.play(.selection)
                        if selection.active { selection.done() } else { selection.begin() }
                    }
                    .frame(minWidth: Theme.minTouch, minHeight: Theme.minTouch).accessibilityIdentifier("gridSelect")
                }
            }
        }
        .presentationDetents([.large]).presentationDragIndicator(.visible).presentationBackground(Theme.surface)
        .overlay(alignment: .bottom) { undo }
        .onDisappear { board.commit(create: create) }
        .onChange(of: items.map(\.id)) { _, ids in selection.prune(alive: Set(ids)) }
        .accessibilityIdentifier("attachGrid")
    }

    private var grid: some View {
        ScrollViewReader { proxy in
            ScrollView {
                if shown.isEmpty { Text(tr("cx.grid.empty")).font(.role(.body)).foregroundStyle(Theme.textSecondary).frame(maxWidth: .infinity).padding(.top, Theme.Space.xxl).accessibilityIdentifier("gridEmpty") }
                LazyVGrid(columns: columns, spacing: 8) {
                    ForEach(Array(shown.enumerated()), id: \.element.id) { index, item in
                        Button { tap(item) } label: {
                            Color.clear.aspectRatio(1, contentMode: .fit)
                                .overlay { AttachTileView(item: item, create: create, library: library, selected: selection.active ? selection.contains(item.id) : nil) }
                        }
                        .buttonStyle(.plain).id(item.id)
                        .onLongPressGesture(minimumDuration: 0.4) { Haptics.play(.selection); selection.toggle(item.id) }
                        .accessibilityElement(children: .ignore)
                        .accessibilityLabel(CreateAttach.describe(item, index: index, total: shown.count, selected: selection.active ? selection.contains(item.id) : nil))
                        .accessibilityAddTraits(.isButton).accessibilityIdentifier("gridTile")
                    }
                }
                .padding(.horizontal, Theme.gutter).padding(.bottom, 90)
            }
            .onAppear { if let id = scrollTo { proxy.scrollTo(id, anchor: .center) } }
        }
    }

    @ViewBuilder private var bottomBar: some View {
        if selection.active {
            HStack {
                Button(tr("cx.grid.select_all", shown.count)) { Haptics.play(.selection); selection.selectAll(shown.map(\.id)) }
                    .buttonStyle(TextButtonStyle()).disabled(shown.isEmpty || selection.allSelected(shown.map(\.id))).accessibilityIdentifier("gridSelectAll")
                Spacer(minLength: Theme.Space.s)
                Button { remove() } label: { Text(tr("cx.grid.remove", selection.count)).font(.role(.headline)).foregroundStyle(Theme.danger).padding(.horizontal, Theme.Space.xl).frame(minHeight: Theme.minTouch + 4).background(Theme.dangerContainer, in: Capsule()) }
                    .buttonStyle(.plain).disabled(selection.count == 0).opacity(selection.count == 0 ? 0.4 : 1).accessibilityIdentifier("gridRemove")
            }
            .padding(.horizontal, Theme.gutter).padding(.vertical, Theme.Space.s).background(Theme.surface)
        }
    }

    @ViewBuilder private var undo: some View {
        if let p = board.pending {
            ToastBar(text: tr("cx.grid.removed", p.count), symbol: nil, action: tr("cx.undo"), identifier: "undoToast") { Haptics.play(.selection); board.undo(create: create, model: model) }
                .padding(.horizontal, Theme.gutter).padding(.bottom, Theme.Space.m).transition(.opacity)
        }
    }

    private func tap(_ item: AttachedItem) {
        if selection.active { Haptics.play(.selection); selection.toggle(item.id); return }
        if case .failed(true) = item.state { retry(item) }
    }

    private func retry(_ item: AttachedItem) {
        switch item.origin { case .phonePhoto: create.photoQueue.retry(item.id); case .phoneVideo: create.retryVideo(item.id); default: break }
    }

    private func retryAll() { create.photoQueue.retryAll(); create.retryAllVideos() }

    private func remove() {
        let ids = selection.selected
        Haptics.play(.selection)
        board.remove(ids, create: create, model: model, items: items)
        selection.done()
    }
}


/// R289 (precaution): a phone video's poster is decoded ONCE per tile, not every time the screen is drawn (with hundreds of videos the progress of each upload redraws the strip many times a second).
@MainActor enum ClipThumbCache {
    private static let cache: NSCache<NSString, UIImage> = { let c = NSCache<NSString, UIImage>(); c.countLimit = 600; return c }()
    static func image(id: String, data: Data) -> UIImage? {
        let key = "\(id)-\(data.count)" as NSString
        if let hit = cache.object(forKey: key) { return hit }
        guard let img = UIImage(data: data) else { return nil }
        cache.setObject(img, forKey: key)
        return img
    }
}
