import SwiftUI
import VideoMKCore

// R485 (docs/BACKGROUND_PICKER_R485.md): the Background picture beside the characters: Automatic and the server's backdrops as small pictures in the video's frame shape.
// Drawn only when `capabilities.looks.backdrop` lists it. "My own picture" is in the core model (BackdropChoice, BackdropRules) and is not offered in this view yet.

/// The backdrops as a row of small pictures with their names. Chosen: a ring on the picture (selection is shown one way).
struct BackdropTiles: View {
    @Bindable var create: CreateModel

    private var caps: BackdropCapabilities? { create.caps.backdrop }
    private var choice: BackdropChoice { BackdropRules.normalized(create.form.backdrop, caps: caps) }
    private var aspect: String { create.form.aspect }

    @Environment(\.dynamicTypeSize) private var typeSize

    var body: some View {
        if let caps, !caps.options.isEmpty {
            VStack(alignment: .leading, spacing: Theme.Space.s) {
                SectionLabel(tr("backdrop.title"))
                if typeSize.isAccessibilitySize {
                    // build 67: at the largest text sizes the names would collide in a strip; rows (the picture, the name beside it), like the look tiles
                    VStack(alignment: .leading, spacing: Theme.Space.s) {
                        tile(id: BackdropChoice.auto, name: caps.autoLabel ?? tr("look.auto"), picture: nil, row: true)
                        ForEach(caps.options) { o in tile(id: o.id, name: o.label, picture: BackdropRules.thumbnail(o, aspect: aspect), row: true) }
                    }
                    .padding(.vertical, 4).padding(.horizontal, 2)
                } else {
                    ScrollView(.horizontal, showsIndicators: false) {
                        HStack(alignment: .top, spacing: Theme.Space.m) {
                            tile(id: BackdropChoice.auto, name: caps.autoLabel ?? tr("look.auto"), picture: nil)
                            ForEach(caps.options) { o in tile(id: o.id, name: o.label, picture: BackdropRules.thumbnail(o, aspect: aspect)) }
                        }
                        .padding(.vertical, 4).padding(.horizontal, 2)
                    }
                    .scrollClipDisabled()      // build 67: the strip runs to the sheet's edge (a tile is never cut flat at the text inset)
                }
                Text(line).font(.role(.caption, weight: .regular)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("backdropLine")
            }
            .accessibilityElement(children: .contain)
        }
    }

    /// What the chosen look does with a background, said plainly.
    private var line: String {
        switch BackdropRules.shown(look: create.form.lookChoice.look) {
        case .stage: tr("backdrop.shown_stage")
        case .text: tr("backdrop.shown_text")
        case .none: tr("backdrop.shown_none")
        case .either: tr("backdrop.shown_either")
        }
    }

    private func tile(id: String, name: String, picture: String?, row: Bool = false) -> some View {
        let selected = choice.id == id
        let shape = RoundedRectangle(cornerRadius: Theme.Radii.field, style: .continuous)
        let thumb = ZStack {
            Theme.surfaceRaised
            if let image = InlineImage.image(picture) { Image(uiImage: image).resizable().scaledToFill() }
            else { Image(systemName: "sparkles").font(.role(.headline)).foregroundStyle(Theme.primary) }
        }
        .aspectRatio(BackdropRules.ratio(aspect), contentMode: .fit).frame(height: row ? 48 : 72).clipShape(shape)      // a row keeps a smaller picture so the name has the width ("Automático" whole)
        .overlay { if selected { ZStack { shape.strokeBorder(Theme.surface, lineWidth: 4.5); shape.strokeBorder(Theme.primary, lineWidth: 2.5) } } }
        return Button {
            create.form.backdrop = BackdropChoice(id: id)
            Haptics.play(.selection)
        } label: {
            if row {
                HStack(spacing: Theme.Space.m) {
                    thumb
                    Text(name).font(.role(.caption, weight: .regular)).foregroundStyle(Theme.text).multilineTextAlignment(.leading).fixedSize(horizontal: false, vertical: true)
                    Spacer(minLength: 0)
                }
                .frame(maxWidth: .infinity, minHeight: Theme.minTouch, alignment: .leading).contentShape(Rectangle())
            } else {
                VStack(spacing: 6) {
                    thumb
                    Text(name).font(.role(.caption, weight: .regular)).foregroundStyle(Theme.text).multilineTextAlignment(.center).fixedSize(horizontal: false, vertical: true)
                }
                .frame(minWidth: 72, minHeight: Theme.minTouch, alignment: .top).contentShape(Rectangle())
            }
        }
        .buttonStyle(.plain)
        .accessibilityLabel(name)
        .accessibilityAddTraits(selected ? [.isButton, .isSelected] : .isButton)
        .accessibilityIdentifier("backdrop-\(id)")
    }
}
