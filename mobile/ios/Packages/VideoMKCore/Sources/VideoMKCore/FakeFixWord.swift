import Foundation

/// A fake server for "A word or name is wrong": tests, previews and the debug fake backend. Records what was asked (never anything but the words of the test).
public actor FakeFixWordAPI: FixWordServing {
    public private(set) var calls: [String] = []
    public private(set) var confirmed: [(wrong: String, right: String, remember: Bool, token: String?, rev: Int)] = []
    public var failWith: FixWordError?
    public var previewAnswer: FixPreview?
    public var saved: [SavedSpelling]

    public init(previewAnswer: FixPreview? = nil, saved: [SavedSpelling] = [], failWith: FixWordError? = nil) { self.previewAnswer = previewAnswer; self.saved = saved; self.failWith = failWith }
    public func setFail(_ e: FixWordError?) { failWith = e }

    public func preview(videoID: String, wrong: String, right: String) async throws -> FixPreview {
        calls.append("preview")
        if let failWith { throw failWith }
        return previewAnswer ?? FixPreview(rev: 4, wrong: wrong, right: right, total: 12, places: FixPlaces(["captions": 9, "board": 2, "titles": 1]), free: true, freeLeft: 2, freePerVideo: 3, audioKept: true)
    }

    public func confirm(videoID: String, preview p: FixPreview, remember: Bool) async throws -> (rev: Int, remembered: Bool) {
        calls.append("confirm")
        if let failWith { throw failWith }
        confirmed.append((p.wrong, p.right, remember, p.token, p.rev))
        if remember { saved.insert(SavedSpelling(wrong: p.wrong, right: p.right), at: 0) }
        return (p.rev + 1, remember)
    }

    public func undo(videoID: String, rev: Int) async throws -> Int {
        calls.append("undo")
        if let failWith { throw failWith }
        return rev + 1
    }

    public func spellings() async throws -> [SavedSpelling] { calls.append("spellings"); return saved }
    public func removeSpelling(wrong: String) async throws { calls.append("remove"); saved.removeAll { $0.wrong == wrong } }
    public func clearSpellings() async throws { calls.append("clear"); saved = [] }
}
