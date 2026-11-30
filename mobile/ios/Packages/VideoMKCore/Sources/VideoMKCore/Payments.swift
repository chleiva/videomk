import Foundation
import Observation

// Apple in-app purchase in the app (R281, docs/PAYMENTS_DESIGN_2026-11-30.md 3.4 and 4, docs/PAYMENTS_SLICE3_2026-11-30.md).
//
// Everything here is plain Swift behind two seams, so the whole purchase story runs under `swift test` with fakes: `StoreGateway` (StoreKit 2: products, the purchase sheet, the transactions the App
// Store holds, restore) and `PayAPI` (our server: the account token, the check of a signed transaction). The server decides what a purchase is worth; the app never says "I bought Pro", it sends the
// signed transaction. Shown only when the server says `purchases.apple` is true (the bundled default is off). Prices, periods and currency ALWAYS come from the store's own `Product`, never from the
// app or from our server. The real gateway is `StoreKitGateway` in the app target (the only file that imports StoreKit).

/// `purchases` of the capabilities answer. Off by default: a server that does not say, or the bundled fallback, shows nothing and asks StoreKit for nothing.
public struct PurchasesInfo: Equatable, Sendable {
    public var apple: Bool
    public var apiBase: URL?
    public init(apple: Bool = false, apiBase: URL? = nil) { self.apple = apple; self.apiBase = apiBase }
    public static let off = PurchasesInfo()
    /// The plans screen exists only when Apple purchases are on AND the pay address is known (https only).
    public var appleOn: Bool { apple && apiBase != nil }
    /// Lenient: anything that is not an object is "off".
    public init(json: AnyJSON?) {
        guard case .object(let o)? = json else { self = .off; return }
        let on = o["apple"]?.flag ?? false
        var base: URL?
        if case .string(let s)? = o["api_base"], let u = URL(string: s.trimmingCharacters(in: .whitespaces)), u.scheme == "https", u.host != nil { base = u }
        self.init(apple: on, apiBase: base)
    }
}

public enum PayPlan: String, CaseIterable, Sendable { case pro, max
    public var rank: Int { self == .pro ? 1 : 2 }
    public static func of(_ id: String?) -> PayPlan? { PayPlan(rawValue: id ?? "") }
}

public enum PayInterval: String, CaseIterable, Sendable { case monthly, yearly
    public var serverID: String { self == .monthly ? "month" : "year" }
    public static func ofServer(_ id: String?) -> PayInterval? { allCases.first { $0.serverID == id } }
}

/// The four App Store products (one subscription group): ids that Apple never lets anyone reuse or rename.
public enum PaySkus {
    public static let bundlePrefix = "com.videomk.app"
    public static func productID(_ plan: PayPlan, _ interval: PayInterval) -> String { "\(bundlePrefix).\(plan.rawValue).\(interval.rawValue)" }
    public static var allIDs: [String] { PayPlan.allCases.flatMap { p in PayInterval.allCases.map { productID(p, $0) } } }
    public static func parse(_ id: String) -> (plan: PayPlan, interval: PayInterval)? {
        for p in PayPlan.allCases { for i in PayInterval.allCases where productID(p, i) == id { return (p, i) } }
        return nil
    }
    /// Upgrade order (the server's `pay_catalog.rank`): every move to a higher plan, or from monthly to yearly, is an upgrade (immediate); every move down waits for the renewal.
    public static func rank(_ plan: PayPlan, _ interval: PayInterval) -> Int { plan.rank * 2 - (interval == .yearly ? 0 : 1) }
}

/// One subscription as the App Store prices it (`Product`): `displayPrice` is the store's own string, `price` and `currencyCode` are the store's numbers, the period is the store's `subscriptionPeriod`.
/// `perMonthDisplay` is a yearly plan's month, formatted by the store's own price style (a smaller line under the full price, never the headline).
public struct StoreProduct: Equatable, Sendable, Identifiable {
    public enum PeriodUnit: Equatable, Sendable { case day, week, month, year }
    public let id: String
    public let plan: PayPlan
    public let interval: PayInterval
    public let displayPrice: String
    public let price: Decimal
    public let currencyCode: String
    public let periodUnit: PeriodUnit
    public let periodCount: Int
    public let perMonthDisplay: String?

    /// nil when the id is not one of ours or the store's period is not the interval the id names (one month, one year): such a product is never offered.
    public init?(id: String, displayPrice: String, price: Decimal, currencyCode: String, periodUnit: PeriodUnit, periodCount: Int, formatPerMonth: (Decimal) -> String) {
        guard let parsed = PaySkus.parse(id), periodCount == 1, (periodUnit == .month) == (parsed.interval == .monthly), (periodUnit == .year) == (parsed.interval == .yearly), price > 0, !displayPrice.isEmpty else { return nil }
        self.id = id; self.plan = parsed.plan; self.interval = parsed.interval; self.displayPrice = displayPrice; self.price = price; self.currencyCode = currencyCode
        self.periodUnit = periodUnit; self.periodCount = periodCount
        perMonthDisplay = parsed.interval == .yearly ? formatPerMonth(price / 12) : nil
    }
}

/// A signed transaction the store holds (`Transaction.jwsRepresentation`). Only VERIFIED ones are ever turned into this (StoreKit's own check); the server verifies the signature again.
public struct StoreTransaction: Equatable, Hashable, Sendable, Codable {
    public let id: UInt64
    public let originalID: UInt64
    public let productID: String
    public let jws: String
    public init(id: UInt64, originalID: UInt64, productID: String, jws: String) { self.id = id; self.originalID = originalID; self.productID = productID; self.jws = jws }
    public var isOurs: Bool { PaySkus.parse(productID) != nil }
}

public enum StorePurchaseResult: Equatable, Sendable {
    case success(StoreTransaction)
    /// Ask to Buy or Strong Customer Authentication: nothing is granted until the store says it is paid (it arrives through `updates`).
    case pending
    case cancelled
    /// `unverified`: StoreKit's own check failed: nothing is granted and nothing is sent.
    case failed(unverified: Bool)
}

public enum StoreSyncResult: Equatable, Sendable { case ok, cancelled, failed }
public enum StoreRefundResult: Equatable, Sendable { case sent, cancelled, failed }

/// StoreKit 2 behind an interface. The real one is `StoreKitGateway` (app target); `FakeStoreGateway` (tests) scripts every answer.
public protocol StoreGateway: Sendable {
    /// `Transaction.updates` and `Transaction.unfinished`: every transaction the store reports outside a purchase call (Ask to Buy approved, a purchase on another device, a renewal, one left unfinished).
    /// Started once, from app start, when purchases are on.
    func updates() -> AsyncStream<StoreTransaction>
    /// False: this device cannot make payments (`AppStore.canMakePayments`: parental controls, a restricted profile).
    var canMakePayments: Bool { get }
    /// The products we sell, with the store's prices; nil when the store could not answer (the screen says so and offers Try again; it never shows a made-up price). Empty: none could be loaded.
    func products() async -> [StoreProduct]?
    /// Opens the purchase sheet with the account token (`Product.PurchaseOption.appAccountToken`).
    func purchase(_ product: StoreProduct, accountToken: UUID) async -> StorePurchaseResult
    /// `Transaction.currentEntitlements`, verified ones only.
    func currentEntitlements() async -> [StoreTransaction]
    /// `AppStore.sync()`: the explicit Restore Purchases (may ask for the Apple Account password: only ever called from a tap).
    func sync() async -> StoreSyncResult
    /// `Transaction.finish()`: only after our server accepted the transaction.
    func finish(_ t: StoreTransaction) async
    /// `AppStore.showManageSubscriptions(in:)`.
    func showManageSubscriptions() async
    /// `Transaction.beginRefundRequest(for:in:)`: Apple's own refund request sheet.
    func requestRefund(transactionID: UInt64) async -> StoreRefundResult
}

// MARK: our server

public struct PayCurrent: Equatable, Sendable {
    public let plan: PayPlan, interval: PayInterval
    public init(plan: PayPlan, interval: PayInterval) { self.plan = plan; self.interval = interval }
}

public enum PrepareOutcome: Equatable, Sendable {
    /// `token` is the `appAccountToken` for this account.
    case ready(token: UUID, current: PayCurrent?)
    /// Another channel runs the plan: no buy button, neutral text.
    case elsewhere
    /// The server switched Apple purchases off (501).
    case off
    /// Network loss or a server that is not ready: try again.
    case retry
}

public enum VerifyOutcome: Equatable, Sendable {
    /// `result`: verified, already_granted, pending or ended; `plan` is what the server now says the account has.
    case ok(result: String, plan: String?)
    /// A stable refusal code: belongs_to_another_account, verification_failed, plan_managed_elsewhere.
    case refused(code: String)
    case off
    /// Network loss, a rate limit or a store that did not answer: the transaction is kept and sent again.
    case retry
}

public protocol PayAPI: Sendable {
    func prepare() async -> PrepareOutcome
    func verify(_ jws: String) async -> VerifyOutcome
}

/// The pay server's Apple routes (`POST /users/{me}/purchases/apple/{prepare|verify}` on the pay address from `purchases.api_base`). Same sign-in as every call. Never throws but for a cancelled task:
/// every failure is a typed outcome. Nothing is logged: a signed transaction names the account and the purchase.
public struct ApplePayAPI: PayAPI {
    let client: APIClient
    public init(client: APIClient, base: URL) { self.client = client.withBase(base) }

    private struct Body: Decodable { let code: String?; let result: String?; let plan: String?; let app_account_token: String?; let managed_by: String?
        struct Current: Decodable { let plan: String?; let interval: String? }
        let current: Current? }

    public func prepare() async -> PrepareOutcome {
        do {
            let (d, http) = try await client.perform("POST", ["purchases", "apple", "prepare"], body: Data("{}".utf8))
            let b = try? JSONDecoder().decode(Body.self, from: d)
            switch http.statusCode {
            case 200..<300:
                guard let t = b?.app_account_token, let token = UUID(uuidString: t) else { return .retry }
                let cur = b?.current.flatMap { c in PayPlan.of(c.plan).flatMap { p in PayInterval.ofServer(c.interval).map { PayCurrent(plan: p, interval: $0) } } }
                return .ready(token: token, current: cur)
            case 501: return .off
            case 409 where b?.code == "plan_managed_elsewhere": return .elsewhere
            default: return b?.code == "purchases_unavailable" ? .off : .retry
            }
        } catch is CancellationError { return .retry } catch { return .retry }
    }

    public func verify(_ jws: String) async -> VerifyOutcome {
        do {
            let body = try JSONSerialization.data(withJSONObject: ["signed_transaction": jws])
            let (d, http) = try await client.perform("POST", ["purchases", "apple", "verify"], body: body)
            let b = try? JSONDecoder().decode(Body.self, from: d)
            switch http.statusCode {
            case 200..<300: return .ok(result: b?.result ?? "verified", plan: b?.plan)
            case 501: return .off
            case 429, 500...599: return .retry
            case 401, 403: return .retry      // a stale session: the same transaction is sent again after the next refresh
            default:
                if b?.code == "store_unavailable" || b?.code == "rate_limited" { return .retry }
                if b?.code == "purchases_unavailable" { return .off }
                return .refused(code: b?.code ?? "verification_failed")
            }
        } catch { return .retry }
    }
}

// MARK: transactions that were paid but not yet accepted by the server

/// Durable (UserDefaults in the app): a transaction is written BEFORE it is sent and removed only on an answer. StoreKit keeps its own unfinished queue too, so this is the second net, and it is
/// safe to wipe at sign-out (the store hands the unfinished ones out again).
public protocol PendingTransactions: AnyObject, Sendable {
    func all() -> [StoreTransaction]
    func add(_ t: StoreTransaction)
    func remove(id: UInt64)
    func removeAll()
}

public final class UserDefaultsPendingTransactions: PendingTransactions, @unchecked Sendable {
    private let defaults: UserDefaults, key: String, lock = NSLock()
    public init(defaults: UserDefaults = .standard, key: String = "vmk.pay.pendingTransactions") { self.defaults = defaults; self.key = key }
    public func all() -> [StoreTransaction] {
        lock.lock(); defer { lock.unlock() }
        return read()
    }
    private func read() -> [StoreTransaction] { (defaults.data(forKey: key)).flatMap { try? JSONDecoder().decode([StoreTransaction].self, from: $0) } ?? [] }
    private func write(_ list: [StoreTransaction]) { defaults.set(try? JSONEncoder().encode(list), forKey: key) }
    public func add(_ t: StoreTransaction) { lock.lock(); defer { lock.unlock() }; var l = read(); if !l.contains(where: { $0.id == t.id }) { l.append(t); write(l) } }
    public func remove(id: UInt64) { lock.lock(); defer { lock.unlock() }; write(read().filter { $0.id != id }) }
    public func removeAll() { lock.lock(); defer { lock.unlock() }; defaults.removeObject(forKey: key) }
}

// MARK: the state machine

public enum PlansPhase: Equatable, Sendable { case loading, unavailable, pricesFailed, ready, elsewhere, off }

public enum PurchaseFlow: Equatable, Sendable {
    case idle
    /// Our server is confirming the purchase ("Setting up your plan").
    case verifying
    /// The store says the payment is waiting for approval (Ask to Buy, SCA); the plan starts when it is approved.
    case pending
    /// A move to a lower plan: it takes effect when the current period ends.
    case downgradeScheduled
    /// Paid, but the server could not be reached: the transaction is kept and sent again at the next start.
    case finishing
    case done(planID: String?)
    /// `code`: belongs_to_another_account, verification_failed or failed.
    case failed(code: String)
    /// Restore found nothing for this account.
    case nothingFound
    /// The refund request was handed to Apple.
    case refundSent
}

public struct PlansUIState: Equatable, Sendable {
    public var phase: PlansPhase = .loading
    public var products: [StoreProduct] = []
    public var interval: PayInterval = .monthly
    public var selected: PayPlan = .pro
    /// What the store runs for this account now (from the server), if anything.
    public var current: PayCurrent?
    public var flow: PurchaseFlow = .idle
    /// The purchase sheet is opening or a check is running: the buttons wait.
    public var busy = false
    public init() {}
    public var selectedProduct: StoreProduct? { product(selected) }
    public func product(_ plan: PayPlan) -> StoreProduct? { products.first { $0.plan == plan && $0.interval == interval } }
    public var isCurrentSelection: Bool { current == PayCurrent(plan: selected, interval: interval) }
    /// The one primary button is live: prices are there, nothing is running, and the choice is not the plan already held.
    public var canBuy: Bool { phase == .ready && selectedProduct != nil && !busy && flow != .verifying && flow != .pending && !isCurrentSelection }
}

/// Whether the plans entry is drawn at all (the Credits sheet row) and whether StoreKit may be touched: only when the server says Apple purchases are on.
public enum PlansEntry {
    public static func visible(_ p: PurchasesInfo) -> Bool { p.appleOn }
}

/// The purchase story as a state machine. The rules, from the design: the server prepares the account token and decides what a transaction is worth; a transaction is stored before it is sent and removed
/// (and finished) only on an answer that cannot change; a lost connection keeps it, and it is sent again at the next start; a pending payment grants nothing until the store says it is paid; a refusal
/// that cannot change (another account's purchase, a transaction Apple does not know) finishes it so it does not come back forever, a retryable one keeps it.
@MainActor @Observable
public final class PlansController {
    public private(set) var state = PlansUIState()
    @ObservationIgnored private let store: any StoreGateway
    @ObservationIgnored private let pay: any PayAPI
    @ObservationIgnored private let kept: any PendingTransactions
    /// Called after the server confirmed a plan, so the wallet and the plan row refresh.
    @ObservationIgnored private let onPlanChanged: @MainActor () async -> Void
    @ObservationIgnored private var accountToken: UUID?
    @ObservationIgnored private var listener: Task<Void, Never>?
    /// Transactions the server accepted in this process: the quiet check at resume does not send them again.
    @ObservationIgnored private var confirmed = Set<UInt64>()
    @ObservationIgnored private var lastQuietSync: TimeInterval = -.infinity
    @ObservationIgnored private var running = false
    @ObservationIgnored private var waiters: [CheckedContinuation<Void, Never>] = []
    public static let quietGap: TimeInterval = 30

    public init(store: any StoreGateway, pay: any PayAPI, kept: any PendingTransactions, onPlanChanged: @escaping @MainActor () async -> Void = {}) {
        self.store = store; self.pay = pay; self.kept = kept; self.onPlanChanged = onPlanChanged
    }

    /// From app start (when the server says purchases are on): listen to `Transaction.updates` for good. Idempotent.
    public func startListening() {
        guard listener == nil else { return }
        let stream = store.updates()
        listener = Task { [weak self] in
            for await t in stream {
                guard let self else { return }
                await self.handle(update: t)
            }
        }
    }

    public func stopListening() { listener?.cancel(); listener = nil }

    /// Sign-out: nothing of this account stays (the store still holds its unfinished transactions).
    public func reset() {
        stopListening(); kept.removeAll(); confirmed = []; accountToken = nil; state = PlansUIState(); lastQuietSync = -.infinity
    }

    public func selectInterval(_ i: PayInterval) { state.interval = i }
    public func selectPlan(_ p: PayPlan) { state.selected = p }
    public func dismissMessage() { switch state.flow { case .done, .failed, .nothingFound, .refundSent, .downgradeScheduled: state.flow = .idle; default: break } }

    public func showManage() async { await store.showManageSubscriptions() }

    /// Opens the screen: say if payments are possible, send any kept transaction again (first: a payment must never wait for prices), load the store's prices, ask the server what the account has.
    public func load() async {
        state.phase = .loading; state.busy = false
        guard store.canMakePayments else { state.phase = .unavailable; return }
        await resendKept()
        guard let products = await store.products(), !products.isEmpty else { state.phase = .pricesFailed; return }
        switch await pay.prepare() {
        case .ready(let token, let current):
            accountToken = token
            state.phase = .ready; state.products = products; state.current = current
            if let c = current { state.interval = c.interval; state.selected = c.plan }
        case .elsewhere: state.phase = .elsewhere; state.products = products
        case .off: state.phase = .off
        case .retry: state.phase = .ready; state.products = products      // prepare is asked again when a purchase starts
        }
    }

    /// The one primary button.
    public func buy() async {
        guard let product = state.selectedProduct, state.canBuy else { return }
        state.busy = true; state.flow = .idle
        defer { state.busy = false }
        let token: UUID
        if let t = accountToken { token = t } else {
            switch await pay.prepare() {
            case .ready(let t, let c): accountToken = t; token = t; state.current = c
            case .elsewhere: state.phase = .elsewhere; return
            case .off: state.phase = .off; return
            case .retry: state.flow = .failed(code: "failed"); return
            }
        }
        let downgrade = state.current.map { PaySkus.rank(product.plan, product.interval) < PaySkus.rank($0.plan, $0.interval) } ?? false
        switch await store.purchase(product, accountToken: token) {
        case .success(let t): await receive(t, fromSheet: true)
        case .pending: state.flow = downgrade ? .downgradeScheduled : .pending
        case .cancelled: state.flow = .idle          // the person said no: nothing to tell
        case .failed: state.flow = .failed(code: "failed")
        }
    }

    /// Restore Purchases: only ever from a tap. The App Store is asked to sync (it may ask for the Apple Account password), then what it holds is sent to the server, which says which belongs to this account.
    public func restore() async {
        state.busy = true; state.flow = .verifying
        defer { state.busy = false }
        switch await store.sync() {
        case .cancelled: state.flow = .idle; return
        case .failed: state.flow = .failed(code: "failed"); return
        case .ok: break
        }
        let owned = await store.currentEntitlements().filter(\.isOurs)
        for t in owned { kept.add(t) }
        let all = (owned + kept.all()).uniqued()
        if all.isEmpty { state.flow = .nothingFound; return }
        await confirm(all)
    }

    /// Apple's own refund request sheet for the current subscription's latest transaction.
    public func requestRefund() async {
        let owned = await store.currentEntitlements().filter(\.isOurs)
        guard let t = owned.max(by: { $0.id < $1.id }) else { state.flow = .nothingFound; return }
        switch await store.requestRefund(transactionID: t.id) {
        case .sent: state.flow = .refundSent
        case .cancelled: break
        case .failed: state.flow = .failed(code: "failed")
        }
    }

    /// At the start: transactions that were paid but never accepted. Quiet when there are none.
    public func resendKept() async {
        let list = kept.all()
        if !list.isEmpty { await confirm(list, quiet: true) }
    }

    /// The quiet check, at app start and on every resume while Apple purchases are on (design 3.4: `currentEntitlements` on start and resume): what the store holds that the server has not accepted in this
    /// process (a purchase on another device, an offer, one approved while the app was closed) plus any kept transaction. Shows nothing: no screen, no message; only the plan and wallet refresh when
    /// something changed, and "waiting for approval" never (a pending payment has no transaction yet). At most once per `quietGap`. The clock is injectable for tests.
    public func syncQuiet(now: TimeInterval = Date().timeIntervalSince1970) async {
        if now - lastQuietSync < Self.quietGap { return }
        lastQuietSync = now
        await resendKept()
        guard store.canMakePayments else { return }
        let fresh = await store.currentEntitlements().filter { $0.isOurs && !confirmed.contains($0.id) }
        if fresh.isEmpty { return }
        for t in fresh { kept.add(t) }
        await confirm(fresh, quiet: true)
    }

    // MARK: inside

    /// A transaction from `Transaction.updates` (Ask to Buy approved, another device, a renewal): sent quietly, never a message, unless the person is on the plans screen.
    func handle(update t: StoreTransaction) async {
        guard t.isOurs else { await store.finish(t); return }      // a product of some other time: nothing for us to grant; clear it from the queue
        await receive(t, fromSheet: false)
    }

    private func receive(_ t: StoreTransaction, fromSheet: Bool) async {
        guard t.isOurs else { return }
        kept.add(t)      // BEFORE any call: a lost connection must never lose a payment
        await confirm([t], quiet: !fromSheet)
    }

    /// One check at a time (a restore tap during the quiet check waits its turn, then reports on its own transactions).
    private func acquire() async {
        if !running { running = true; return }
        await withCheckedContinuation { waiters.append($0) }
    }
    private func release() {
        if waiters.isEmpty { running = false } else { waiters.removeFirst().resume() }      // `running` stays true: the next one is handed the turn
    }

    private func confirm(_ list: [StoreTransaction], quiet: Bool = false) async {
        for t in list { kept.add(t) }
        await acquire()
        defer { release() }
        let todo = list.uniqued().filter { !quiet || !confirmed.contains($0.id) }      // the quiet paths never send again what the server accepted in this process
        if !quiet { state.flow = .verifying }
        var best: PurchaseFlow?
        var changed = false
        for t in todo {
            let flow: PurchaseFlow
            switch await pay.verify(t.jws) {
            case .ok(let result, let plan):
                switch result {
                case "pending": flow = .pending         // kept, not finished: the store pays it later
                case "ended": kept.remove(id: t.id); await store.finish(t); flow = .failed(code: "verification_failed")
                default:
                    kept.remove(id: t.id); confirmed.insert(t.id); await store.finish(t)      // finished only now, after the server accepted it
                    changed = changed || result == "verified" || !quiet
                    flow = .done(planID: plan)
                }
            case .refused(let code):
                if code != "plan_managed_elsewhere" { kept.remove(id: t.id); await store.finish(t) }      // it cannot become valid: stop sending it, and do not let the store hand it back forever
                confirmed.insert(t.id)
                flow = .failed(code: code)
            case .off: state.phase = .off; flow = .idle
            case .retry: flow = .finishing
            }
            best = Self.pick(best, flow)
        }
        // a quiet check never puts a message on the screen
        if !quiet { state.flow = best ?? .idle }
        if changed { await onPlanChanged(); await refreshCurrent() }
    }

    /// A confirmed plan: ask the server again what the account has, so Free, Pro and Max show the truth.
    public func refreshCurrent() async {
        if case .ready(let t, let c) = await pay.prepare() { accountToken = t; state.current = c }
    }

    /// Several transactions, one thing to say: a success wins, then a payment still being finished, then waiting, then a refusal.
    static func pick(_ a: PurchaseFlow?, _ b: PurchaseFlow) -> PurchaseFlow {
        func weight(_ f: PurchaseFlow?) -> Int {
            switch f { case .done?: 4; case .finishing?: 3; case .pending?: 2; case .failed?: 1; default: 0 }
        }
        return weight(b) > weight(a) ? b : (a ?? b)
    }
}

extension Array where Element: Hashable {
    fileprivate func uniqued() -> [Element] { var seen = Set<Element>(); return filter { seen.insert($0).inserted } }
}

// MARK: the words (pure: the screen only draws them)

/// What the plans screen says about the selected product: the disclosure block Apple's rules ask for before a subscription is bought (guideline 3.1.2(c), Schedule 2): the title of the service, the
/// length of the subscription, the price (the full price charged is the most prominent), what is provided each period, that it renews until cancelled, how to cancel, and the links.
public enum PlansText {
    public static func planName(_ p: PayPlan) -> String { tr(p == .pro ? "pay.plan_pro" : "pay.plan_max") }
    /// The full price charged for one period, from the store's own string.
    public static func fullPrice(_ p: StoreProduct) -> String { tr(p.interval == .yearly ? "pay.price_year" : "pay.price_month", p.displayPrice) }
    /// A yearly plan's month, small and quiet; nil for a monthly plan.
    public static func perMonth(_ p: StoreProduct) -> String? { p.perMonthDisplay.map { tr("pay.price_year_per_month", $0) } }
    /// "Pro, 1 month subscription": name and length.
    public static func title(_ p: StoreProduct) -> String { tr(p.interval == .yearly ? "pay.disc_title_year" : "pay.disc_title_month", planName(p.plan)) }
    public static func renews(_ p: StoreProduct) -> String { tr(p.interval == .yearly ? "pay.disc_renews_year" : "pay.disc_renews_month") }
    /// Every line of the block, in order. The screen draws exactly these (a test checks that none is missing).
    public static func disclosure(_ p: StoreProduct) -> [String] {
        [title(p), fullPrice(p), tr("pay.includes"), tr("pay.allowance_expiry"), renews(p), tr("pay.disc_payment"), tr("pay.disc_cancel")]
    }
    public static func message(_ f: PurchaseFlow) -> String? {
        switch f {
        case .idle: nil
        case .verifying: tr("pay.verifying")
        case .pending: tr("pay.pending")
        case .downgradeScheduled: tr("pay.downgrade_scheduled")
        case .finishing: tr("pay.finishing")
        case .done(let id): PayPlan.of(id).map { tr("pay.done", planName($0)) } ?? tr("pay.done_plain")
        case .failed(let code): tr(code == "belongs_to_another_account" ? "pay.other_account" : "pay.failed")
        case .nothingFound: tr("pay.nothing_found")
        case .refundSent: tr("pay.refund_sent")
        }
    }
}
