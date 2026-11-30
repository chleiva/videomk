import Foundation
import Testing
@testable import VideoMKCore

/// R275 (docs/EXPERIMENTAL_FEATURES_2026-11-30.md): the "Experimental" tag is server driven. The server's list wins, an empty list removes every tag, a server that does not send
/// the field (or sends nonsense) gets the bundled list (cartoon). The line under the picker and the video record's flag. Label only: nothing here touches the request.
@Suite struct ExperimentalLooksTests {
    private let base = #""aspects":[{"id":"16:9","label":"Landscape","ready":true}],"resolutions":[{"id":"1080p"}]"#
    private func caps(_ extra: String) throws -> CreateCapabilities { try JSONDecoder().decode(CreateCapabilities.self, from: Data("{\(base)\(extra)}".utf8)) }

    @Test func theServersListLabelAndLinesAreRead() throws {
        let c = try caps(#","experimental":{"looks":["cartoon","whiteboard"],"label":"Experimental","notes":{"cartoon":"Cartoon is experimental. Results can vary."},"note":"x"}"#)
        #expect(c.experimentalLooks.looks == ["cartoon", "whiteboard"])
        #expect(c.experimentalLooks.isExperimental("whiteboard")); #expect(!c.experimentalLooks.isExperimental("real")); #expect(!c.experimentalLooks.isExperimental(nil))
        #expect(ExperimentalRules.line(c.experimentalLooks, look: "cartoon", lookLabel: "Cartoon") == "Cartoon is experimental. Results can vary.")
    }

    @Test func withoutTheFieldTheBundledListIsCartoon() throws {
        let c = try caps("")
        #expect(c.experimental == nil)
        #expect(c.experimentalLooks.looks == ["cartoon"])
        #expect(c.experimentalLooks.isExperimental("cartoon")); #expect(!c.experimentalLooks.isExperimental("auto"))
    }

    @Test func aFieldThatIsNotReadableIsTheSameAsAMissingOne() throws {
        for extra in [#","experimental":null"#, #","experimental":"cartoon""#, #","experimental":[]"#, #","experimental":{"label":"x"}"#, #","experimental":{"looks":"cartoon"}"#] {
            #expect(try caps(extra).experimentalLooks.looks == ["cartoon"], "\(extra)")
        }
    }

    @Test func anEmptyListFromTheServerRemovesEveryTagAndEveryLine() throws {
        let c = try caps(#","experimental":{"looks":[],"label":"Experimental","notes":{},"note":null}"#)
        #expect(c.experimentalLooks.looks.isEmpty)
        #expect(ExperimentalRules.line(c.experimentalLooks, look: "cartoon", lookLabel: "Cartoon") == nil)
        #expect(!c.experimentalLooks.isExperimental("cartoon"))
    }

    @Test func junkInsideTheListIsDroppedNeverACrash() throws {
        let c = try caps(#","experimental":{"looks":["cartoon",3,null,"","two words",{"a":1}],"notes":{"cartoon":7,"real":"  "}}"#)
        #expect(c.experimentalLooks.looks == ["cartoon"]); #expect(c.experimentalLooks.notes.isEmpty)
    }

    @Test func theBundledLineAndTagReadInEnglishAndSpanishAndAreShortAndPlain() {
        let b = ExperimentalCaps.bundled
        let banned = try! NSRegularExpression(pattern: "\\b(beta|preview|test|coming soon|pr[oó]ximamente|prueba)\\b|[—–]", options: [.caseInsensitive])
        func clean(_ s: String) -> Bool { banned.firstMatch(in: s, range: NSRange(s.startIndex..., in: s)) == nil && s.count < 60 }
        for lang in [AppLanguage.en, .es] {
            Localization.$override.withValue(lang) {
                #expect(ExperimentalRules.label(b) == "Experimental")
                let line = ExperimentalRules.line(b, look: "cartoon", lookLabel: lang == .es ? "Animado" : "Cartoon")!
                #expect(line == (lang == .es ? "Animado es experimental. Los resultados pueden variar." : "Cartoon is experimental. Results can vary."))
                #expect(clean(line) && clean(ExperimentalRules.label(b)))
            }
        }
        #expect(ExperimentalRules.line(b, look: "real", lookLabel: "Real") == nil)
    }

    @Test func voiceOverHearsTheTagAfterTheTilesWords() {
        Localization.$override.withValue(.en) {
            #expect(ExperimentalRules.spoken("Cartoon", experimental: true, caps: .bundled) == "Cartoon, Experimental")
            #expect(ExperimentalRules.spoken("Real", experimental: false, caps: .bundled) == "Real")
            #expect(ExperimentalRules.spoken("Cartoon", experimental: true, caps: ExperimentalCaps(looks: ["cartoon"], label: "Experimental")) == "Cartoon, Experimental")
        }
    }

    @Test func aVideoWhoseRecordSaysExperimentalCarriesTheTagAnyOtherDoesNot() throws {
        func item(_ extra: String) throws -> VideoItem { try JSONDecoder().decode(VideoItem.self, from: Data(#"{"video_id":"v1","status":"COMPLETED","title":"Rain"\#(extra)}"#.utf8)) }
        #expect(try item(#","experimental":true,"look":{"chosen":"auto","applied":"cartoon"}"#).experimental)
        #expect(try !item(#","look":{"chosen":"real","applied":"real"}"#).experimental)
        #expect(try !item(#","experimental":"yes""#).experimental)
        #expect(try !item("").experimental)
    }

    @Test func theTagChangesNothingInWhatIsSent() {
        var choice = LookChoice(look: "cartoon"); choice.cast = ["fox"]
        #expect(choice.requestLook == "cartoon"); #expect(choice.requestCast == ["fox"]); #expect(choice.requestExtras == nil)
    }
}
