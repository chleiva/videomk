import Foundation

// Look-aware Options (R197, docs/LOOK_AWARE_OPTIONS_DESIGN.md) and "Only use my media" (R194, docs/OWN_MEDIA_ONLY.md) on iPhone. iOS has no Colors and no Background
// sections (the design: it stays that way), so what this file does is the request rule: a colour (`theme`) is never sent with a look that ignores it, and the toggle's
// value is sent explicitly when it was shown. Same rules as Android's OptionsRules.kt.

public enum OptionsRules {
    public static let colors = "colors"
    public static let background = "background"

    /// What the chosen look can show. Without the picker (an older server) or without `honours` (an older server): both, as before.
    public static func honours(_ choice: LookChoice, caps: LookCapabilities?) -> Set<String> {
        caps?.option(choice.look)?.honours ?? [colors, background]
    }

    /// "Only use my media" has something to act on only when the person attached something of their own (photos, clips, library items); a presentation is not media.
    public static func ownMediaShown(photos: Bool) -> Bool { photos }

    /// The options of the request: `theme` only when the chosen look can show Colors; `own_media_only` explicit (true or false) when the toggle was shown, nil when nothing is attached.
    public static func forRequest(_ o: CreateOptions, caps: LookCapabilities?, ownMediaAttached: Bool, ownMediaOnly: Bool) -> CreateOptions {
        var r = o
        if caps != nil, !honours(o.lookChoice, caps: caps).contains(colors) { r.look = nil }
        r.ownMediaOnly = ownMediaShown(photos: ownMediaAttached) ? ownMediaOnly : nil
        return r
    }
}

/// The person's last explicit choice of "Only use my media": the default for the next video (on until they say otherwise), kept on this phone.
public enum OwnMediaPreference {
    public static let key = "vmk.own_media_only"
    public static func isOn(_ defaults: UserDefaults = .standard) -> Bool { defaults.object(forKey: key) as? Bool ?? true }
    public static func set(_ on: Bool, _ defaults: UserDefaults = .standard) { defaults.set(on, forKey: key) }
}
