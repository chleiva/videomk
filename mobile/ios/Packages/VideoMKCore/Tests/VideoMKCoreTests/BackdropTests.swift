import Foundation
import Testing
@testable import VideoMKCore

/// R485 (docs/BACKGROUND_PICKER_R485.md): the Background picture: what the server offers, what is sent, the rules.
@Suite struct BackdropTests {
    static let jpeg = "data:image/jpeg;base64,/9j/4AAQSkZJRgABAQEASABIAAD/2Q=="
    static let contract = """
    {"look": {"options": [{"id": "auto", "label": "Auto"}]},
     "backdrop": {"param": "backdrop", "default": "auto", "available": true, "title": "Background", "note": "Shown behind your characters.",
       "auto": {"label": "Automatic", "note": "We choose a place that fits the topic."},
       "options": [
         {"id": "office_bright", "label": "Office", "thumbnails": {"16:9": "\(jpeg)", "9:16": "\(jpeg)", "1:1": "\(jpeg)", "4:5": "\(jpeg)"}},
         {"id": "meeting_glass", "label": "Glass meeting room", "thumbnails": {"16:9": "\(jpeg)", "bad": "javascript:alert(1)"}},
         {"id": "home_office_cosy", "label": "Home office", "thumbnails": {}},
         {"id": "coworking_loft", "label": "Loft"},
         {"id": "studio_neutral", "label": "Studio"},
         {"id": "auto", "label": "never a second Automatic"}, {"id": "custom", "label": "never from the list"}, {"id": "office_bright", "label": "twice"}],
       "custom": {"available": true, "label": "My own picture", "note": "Shown whole.", "min_short_side": 360, "soft_short_side": 720},
       "extra_credits": 0}}
    """
    static func caps(_ json: String = contract) throws -> BackdropCapabilities? {
        BackdropCapabilities(json: try JSONDecoder().decode(AnyJSON.self, from: Data(json.utf8)))
    }

    @Test func theFiveBackdropsInTheServersOrderWithAPicturePerShape() throws {
        let c = try #require(try Self.caps())
        #expect(c.options.map(\.id) == ["office_bright", "meeting_glass", "home_office_cosy", "coworking_loft", "studio_neutral"])
        #expect(c.options.map(\.label) == ["Office", "Glass meeting room", "Home office", "Loft", "Studio"])
        #expect(c.option("office_bright")?.thumbnails.count == 4)
        #expect(c.option("meeting_glass")?.thumbnails == ["16:9": Self.jpeg])      // only image data URIs are pictures
        #expect(c.title == "Background" && c.autoLabel == "Automatic" && c.custom?.minShortSide == 360 && c.custom?.softShortSide == 720)
    }

    @Test func aServerThatSaysNothingDrawsNothing() throws {
        #expect(BackdropCapabilities(json: nil) == nil)
        #expect(try Self.caps(#"{"look": {"options": []}}"#) == nil)
        #expect(try Self.caps(#"{"backdrop": {"available": false, "options": [{"id": "office_bright", "label": "Office"}]}}"#) == nil)
        #expect(try Self.caps(#"{"backdrop": {"available": true, "options": []}}"#) == nil)
        let noCustom = try #require(try Self.caps(#"{"backdrop": {"available": true, "options": [{"id": "office_bright", "label": "Office"}], "custom": {"available": false}}}"#))
        #expect(noCustom.custom == nil)
    }

    @Test func automaticSendsNothingABackdropItsIdAnOwnPictureItsIdAndSource() throws {
        #expect(BackdropChoice().requestValue == nil && BackdropChoice().isAuto)
        #expect(BackdropChoice(id: "coworking_loft").requestValue as? String == "coworking_loft")
        let own = BackdropChoice(id: BackdropChoice.custom, media: "0123456789abcdef", from: "library").requestValue as? [String: String]
        #expect(own == ["id": "custom", "media": "0123456789abcdef", "from": "library"])
        #expect(BackdropChoice(id: BackdropChoice.custom).requestValue == nil)
        #expect(BackdropChoice(id: BackdropChoice.custom, media: "XYZ", from: "upload").requestValue == nil)
        #expect(BackdropChoice(id: BackdropChoice.custom, media: "0123456789abcdef", from: "web").requestValue == nil)
    }

    @Test func theGenerateBodyCarriesTheFieldOnlyWhenChosen() throws {
        var options = CreateOptions()
        let plain = GenerateBody.fields(prompt: "Quarterly results", clientRequestID: "r1", options: options, media: [], mediaMeta: [:], libraryMedia: [], libraryChoices: [:], brief: nil, deck: nil, sendMinutes: true, dictationIDs: [], videoAssets: [], priceToken: nil, documents: [])
        #expect(plain["backdrop"] == nil)
        options.backdrop = BackdropChoice(id: "studio_neutral")
        let chosen = GenerateBody.fields(prompt: "Quarterly results", clientRequestID: "r1", options: options, media: [], mediaMeta: [:], libraryMedia: [], libraryChoices: [:], brief: nil, deck: nil, sendMinutes: true, dictationIDs: [], videoAssets: [], priceToken: nil, documents: [])
        #expect(chosen["backdrop"] as? String == "studio_neutral")
        #expect(chosen["look"] == nil && chosen["cast"] == nil)      // independent of the look and the cast
    }

    @Test func aChoiceStaysInsideWhatTheServerOffers() throws {
        let c = try Self.caps()
        #expect(BackdropRules.normalized(BackdropChoice(id: "meeting_glass"), caps: c) == BackdropChoice(id: "meeting_glass"))
        #expect(BackdropRules.normalized(BackdropChoice(id: "beach"), caps: c).isAuto)
        #expect(BackdropRules.normalized(BackdropChoice(id: "meeting_glass"), caps: nil).isAuto)
        let own = BackdropChoice(id: BackdropChoice.custom, media: "0123456789abcdef", from: "upload")
        #expect(BackdropRules.normalized(own, caps: c) == own)
        #expect(BackdropRules.normalized(BackdropChoice(id: BackdropChoice.custom), caps: c).isAuto)
    }

    @Test func theFormRemembersResetsAndQueuesTheChoice() throws {
        var form = CreateForm()
        #expect(form.options.backdrop == nil)
        form.backdrop = BackdropChoice(id: "office_bright")
        #expect(form.options.backdrop == BackdropChoice(id: "office_bright"))
        let data = try JSONEncoder().encode(form.options)
        #expect(try JSONDecoder().decode(CreateOptions.self, from: data).backdrop == BackdropChoice(id: "office_bright"))
        let old = try JSONEncoder().encode(CreateOptions())      // a request queued before this existed still decodes
        #expect(try JSONDecoder().decode(CreateOptions.self, from: old).backdrop == nil)
    }

    @Test func thePictureOfATileHasTheVideosShape() throws {
        let c = try #require(try Self.caps())
        let office = try #require(c.option("office_bright")), glass = try #require(c.option("meeting_glass")), home = try #require(c.option("home_office_cosy"))
        #expect(BackdropRules.thumbnail(office, aspect: "9:16") == Self.jpeg)
        #expect(BackdropRules.thumbnail(glass, aspect: "4:5") == Self.jpeg)      // a missing shape falls back: a tile is never empty when a picture exists
        #expect(BackdropRules.thumbnail(home, aspect: "16:9") == nil)
        #expect(abs(BackdropRules.ratio("9:16") - 0.5625) < 1e-9 && BackdropRules.ratio("1:1") == 1 && abs(BackdropRules.ratio("4:5") - 0.8) < 1e-9 && abs(BackdropRules.ratio("x") - 16.0 / 9.0) < 1e-9)
    }

    @Test func sizeRuleAndWhatALookShows() throws {
        let c = try Self.caps()
        #expect(BackdropRules.size(width: 359, height: 2000, caps: c) == .tooSmall)
        #expect(BackdropRules.size(width: 480, height: 400, caps: c) == .soft)
        #expect(BackdropRules.size(width: 4000, height: 3000, caps: c) == .ok)
        #expect(BackdropRules.size(width: 4000, height: 3000, caps: nil) == .tooSmall)
        #expect(BackdropRules.shown(look: "cartoon") == .stage && BackdropRules.shown(look: "real") == .text && BackdropRules.shown(look: "whiteboard") == BackdropRules.Shown.none && BackdropRules.shown(look: "auto") == .either)
        #expect(BackdropRules.label(BackdropChoice(), caps: c, autoWord: "Auto", customWord: "Mine") == "Automatic")
        #expect(BackdropRules.label(BackdropChoice(id: "coworking_loft"), caps: c, autoWord: "Auto", customWord: "Mine") == "Loft")
    }

    @Test func theStringsExistInBothLanguages() throws {
        for key in ["backdrop.title", "backdrop.shown_stage", "backdrop.shown_text", "backdrop.shown_none", "backdrop.shown_either"] {
            let en = LocalizationCatalog.shared.entries[key]?["en"]?.value, es = LocalizationCatalog.shared.entries[key]?["es"]?.value
            #expect(en?.isEmpty == false && es?.isEmpty == false && en != es, "\(key)")
        }
    }
}
