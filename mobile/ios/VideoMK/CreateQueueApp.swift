import BackgroundTasks
import Foundation
import UIKit
import UserNotifications
import VideoMKCore

// R205, the iPhone side of the durable Create queue (VideoMKCore/CreateQueue.swift does the thinking). Where the queue lives, how photos travel (a URLSession with a BACKGROUND configuration, so
// a transfer goes on while the app is not in front, and is picked up again after a restart), how iOS is asked to look again later (a background refresh) and the local notification when a
// send that went on while the app was away ended (until there is push).

enum CreateQueueFiles {
    /// Application Support (never purged by the system), out of device backups: the saved requests, their photos and the transfers in flight.
    static var directory: URL {
        let base = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0].appendingPathComponent("VMKCreateQueue", isDirectory: true)
        try? FileManager.default.createDirectory(at: base, withIntermediateDirectories: true)
        var v = URLResourceValues(); v.isExcludedFromBackup = true
        var url = base; try? url.setResourceValues(v)
        return base
    }
}

/// The signed-in account's id, readable from any thread (the runner asks it from outside the main actor).
final class QueueOwner: @unchecked Sendable {
    private let lock = NSLock(); private var id: String?
    var value: String? { lock.withLock { id } }
    func set(_ new: String?) { lock.withLock { id = new } }
}

// MARK: the background transfer of photos

/// Sends one photo per presigned POST through a background URLSession. The system keeps the transfer going when the app is suspended; when the app is woken (or relaunched) for it, the finished
/// transfers are matched to their photo by `taskDescription` (the photo's key), so a result that arrived while nobody was waiting is not lost. The id the server gave the photo's upload slot is
/// saved beside it, so a photo that went up while the app was gone is never uploaded a second time.
final class BackgroundPhotoUploader: NSObject, URLSessionTaskDelegate, @unchecked Sendable {
    static let identifier = "com.videomk.app.createupload"
    static let shared = BackgroundPhotoUploader()

    private let lock = NSLock()
    private var waiters: [String: CheckedContinuation<Result<Void, Error>, Never>] = [:]
    private var results: [String: Result<Void, Error>] = [:]
    private var onWaiting: [String: @Sendable () -> Void] = [:]
    private var systemCompletion: (() -> Void)?
    private let scratch: URL

    private lazy var session: URLSession = {
        let c = URLSessionConfiguration.background(withIdentifier: Self.identifier)
        c.sessionSendsLaunchEvents = true
        c.isDiscretionary = false
        c.waitsForConnectivity = true            // a lost connection waits for the network instead of failing (the card says "Paused: no connection")
        c.allowsCellularAccess = true
        return URLSession(configuration: c, delegate: self, delegateQueue: nil)
    }()

    private override init() {
        scratch = CreateQueueFiles.directory.appendingPathComponent("transfers", isDirectory: true)
        try? FileManager.default.createDirectory(at: scratch, withIntermediateDirectories: true)
        super.init()
        _ = session            // created at once: the system hands finished tasks back to a session with this identifier
    }

    private static func name(_ key: String) -> String { key.replacingOccurrences(of: "/", with: "-") }
    private func file(_ key: String, _ ext: String) -> URL { scratch.appendingPathComponent(Self.name(key) + "." + ext) }
    private func savedSlot(_ key: String) -> String? { (try? String(contentsOf: file(key, "slot"), encoding: .utf8)).flatMap { $0.isEmpty ? nil : $0 } }
    private func cleanup(_ key: String) { for ext in ["slot", "body"] { try? FileManager.default.removeItem(at: file(key, ext)) } }

    /// Uploads `data` and returns the id of its slot. Safe to ask again for the same `key` after a restart: a finished transfer answers at once, a running one is waited for.
    func upload(key: String, data: Data, api: APIClient, waiting: @escaping @Sendable () -> Void) async throws -> String {
        if let early = lock.withLock({ results.removeValue(forKey: key) }) {      // finished while the app was gone
            let id = savedSlot(key); cleanup(key)
            if case .failure(let e) = early { throw e }
            if let id { return id }
        }
        let existing = await session.allTasks.first { $0.taskDescription == key }
        var fresh: URLSessionUploadTask?
        var slotID: String
        if existing != nil, let id = savedSlot(key) { slotID = id }       // still running: wait for that one, never start a second
        else {
            existing?.cancel()
            let slots = try await api.requestUploads(count: 1)
            guard let slot = slots.first else { throw APIError.server }
            slotID = slot.id
            let form = MultipartForm.body(fields: slot.fields, file: data)
            let body = file(key, "body")
            try? slotID.write(to: file(key, "slot"), atomically: true, encoding: .utf8)
            try form.body.write(to: body, options: .atomic)
            var req = URLRequest(url: slot.url); req.httpMethod = "POST"
            req.setValue(form.contentType, forHTTPHeaderField: "Content-Type")
            // deliberately no Authorization header: the presigned fields are the credential, and the login token must never go to storage
            let task = session.uploadTask(with: req, fromFile: body)
            task.taskDescription = key
            fresh = task
        }
        let result: Result<Void, Error> = await withCheckedContinuation { c in
            let early: Result<Void, Error>? = lock.withLock {
                if let r = results.removeValue(forKey: key) { return r }
                waiters[key] = c; onWaiting[key] = waiting
                return nil
            }
            if let early { c.resume(returning: early); fresh?.cancel(); return }
            fresh?.resume()
        }
        cleanup(key)
        try result.get()
        return slotID
    }

    /// One draft photo that was removed (or a draft that was discarded): its transfer stops and nothing of it stays on disk.
    func cancel(key: String) {
        session.getAllTasks { tasks in tasks.filter { $0.taskDescription == key }.forEach { $0.cancel() } }
        lock.withLock { results[key] = nil }
        cleanup(key)
    }

    /// A request that was removed: its transfers stop and nothing of it stays on disk.
    func cancel(jobID: String) {
        session.getAllTasks { tasks in tasks.filter { $0.taskDescription?.hasPrefix(jobID + "/") == true }.forEach { $0.cancel() } }
        if let names = try? FileManager.default.contentsOfDirectory(atPath: scratch.path) { for n in names where n.hasPrefix(jobID + "-") { try? FileManager.default.removeItem(at: scratch.appendingPathComponent(n)) } }
    }

    func cancelAll() {
        session.getAllTasks { $0.forEach { $0.cancel() } }
        lock.withLock { results = [:] }
        try? FileManager.default.removeItem(at: scratch)
        try? FileManager.default.createDirectory(at: scratch, withIntermediateDirectories: true)
    }

    /// Called from `AppDelegate.application(_:handleEventsForBackgroundURLSession:)`; the system's handler is called once the finished transfers were handed back.
    func attachSystemCompletion(_ handler: @escaping () -> Void) { lock.withLock { systemCompletion = handler } }

    func urlSession(_ session: URLSession, taskIsWaitingForConnectivity task: URLSessionTask) {
        guard let key = task.taskDescription else { return }
        lock.withLock { onWaiting[key] }?()
    }

    func urlSession(_ session: URLSession, task: URLSessionTask, didCompleteWithError error: Error?) {
        guard let key = task.taskDescription else { return }
        let result: Result<Void, Error>
        if let error {
            result = (error as? URLError)?.code == .cancelled ? .failure(CancellationError()) : .failure(APIError.network)
        } else if let http = task.response as? HTTPURLResponse {
            switch http.statusCode {
            case 200..<300: result = .success(())
            case 400..<500: result = .failure(APIError.invalid(tr("photos.upload_failed")))      // the link expired or was never valid: a fresh one is asked for on the next try
            default: result = .failure(APIError.server)
            }
        } else { result = .failure(APIError.network) }
        lock.withLock {
            onWaiting[key] = nil
            if let c = waiters.removeValue(forKey: key) { c.resume(returning: result) } else if case .failure(let e) = result, e is CancellationError {} else { results[key] = result }
        }
    }

    func urlSessionDidFinishEvents(forBackgroundURLSession session: URLSession) {
        guard let done = lock.withLock({ () -> (() -> Void)? in let d = systemCompletion; systemCompletion = nil; return d }) else { return }
        DispatchQueue.main.asyncAfter(deadline: .now() + 4) { done() }       // the next photo of each request can be started while the app still has time to run
    }
}

/// The network half of the queue: a photo through the background uploader, and the generate call (the same one Create always made).
struct AppQueueTransport: CreateQueueTransport {
    let api: APIClient

    func uploadPhoto(key: String, data: Data, waiting: @escaping @Sendable () -> Void) async throws -> String {
        do { return try await BackgroundPhotoUploader.shared.upload(key: key, data: data, api: api, waiting: waiting) }
        catch let e as AuthError { throw e == .signedOut ? APIError.unauthorized : APIError.network }
    }

    func startVideo(_ job: QueuedCreate, media: [String], mediaMeta: [String: PhotoMeta]) async throws -> StartedVideo {
        do {
            return try await api.startVideo(prompt: job.brief, clientRequestID: job.id, options: job.options, media: media, mediaMeta: mediaMeta, libraryMedia: job.library, libraryChoices: job.choices,
                                            brief: job.intake, deck: job.deckID, sendMinutes: job.deckSendsMinutes, dictationIDs: job.dictation, videoAssets: job.clips, priceToken: job.priceToken, documents: job.documents ?? [])
        }
        catch let e as AuthError { throw e == .signedOut ? APIError.unauthorized : APIError.network }
    }

    /// R340: after a 409 `price_changed` of a request that is not on screen: the same request is reviewed again (the review prices it) and Create is sent once more with the new token.
    func refreshPrice(_ job: QueuedCreate, media: [String]) async -> PriceRefresh {
        var req = BriefRequest(prompt: job.brief, options: job.options, mediaCount: media.count + job.library.count, videoAssets: job.clips, libraryMedia: job.library, libraryChoices: job.choices)
        req.creditsFor = QuoteInputs(minutes: job.options.minutes, resolution: job.options.resolution, style: job.options.lookChoice.look == LookChoice.auto ? nil : job.options.lookChoice.look,
                                     libraryIDs: job.library, libraryChoices: job.choices.filter { job.library.contains($0.key) }, clipIDs: job.clips, declaredPhotos: media.count,
                                     auto: job.options.autoLength == true, prompt: job.brief, coldOpen: job.options.coldOpen == true)
        req.creditsFor?.documents = job.documents ?? []      // R408: the text is part of the priced request, so a re-review binds the same token
        guard !job.brief.isEmpty, job.deckID == nil, let answer = try? await api.checkRequest(req) else { return .unavailable }
        switch answer {
        case .ok(_, let credits?): return credits.isShort ? .needsCredits(needed: credits.credits, balance: credits.balance ?? 0) : (credits.token.map(PriceRefresh.token) ?? .unavailable)
        case .needsCredits(let needed, let balance, _): return .needsCredits(needed: needed, balance: balance)
        default: return .unavailable
        }
    }
}

// MARK: waking the app

/// The app woke for finished background transfers or a background refresh: the model that owns the queue carries on (it may not exist yet when the system wakes the app: the wake is kept until it does).
@MainActor enum CreateQueueWake {
    private static var handler: (@MainActor () -> Void)?
    private static var pending = false
    static func register(_ h: @escaping @MainActor () -> Void) { handler = h; if pending { pending = false; h() } }
    static func fire() { if let handler { handler() } else { pending = true } }
}

/// Asks iOS to give the app a moment later (a background refresh), to carry on with what is waiting. iOS decides when; it never promises.
struct AppQueueScheduler: CreateQueueScheduling {
    static let refreshTask = "com.videomk.app.createqueue"
    func schedule(after seconds: TimeInterval) {
        let request = BGAppRefreshTaskRequest(identifier: Self.refreshTask)
        request.earliestBeginDate = Date().addingTimeInterval(max(60, seconds))
        try? BGTaskScheduler.shared.submit(request)
    }
}

/// A local notification when a send that went on while the app was away ended, either way. Nothing while the app is on screen (the card says it) and nothing when the person has not allowed
/// notifications (the "Tell me when it's ready" switch is where they are asked).
struct AppQueueNotifier: CreateQueueNotifying {
    func sent(_ job: QueuedCreate) { post(tr("notify.send_done_title"), tr("notify.send_done_text"), id: "send-" + job.id) }
    func couldNotSend(_ job: QueuedCreate) { post(tr("notify.send_failed_title"), tr("notify.send_failed_text"), id: "send-" + job.id) }

    private func post(_ title: String, _ body: String, id: String) {
        Task { @MainActor in
            guard UIApplication.shared.applicationState != .active else { return }
            let center = UNUserNotificationCenter.current()
            guard await center.notificationSettings().authorizationStatus == .authorized else { return }
            let content = UNMutableNotificationContent()
            content.title = title; content.body = body; content.sound = .default
            try? await center.add(UNNotificationRequest(identifier: id, content: content, trigger: nil))
        }
    }
}
