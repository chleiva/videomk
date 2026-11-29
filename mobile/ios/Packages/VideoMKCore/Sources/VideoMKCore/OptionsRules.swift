import Foundation

// Look-aware Options (R197, docs/LOOK_AWARE_OPTIONS_DESIGN.md) and "Only use my media" (R194, docs/OWN_MEDIA_ONLY.md) on iPhone. R207: like Android, the Options sheet has Colors and
// Background; this file is the rule of both the sheet and the request: a colour (`theme`) or a background is never sent with a look that ignores it, and the toggle's value is
// sent explicitly when it was shown. Same rules as Android's OptionsRules.kt.

public enum OptionsRules {
    public static let colors = "colors"
    public static let background = "background"

    /// The one quiet line that says why a control is missing, only where a person might look for it.
    public enum Footnote: String, Sendable { case whiteboard, cartoon }

    /// Which sections the Options sheet has for the chosen look (the order of the sheet never changes).
    public struct Sections: Sendable, Equatable {
        public var colors: Bool, background: Bool
        public var footnote: Footnote?
        public init(colors: Bool, background: Bool, footnote: Footnote? = nil) { self.colors = colors; self.background = background; self.footnote = footnote }
    }

    /// What the chosen look can show. Without the picker (an older server) or without `honours` (an older server): both, as before.
    public static func honours(_ choice: LookChoice, caps: LookCapabilities?) -> Set<String> {
        caps?.option(choice.look)?.honours ?? [colors, background]
    }

    /// Same rule as Android's `OptionsRules.sections`: Colors only with the look picker and a look that honours them; Background only for a look that honours it, when the server lists
    /// backgrounds and nothing of the person's own (photos, clips, library items, a presentation) is attached (they keep a still background).
    public static func sections(_ choice: LookChoice, caps: LookCapabilities?, attached: LookRules.Attached) -> Sections {
        guard let caps else { return Sections(colors: false, background: false) }
        let h = honours(choice, caps: caps), wishes = !caps.wishes.isEmpty
        let c = h.contains(colors), b = h.contains(background) && wishes && !attached.any
        let note: Footnote? = !c && !h.contains(background) ? .whiteboard : (c && !h.contains(background) && wishes ? .cartoon : nil)
        return Sections(colors: c, background: b, footnote: note)
    }

    /// The Background chips for the chosen Colors: Auto shows every phrase; a colour shows the 3D looks that fit it and the ones that fit any (`theme` nil).
    public static func fit(_ wishes: [LookCapabilities.Wish], colors theme: VideoLook?) -> [LookCapabilities.Wish] {
        guard let theme else { return wishes }
        return wishes.filter { $0.theme == nil || $0.theme == theme.rawValue }
    }

    /// A tap on a Colors choice. `reset` is true when the chosen Background does not fit the new Colors and went back to Auto (said aloud, shown on the chips).
    public static func pickColors(_ theme: VideoLook?, wish current: String?, wishes: [LookCapabilities.Wish]) -> (wish: String?, reset: Bool) {
        guard let chosen = current.flatMap({ say in wishes.first { $0.say == say } }) else { return (current, false) }
        return fit(wishes, colors: theme).contains(chosen) ? (current, false) : (nil, true)
    }

    public static func pickColors(_ o: CreateOptions, _ theme: VideoLook?, wishes: [LookCapabilities.Wish]) -> (options: CreateOptions, reset: Bool) {
        let r = pickColors(theme, wish: o.backgroundWish, wishes: wishes)
        var next = o; next.look = theme; next.backgroundWish = r.wish
        return (next, r.reset)
    }

    /// "Only use my media" has something to act on only when the person attached something of their own (photos, clips, library items); a presentation is not media.
    public static func ownMediaShown(photos: Bool) -> Bool { photos }

    /// The options of the request: `theme` only when Colors applies; the Background phrase only when Background applies; `own_media_only` explicit (true or false) when the toggle was shown,
    /// nil when nothing is attached. A choice that is hidden is kept on the screen but never gets here. An older server without the picker is untouched.
    public static func forRequest(_ o: CreateOptions, caps: LookCapabilities?, attached: LookRules.Attached = .nothing, ownMediaAttached: Bool, ownMediaOnly: Bool) -> CreateOptions {
        var r = o
        r.ownMediaOnly = ownMediaShown(photos: ownMediaAttached) ? ownMediaOnly : nil
        guard caps != nil else { r.backgroundWish = nil; return r }
        let s = sections(o.lookChoice, caps: caps, attached: attached)
        if !s.colors { r.look = nil }
        if !s.background { r.backgroundWish = nil }
        return r
    }
}

/// The person's last explicit choice of "Only use my media": the default for the next video (on until they say otherwise), kept on this phone.
public enum OwnMediaPreference {
    public static let key = "vmk.own_media_only"
    public static func isOn(_ defaults: UserDefaults = .standard) -> Bool { defaults.object(forKey: key) as? Bool ?? true }
    public static func set(_ on: Bool, _ defaults: UserDefaults = .standard) { defaults.set(on, forKey: key) }
}
