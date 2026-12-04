import Foundation

public enum APIError: Error, Equatable, Sendable {
    case unauthorized
    case invalid(String)
    case quota(String)
    case notReady(VideoStatus)
    /// The video changed since it was loaded, or a render is already running (editor only).
    case conflict(String)
    case network
    case server
    case insufficientCredits(balance: Int, needed: Int)
    /// The safety check stopped the request. Nothing was charged.
    case blocked(String)
    /// Creation is paused for this account for a while.
    case paused(String, retryAfter: Int?)
    /// Create said a video of My media is not ready as a clip: `video_preparing` (being prepared) or `video_not_prepared` (nobody asked). The app prepares it again and sends again.
    case libraryClip(code: String, message: String)
    /// Create said `too_many_video_clips`: the hard backstop of `VideoCap.max` videos in one video. Edited, never sent again as it was; the sentence is the app's own, in the app's language.
    case tooManyVideos(max: Int)
    /// R196: today's first-video budget is spent (HTTP 429 `first_video_budget_spent`). Nothing was charged; the sentence is the app's own.
    case firstVideoBudget
    /// The video (or its source) is not found.
    case notFound
    /// R269: the server wants the AI data consent first (403 `ai_consent_required`, only where the server switch is on): nothing was sent or charged; the app shows the consent sheet at the next tap.
    case consentRequired
    /// R252: Create said 409 `price_changed`: the price now (`credits`) is above the one shown. Nothing was charged and nothing started: the screen shows the new price and the next tap goes through.
    case priceChanged(credits: Int)
    /// Templates (R387): the server refused the template of the request (400 with a `template_*` code): the sentence is the server's, in the app's language. A slot error keeps the template; any other drops it (`TemplateRules.clearsTemplate`).
    case template(code: String, message: String)
    /// R341: 400 `cap.motion.unavailable`: the server's Dynamic motion switch went off. The request is sent again without the motion field (Calm); the row goes when the capabilities are read again.
    case motionUnavailable

    public var message: String {
        switch self {
        case .unauthorized: tr("err.session_expired")
        case .invalid(let m), .quota(let m): m
        case .notReady: tr("err.video_not_ready")
        case .conflict(let m): m
        case .insufficientCredits(let have, let need): tr("err.insufficient_credits", need, have)
        case .blocked(let m): m
        case .paused(let m, _): m
        case .libraryClip(_, let m): m
        case .tooManyVideos(let n): tr("reject.too_many_videos", n)
        case .firstVideoBudget: tr("first.err_budget")
        case .notFound: tr("first.err_gone")
        case .priceChanged: tr("create.confirm.recheck_failed")      // R340: never "The price is now N credits"
        case .template(_, let m): m
        case .motionUnavailable: tr("err.brief_invalid")
        case .consentRequired: tr("consent.err.required")
        case .network: tr("err.network")
        case .server: tr("err.server")
        }
    }
}

public enum RetryResult: Equatable, Sendable {
    case started(photos: Int?, unusable: Int)
    case alreadyRunning
    case unsupported
    /// `friendly`: the answer carried its own friendly sentence (`user_message`): the card hides the retry action (R199).
    case refused(code: String, message: String, friendly: Bool)
}

/// The answer to `POST .../videos/{id}/cancel`.
public enum CancelResult: Equatable, Sendable {
    case cancelled(refunded: Int)                    // stopped (or already was): the item is CANCELLED, `refunded` credits are back
    case notCancellable(message: String)             // it is not being made any more (it finished, failed or was refused meanwhile): refresh the item
    case tryAgain                                    // it moved between two steps: send the same call once more
    case unsupported                                 // an older server without the route
}

public protocol AuthorizationProviding: Sendable {
    /// A valid ID token (refreshed if needed) and the user id (the token's `sub`).
    func authorization() async throws -> (idToken: String, userID: String)
    /// The server refused the token although the phone thought it was still good (the app was suspended for a while, the clock moved): get a new one
    /// now. Returns false when there is nothing to refresh with.
    func refreshNow() async throws -> Bool
}

public extension AuthorizationProviding {
    func refreshNow() async throws -> Bool { false }
}

public struct APIClient: Sendable {
    private let config: AppConfig
    private let auth: any AuthorizationProviding
    private let session: URLSession
    private let appVersion: String
    private let region: @Sendable () -> String?
    private let locale: @Sendable () -> String
    /// `region`: the device's region setting (ISO country code). The server uses it only to pick a default voice accent.
    public init(config: AppConfig, auth: any AuthorizationProviding, session: URLSession = .shared, appVersion: String = "0",
                region: @escaping @Sendable () -> String? = { Locale.current.region?.identifier },
                locale: @escaping @Sendable () -> String = { Localization.shared.headerValue }) {
        self.config = config; self.auth = auth; self.session = session; self.appVersion = appVersion; self.region = region; self.locale = locale
    }

    public func requestUploads(count: Int) async throws -> [UploadSlot] {
        let body = try JSONSerialization.data(withJSONObject: ["count": count])
        let (data, _) = try await send("POST", ["uploads"], body: body)
        return try decode(UploadSlotsResponse.self, data).uploads
    }

    /// R252: the server quote (`POST videos/quote`, or the path `capabilities.pricing.quote_path` says): ONE price, the time after the upload, whether everything fits, the plan's limits and a price token.
    /// Any failure is an `APIError` the screen falls back from (the phone's own price), never a message.
    public func quote(_ inputs: QuoteInputs, path: String = "videos/quote") async throws -> QuoteResult {
        // R289: JSONSerialization raises an Objective-C exception (the app ends, nothing can catch it) for a NaN or infinite number: such a question is simply not asked
        guard JSONSerialization.isValidJSONObject(inputs.json) else { throw APIError.server }
        let body = try JSONSerialization.data(withJSONObject: inputs.json)
        let segments = path.split(separator: "/").map(String.init)
        let (data, http) = try await perform("POST", segments.isEmpty ? ["videos", "quote"] : segments, body: body)
        if http.statusCode == 400, Self.code(data) == "cap.motion.unavailable", inputs.motionDynamic || inputs.motionReduced {      // R341: the switch went off: ask again as Calm
            var calm = inputs; calm.motionDynamic = false; calm.motionReduced = false
            return try await quote(calm, path: path)
        }
        if http.statusCode == 400, let c = Self.code(data), TemplateRules.isError(c) { throw APIError.template(code: c, message: Self.message(data) ?? tr("err.brief_invalid")) }      // Templates (R387): one plain line, the price falls back as for any failed quote
        guard (200..<300).contains(http.statusCode), let result = QuoteResult(data: data) else { throw http.statusCode == 401 || http.statusCode == 403 ? APIError.unauthorized : APIError.server }
        return result
    }

    public func wallet() async throws -> WalletInfo {
        let (data, _) = try await send("GET", ["wallet"])
        return try decode(WalletInfo.self, data)
    }

    public func listVideos() async throws -> [VideoItem] {
        let (data, _) = try await send("GET", ["videos"])
        return try decode(VideoListResponse.self, data).items
    }

    /// What the server says about a video while it is being made, from the video's own status answer (the body of the 200 or of the 409 "not ready yet").
    /// nil when the server does not send `making` (older servers) or the answer cannot be read: the screen then keeps its calm fallback.
    public func makingInfo(videoID: String) async throws -> MakingInfo? {
        let (data, _) = try await perform("GET", ["videos", videoID])
        return MakingInfo.fromStatusBody(data)
    }

    /// A presigned MP4 URL. Throws `.notReady` (with the current status) while the video is still being made.
    public func playbackURL(videoID: String) async throws -> URL { try await playback(videoID: videoID).url }

    public func playback(videoID: String) async throws -> PlaybackInfo {
        let (data, _) = try await send("GET", ["videos", videoID])
        let r = try decode(PlaybackResponse.self, data)
        guard let url = URL(string: r.url) else { throw APIError.server }
        var info = PlaybackInfo(url: url, description: r.description, delivery: DeliveryView.parse(data: data))
        info.recordingLed = (((try? JSONSerialization.jsonObject(with: data)) as? [String: Any])?["edit_route"] as? [String: Any])?["route"] as? String == "recording"
        return info
    }

    /// `clientRequestID` makes a retry of the same attempt idempotent (no double charge, no second video).
    public func startGeneration(prompt: String, clientRequestID: String, options: CreateOptions = CreateOptions(), media: [String] = [], mediaMeta: [String: PhotoMeta] = [:], libraryMedia: [String] = [], libraryChoices: [String: LibraryChoice] = [:], brief: [String: String]? = nil, deck: String? = nil, sendMinutes: Bool = true, dictationIDs: [String] = []) async throws -> String {
        try await startVideo(prompt: prompt, clientRequestID: clientRequestID, options: options, media: media, mediaMeta: mediaMeta, libraryMedia: libraryMedia, libraryChoices: libraryChoices, brief: brief, deck: deck, sendMinutes: sendMinutes, dictationIDs: dictationIDs).videoID
    }

    /// The same request, with what the answer says about the look: `look` (what the video gets) and `note` (one sentence when the chosen look had to be adapted).
    public func startVideo(prompt: String, clientRequestID: String, options: CreateOptions = CreateOptions(), media: [String] = [], mediaMeta: [String: PhotoMeta] = [:], libraryMedia: [String] = [], libraryChoices: [String: LibraryChoice] = [:], brief: [String: String]? = nil, deck: String? = nil, sendMinutes: Bool = true, dictationIDs: [String] = [], videoAssets: [String] = [], priceToken: String? = nil, documents: [DocRef] = []) async throws -> StartedVideo {
        var fields = GenerateBody.fields(prompt: prompt, clientRequestID: clientRequestID, options: options, media: media, mediaMeta: mediaMeta, libraryMedia: libraryMedia, libraryChoices: libraryChoices, brief: brief, deck: deck, sendMinutes: sendMinutes, dictationIDs: dictationIDs, videoAssets: videoAssets, priceToken: priceToken, documents: documents)
        guard JSONSerialization.isValidJSONObject(fields) else { throw APIError.invalid(tr("err.brief_invalid")) }      // R289: see `quote`
        let body = try JSONSerialization.data(withJSONObject: fields)
        let data: Data
        do { (data, _) = try await send("POST", ["videos", "generate"], body: body) }
        catch APIError.motionUnavailable where fields["motion_style"] != nil || fields["reduced_motion"] != nil {      // R341: the server's Dynamic switch went off: the same request as Calm (no motion field)
            fields["motion_style"] = nil; fields["reduced_motion"] = nil
            guard JSONSerialization.isValidJSONObject(fields) else { throw APIError.invalid(tr("err.brief_invalid")) }
            (data, _) = try await send("POST", ["videos", "generate"], body: try JSONSerialization.data(withJSONObject: fields))
        }
        guard let started = StartedVideo.decode(data) else { throw APIError.server }
        return started
    }

    /// R196: "See it as real footage" / "See it as a sketch": the same idea again in the other look, from the finished first video (`POST generate {"from_video": id}`). Every refusal is an `APIError` with a plain sentence.
    public func startFollowUp(videoID: String) async throws -> StartedVideo {
        let body = try JSONSerialization.data(withJSONObject: FirstRun.secondBody(videoID))
        let (data, http) = try await perform("POST", ["videos", "generate"], body: body)
        return try FollowUpRules.result(status: http.statusCode, body: data)
    }

    /// "Try again" on a video that did not finish: the SAME video starts again on the server with everything it was made with (photos, options, language, watermark), no second row.
    /// Never resends anything from the phone. `.unsupported` is an older server without the route: the caller must not rebuild the request (that would drop the attachments).
    public func retryVideo(videoID: String) async throws -> RetryResult {
        let (data, http) = try await perform("POST", ["videos", videoID, "retry"])
        return try RetryRules.result(status: http.statusCode, body: data)
    }

    /// "Continue from where it stopped" on a failed video: the SAME video goes on with what is already made (plan, speech, scenes). Never charged, nothing sent from the phone.
    /// `.unsupported` is a server without the route.
    public func resumeVideo(videoID: String) async throws -> ResumeResult {
        let (data, http) = try await perform("POST", ["videos", videoID, "resume"])
        return try ResumeRules.result(status: http.statusCode, body: data)
    }

    /// Stops a video that is being made. The credits of this attempt come back (`refunded`). "try_again" from the server is sent once more here.
    public func cancelVideo(videoID: String) async throws -> CancelResult {
        var (data, http) = try await perform("POST", ["videos", videoID, "cancel"])
        var result = try RetryRules.cancelled(status: http.statusCode, body: data)
        if result == .tryAgain {
            (data, http) = try await perform("POST", ["videos", videoID, "cancel"])
            result = try RetryRules.cancelled(status: http.statusCode, body: data)
        }
        return result
    }

    /// R277: the one-time goodwill refund of an experimental video (docs/EXPERIMENTAL_REFUND_ONCE_2026-11-30.md): `POST videos/{id}/cancel {"action": "experimental_refund"}`. A second tap answers the same numbers.
    public func experimentalRefund(videoID: String) async throws -> RefundResult {
        let body = try JSONSerialization.data(withJSONObject: ["action": "experimental_refund"])
        let (data, http) = try await perform("POST", ["videos", videoID, "cancel"], body: body)
        if http.statusCode == 401 { throw APIError.unauthorized }
        return ExperimentalRefundRules.result(status: http.statusCode, body: data)
    }

    /// Deletes a video: a finished one, or one that did not finish (failed, cancelled or refused). One that is being made must be cancelled first
    /// (409 `not_deletable`), and one whose edit is rendering is `busy` (409): both throw with the server's line. False: the server does not have the route.
    public func deleteVideo(videoID: String) async throws -> Bool {
        let (data, http) = try await perform("DELETE", ["videos", videoID])
        return try RetryRules.removed(status: http.statusCode, body: data)
    }

    // MARK: editor

    public func editorSnapshot(videoID: String) async throws -> EditorSnapshot {
        let (data, _) = try await send("GET", ["videos", videoID, "plan"], conflictIsEdit: true)
        return try decode(EditorSnapshot.self, data)
    }

    /// Returns the new revision. Throws `.conflict` when the base revision is stale or a render is running.
    public func applyEdits(videoID: String, baseRev: Int, ops: [EditOp], mode: RenderMode) async throws -> Int {
        let body = try JSONSerialization.data(withJSONObject: ["base_rev": baseRev, "ops": ops.map(\.json), "mode": mode.rawValue] as [String: Any])
        let (data, _) = try await send("POST", ["videos", videoID, "edits"], body: body, conflictIsEdit: true)
        struct R: Decodable { let rev: Int }
        return try decode(R.self, data).rev
    }

    // MARK: - plumbing

    /// The same client pointed at another API base (the video clips live in their own API: `capabilities.video_upload.api_url`). Same token, same headers.
    func withBase(_ base: URL) -> APIClient {
        APIClient(config: AppConfig(apiBase: base, authDomain: config.authDomain, clientID: config.clientID, redirectURI: config.redirectURI), auth: auth, session: session, appVersion: appVersion, region: region, locale: locale)
    }

    /// The authenticated request without any status mapping: only a missing session or a network failure throws. The library client maps statuses itself.
    func perform(_ method: String, _ path: [String], query: [URLQueryItem] = [], body: Data? = nil) async throws -> (Data, HTTPURLResponse) {
        let first = try await performOnce(method, path, query: query, body: body)
        // An expired session is handled here, once, for every call: refresh the token, then send the same request again. Only a second 401
        // (or a refresh token the server no longer accepts) is a real sign-out.
        guard first.1.statusCode == 401, (try? await auth.refreshNow()) == true else { return first }
        return try await performOnce(method, path, query: query, body: body)
    }

    private func performOnce(_ method: String, _ path: [String], query: [URLQueryItem], body: Data?) async throws -> (Data, HTTPURLResponse) {
        let (token, userID) = try await auth.authorization()
        var url = config.apiBase.appendingPathComponent("users").appendingPathComponent(userID)
        for p in path { url.appendPathComponent(p) }
        if !query.isEmpty, var c = URLComponents(url: url, resolvingAgainstBaseURL: false) { c.queryItems = query; url = c.url ?? url }
        var req = URLRequest(url: url, timeoutInterval: 30)
        req.httpMethod = method
        req.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        req.setValue("ios", forHTTPHeaderField: "X-Platform")
        req.setValue(appVersion, forHTTPHeaderField: "X-App-Version")
        req.setValue(TimeZone.current.identifier, forHTTPHeaderField: "X-Timezone")  // where the user's day ends, for the daily free credits
        if let region = region(), region.count == 2 { req.setValue(region.uppercased(), forHTTPHeaderField: "X-Region") }
        req.setValue(locale(), forHTTPHeaderField: "X-Locale")   // the app language (en|es): the server answers in it (docs/I18N.md)
        if let body { req.httpBody = body; req.setValue("application/json", forHTTPHeaderField: "Content-Type") }

        let data: Data, resp: URLResponse
        do { (data, resp) = try await session.data(for: req) }
        catch is CancellationError { throw CancellationError() }
        catch let e as URLError where e.code == .cancelled { throw CancellationError() }      // a cancelled task is not a failed request (R207: it must not look like an offline server)
        catch { throw APIError.network }
        guard let http = resp as? HTTPURLResponse else { throw APIError.server }
        return (data, http)
    }

    private func send(_ method: String, _ path: [String], body: Data? = nil, conflictIsEdit: Bool = false) async throws -> (Data, HTTPURLResponse) {
        let (data, http) = try await perform(method, path, body: body)

        switch http.statusCode {
        case 200..<300: return (data, http)
        case 403 where Self.code(data) == "ai_consent_required": throw APIError.consentRequired   // R269: never a sign-out
        case 403 where Self.code(data) == "plan_photos":   // R230: more photos than the plan allows is a refusal the person reads (the server's sentence says how many), never a sign-out
            throw APIError.invalid(Self.message(data) ?? tr("err.brief_invalid"))
        case 401, 403: throw APIError.unauthorized
        case 400:
            if Self.code(data) == "cap.motion.unavailable" { throw APIError.motionUnavailable }
            if (try? JSONDecoder().decode(MessageResponse.self, from: data))?.status == "blocked" { throw APIError.blocked(Self.message(data) ?? tr("err.blocked")) }
            if let c = Self.code(data), TemplateRules.isError(c) { throw APIError.template(code: c, message: Self.message(data) ?? tr("err.brief_invalid")) }
            if Self.code(data) == "too_many_video_clips" { throw APIError.tooManyVideos(max: ((try? JSONSerialization.jsonObject(with: data) as? [String: Any])?["max"] as? Int) ?? VideoCap.max) }
            throw APIError.invalid(Self.message(data) ?? tr("err.brief_invalid"))
        case 409 where conflictIsEdit: throw APIError.conflict(Self.message(data) ?? tr("err.video_changed"))
        case 409 where Self.code(data) == "price_changed":
            throw APIError.priceChanged(credits: Quote.int((try? JSONSerialization.jsonObject(with: data) as? [String: Any])?["credits"]) ?? 0)
        case 409 where Self.code(data) == "video_preparing" || Self.code(data) == "video_not_prepared":
            throw APIError.libraryClip(code: Self.code(data) ?? "video_preparing", message: Self.message(data) ?? tr("mvid.create.preparing_wait"))
        case 409: throw APIError.notReady(VideoStatus(serverStatus: (try? JSONDecoder().decode(MessageResponse.self, from: data))?.status ?? ""))
        case 402:
            struct Short: Decodable { let balance: Int?; let needed: Int? }
            let s = try? JSONDecoder().decode(Short.self, from: data)
            throw APIError.insufficientCredits(balance: s?.balance ?? 0, needed: s?.needed ?? 1)
        case 429:
            struct Paused: Decodable { let status: String?; let message: String?; let retry_after: Int? }
            if let p = try? JSONDecoder().decode(Paused.self, from: data), p.status == "paused" { throw APIError.paused(p.message ?? tr("err.paused"), retryAfter: p.retry_after) }
            if Self.code(data) == "first_video_budget_spent" { throw APIError.firstVideoBudget }      // R196: today's first-video budget is spent: the app's own plain sentence
            throw APIError.quota(Self.message(data) ?? tr("err.daily_limit"))
        default: throw APIError.server
        }
    }

    private static func code(_ data: Data) -> String? { (try? JSONSerialization.jsonObject(with: data) as? [String: Any])?["code"] as? String }
    private static func message(_ data: Data) -> String? { (try? JSONDecoder().decode(MessageResponse.self, from: data))?.message }

    private func decode<T: Decodable>(_ type: T.Type, _ data: Data) throws -> T {
        do { return try JSONDecoder().decode(type, from: data) } catch { throw APIError.server }
    }
}
