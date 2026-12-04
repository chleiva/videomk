import Foundation

// R474 brand kit (docs/BRAND_KIT.md): what Settings > Brand shows and saves. The iPhone twin of the web's `lib/brandKit.ts`: pure rules first (tested in BrandKitTests), then the calls.
// The server validates every field again; what is here only keeps a person from sending something that will be refused. Served on the watermark's routes with `?kit=brand`.

public struct BrandFont: Sendable, Equatable, Identifiable { public let id: String, label: String, kind: String
    public init(id: String, label: String, kind: String = "sans") { self.id = id; self.label = label; self.kind = kind } }
public struct BrandPreview: Sendable, Equatable { public let background: String, accent: String, title: String; public let adjusted: Bool }
public struct BrandSettings: Sendable, Equatable {
    public var colour: String, font: String, closingCard: Bool, line: String, cornerLogo: Bool
    public init(colour: String = BrandRules.defaultColour, font: String = "inter", closingCard: Bool = true, line: String = "", cornerLogo: Bool = false) {
        self.colour = colour; self.font = font; self.closingCard = closingCard; self.line = line; self.cornerLogo = cornerLogo
    }
    /// The PUT body: exactly the five known fields (the server refuses any other).
    public var json: [String: Any] { ["colour": colour, "font": font, "closing_card": closingCard, "line": line, "corner_logo": cornerLogo] }
}

public struct BrandView: Sendable, Equatable {
    public var exists: Bool
    public var settings: BrandSettings
    public var hasLogo: Bool
    public var logoURL: URL?
    /// midnight / paper / sunrise, in that order when present
    public var preview: [(id: String, value: BrandPreview)]
    public var fonts: [BrandFont]
    public var lineMax: Int
    public var cornerAvailable: Bool
    public var logoMaxBytes: Int
    public var adjusted: Bool { preview.contains { $0.value.adjusted } }
    public static func == (a: BrandView, b: BrandView) -> Bool {
        a.exists == b.exists && a.settings == b.settings && a.hasLogo == b.hasLogo && a.logoURL == b.logoURL && a.fonts == b.fonts && a.lineMax == b.lineMax && a.cornerAvailable == b.cornerAvailable
            && a.preview.map(\.id) == b.preview.map(\.id) && a.preview.map(\.value) == b.preview.map(\.value)
    }
}

public enum BrandRules {
    /// The app's own primary: only what the picker starts on, never saved unless the person saves.
    public static let defaultColour = "#4b45e0"

    /// "#1A73E8", "1a73e8", " #abc " -> "#1a73e8" / "#aabbcc"; nil for anything that is not a hex colour.
    public static func normaliseColour(_ raw: String?) -> String? {
        var s = (raw ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        if !s.isEmpty, !s.hasPrefix("#") { s = "#" + s }
        let hex = s.dropFirst()
        guard s.hasPrefix("#"), hex.count == 3 || hex.count == 6, hex.allSatisfy(\.isHexDigit) else { return nil }
        let low = hex.lowercased()
        return "#" + (low.count == 3 ? low.map { "\($0)\($0)" }.joined() : low)
    }

    /// The closing line as it will be saved: one line, no control or direction characters, at most `max` characters.
    public static func cleanLine(_ raw: String, max: Int) -> String {
        let bad: (Unicode.Scalar) -> Bool = { u in
            let v = u.value
            return v < 0x20 || (0x7f...0x9f).contains(v) || (0x200b...0x200f).contains(v) || (0x202a...0x202e).contains(v) || (0x2066...0x2069).contains(v)
        }
        let spaced = String(String.UnicodeScalarView(raw.unicodeScalars.map { bad($0) ? " " : $0 }))
        var collapsed = spaced.replacingOccurrences(of: "\\s+", with: " ", options: .regularExpression)
        while collapsed.hasPrefix(" ") { collapsed.removeFirst() }
        return String(collapsed.prefix(max))
    }

    public enum Problem: Sendable, Equatable { case colour, font, line }
    /// Why the form cannot be saved yet, or nil.
    public static func problem(_ s: BrandSettings, fonts: [BrandFont], lineMax: Int) -> Problem? {
        if normaliseColour(s.colour) == nil { return .colour }
        if !fonts.contains(where: { $0.id == s.font }) { return .font }
        return s.line.count > lineMax ? .line : nil
    }

    /// GET / PUT / DELETE `watermark?kit=brand` -> what Settings shows; nil when the server does not have the feature (the row is then hidden).
    public static func parse(_ raw: Any?) -> BrandView? {
        guard let o = raw as? [String: Any], let b = o["brand"] as? [String: Any], let c = o["capabilities"] as? [String: Any], let rawFonts = c["fonts"] as? [Any] else { return nil }
        let fonts: [BrandFont] = rawFonts.compactMap { f in
            guard let x = f as? [String: Any], let id = x["id"] as? String, let label = x["label"] as? String else { return nil }
            return BrandFont(id: id, label: label, kind: (x["kind"] as? String) ?? "sans")
        }
        guard !fonts.isEmpty else { return nil }
        let lineMax = Quote.int(c["line_max"]).flatMap { $0 > 0 ? $0 : nil } ?? 60
        let saved = b["font"] as? String, def = c["default_font"] as? String
        let font = fonts.contains { $0.id == saved } ? saved! : (fonts.contains { $0.id == def } ? def! : fonts[0].id)
        var preview: [(String, BrandPreview)] = []
        if let p = b["preview"] as? [String: Any] {
            for k in ["midnight", "paper", "sunrise"] + p.keys.sorted().filter({ !["midnight", "paper", "sunrise"].contains($0) }) {
                guard let v = p[k] as? [String: Any], let bg = normaliseColour(v["background"] as? String), let ac = normaliseColour(v["accent"] as? String), let ti = normaliseColour(v["title"] as? String) else { continue }
                preview.append((k, BrandPreview(background: bg, accent: ac, title: ti, adjusted: (v["adjusted"] as? Bool) == true)))
            }
        }
        let logo = (b["logo_url"] as? String).flatMap { $0.hasPrefix("https://") ? URL(string: $0) : nil }
        let maxBytes = Quote.int((c["logo"] as? [String: Any])?["max_bytes"]).flatMap { $0 > 0 ? $0 : nil } ?? 2 * 1024 * 1024
        return BrandView(exists: (b["exists"] as? Bool) == true,
                         settings: BrandSettings(colour: normaliseColour(b["colour"] as? String) ?? defaultColour, font: font, closingCard: (b["closing_card"] as? Bool) != false,
                                                 line: (b["line"] as? String).map { cleanLine($0, max: lineMax) } ?? "", cornerLogo: (b["corner_logo"] as? Bool) == true),
                         hasLogo: (b["has_logo"] as? Bool) == true, logoURL: logo, preview: preview, fonts: fonts, lineMax: lineMax,
                         cornerAvailable: ((c["corner_logo"] as? [String: Any])?["available"] as? Bool) == true, logoMaxBytes: maxBytes)
    }

    /// The image types a logo may be (decided again from the content on the server).
    public static func logoAllowed(_ data: Data) -> Bool {
        let b = [UInt8](data.prefix(16))
        if b.starts(with: [0x89, 0x50, 0x4E, 0x47]) || b.starts(with: [0xFF, 0xD8, 0xFF]) { return true }
        let head = String(decoding: data.prefix(512), as: UTF8.self).lowercased()
        return head.contains("<svg")
    }
}

/// The answer of a brand call: the new view, or the server's own sentence (English or Spanish).
public enum BrandResult: Sendable, Equatable { case ok(BrandView?), failed(String?) }

public protocol BrandServing: Sendable {
    func loadBrand() async throws -> BrandView?
    func saveBrand(_ s: BrandSettings) async -> BrandResult
    func removeBrand() async -> BrandResult
    func uploadBrandLogo(_ data: Data) async -> BrandResult
    func removeBrandLogo() async -> BrandResult
}

extension APIClient: BrandServing {
    private func brandCall(_ method: String, _ path: [String], _ body: [String: Any]? = nil) async -> BrandResult {
        do {
            let data = try body.map { try JSONSerialization.data(withJSONObject: $0) }
            let (out, http) = try await perform(method, path, query: [URLQueryItem(name: "kit", value: "brand")], body: data)
            let obj = try? JSONSerialization.jsonObject(with: out)
            if http.statusCode == 200 { return .ok(BrandRules.parse(obj)) }
            return .failed((obj as? [String: Any])?["message"] as? String)
        } catch { return .failed(nil) }
    }
    /// nil: the server does not have the brand kit (404 or anything else unreadable).
    public func loadBrand() async throws -> BrandView? {
        let (data, http) = try await perform("GET", ["watermark"], query: [URLQueryItem(name: "kit", value: "brand")])
        if http.statusCode == 401 { throw APIError.unauthorized }
        guard http.statusCode == 200 else { if http.statusCode >= 500 { throw APIError.server }; return nil }
        return BrandRules.parse(try? JSONSerialization.jsonObject(with: data))
    }
    public func saveBrand(_ s: BrandSettings) async -> BrandResult { await brandCall("PUT", ["watermark"], s.json) }
    public func removeBrand() async -> BrandResult { await brandCall("DELETE", ["watermark"]) }
    public func uploadBrandLogo(_ data: Data) async -> BrandResult { await brandCall("PUT", ["watermark", "logo"], ["data": data.base64EncodedString()]) }
    public func removeBrandLogo() async -> BrandResult { await brandCall("DELETE", ["watermark", "logo"]) }
}
