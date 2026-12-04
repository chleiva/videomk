import Foundation
import Testing
@testable import VideoMKCore

// R474 brand kit on iPhone (docs/BRAND_KIT.md section 11): the Settings answer, the rules that keep a person from sending what the server refuses, Create's switch and its request field.

@Suite struct BrandKitTests {
    private func answer(exists: Bool = true, font: String = "playfair", preview: Bool = true) -> [String: Any] {
        var b: [String: Any] = ["exists": exists, "colour": "#E08A00", "font": font, "closing_card": true, "line": "Bee Co:\u{202E} honey\n from our hills", "corner_logo": false, "has_logo": true,
                                "logo_url": "https://bucket.example/logo.png?sig=1"]
        if preview { b["preview"] = ["paper": ["background": "#f7f3ea", "accent": "#968200", "title": "#756600", "adjusted": true], "midnight": ["background": "#0b1020", "accent": "#e08a00", "title": "#e08a00", "adjusted": false]] }
        let c: [String: Any] = ["fonts": [["id": "inter", "label": "Inter", "kind": "sans"], ["id": "playfair", "label": "Playfair Display", "kind": "serif"]], "default_font": "inter", "line_max": 60,
                                "logo": ["max_bytes": 2_097_152], "corner_logo": ["available": true]]
        return ["brand": b, "capabilities": c]
    }

    @Test func theSettingsAnswerIsReadLenientlyAndCleaned() throws {
        let v = try #require(BrandRules.parse(answer()))
        #expect(v.exists && v.hasLogo && v.cornerAvailable)
        #expect(v.settings.colour == "#e08a00" && v.settings.font == "playfair")
        #expect(v.settings.line == "Bee Co: honey from our hills")      // the direction override and the line break are gone
        #expect(v.preview.map(\.id) == ["midnight", "paper"])            // the fixed order of the backgrounds
        #expect(v.adjusted)
        #expect(v.logoURL?.scheme == "https")
        // a font that is not offered falls back to the default
        #expect(BrandRules.parse(answer(font: "comic"))?.settings.font == "inter")
        // an older server or a broken answer: no screen
        #expect(BrandRules.parse(["brand": ["exists": false]]) == nil)
        #expect(BrandRules.parse(nil) == nil)
    }

    @Test func coloursAreHexOnly() {
        #expect(BrandRules.normaliseColour("#1A73E8") == "#1a73e8")
        #expect(BrandRules.normaliseColour(" 1a73e8 ") == "#1a73e8")
        #expect(BrandRules.normaliseColour("#abc") == "#aabbcc")
        for bad in ["", "red", "#12345", "#ggg", "rgb(1,2,3)", "#1a73e8;", "<b>"] { #expect(BrandRules.normaliseColour(bad) == nil) }
    }

    @Test func theFormSaysWhyItCannotBeSaved() {
        let fonts = [BrandFont(id: "inter", label: "Inter")]
        #expect(BrandRules.problem(BrandSettings(colour: "#nothex"), fonts: fonts, lineMax: 60) == .colour)
        #expect(BrandRules.problem(BrandSettings(font: "playfair"), fonts: fonts, lineMax: 60) == .font)
        #expect(BrandRules.problem(BrandSettings(line: String(repeating: "a", count: 61)), fonts: fonts, lineMax: 60) == .line)
        #expect(BrandRules.problem(BrandSettings(), fonts: fonts, lineMax: 60) == nil)
        #expect(BrandRules.cleanLine("  one\t two\u{0007}  ", max: 60) == "one two ")
        #expect(BrandRules.cleanLine(String(repeating: "x", count: 80), max: 60).count == 60)
        // the PUT body is exactly the five known fields
        #expect(Set(BrandSettings().json.keys) == ["colour", "font", "closing_card", "line", "corner_logo"])
    }

    @Test func aLogoIsAPictureByItsContent() {
        #expect(BrandRules.logoAllowed(Data([0x89, 0x50, 0x4E, 0x47, 0, 0])))
        #expect(BrandRules.logoAllowed(Data([0xFF, 0xD8, 0xFF, 0xE0])))
        #expect(BrandRules.logoAllowed(Data("<?xml version=\"1.0\"?><svg xmlns=\"http://www.w3.org/2000/svg\"/>".utf8)))
        #expect(!BrandRules.logoAllowed(Data("GIF89a".utf8)))
    }

    @Test func createSendsBrandFalseOnlyWhenTheSwitchIsOffForASavedBrand() throws {
        #expect(BrandCaps.parse(["exists": true, "default_on": false])?.exists == true)
        #expect(BrandCaps.parse(nil) == nil)
        let saved = BrandCaps(exists: true)
        #expect(CreateExtras.make(sound: SoundChoice(), soundCaps: nil, language: "en", musicOff: false, brandOn: true, brandCaps: saved, script: .auto, webAddress: nil) == nil)
        let off = try #require(CreateExtras.make(sound: SoundChoice(), soundCaps: nil, language: "en", musicOff: false, brandOn: false, brandCaps: saved, script: .auto, webAddress: nil))
        #expect(off.fields()["brand"] as? Bool == false)
        #expect(off.fields(includeBrand: false)["brand"] == nil)
        // no saved brand (or an older server): never a brand field, whatever the switch says
        #expect(CreateExtras.make(sound: SoundChoice(), soundCaps: nil, language: "en", musicOff: false, brandOn: false, brandCaps: BrandCaps(exists: false), script: .auto, webAddress: nil) == nil)
        #expect(CreateExtras.make(sound: SoundChoice(), soundCaps: nil, language: "en", musicOff: false, brandOn: false, brandCaps: nil, script: .auto, webAddress: nil) == nil)
        // the generate body carries it; a request without it is byte for byte today's
        var o = CreateOptions(); o.extras = off
        let body = GenerateBody.fields(prompt: "Bees", clientRequestID: "r", options: o, media: [], mediaMeta: [:], libraryMedia: [], libraryChoices: [:], brief: nil, deck: nil, sendMinutes: true, dictationIDs: [], videoAssets: [])
        #expect(body["brand"] as? Bool == false)
        let plain = GenerateBody.fields(prompt: "Bees", clientRequestID: "r", options: CreateOptions(), media: [], mediaMeta: [:], libraryMedia: [], libraryChoices: [:], brief: nil, deck: nil, sendMinutes: true, dictationIDs: [], videoAssets: [])
        #expect(plain["brand"] == nil)
    }

    @Test func theQACapabilitiesCarryTheBrandBlock() throws {
        let caps = try qaCaps()
        #expect(caps.brand != nil)
        #expect(try qaCaps("es").brand != nil)
    }
}
