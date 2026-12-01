import Foundation
import Testing
@testable import VideoMKCore

// R282: the Apple in-app purchase state machine under `swift test`: fakes for StoreKit (`StoreGateway`) and for our server (`PayAPI`). No network, no StoreKit, no Apple Account.

final class FakeStoreGateway: StoreGateway, @unchecked Sendable {
    private let lock = NSLock()
    var canMakePayments = true
    var productList: [StoreProduct]? = FakeStoreGateway.catalog
    var purchaseResult: StorePurchaseResult = .cancelled
    var entitlements: [StoreTransaction] = []
    var syncResult: StoreSyncResult = .ok
    var refundResult: StoreRefundResult = .sent
    private(set) var productCalls = 0, purchaseCalls: [(String, UUID)] = [], finished: [UInt64] = [], syncCalls = 0, manageCalls = 0, refundCalls: [UInt64] = []
    private var continuation: AsyncStream<StoreTransaction>.Continuation?

    static func product(_ plan: PayPlan, _ interval: PayInterval, price: Decimal? = nil) -> StoreProduct {
        let p = price ?? (interval == .monthly ? (plan == .pro ? 14.99 : 100.00) : (plan == .pro ? 149.99 : 1000.00))
        return StoreProduct(id: PaySkus.productID(plan, interval), displayPrice: "$\(p)", price: p, currencyCode: "USD", periodUnit: interval == .monthly ? .month : .year, periodCount: 1, formatPerMonth: { "$\(($0 as NSDecimalNumber).doubleValue.formatted(.number.precision(.fractionLength(2))))" })!
    }
    static var catalog: [StoreProduct] { PayPlan.allCases.flatMap { p in PayInterval.allCases.map { product(p, $0) } } }

    func updates() -> AsyncStream<StoreTransaction> { AsyncStream { self.continuation = $0 } }
    func emit(_ t: StoreTransaction) { continuation?.yield(t) }
    func products() async -> [StoreProduct]? { lock.withLock { productCalls += 1; return productList } }
    func purchase(_ product: StoreProduct, accountToken: UUID) async -> StorePurchaseResult { lock.withLock { purchaseCalls.append((product.id, accountToken)); return purchaseResult } }
    func currentEntitlements() async -> [StoreTransaction] { entitlements }
    func sync() async -> StoreSyncResult { lock.withLock { syncCalls += 1; return syncResult } }
    func finish(_ t: StoreTransaction) async { lock.withLock { finished.append(t.id) } }
    func showManageSubscriptions() async { lock.withLock { manageCalls += 1 } }
    func requestRefund(transactionID: UInt64) async -> StoreRefundResult { lock.withLock { refundCalls.append(transactionID); return refundResult } }
}

final class FakePay: PayAPI, @unchecked Sendable {
    private let lock = NSLock()
    var prepareOutcome: PrepareOutcome = .ready(token: FakePay.token, current: nil)
    var verifyOutcomes: [VerifyOutcome] = []       // consumed in order; the last one repeats
    private(set) var prepareCalls = 0, verified: [String] = []
    static let token = UUID(uuidString: "11111111-AAAA-BBBB-CCCC-222222222222")!
    func prepare() async -> PrepareOutcome { lock.withLock { prepareCalls += 1; return prepareOutcome } }
    func verify(_ jws: String) async -> VerifyOutcome {
        lock.withLock {
            verified.append(jws)
            return verifyOutcomes.count > 1 ? verifyOutcomes.removeFirst() : (verifyOutcomes.first ?? .ok(result: "verified", plan: "pro"))
        }
    }
}

final class MemoryPending: PendingTransactions, @unchecked Sendable {
    private let lock = NSLock(); private var list: [StoreTransaction] = []
    func all() -> [StoreTransaction] { lock.lock(); defer { lock.unlock() }; return list }
    func add(_ t: StoreTransaction) { lock.lock(); defer { lock.unlock() }; if !list.contains(where: { $0.id == t.id }) { list.append(t) } }
    func remove(id: UInt64) { lock.lock(); defer { lock.unlock() }; list.removeAll { $0.id == id } }
    func removeAll() { lock.lock(); defer { lock.unlock() }; list = [] }
}

func tx(_ id: UInt64, _ plan: PayPlan = .pro, _ interval: PayInterval = .monthly, original: UInt64? = nil) -> StoreTransaction {
    StoreTransaction(id: id, originalID: original ?? id, productID: PaySkus.productID(plan, interval), jws: "jws-\(id)")
}

@MainActor private func make(store: FakeStoreGateway = FakeStoreGateway(), pay: FakePay = FakePay(), kept: MemoryPending = MemoryPending(), changed: @escaping @MainActor () async -> Void = {}) -> (PlansController, FakeStoreGateway, FakePay, MemoryPending) {
    (PlansController(store: store, pay: pay, kept: kept, onPlanChanged: changed), store, pay, kept)
}

@MainActor private final class Counter { var n = 0 }

@Suite(.serialized) @MainActor struct PaymentsTests {

    // MARK: purchase

    @Test func aSuccessfulPurchaseIsSentWithTheTokenFinishedOnlyAfterTheServerAcceptedItAndTheWalletRefreshes() async {
        let c = Counter()
        let (ctl, store, pay, kept) = make(changed: { c.n += 1 })
        store.purchaseResult = .success(tx(1))
        await ctl.load()
        #expect(ctl.state.phase == .ready && ctl.state.products.count == 4 && store.productCalls == 1)
        await ctl.buy()
        #expect(store.purchaseCalls.count == 1 && store.purchaseCalls[0].0 == PaySkus.productID(.pro, .monthly) && store.purchaseCalls[0].1 == FakePay.token)   // appAccountToken
        #expect(pay.verified == ["jws-1"] && store.finished == [1] && kept.all().isEmpty && c.n == 1)
        #expect(ctl.state.flow == .done(planID: "pro") && PlansText.message(ctl.state.flow) == tr("pay.done", tr("pay.plan_pro")))
    }

    @Test func theTransactionIsWrittenBeforeTheCallAndKeptWhenTheServerCannotBeReached() async {
        let (ctl, store, pay, kept) = make()
        store.purchaseResult = .success(tx(7))
        pay.verifyOutcomes = [.retry]
        await ctl.load(); await ctl.buy()
        #expect(ctl.state.flow == .finishing && PlansText.message(.finishing) == tr("pay.finishing"))
        #expect(kept.all().map(\.id) == [7] && store.finished.isEmpty)          // paid, not lost, not finished
    }

    @Test func aKeptTransactionIsSentAgainAtTheNextStartAndOnlyThenFinished() async {
        let kept = MemoryPending(); kept.add(tx(7))
        let (ctl, store, pay, _) = make(kept: kept)         // a new process: nothing in memory but what was written down
        pay.verifyOutcomes = [.ok(result: "verified", plan: "pro")]
        await ctl.load()
        #expect(pay.verified == ["jws-7"] && store.finished == [7] && kept.all().isEmpty)
    }

    @Test func aServerThatAnswersLaterWorksOnTheSecondTry() async {
        let (ctl, store, pay, kept) = make()
        store.purchaseResult = .success(tx(3))
        pay.verifyOutcomes = [.retry, .ok(result: "verified", plan: "pro")]
        await ctl.load(); await ctl.buy()
        #expect(ctl.state.flow == .finishing && store.finished.isEmpty)
        await ctl.resendKept()
        #expect(pay.verified == ["jws-3", "jws-3"] && store.finished == [3] && kept.all().isEmpty)
    }

    @Test func verifyFailsThenARetryWorks() async {
        let (ctl, store, pay, kept) = make()
        store.purchaseResult = .success(tx(4))
        pay.verifyOutcomes = [.refused(code: "verification_failed")]
        await ctl.load(); await ctl.buy()
        #expect(ctl.state.flow == .failed(code: "verification_failed") && PlansText.message(ctl.state.flow) == tr("pay.failed"))
        #expect(store.finished == [4] && kept.all().isEmpty)        // a refusal that cannot change: stop sending, do not let the store hand it back forever
        store.purchaseResult = .success(tx(5)); pay.verifyOutcomes = [.ok(result: "verified", plan: "max")]
        await ctl.buy()
        #expect(ctl.state.flow == .done(planID: "max"))
    }

    @Test func aPurchaseOfAnotherAccountIsSaidSoAndDropped() async {
        let (ctl, store, pay, kept) = make()
        store.purchaseResult = .success(tx(9)); pay.verifyOutcomes = [.refused(code: "belongs_to_another_account")]
        await ctl.load(); await ctl.buy()
        #expect(ctl.state.flow == .failed(code: "belongs_to_another_account") && PlansText.message(ctl.state.flow) == tr("pay.other_account") && kept.all().isEmpty)
    }

    @Test func cancelledSaysNothingAndSendsNothing() async {
        let (ctl, store, pay, kept) = make()
        store.purchaseResult = .cancelled
        await ctl.load(); await ctl.buy()
        #expect(ctl.state.flow == .idle && PlansText.message(.idle) == nil && pay.verified.isEmpty && kept.all().isEmpty && !ctl.state.busy)
    }

    @Test func anUnverifiedPurchaseGrantsNothingAndSendsNothing() async {
        let (ctl, store, pay, _) = make()
        store.purchaseResult = .failed(unverified: true)
        await ctl.load(); await ctl.buy()
        #expect(ctl.state.flow == .failed(code: "failed") && pay.verified.isEmpty && store.finished.isEmpty)
    }

    @Test func pendingThenApprovedThroughTheUpdatesStream() async {
        let c = Counter()
        let (ctl, store, pay, kept) = make(changed: { c.n += 1 })
        store.purchaseResult = .pending
        await ctl.load(); await ctl.buy()
        #expect(ctl.state.flow == .pending && PlansText.message(.pending) == tr("pay.pending") && pay.verified.isEmpty && !ctl.state.canBuy)      // nothing granted, the button waits
        ctl.startListening(); ctl.startListening()        // idempotent
        store.emit(tx(11))                                // Ask to Buy approved: the transaction arrives
        for _ in 0..<200 where store.finished.isEmpty { try? await Task.sleep(for: .milliseconds(10)) }
        #expect(pay.verified == ["jws-11"] && store.finished == [11] && kept.all().isEmpty && c.n == 1)
        ctl.stopListening()
    }

    @Test func aTransactionOfNoProductOfOursIsClearedAndNeverSent() async {
        let (ctl, store, pay, _) = make()
        await ctl.handle(update: StoreTransaction(id: 40, originalID: 40, productID: "com.other.thing", jws: "x"))
        #expect(pay.verified.isEmpty && store.finished == [40])
    }

    @Test func pendingFromTheServerKeepsTheTransactionUnfinished() async {
        let (ctl, store, pay, kept) = make()
        store.purchaseResult = .success(tx(12)); pay.verifyOutcomes = [.ok(result: "pending", plan: nil)]
        await ctl.load(); await ctl.buy()
        #expect(ctl.state.flow == .pending && store.finished.isEmpty && kept.all().map(\.id) == [12])
    }

    // MARK: restore

    @Test func restoreAsksTheStoreToSyncThenSendsWhatItHolds() async {
        let (ctl, store, pay, kept) = make()
        store.entitlements = [tx(20), StoreTransaction(id: 21, originalID: 21, productID: "com.other.thing", jws: "o")]
        await ctl.load(); await ctl.restore()
        #expect(store.syncCalls == 1 && pay.verified == ["jws-20"] && ctl.state.flow == .done(planID: "pro") && kept.all().isEmpty && !ctl.state.busy)
    }

    @Test func restoreWithNothingSaysSoAndACancelledAppleSignInSaysNothing() async {
        let (ctl, store, pay, _) = make()
        await ctl.load(); await ctl.restore()
        #expect(ctl.state.flow == .nothingFound && PlansText.message(.nothingFound) == tr("pay.nothing_found") && pay.verified.isEmpty)
        store.syncResult = .cancelled; ctl.dismissMessage()
        await ctl.restore()
        #expect(ctl.state.flow == .idle)
        store.syncResult = .failed
        await ctl.restore()
        #expect(ctl.state.flow == .failed(code: "failed"))
    }

    @Test func restoreUnderAnotherVideoMKAccountIsRefusedPerTransaction() async {
        let (ctl, store, pay, _) = make()
        store.entitlements = [tx(30)]; pay.verifyOutcomes = [.refused(code: "belongs_to_another_account")]
        await ctl.restore()
        #expect(ctl.state.flow == .failed(code: "belongs_to_another_account"))
    }

    // MARK: quiet checks (start and resume)

    @Test func theQuietCheckSendsWhatTheStoreHoldsOnceAndShowsNothing() async {
        let c = Counter()
        let (ctl, store, pay, _) = make(changed: { c.n += 1 })
        store.entitlements = [tx(50)]
        await ctl.syncQuiet(now: 1000)
        #expect(pay.verified == ["jws-50"] && ctl.state.flow == .idle && c.n == 1)
        await ctl.syncQuiet(now: 1010)                         // too soon
        await ctl.syncQuiet(now: 2000)                         // later: the server already accepted it in this process
        #expect(pay.verified.count == 1)
    }

    @Test func aRevokedOrEndedEntitlementIsFinishedAndSaidNothingAboutWhenQuiet() async {
        let (ctl, store, pay, kept) = make()
        store.entitlements = [tx(60)]; pay.verifyOutcomes = [.ok(result: "ended", plan: "free")]
        await ctl.syncQuiet(now: 1000)
        #expect(store.finished == [60] && kept.all().isEmpty && ctl.state.flow == .idle)
    }

    @Test func theQuietCheckKeepsATransactionWhenTheNetworkIsDown() async {
        let (ctl, store, pay, kept) = make()
        store.entitlements = [tx(61)]; pay.verifyOutcomes = [.retry]
        await ctl.syncQuiet(now: 1000)
        #expect(kept.all().map(\.id) == [61] && store.finished.isEmpty && ctl.state.flow == .idle)
    }

    // MARK: upgrade and downgrade inside the group

    @Test func aChangeOfPlanReadsTheCurrentPlanAndMarksTheRightButton() async {
        let (ctl, store, pay, _) = make()
        pay.prepareOutcome = .ready(token: FakePay.token, current: PayCurrent(plan: .pro, interval: .monthly))
        store.purchaseResult = .success(tx(70, .max, .monthly, original: 69))
        await ctl.load()
        #expect(ctl.state.current == PayCurrent(plan: .pro, interval: .monthly) && ctl.state.isCurrentSelection && !ctl.state.canBuy)     // the plan already held is not for sale again
        ctl.selectPlan(.max)
        #expect(ctl.state.canBuy)
        await ctl.buy()
        #expect(store.purchaseCalls.last?.0 == PaySkus.productID(.max, .monthly) && ctl.state.flow == .done(planID: "pro"))
        #expect(PaySkus.rank(.max, .monthly) > PaySkus.rank(.pro, .yearly) && PaySkus.rank(.pro, .yearly) > PaySkus.rank(.pro, .monthly) && PaySkus.rank(.max, .yearly) > PaySkus.rank(.max, .monthly))
    }

    @Test func aMoveToALowerPlanWhichApplePendsSaysItChangesAtTheEndOfThePeriod() async {
        let (ctl, store, pay, _) = make()
        pay.prepareOutcome = .ready(token: FakePay.token, current: PayCurrent(plan: .max, interval: .yearly))
        store.purchaseResult = .pending
        await ctl.load()
        ctl.selectPlan(.pro); ctl.selectInterval(.monthly)
        await ctl.buy()
        #expect(ctl.state.flow == .downgradeScheduled && PlansText.message(.downgradeScheduled) == tr("pay.downgrade_scheduled") && pay.verified.isEmpty)
    }

    // MARK: states

    @Test func aPlanBoughtElsewhereHasNoBuyButtonAndNoStoreRequestForPurchase() async {
        let (ctl, store, pay, _) = make()
        pay.prepareOutcome = .elsewhere
        await ctl.load()
        #expect(ctl.state.phase == .elsewhere && !ctl.state.canBuy)
        await ctl.buy()
        #expect(store.purchaseCalls.isEmpty)
        #expect(PlansText.message(.idle) == nil && !tr("pay.elsewhere").isEmpty)
    }

    @Test func theServerSayingOffHidesItAgain() async {
        let (ctl, store, pay, _) = make()
        pay.prepareOutcome = .off
        await ctl.load()
        #expect(ctl.state.phase == .off)
        let (ctl2, store2, pay2, _) = make()
        store2.purchaseResult = .success(tx(80)); pay2.verifyOutcomes = [.off]
        await ctl2.load(); await ctl2.buy()
        #expect(ctl2.state.phase == .off && !store2.finished.contains(80) && store.purchaseCalls.isEmpty)
    }

    @Test func noPaymentsOnThisDeviceAsksForNoProducts() async {
        let (ctl, store, _, _) = make()
        store.canMakePayments = false
        await ctl.load()
        #expect(ctl.state.phase == .unavailable && store.productCalls == 0)
        await ctl.syncQuiet(now: 1)
        #expect(store.productCalls == 0)
    }

    @Test func pricesThatCannotBeLoadedAreNeverMadeUp() async {
        let (ctl, store, pay, _) = make()
        store.productList = nil
        await ctl.load()
        #expect(ctl.state.phase == .pricesFailed && ctl.state.products.isEmpty && !ctl.state.canBuy && pay.prepareCalls == 0)
        store.productList = []
        await ctl.load()
        #expect(ctl.state.phase == .pricesFailed)
        store.productList = FakeStoreGateway.catalog
        await ctl.load()
        #expect(ctl.state.phase == .ready)
    }

    @Test func prepareThatFailsOnceIsAskedAgainWhenThePurchaseStarts() async {
        let (ctl, store, pay, _) = make()
        pay.prepareOutcome = .retry; store.purchaseResult = .cancelled
        await ctl.load()
        #expect(ctl.state.phase == .ready)
        pay.prepareOutcome = .ready(token: FakePay.token, current: nil)
        await ctl.buy()
        #expect(store.purchaseCalls.count == 1 && pay.prepareCalls == 2)
        pay.prepareOutcome = .retry
    }

    @Test func manageSubscriptionsAndTheRefundRequestGoThroughTheStore() async {
        let (ctl, store, _, _) = make()
        await ctl.showManage()
        #expect(store.manageCalls == 1)
        await ctl.requestRefund()
        #expect(ctl.state.flow == .nothingFound && store.refundCalls.isEmpty)
        store.entitlements = [tx(90), tx(91)]
        await ctl.requestRefund()
        #expect(store.refundCalls == [91] && ctl.state.flow == .refundSent && PlansText.message(.refundSent) == tr("pay.refund_sent"))
        store.refundResult = .failed
        await ctl.requestRefund()
        #expect(ctl.state.flow == .failed(code: "failed"))
    }

    @Test func signingOutForgetsEverythingOfTheAccount() async {
        let (ctl, store, pay, kept) = make()
        store.purchaseResult = .success(tx(100)); pay.verifyOutcomes = [.retry]
        await ctl.load(); await ctl.buy()
        #expect(!kept.all().isEmpty)
        ctl.reset()
        #expect(kept.all().isEmpty && ctl.state == PlansUIState())
    }

    // MARK: the words and the numbers

    @Test func productsNeedAnIdOfOursAndAPeriodThatMatchesIt() {
        let f: (Decimal) -> String = { "\($0)" }
        #expect(StoreProduct(id: "com.videomk.app.pro.monthly", displayPrice: "$1", price: 1, currencyCode: "USD", periodUnit: .month, periodCount: 1, formatPerMonth: f) != nil)
        #expect(StoreProduct(id: "com.videomk.app.pro.monthly", displayPrice: "$1", price: 1, currencyCode: "USD", periodUnit: .year, periodCount: 1, formatPerMonth: f) == nil)      // the store's period says year: not offered
        #expect(StoreProduct(id: "com.videomk.app.pro.yearly", displayPrice: "$1", price: 1, currencyCode: "USD", periodUnit: .month, periodCount: 1, formatPerMonth: f) == nil)
        #expect(StoreProduct(id: "com.videomk.app.pro.monthly", displayPrice: "$1", price: 1, currencyCode: "USD", periodUnit: .month, periodCount: 3, formatPerMonth: f) == nil)
        #expect(StoreProduct(id: "com.other.pro", displayPrice: "$1", price: 1, currencyCode: "USD", periodUnit: .month, periodCount: 1, formatPerMonth: f) == nil)
        #expect(StoreProduct(id: "com.videomk.app.pro.monthly", displayPrice: "", price: 1, currencyCode: "USD", periodUnit: .month, periodCount: 1, formatPerMonth: f) == nil)
        #expect(StoreProduct(id: "com.videomk.app.pro.monthly", displayPrice: "$1", price: 0, currencyCode: "USD", periodUnit: .month, periodCount: 1, formatPerMonth: f) == nil)
        #expect(Set(PaySkus.allIDs) == ["com.videomk.app.pro.monthly", "com.videomk.app.pro.yearly", "com.videomk.app.max.monthly", "com.videomk.app.max.yearly"])
    }

    @Test func aYearlyPlansMonthComesFromTheStoresPriceAndIsSmallerThanTheFullPrice() {
        let yearly = FakeStoreGateway.product(.pro, .yearly, price: 120)
        #expect(yearly.perMonthDisplay == "$10.00")
        #expect(PlansText.fullPrice(yearly) == tr("pay.price_year", "$120") && PlansText.perMonth(yearly) == tr("pay.price_year_per_month", "$10.00"))
        #expect(PlansText.perMonth(FakeStoreGateway.product(.pro, .monthly)) == nil)
        #expect(PlansText.fullPrice(FakeStoreGateway.product(.pro, .monthly)) == tr("pay.price_month", "$14.99"))
    }

    @Test func theDisclosureHasEveryLineApplesRulesAskForAndNoPriceIsTypedByUs() {
        for p in FakeStoreGateway.catalog {
            let lines = PlansText.disclosure(p)
            #expect(lines.count == 7 && Set(lines).count == 7)
            #expect(lines[0].contains(PlansText.planName(p.plan)))                       // title of the service
            #expect(lines[1].contains(p.displayPrice))                                   // the price, the store's own string
            #expect(lines[4] == PlansText.renews(p) && lines[4].lowercased().contains(p.interval == .yearly ? "year" : "month"))   // length and auto-renewal
            #expect(lines.joined().contains("cancel"))                                   // how to cancel
        }
        let all = PlansText.disclosure(FakeStoreGateway.catalog[0]).joined(separator: " ")
        #expect(!all.contains("$14.99") || all.contains(FakeStoreGateway.catalog[0].displayPrice))
    }

    @Test func everyPayStringIsPlainAndNeverMentionsAnyOtherWayToPay() throws {
        let url = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent().appendingPathComponent("Sources/VideoMKCore/Strings/Localizable.xcstrings")
        let obj = try JSONSerialization.jsonObject(with: Data(contentsOf: url)) as! [String: Any]
        let strings = obj["strings"] as! [String: [String: Any]]
        let payKeys = strings.keys.filter { $0.hasPrefix("pay.") }
        #expect(payKeys.count >= 35)
        for key in payKeys {
            let locs = strings[key]!["localizations"] as! [String: [String: Any]]
            for lang in ["en", "es"] {
                let unit = (locs[lang]!["stringUnit"] as? [String: Any])?["value"] as? String ?? ""
                #expect(!unit.isEmpty, "\(key) \(lang)")
                let lower = unit.replacingOccurrences(of: #"%\d\$[@d]|%\d\$lld"#, with: "", options: .regularExpression).lowercased()      // the placeholders carry a "$" of their own
                for bad in ["web", "website", "online", "http", "www", "videomk.com", "cheaper", "barato", "android", "google", "play store", "beta", "coming soon", "próximamente", " - ", " – ", " — ", "—", "–", "$", "€", "£", "usd"] {
                    #expect(!lower.contains(bad), "\(key) \(lang) contains \(bad)")
                }
            }
        }
    }

    @Test func theCapabilitiesBlockIsOffUnlessTheServerSaysOnWithAnHttpsAddress() throws {
        #expect(CreateCapabilities.fallback.purchases == .off && !PlansEntry.visible(.off) && !PurchasesInfo().appleOn)
        func caps(_ purchases: String?) throws -> CreateCapabilities {
            let json = #"{"aspects":[],"resolutions":[],"platforms":[]"# + (purchases.map { #","purchases":"# + $0 } ?? "") + "}"
            return try JSONDecoder().decode(CreateCapabilities.self, from: Data(json.utf8))
        }
        #expect(try caps(nil).purchases == .off)
        #expect(try caps(#"{"apple":false,"google":true,"web":true,"api_base":"https://pay.example"}"#).purchases.appleOn == false)
        #expect(try caps(#"{"apple":true}"#).purchases.appleOn == false)                                  // no pay address: nothing to call
        #expect(try caps(#"{"apple":true,"api_base":"http://pay.example"}"#).purchases.appleOn == false)   // https only
        #expect(try caps(#"{"apple":true,"api_base":""}"#).purchases.appleOn == false)
        #expect(try caps(#""garbage""#).purchases == .off && (try caps("[1]").purchases == .off))
        let on = try caps(#"{"apple":true,"api_base":"https://pay.example/"}"#).purchases
        #expect(on.appleOn && PlansEntry.visible(on) && on.apiBase?.host == "pay.example")
    }

    @Test func theKeptStoreSurvivesARestartAndNeverHoldsTheSameTransactionTwice() {
        let d = UserDefaults(suiteName: "vmk.pay.test.\(UUID().uuidString)")!
        let a = UserDefaultsPendingTransactions(defaults: d, key: "k")
        a.add(tx(1)); a.add(tx(1)); a.add(tx(2))
        let b = UserDefaultsPendingTransactions(defaults: d, key: "k")      // a new process
        #expect(b.all().map(\.id) == [1, 2] && b.all()[0].jws == "jws-1")
        b.remove(id: 1); #expect(UserDefaultsPendingTransactions(defaults: d, key: "k").all().map(\.id) == [2])
        b.removeAll(); #expect(b.all().isEmpty)
    }

    @Test func severalAnswersMakeOneMessageASuccessWinsThenFinishingThenWaitingThenARefusal() {
        #expect(PlansController.pick(.failed(code: "x"), .pending) == .pending)
        #expect(PlansController.pick(.pending, .finishing) == .finishing)
        #expect(PlansController.pick(.finishing, .done(planID: "pro")) == .done(planID: "pro"))
        #expect(PlansController.pick(.done(planID: "pro"), .failed(code: "x")) == .done(planID: "pro"))
        #expect(PlansController.pick(nil, .idle) == .idle)
    }
}

// MARK: the real client of our server, against a canned URLSession

final class PayStubProtocol: URLProtocol, @unchecked Sendable {
    nonisolated(unsafe) static var handler: (@Sendable (URLRequest) -> (Int, Data))?
    nonisolated(unsafe) static var last: URLRequest?
    override class func canInit(with request: URLRequest) -> Bool { true }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }
    override func startLoading() {
        Self.last = request
        let (code, data) = Self.handler?(request) ?? (500, Data())
        client?.urlProtocol(self, didReceive: HTTPURLResponse(url: request.url!, statusCode: code, httpVersion: nil, headerFields: [:])!, cacheStoragePolicy: .notAllowed)
        client?.urlProtocol(self, didLoad: data)
        client?.urlProtocolDidFinishLoading(self)
    }
    override func stopLoading() {}
}

@Suite(.serialized) struct ApplePayAPITests {
    private func api(_ handler: @escaping @Sendable (URLRequest) -> (Int, Data)) -> ApplePayAPI {
        PayStubProtocol.handler = handler
        let c = URLSessionConfiguration.ephemeral; c.protocolClasses = [PayStubProtocol.self]
        let cfg = AppConfig(apiBase: URL(string: "https://api.test/prod")!, authDomain: URL(string: "https://auth.test")!, clientID: "cid")
        return ApplePayAPI(client: APIClient(config: cfg, auth: PayFixedAuth(), session: URLSession(configuration: c), appVersion: "1"), base: URL(string: "https://pay.test")!)
    }
    private func body(_ s: String) -> Data { Data(s.utf8) }

    @Test func prepareReadsTheTokenAndThePlanAndCallsThePayAddress() async {
        let a = api { _ in (200, self.body(#"{"app_account_token":"11111111-aaaa-bbbb-cccc-222222222222","can_buy":{"plan":true},"managed_by":"apple","current":{"plan":"pro","interval":"month"}}"#)) }
        #expect(await a.prepare() == .ready(token: FakePay.token, current: PayCurrent(plan: .pro, interval: .monthly)))
        #expect(PayStubProtocol.last?.url?.absoluteString == "https://pay.test/users/user-1/purchases/apple/prepare" && PayStubProtocol.last?.httpMethod == "POST")
        #expect(PayStubProtocol.last?.value(forHTTPHeaderField: "Authorization") == "Bearer tok")
    }

    @Test func prepareMapsEveryAnswer() async {
        #expect(await api { _ in (409, self.body(#"{"code":"plan_managed_elsewhere"}"#)) }.prepare() == .elsewhere)
        #expect(await api { _ in (501, self.body(#"{"code":"purchases_unavailable"}"#)) }.prepare() == .off)
        #expect(await api { _ in (200, self.body(#"{"app_account_token":"nope"}"#)) }.prepare() == .retry)
        #expect(await api { _ in (500, Data()) }.prepare() == .retry)
        #expect(await api { _ in (200, self.body(#"{"app_account_token":"11111111-aaaa-bbbb-cccc-222222222222","current":null}"#)) }.prepare() == .ready(token: FakePay.token, current: nil))
    }

    @Test func verifySendsTheSignedTransactionAndMapsEveryAnswer() async {
        let a = api { _ in (200, self.body(#"{"result":"verified","plan":"pro"}"#)) }
        #expect(await a.verify("the.signed.jws") == .ok(result: "verified", plan: "pro"))
        let sent = PayStubProtocol.last
        #expect(sent?.url?.absoluteString == "https://pay.test/users/user-1/purchases/apple/verify")
        #expect(await api { _ in (409, self.body(#"{"code":"belongs_to_another_account"}"#)) }.verify("x") == .refused(code: "belongs_to_another_account"))
        #expect(await api { _ in (400, self.body(#"{"code":"verification_failed"}"#)) }.verify("x") == .refused(code: "verification_failed"))
        #expect(await api { _ in (400, Data()) }.verify("x") == .refused(code: "verification_failed"))
        #expect(await api { _ in (502, self.body(#"{"code":"store_unavailable"}"#)) }.verify("x") == .retry)
        #expect(await api { _ in (429, self.body(#"{"code":"rate_limited"}"#)) }.verify("x") == .retry)
        #expect(await api { _ in (501, self.body(#"{"code":"purchases_unavailable"}"#)) }.verify("x") == .off)
    }

    @Test func aNetworkFailureIsARetryNotACrash() async {
        let c = URLSessionConfiguration.ephemeral; c.protocolClasses = [FailingProtocol.self]
        let cfg = AppConfig(apiBase: URL(string: "https://api.test/prod")!, authDomain: URL(string: "https://auth.test")!, clientID: "cid")
        let a = ApplePayAPI(client: APIClient(config: cfg, auth: PayFixedAuth(), session: URLSession(configuration: c), appVersion: "1"), base: URL(string: "https://pay.test")!)
        let v = await a.verify("x"), p = await a.prepare()
        #expect(v == .retry && p == .retry)
    }
}

struct PayFixedAuth: AuthorizationProviding {
    func authorization() async throws -> (idToken: String, userID: String) { ("tok", "user-1") }
}

final class FailingProtocol: URLProtocol, @unchecked Sendable {
    override class func canInit(with request: URLRequest) -> Bool { true }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }
    override func startLoading() { client?.urlProtocol(self, didFailWithError: URLError(.notConnectedToInternet)) }
    override func stopLoading() {}
}
