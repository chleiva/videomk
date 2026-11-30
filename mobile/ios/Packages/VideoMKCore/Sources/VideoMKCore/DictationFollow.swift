import Foundation

// R290 (owner, 30 Nov: "When you are dictating for long text, at some point you don't see what you're writing anymore because it gets hidden. We should scroll automatically and follow the text"):
// while dictation runs, the description field on Create follows the live text, so the END of it stays visible above the keyboard and the dictation panel. Pure rules here; the screen only reports
// where the end of the text is (`endMoved`) and asks whether to scroll (`shouldScroll`). The person always wins: a hand scroll away from the end stops the following until they come back to the end,
// or dictation starts again.

public struct DictationFollow: Equatable, Sendable {
    /// How far (points) the end of the text may sit below the visible edge and still count as "at the end".
    public static let tolerance: Double = 24
    /// The field's usual height limit in lines, and the one while dictation is active (the whole text is shown, so the end is a place the page can scroll to).
    public static let usualLines = 12, activeLines = 1000

    public private(set) var following = true
    public init() {}

    /// Dictation starts (again): follow, whatever happened before.
    public mutating func dictationStarted() { following = true }

    /// The end of the text moved against the visible bottom edge. `distance`: points of the end hidden below the edge (0 or less: visible). `byUser`: the person's finger is (or just was) moving the page.
    /// Back at the end: following again, however it got there. Away from the end by the person's hand: not following. Away because the text grew: no change (the page then scrolls).
    public mutating func endMoved(distance: Double, byUser: Bool) {
        if distance <= Self.tolerance { following = true }
        else if byUser { following = false }
    }

    /// Whether the page should scroll to the end now: the text changed (words arriving, or the better text replacing the preview) while dictation is active or just finished, and the person has not scrolled away.
    public func shouldScroll(textChanged: Bool, active: Bool) -> Bool { textChanged && active && following }

    /// Lines the field may grow to: the usual cap, none to speak of while dictation is active (a field cut at 12 lines would scroll inside itself and hide its end).
    public static func lineLimit(active: Bool) -> Int { active ? activeLines : usualLines }
}
