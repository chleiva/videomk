import PhotosUI
import SwiftUI
import UniformTypeIdentifiers
import VideoMKCore

// R474 brand kit (docs/BRAND_KIT.md section 11): Settings > Brand. One pushed page: colour, font, logo, closing card and line, the corner logo where the plan has it, a preview of the three
// backgrounds after saving, Save, Remove brand. Nothing is sent until Save (the logo goes up on its own, it is one file the server re-encodes). The rules live in VideoMKCore/BrandKit.swift.

@MainActor @Observable
final class BrandModel {
    enum Phase: Equatable { case idle, loading, ready, unavailable, failed }
    private(set) var phase = Phase.idle
    private(set) var view: BrandView?
    var draft = BrandSettings()
    var hexText = BrandRules.defaultColour.uppercased()
    private(set) var busy = false
    private(set) var logoBusy = false
    /// One line under the bar: "Brand saved.", "Brand removed." or the server's own sentence.
    private(set) var notice: String?
    private(set) var noticeIsError = false
    private let api: (any BrandServing)?
    /// Called after a save or a removal: Create reads its capabilities again ("Use my brand" shows only for a saved brand).
    @ObservationIgnored var onChanged: (() -> Void)?

    init(api: (any BrandServing)?) { self.api = api }

    var exists: Bool { view?.exists == true }
    var fonts: [BrandFont] { view?.fonts ?? [] }
    var lineMax: Int { view?.lineMax ?? 60 }
    var problem: BrandRules.Problem? { guard let v = view else { return .font }; return BrandRules.problem(draft, fonts: v.fonts, lineMax: v.lineMax) }
    var dirty: Bool { !exists || draft != view?.settings }
    var canSave: Bool { view != nil && problem == nil && dirty && !busy }

    func load() async {
        guard let api, phase != .loading else { if api == nil { phase = .unavailable }; return }
        if view == nil { phase = .loading }
        do {
            guard let v = try await api.loadBrand() else { phase = .unavailable; return }
            adopt(v); phase = .ready
        } catch { if view == nil { phase = .failed } }
    }

    private func adopt(_ v: BrandView) { view = v; draft = v.settings; hexText = v.settings.colour.uppercased() }

    /// The hex field: a valid colour is taken at once (the picker follows); anything else waits and says why under the field.
    func typed(_ text: String) { hexText = text; if let c = BrandRules.normaliseColour(text) { draft.colour = c } }
    var hexInvalid: Bool { BrandRules.normaliseColour(hexText) == nil }
    func picked(_ hex: String) { draft.colour = hex; hexText = hex.uppercased() }

    func save() async {
        guard let api, canSave else { return }
        busy = true; defer { busy = false }
        var s = draft; s.line = BrandRules.cleanLine(s.line, max: lineMax)
        switch await api.saveBrand(s) {
        case .ok(let v?): adopt(v); say(tr("settings.brand.saved")); Haptics.play(.uploadDone); onChanged?()
        case .ok(nil): say(tr("err.server"), error: true)
        case .failed(let m): say(m ?? tr("err.server"), error: true)
        }
    }

    func remove() async {
        guard let api else { return }
        busy = true; defer { busy = false }
        switch await api.removeBrand() {
        case .ok(let v): if let v { adopt(v) } else { view?.exists = false }; say(tr("settings.brand.removed")); onChanged?()
        case .failed(let m): say(m ?? tr("err.server"), error: true)
        }
    }

    func uploadLogo(_ data: Data) async {
        guard let api else { return }
        guard BrandRules.logoAllowed(data) else { say(tr("settings.brand.logo_type"), error: true); return }
        guard data.count <= (view?.logoMaxBytes ?? 2 * 1024 * 1024) else { say(tr("settings.brand.logo_big"), error: true); return }
        logoBusy = true; defer { logoBusy = false }
        let keep = draft
        switch await api.uploadBrandLogo(data) {
        case .ok(let v?): view = v; draft = keep; Haptics.play(.uploadDone)      // the unsaved choices stay as they were
        case .ok(nil): say(tr("err.server"), error: true)
        case .failed(let m): say(m ?? tr("err.server"), error: true)
        }
    }

    func removeLogo() async {
        guard let api else { return }
        logoBusy = true; defer { logoBusy = false }
        let keep = draft
        switch await api.removeBrandLogo() {
        case .ok(let v?): view = v; draft = keep; draft.cornerLogo = false
        case .ok(nil): break
        case .failed(let m): say(m ?? tr("err.server"), error: true)
        }
    }

    func say(_ text: String, error: Bool = false) {
        notice = text; noticeIsError = error
        UIAccessibility.post(notification: .announcement, argument: text)
    }
    func clearNotice() { notice = nil }

    /// The Settings row's value: the font name (the colour dot is drawn beside it), or nil for "Set up".
    var rowFont: String? { exists ? fonts.first { $0.id == view?.settings.font }?.label : nil }
}

struct BrandSettingsView: View {
    @Bindable var brand: BrandModel
    @State private var photo: PhotosPickerItem?
    @State private var showFiles = false
    @State private var confirmRemove = false
    @FocusState private var focus: Field?
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    enum Field { case hex, line }

    var body: some View {
        Group {
            switch brand.phase {
            case .ready: content
            case .unavailable, .failed:
                VStack(spacing: Theme.Space.m) {
                    Text(tr(brand.phase == .failed ? "err.network" : "settings.brand.unavailable")).font(.role(.body)).foregroundStyle(Theme.textSecondary).multilineTextAlignment(.center)
                    if brand.phase == .failed { Button(tr("common.try_again")) { Task { await brand.load() } }.buttonStyle(TonalButtonStyle(fullWidth: false)) }
                }
                .padding(Theme.gutter).frame(maxWidth: .infinity, maxHeight: .infinity)
            default: ProgressView().frame(maxWidth: .infinity, maxHeight: .infinity).accessibilityLabel(tr("common.loading"))
            }
        }
        .background(Theme.background.ignoresSafeArea())
        .navigationTitle(tr("settings.brand.title")).navigationBarTitleDisplayMode(.inline)
        .toolbar(.visible, for: .navigationBar)
        .toolbar { ToolbarItemGroup(placement: .keyboard) { Spacer(); Button(tr("common.done")) { focus = nil } } }
        .task { await brand.load() }
        .onDisappear { brand.clearNotice() }
        .accessibilityIdentifier("brandSettings")
    }

    private var content: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: Theme.Space.xl) {
                Text(tr(brand.exists ? "settings.brand.note_on" : "settings.brand.note_empty")).font(.role(.subhead)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true)
                colourSection
                fontSection
                logoSection
                cardSection
                if brand.exists, let v = brand.view, !v.preview.isEmpty { previewSection(v) }
                if brand.exists {
                    Button(role: .destructive) { confirmRemove = true } label: { Text(tr("settings.brand.remove")).font(.role(.body, weight: .medium)).foregroundStyle(Theme.danger).frame(maxWidth: .infinity, minHeight: Theme.minTouch) }
                        .buttonStyle(.plain).disabled(brand.busy).accessibilityIdentifier("brandRemove")
                        .confirmationDialog(tr("settings.brand.remove_confirm"), isPresented: $confirmRemove, titleVisibility: .visible) {
                            Button(tr("settings.brand.remove_yes"), role: .destructive) { Task { await brand.remove() } }
                            Button(tr("settings.brand.remove_no"), role: .cancel) {}
                        }
                }
            }
            .padding(.horizontal, Theme.gutter).padding(.top, Theme.Space.m).padding(.bottom, Theme.Space.xxl)
            .frame(maxWidth: 640).frame(maxWidth: .infinity)
        }
        .scrollDismissesKeyboard(.interactively)
        .safeAreaInset(edge: .bottom, spacing: 0) { saveBar }
        .disabled(brand.busy)
        .photosPicker(isPresented: $pickingPhoto, selection: $photo, matching: .images)
        .onChange(of: photo) { _, item in guard let item else { return }; Task { await loadPhoto(item); photo = nil } }
        .fileImporter(isPresented: $showFiles, allowedContentTypes: [.png, .jpeg, .svg]) { result in
            guard case .success(let url) = result else { return }
            let scoped = url.startAccessingSecurityScopedResource(); defer { if scoped { url.stopAccessingSecurityScopedResource() } }
            if let data = try? Data(contentsOf: url) { Task { await brand.uploadLogo(data) } }
        }
    }
    @State private var pickingPhoto = false

    // MARK: colour

    private var colourSection: some View {
        VStack(alignment: .leading, spacing: Theme.Space.s) {
            SectionLabel(tr("settings.brand.colour"))
            SettingsCard {
                HStack(spacing: Theme.Space.m) {
                    ColorPicker(selection: Binding(get: { Color(brandHex: brand.draft.colour) }, set: { if let hex = Self.hex($0) { brand.picked(hex) } }), supportsOpacity: false) {
                        Text(tr("settings.brand.colour_pick")).font(.role(.body)).foregroundStyle(Theme.text)
                    }
                    .accessibilityIdentifier("brandColourPicker")
                }
                .padding(.horizontal, Theme.Space.l).frame(minHeight: 52)
                SettingsDivider()
                HStack(spacing: Theme.Space.m) {
                    Circle().fill(Color(brandHex: brand.draft.colour)).frame(width: 28, height: 28).overlay(Circle().strokeBorder(Theme.outline, lineWidth: 1)).accessibilityHidden(true)
                    TextField(tr("settings.brand.colour_placeholder"), text: Binding(get: { brand.hexText }, set: { brand.typed($0) }))
                        .font(.role(.body).monospaced()).textInputAutocapitalization(.characters).autocorrectionDisabled().keyboardType(.asciiCapable)
                        .focused($focus, equals: .hex).submitLabel(.done)
                        .accessibilityLabel(tr("settings.brand.colour")).accessibilityIdentifier("brandHex")
                }
                .padding(.horizontal, Theme.Space.l).frame(minHeight: 52)
            }
            if brand.hexInvalid {
                Label(tr("settings.brand.err_colour"), systemImage: "exclamationmark.circle").font(.role(.footnote)).foregroundStyle(Theme.danger).fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("brandHexError")
            }
        }
    }

    // MARK: font

    private var fontSection: some View {
        VStack(alignment: .leading, spacing: Theme.Space.s) {
            SectionLabel(tr("settings.brand.font"))
            SettingsCard {
                ForEach(Array(brand.fonts.enumerated()), id: \.element.id) { i, f in
                    if i > 0 { SettingsDivider() }
                    Button { brand.draft.font = f.id; Haptics.play(.selection) } label: {
                        HStack(spacing: Theme.Space.m) {
                            Text(f.label).font(Self.previewFont(f.kind)).foregroundStyle(Theme.text).multilineTextAlignment(.leading)
                            Spacer(minLength: Theme.Space.s)
                            if brand.draft.font == f.id { Image(systemName: "checkmark").font(.role(.body, weight: .semibold)).foregroundStyle(Theme.primary).accessibilityHidden(true) }
                        }
                        .padding(.horizontal, Theme.Space.l).frame(minHeight: 52).contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .accessibilityAddTraits(brand.draft.font == f.id ? [.isButton, .isSelected] : .isButton)
                    .accessibilityIdentifier("brandFont_\(f.id)")
                }
            }
            Text(tr("settings.brand.font_hint")).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true).padding(.horizontal, Theme.Space.xs)
        }
    }

    // MARK: logo

    private var logoSection: some View {
        VStack(alignment: .leading, spacing: Theme.Space.s) {
            SectionLabel(tr("settings.brand.logo"))
            SettingsCard {
                HStack(spacing: Theme.Space.m) {
                    ZStack {
                        RoundedRectangle(cornerRadius: Theme.Radii.thumb, style: .continuous).fill(Theme.surfaceRaised)
                        if brand.logoBusy { ProgressView() }
                        else if brand.view?.hasLogo == true, let url = brand.view?.logoURL {
                            AsyncImage(url: url) { img in img.resizable().scaledToFit().padding(6) } placeholder: { ProgressView() }
                                .accessibilityLabel(tr("settings.brand.logo_alt"))
                        } else { Image(systemName: "photo").font(.role(.title)).foregroundStyle(Theme.textSecondary).accessibilityHidden(true) }
                    }
                    .frame(width: 64, height: 64)
                    VStack(alignment: .leading, spacing: Theme.Space.xs) {
                        Menu {
                            Button { pickingPhoto = true } label: { Label(tr("settings.brand.logo_photos"), systemImage: "photo.on.rectangle") }
                            Button { showFiles = true } label: { Label(tr("settings.brand.logo_files"), systemImage: "folder") }
                        } label: {
                            Text(tr(brand.view?.hasLogo == true ? "settings.brand.logo_replace" : "settings.brand.logo_add")).font(.role(.body, weight: .medium)).foregroundStyle(Theme.primary)
                                .frame(minHeight: Theme.minTouch)
                        }
                        .disabled(brand.logoBusy).accessibilityIdentifier("brandLogoAdd")
                        if brand.view?.hasLogo == true {
                            Button { Task { await brand.removeLogo() } } label: { Text(tr("settings.brand.logo_remove")).font(.role(.subhead)).foregroundStyle(Theme.danger).frame(minHeight: Theme.minTouch) }
                                .buttonStyle(.plain).disabled(brand.logoBusy).accessibilityIdentifier("brandLogoRemove")
                        }
                    }
                    Spacer(minLength: 0)
                }
                .padding(.horizontal, Theme.Space.l).padding(.vertical, Theme.Space.s)
            }
            Text(tr("settings.brand.logo_hint")).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true).padding(.horizontal, Theme.Space.xs)
        }
    }

    private func loadPhoto(_ item: PhotosPickerItem) async {
        guard let raw = try? await item.loadTransferable(type: Data.self) else { brand.say(tr("settings.brand.logo_type"), error: true); return }
        // a photo comes as HEIC or JPEG: sent as PNG (keeps transparency), at most 1024 px on its longest side (the server keeps at most that too)
        guard let image = UIImage(data: raw) else { brand.say(tr("settings.brand.logo_type"), error: true); return }
        let side = max(image.size.width, image.size.height), scale = side > 1024 ? 1024 / side : 1
        let size = CGSize(width: (image.size.width * scale).rounded(), height: (image.size.height * scale).rounded())
        let format = UIGraphicsImageRendererFormat.default(); format.scale = 1
        let png = UIGraphicsImageRenderer(size: size, format: format).pngData { _ in image.draw(in: CGRect(origin: .zero, size: size)) }
        await brand.uploadLogo(png)
    }

    // MARK: closing card

    private var cardSection: some View {
        VStack(alignment: .leading, spacing: Theme.Space.s) {
            SectionLabel(tr("settings.brand.card"))
            SettingsCard {
                Toggle(isOn: $brand.draft.closingCard) {
                    VStack(alignment: .leading, spacing: 2) {
                        Text(tr("settings.brand.card")).font(.role(.body)).foregroundStyle(Theme.text)
                        Text(tr("settings.brand.card_hint")).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true)
                    }
                }
                .tint(Theme.primary).padding(.horizontal, Theme.Space.l).padding(.vertical, Theme.Space.s).frame(minHeight: 52).accessibilityIdentifier("brandCardToggle")
                if brand.draft.closingCard {
                    SettingsDivider()
                    VStack(alignment: .leading, spacing: Theme.Space.xs) {
                        TextField(tr("settings.brand.line_placeholder"), text: Binding(get: { brand.draft.line }, set: { brand.draft.line = String(BrandRules.cleanLine($0, max: brand.lineMax + 1).prefix(brand.lineMax)) }))
                            .font(.role(.body)).focused($focus, equals: .line).submitLabel(.done)
                            .accessibilityLabel(tr("settings.brand.line")).accessibilityIdentifier("brandLine")
                        Text(tr("settings.brand.line_left", max(0, brand.lineMax - brand.draft.line.count))).font(.role(.caption)).monospacedDigit().foregroundStyle(Theme.textSecondary)
                            .accessibilityIdentifier("brandLineLeft")
                    }
                    .padding(.horizontal, Theme.Space.l).padding(.vertical, Theme.Space.s).frame(minHeight: 52)
                }
                if brand.view?.cornerAvailable == true {
                    SettingsDivider()
                    Toggle(isOn: $brand.draft.cornerLogo) {
                        VStack(alignment: .leading, spacing: 2) {
                            Text(tr("settings.brand.corner")).font(.role(.body)).foregroundStyle(Theme.text)
                            Text(tr(brand.view?.hasLogo == true ? "settings.brand.corner_hint" : "settings.brand.corner_needs_logo")).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true)
                        }
                    }
                    .tint(Theme.primary).padding(.horizontal, Theme.Space.l).padding(.vertical, Theme.Space.s).frame(minHeight: 52)
                    .disabled(brand.view?.hasLogo != true).accessibilityIdentifier("brandCornerToggle")
                }
            }
        }
    }

    // MARK: preview

    private func previewSection(_ v: BrandView) -> some View {
        VStack(alignment: .leading, spacing: Theme.Space.s) {
            SectionLabel(tr("settings.brand.preview"))
            HStack(spacing: Theme.Space.s) {
                ForEach(v.preview, id: \.id) { p in
                    VStack(alignment: .leading, spacing: Theme.Space.xs) {
                        Text(verbatim: "Aa").font(Self.previewFont(v.fonts.first { $0.id == v.settings.font }?.kind ?? "sans", size: .title)).foregroundStyle(Color(brandHex: p.value.title))
                        Capsule().fill(Color(brandHex: p.value.accent)).frame(width: 32, height: 4)
                    }
                    .padding(Theme.Space.m).frame(maxWidth: .infinity, minHeight: 72, alignment: .leading)
                    .background(Color(brandHex: p.value.background), in: RoundedRectangle(cornerRadius: Theme.Radii.thumb, style: .continuous))
                    .overlay(RoundedRectangle(cornerRadius: Theme.Radii.thumb, style: .continuous).strokeBorder(Theme.outline, lineWidth: 1))
                }
            }
            .accessibilityElement(children: .ignore).accessibilityLabel(tr("settings.brand.preview_alt")).accessibilityIdentifier("brandPreview")
            if v.adjusted { Text(tr("settings.brand.adjusted")).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true).accessibilityIdentifier("brandAdjusted") }
        }
    }

    // MARK: the bar

    private var saveBar: some View {
        VStack(spacing: Theme.Space.xs) {
            if let n = brand.notice {
                Label(n, systemImage: brand.noticeIsError ? "exclamationmark.circle" : "checkmark.circle").font(.role(.footnote)).foregroundStyle(brand.noticeIsError ? Theme.danger : Theme.textSecondary)
                    .fixedSize(horizontal: false, vertical: true).frame(maxWidth: .infinity, alignment: .leading).accessibilityIdentifier("brandNotice")
            }
            Button { focus = nil; Task { await brand.save() } } label: {
                HStack(spacing: Theme.Space.s) { if brand.busy { ProgressView().tint(Theme.onPrimary) }; Text(tr(brand.exists ? "settings.brand.save" : "settings.brand.create")) }
            }
            .buttonStyle(PrimaryButtonStyle(looksDisabled: !brand.canSave)).disabled(!brand.canSave).accessibilityIdentifier("brandSave")
        }
        .padding(.horizontal, Theme.gutter).padding(.top, Theme.Space.s).padding(.bottom, Theme.Space.s)
        .frame(maxWidth: 640).frame(maxWidth: .infinity)
        .background(Theme.background.opacity(0.96).ignoresSafeArea(edges: .bottom))
        .overlay(alignment: .top) { Rectangle().fill(Theme.outline).frame(height: 0.5) }
    }

    // MARK: helpers

    /// How a brand font is suggested on the phone (the video is drawn with the real face on the server): serif, mono, hand, or the app's own.
    static func previewFont(_ kind: String, size: Font.TextStyle = .body) -> Font {
        switch kind {
        case "serif": .system(size, design: .serif).weight(.semibold)
        case "mono": .system(size, design: .monospaced).weight(.semibold)
        case "hand": .custom("Bradley Hand", size: size == .title ? 28 : 19, relativeTo: size).weight(.bold)
        default: .system(size).weight(.semibold)
        }
    }

    static func hex(_ c: Color) -> String? {
        var r: CGFloat = 0, g: CGFloat = 0, b: CGFloat = 0, a: CGFloat = 0
        guard UIColor(c).getRed(&r, green: &g, blue: &b, alpha: &a) else { return nil }
        func h(_ v: CGFloat) -> String { String(format: "%02x", Int((min(1, max(0, v)) * 255).rounded())) }
        return "#" + h(r) + h(g) + h(b)
    }
}

/// The Settings row: "Brand", with the saved colour as a dot and the font name, or "Set up".
struct BrandSettingsRow: View {
    let brand: BrandModel
    var body: some View {
        HStack(spacing: Theme.Space.m) {
            Image(systemName: "paintpalette").font(.role(.body)).foregroundStyle(Theme.textSecondary).frame(width: 28).accessibilityHidden(true)
            Text(tr("settings.brand.title")).font(.role(.body)).foregroundStyle(Theme.text)
            Spacer(minLength: Theme.Space.s)
            if let font = brand.rowFont, let v = brand.view {
                Circle().fill(Color(brandHex: v.settings.colour)).frame(width: 14, height: 14).overlay(Circle().strokeBorder(Theme.outline, lineWidth: 1)).accessibilityHidden(true)
                Text(font).font(.role(.subhead)).foregroundStyle(Theme.textSecondary).lineLimit(1)
            } else {
                Text(tr("settings.brand.set_up")).font(.role(.subhead)).foregroundStyle(Theme.textSecondary)
            }
            Image(systemName: "chevron.right").font(.role(.footnote, weight: .semibold)).foregroundStyle(Theme.textSecondary).accessibilityHidden(true)
        }
        .padding(.horizontal, Theme.Space.l).padding(.vertical, Theme.Space.s).frame(minHeight: 52).contentShape(Rectangle())
        .accessibilityElement(children: .combine).accessibilityIdentifier("brandRow")
        .task { if brand.phase == .idle { await brand.load() } }
    }
}

extension Color {
    /// "#rrggbb" (normalised by `BrandRules`) as a colour; the app's primary for anything else.
    init(brandHex: String) {
        let hex = BrandRules.normaliseColour(brandHex) ?? BrandRules.defaultColour
        self.init(hex: UInt32(hex.dropFirst(), radix: 16) ?? 0x4b45e0)
    }
}
