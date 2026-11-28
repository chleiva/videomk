import Foundation
import Testing
@testable import VideoMKCore

/// 28 Nov 2026: the clarifying-question call sends `video_assets` (the READY clips of the draft, same ids and cap as `generate`); and the length the person chose
/// is the length that goes on the wire for every chip (a 30 s Android Create once went out as 1 minute).
final class BriefStub: URLProtocol, @unchecked Sendable {
    nonisolated(unsafe) static var bodies: [[String: Any]] = []
    override class func canInit(with request: URLRequest) -> Bool { request.url?.host == "brief.test" }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }
    override func startLoading() {
        var body = request.httpBody
        if body == nil, let s = request.httpBodyStream { s.open(); var d = Data(); var buf = [UInt8](repeating: 0, count: 4096); while s.hasBytesAvailable { let n = s.read(&buf, maxLength: buf.count); if n <= 0 { break }; d.append(buf, count: n) }; s.close(); body = d }
        Self.bodies.append((try? JSONSerialization.jsonObject(with: body ?? Data()) as? [String: Any]) ?? [:])
        let json = request.url?.path.hasSuffix("/brief") == true ? #"{"status":"ok","brief":{}}"# : #"{"video_id":"v"}"#
        client?.urlProtocol(self, didReceive: HTTPURLResponse(url: request.url!, statusCode: 200, httpVersion: nil, headerFields: nil)!, cacheStoragePolicy: .notAllowed)
        client?.urlProtocol(self, didLoad: Data(json.utf8))
        client?.urlProtocolDidFinishLoading(self)
    }
    override func stopLoading() {}
}

@Suite(.serialized) struct VideoBriefLengthTests {
    private let chips: [Double] = [0.25, 0.5, 0.75, 1, 2, 3, 5, 8, 12]      // capabilities.lengths.presets: 15 s, 30 s, 45 s, 1, 2, 3, 5, 8, 12 min
    private func json(_ r: BriefRequest) throws -> [String: Any] { try #require(JSONSerialization.jsonObject(with: JSONEncoder().encode(r)) as? [String: Any]) }
    private func api() -> APIClient {
        let c = URLSessionConfiguration.ephemeral; c.protocolClasses = [BriefStub.self]; BriefStub.bodies = []
        return APIClient(config: AppConfig(apiBase: URL(string: "https://brief.test/prod")!, authDomain: URL(string: "https://auth.test")!, clientID: "cid"), auth: FixedAuth(), session: URLSession(configuration: c))
    }

    @Test func theCheckRequestCarriesTheReadyClipIdsAndNothingWhenThereAreNone() throws {
        let with = try json(BriefRequest(prompt: "A day at the fair", options: CreateOptions(), mediaCount: 0, videoAssets: ["c1", "c2"]))
        #expect(with["video_assets"] as? [String] == ["c1", "c2"] && with["media_count"] as? Int == 0)
        #expect(try json(BriefRequest(prompt: "A day at the fair", options: CreateOptions(), mediaCount: 0))["video_assets"] == nil)
        #expect(try json(BriefRequest(prompt: "A day at the fair", options: CreateOptions(), mediaCount: 3, answers: [.skipped("tone")], videoAssets: []))["video_assets"] == nil)
        let later = try json(BriefRequest(prompt: "A day at the fair", options: CreateOptions(), mediaCount: 0, answers: [.other("tone", "warm")], videoAssets: ["c1"]))
        #expect(later["video_assets"] as? [String] == ["c1"] && (later["answers"] as? [Any])?.count == 1)
    }

    @Test func theClipsOfTheCheckAreTheReadyOnesOnlyAndCappedLikeGenerate() {
        func e(_ phase: ClipPhase, _ sid: String?) -> ClipEntry { ClipEntry(phase: phase, serverID: sid) }
        let list = [e(.ready, "a"), e(.analysing(slow: false), "b"), e(.uploading(0.1), nil), e(.failed(ClipFailure(.rejected)), "d"), e(.ready, "a"), e(.ready, "f"), e(.ready, "g")]
        #expect(VideoClipRules.videoAssets(list, perVideo: 2) == ["a", "f"] && VideoClipRules.videoAssets(list, perVideo: 5) == ["a", "f", "g"])
        for p in [ClipPhase.inspecting, .askSound, .queued, .preparing, .uploading(0), .analysing(slow: false)] { #expect(p.isBusy) }   // Create waits for these
        #expect(!ClipPhase.ready.isBusy)
    }

    @Test func theCheckWireBodyHasVideoAssetsNextToTheOptions() async throws {
        let a = api()
        _ = try await a.checkRequest(BriefRequest(prompt: "A day at the fair", options: CreateOptions(minutes: 0.5), mediaCount: 0, videoAssets: ["c1", "c2"]))
        _ = try await a.checkRequest(BriefRequest(prompt: "A day at the fair", options: CreateOptions(minutes: 0.5), mediaCount: 0))
        #expect(BriefStub.bodies[0]["video_assets"] as? [String] == ["c1", "c2"] && BriefStub.bodies[1]["video_assets"] == nil)
        #expect((BriefStub.bodies[0]["options"] as? [String: Any])?["target_minutes"] as? Double == 0.5)
    }

    @Test func everyLengthChipReachesTheCheckAndGenerateUnchangedWithTheSameKey() async throws {
        let a = api()
        let caps = CreateCapabilities(aspects: [.init(id: "16:9", label: "Landscape")], resolutions: [.init(id: "1080p"), .init(id: "2160p", creditsMultiplier: 2)], platforms: CreateCapabilities.platformDefaults, lengths: .init(minMinutes: 0.25, maxMinutes: 12, presets: chips))
        for m in chips {
            var f = CreateForm(); f.normalize(caps); f.setResolution("2160p"); f.setMinutes(m); f.normalize(caps)
            #expect(f.options.minutes == m && f.minutes == m)
            BriefStub.bodies = []
            _ = try await a.checkRequest(BriefRequest(prompt: "A day at the fair", options: f.options, mediaCount: 0, videoAssets: ["c1"]))
            _ = try await a.startVideo(prompt: "A day at the fair", clientRequestID: "req-\(m)", options: f.options, videoAssets: ["c1", "c2"])
            #expect((BriefStub.bodies[0]["options"] as? [String: Any])?["target_minutes"] as? Double == m, "check \(m)")
            #expect(BriefStub.bodies[1]["target_minutes"] as? Double == m && BriefStub.bodies[1]["client_request_id"] as? String == "req-\(m)" && BriefStub.bodies[1]["video_assets"] as? [String] == ["c1", "c2"], "generate \(m)")
            #expect(BriefStub.bodies[1]["resolution"] as? String == "2160p")            // the resolution the person chose goes as chosen
        }
    }

    @Test func theAffordabilityFixIsPricedWithTheResolutionAndNeverLongerThanAsked() {
        let text = "A short film about my golden retriever's first summer"
        let o4k = CreateOptions(minutes: 0.5, resolution: "2160p", creditsMultiplier: 2)
        let s = ComposerPlan.status(text: text, balance: 1, options: o4k, lengths: chips)
        #expect(s.kind == .notAffordable && !s.canSend)
        #expect(s.fix == nil, "no length pays at 4K with 1 credit, so no longer length is offered")
        for m in chips { for balance in 1...4 { for mult in 1...2 {
            let st = ComposerPlan.status(text: text, balance: balance, options: CreateOptions(minutes: m, creditsMultiplier: mult), lengths: chips)
            if case .useMinutes(let fix, let credits)? = st.fix { #expect(fix <= m + 1e-9 && credits <= balance && credits == ComposerPlan.credits(forMinutes: fix, multiplier: mult), "chip \(m) balance \(balance) x\(mult)") }
        } } }
    }
}
