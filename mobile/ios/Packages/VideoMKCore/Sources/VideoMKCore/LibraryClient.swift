import Foundation

/// Everything the Media tab needs from the server. Real: `LibraryClient`. Tests and previews: `FakeLibraryAPI`.
public protocol LibraryAPI: Sendable {
    func summary() async throws -> LibrarySummary
    func requestUploads(_ items: [UploadRequestItem]) async throws -> UploadsResponse
    func items(limit: Int, cursor: String?, filter: ItemsFilter) async throws -> ItemsPage
    func item(id: String) async throws -> LibraryPhoto
    func delete(ids: [String]) async throws -> DeleteResult
    /// `kind` is always sent (an app that sends none gets photos only).
    func search(query: String, limit: Int?, drop: [String], cursor: String?, kind: MediaKind) async throws -> SearchResponse
    /// "Keep in my media": moves a READY clip into the library (`POST .../library/items {clip_id, taken?}`). Idempotent: the same clip answers `duplicate` with the existing item.
    func keepClip(clipID: String, taken: String?) async throws -> KeepResult
    func collections() async throws -> [LibraryCollection]
    func createCollection(name: String, emoji: String?) async throws -> LibraryCollection
    func updateCollection(id: String, name: String?, emoji: String?) async throws -> LibraryCollection
    func deleteCollection(id: String) async throws
    func editCollection(id: String, add: [String], remove: [String]) async throws
    func organizePreview(since: String?) async throws -> OrganizePreview
    /// `mode` is "auto" or "single" (then `name`, and `collectionID` from the first answer on the following calls).
    func organizeApply(mode: String, since: String?, name: String?, collectionID: String?) async throws -> OrganizeApplyResult
    func setOrganizePref(_ pref: OrganizePref) async throws
}

public extension LibraryAPI {
    /// Everything (photos and videos): what the screens ask for unless the person chose a kind.
    func search(query: String, limit: Int?, drop: [String], cursor: String?) async throws -> SearchResponse {
        try await search(query: query, limit: limit, drop: drop, cursor: cursor, kind: .all)
    }
}

/// Posts a file to a presigned S3 form. Separate from `LibraryAPI` because it never carries the login token.
public protocol FilePosting: Sendable {
    func post(_ file: Data, to url: URL, fields: [String: String]) async throws
}

public struct S3FilePoster: FilePosting {
    let session: URLSession
    public init(session: URLSession = .shared) { self.session = session }
    public func post(_ file: Data, to url: URL, fields: [String: String]) async throws {
        var req = URLRequest(url: url, timeoutInterval: 120)
        req.httpMethod = "POST"
        let form = MultipartForm.body(fields: fields, file: file)     // the file is the LAST part, as S3 requires
        req.setValue(form.contentType, forHTTPHeaderField: "Content-Type")
        // deliberately no Authorization header: the presigned fields are the credential
        do {
            let (_, resp) = try await session.upload(for: req, from: form.body)
            guard let code = (resp as? HTTPURLResponse)?.statusCode, (200..<300).contains(code) else { throw LibraryAPIError.server }
        } catch let e as LibraryAPIError { throw e }
        catch is CancellationError { throw CancellationError() }
        catch { throw LibraryAPIError.network }
    }
}

public struct LibraryClient: LibraryAPI {
    let api: APIClient
    public init(api: APIClient) { self.api = api }

    private func call<T: Decodable>(_ method: String, _ path: [String], query: [URLQueryItem] = [], body: (any Encodable)? = nil, as type: T.Type = T.self) async throws -> T {
        let data = try await raw(method, path, query: query, body: body)
        do { return try JSONDecoder().decode(T.self, from: data) } catch { throw LibraryAPIError.server }
    }

    private func raw(_ method: String, _ path: [String], query: [URLQueryItem] = [], body: (any Encodable)? = nil) async throws -> Data {
        let payload = try body.map { try JSONEncoder().encode(AnyEncodable($0)) }
        let data: Data, http: HTTPURLResponse
        do { (data, http) = try await api.perform(method, ["library"] + path, query: query, body: payload) }
        catch let e as APIError { throw e == .network ? LibraryAPIError.network : e == .unauthorized ? LibraryAPIError.unauthorized : LibraryAPIError.server }
        if (200..<300).contains(http.statusCode) { return data }
        throw LibraryAPIError.map(status: http.statusCode, body: data, retryAfter: http.value(forHTTPHeaderField: "Retry-After").flatMap { Int($0) })
    }

    public func summary() async throws -> LibrarySummary { try await call("GET", ["summary"]) }

    public func requestUploads(_ items: [UploadRequestItem]) async throws -> UploadsResponse {
        guard (1...100).contains(items.count) else { throw LibraryAPIError.invalid(tr("lib.err.batch_range")) }
        return try await call("POST", ["uploads"], body: ["items": items])
    }

    public func items(limit: Int, cursor: String?, filter: ItemsFilter) async throws -> ItemsPage {
        try await call("GET", ["items"], query: filter.queryItems(limit: limit, cursor: cursor))
    }

    public func item(id: String) async throws -> LibraryPhoto { try await call("GET", ["items", id]) }

    public func delete(ids: [String]) async throws -> DeleteResult {
        guard (1...100).contains(ids.count) else { throw LibraryAPIError.invalid(tr("lib.err.batch_range")) }
        return try await call("POST", ["items", "delete"], body: ["ids": ids])
    }

    public func search(query: String, limit: Int?, drop: [String], cursor: String?, kind: MediaKind) async throws -> SearchResponse {
        struct Body: Encodable { let query: String; let limit: Int?; let drop: [String]?; let cursor: String?; let kind: String }
        return try await call("POST", ["search"], body: Body(query: query, limit: limit, drop: drop.isEmpty ? nil : drop, cursor: (cursor?.isEmpty ?? true) ? nil : cursor, kind: kind.rawValue))
    }

    public func keepClip(clipID: String, taken: String?) async throws -> KeepResult {
        try await call("POST", ["items"], body: KeepRequest.body(clipID: clipID, taken: taken))
    }

    public func collections() async throws -> [LibraryCollection] {
        struct R: Decodable { let collections: [LibraryCollection] }
        return try await call("GET", ["collections"], as: R.self).collections
    }

    public func createCollection(name: String, emoji: String?) async throws -> LibraryCollection {
        struct Body: Encodable { let name: String; let emoji: String? }
        return try await call("POST", ["collections"], body: Body(name: name, emoji: emoji))
    }

    public func updateCollection(id: String, name: String?, emoji: String?) async throws -> LibraryCollection {
        struct Body: Encodable { let name: String?; let emoji: String? }
        return try await call("POST", ["collections", id], body: Body(name: name, emoji: emoji))
    }

    public func deleteCollection(id: String) async throws { _ = try await raw("POST", ["collections", id, "delete"], body: [String: String]()) }

    public func organizePreview(since: String?) async throws -> OrganizePreview {
        struct Body: Encodable { let since: String? }
        return try await call("POST", ["organize", "preview"], body: Body(since: since))
    }

    public func organizeApply(mode: String, since: String?, name: String?, collectionID: String?) async throws -> OrganizeApplyResult {
        struct Body: Encodable { let mode: String; let since: String?; let name: String?; let collection_id: String? }
        return try await call("POST", ["organize", "apply"], body: Body(mode: mode, since: since, name: name, collection_id: collectionID))
    }

    public func setOrganizePref(_ pref: OrganizePref) async throws {
        struct Body: Encodable { let organize: String }
        _ = try await raw("POST", ["prefs"], body: Body(organize: pref.rawValue))
    }

    public func editCollection(id: String, add: [String], remove: [String]) async throws {
        struct Body: Encodable { let add: [String]?; let remove: [String]? }
        _ = try await raw("POST", ["collections", id, "items"], body: Body(add: add.isEmpty ? nil : add, remove: remove.isEmpty ? nil : remove))
    }
}

struct AnyEncodable: Encodable {
    let value: any Encodable
    init(_ v: any Encodable) { value = v }
    func encode(to encoder: Encoder) throws { try value.encode(to: encoder) }
}
