import SwiftUI
import VideoMKCore

/// R340 (docs/CREDIT_CONFIRM_R340.md): the calm card that replaces the "Checking your request" capsule once the review is done. "This video will use N credits", a bar that drains for 5 s, and the
/// video starts by itself. Cancel, Pause and Start now are the three ways out (never a timing trap). Not a sheet: nothing needs an answer. The countdown itself lives in `CreateModel.confirm`
/// (pure `ConfirmCountdown`); this view only draws it and feeds it the clock.
struct CreditConfirmCard: View {
    @Bindable var create: CreateModel
    let session: CreateModel.ConfirmSession
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.dynamicTypeSize) private var typeSize
    @Environment(\.scenePhase) private var scenePhase
    @State private var announced = false
    @State private var pausedByPerson = false
    @AccessibilityFocusState private var voiceOverOnCard: Bool

    private var c: ConfirmCountdown { session.countdown }
    private var credits: ReviewCredits { session.credits }
    private var stacked: Bool { typeSize >= .accessibility1 }

    var body: some View {
        VStack(alignment: .leading, spacing: Theme.Space.s) {
            Text(tr("create.confirm.title", credits.credits)).font(.role(.title, weight: .semibold)).monospacedDigit().foregroundStyle(Theme.text)
                .fixedSize(horizontal: false, vertical: true).accessibilityIdentifier("confirmTitle")
                .id(session.generation).transition(reduceMotion ? .opacity : .scale(scale: 0.94).combined(with: .opacity))
            if let extra = credits.extra {
                Text(extraLine(extra)).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true).accessibilityIdentifier("confirmExtra")
            }
            Text(session.waiting ? tr("create.confirm_choose") : c.phase == .paused ? tr("create.confirm.paused") : tr("create.confirm.starts_in", c.secondsLeft)).font(.role(.subhead)).monospacedDigit().foregroundStyle(Theme.textSecondary)
                .fixedSize(horizontal: false, vertical: true).accessibilityHidden(!session.waiting).accessibilityIdentifier("confirmSub")
            if !reduceMotion, !session.waiting {
                GeometryReader { geo in
                    ZStack(alignment: .leading) {
                        Capsule().fill(Theme.surface3)
                        Capsule().fill(Theme.gradient).frame(width: geo.size.width * c.drained).animation(.linear(duration: 0.12), value: c.drained)
                    }
                }
                .frame(height: 4).accessibilityHidden(true).accessibilityIdentifier("confirmBar")
            }
            if !session.lines.isEmpty {      // slice 5: "We understood", inside the card between the bar and the buttons (no lines: the card is exactly the card of before)
                UnderstoodBlock(lines: session.lines, stacked: stacked, onUse: { line in Haptics.play(.selection); create.useOffer(line) })
                    .padding(.top, Theme.Space.xs).accessibilityFocused($voiceOverOnCard)
            }
            if session.waiting { answers } else { actions }
        }
        .padding(Theme.Space.l).frame(maxWidth: .infinity, alignment: .leading)
        .background(Theme.surfaceRaised, in: RoundedRectangle(cornerRadius: Theme.Radii.card, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: Theme.Radii.card, style: .continuous).stroke(Theme.outline, lineWidth: 1))
        .accessibilityElement(children: .contain).accessibilityIdentifier("creditConfirm")
        .onAppear { announce() }
        .onChange(of: session.generation) { _, _ in announced = false; pausedByPerson = false; announce() }
        .onChange(of: scenePhase) { _, phase in if phase != .active { create.leftAppDuringConfirm() } }      // left the app: the video starts at once, never lost
        .onChange(of: voiceOverOnCard) { _, on in if session.assistive, !pausedByPerson { create.pauseConfirm(on) } }      // VoiceOver on a control: the countdown waits
        .task(id: session.generation) { await run() }
    }

    private func extraLine(_ e: ExtraScenes) -> String {
        let base = tr("create.confirm.extra", e.baseCredits, e.credits)
        return e.refundIfNone ? base + " " + tr("create.confirm.extra_refund") : base
    }

    @ViewBuilder private var actions: some View {
        let cancel = Button { Haptics.play(.selection); create.cancelConfirm() } label: {
            Text(tr("create.confirm.cancel")).font(.role(.headline, weight: .medium)).foregroundStyle(Theme.text).padding(.horizontal, Theme.Space.l).frame(maxWidth: stacked ? .infinity : nil, minHeight: Theme.minTouch)
                .overlay(Capsule().stroke(Theme.outline, lineWidth: 1))
        }.buttonStyle(.plain).accessibilityIdentifier("confirmCancel").accessibilityFocused($voiceOverOnCard)
        let pause = Button { pausedByPerson.toggle(); create.pauseConfirm(pausedByPerson) } label: {
            Text(c.phase == .paused ? tr("create.confirm.resume") : tr("create.confirm.pause"))
        }.buttonStyle(TextButtonStyle(tint: Theme.textSecondary)).accessibilityIdentifier("confirmPause").accessibilityAddTraits(.isToggle)
        let start = Button { Haptics.play(.send); create.startConfirmNow() } label: {
            Text(tr("create.confirm.start_now")).frame(maxWidth: stacked ? .infinity : nil)
        }.buttonStyle(PrimaryButtonStyle(fullWidth: stacked, compact: true, height: Theme.minTouch)).accessibilityIdentifier("confirmStartNow")
        if stacked { VStack(spacing: Theme.Space.s) { start; cancel; pause } }
        else { HStack(spacing: Theme.Space.s) { cancel; pause; Spacer(minLength: Theme.Space.xs); start } }
    }

    /// Slice 7: the card waits for the answer to "Use your text as written?". Phone: one column, full width, the filled answer (As written) first, then the other as an outlined button,
    /// then Cancel as a quiet text button. No countdown, no Pause, no Start now while the question waits.
    @ViewBuilder private var answers: some View {
        let list = Understood.cardAnswers(session.lines)      // the filled answer is LAST in the card order
        VStack(spacing: Theme.Space.s) {
            ForEach(Array(list.reversed().enumerated()), id: \.element.id) { i, a in
                if i == 0 {
                    Button { Haptics.play(.selection); create.answerScript(a.id) } label: { Text(a.label).frame(maxWidth: .infinity) }
                        .buttonStyle(PrimaryButtonStyle(fullWidth: true, compact: true, height: Theme.minTouch)).accessibilityIdentifier("answer_\(a.id.rawValue)")
                } else {
                    Button { Haptics.play(.selection); create.answerScript(a.id) } label: {
                        Text(a.label).font(.role(.headline, weight: .medium)).foregroundStyle(Theme.text).multilineTextAlignment(.center).padding(.horizontal, Theme.Space.l)
                            .frame(maxWidth: .infinity, minHeight: Theme.minTouch).overlay(Capsule().stroke(Theme.outline, lineWidth: 1)).contentShape(Capsule())
                    }.buttonStyle(.plain).accessibilityIdentifier("answer_\(a.id.rawValue)")
                }
            }
            Button { Haptics.play(.selection); create.cancelConfirm() } label: { Text(tr("create.confirm.cancel")) }
                .buttonStyle(TextButtonStyle(tint: Theme.textSecondary)).accessibilityIdentifier("confirmCancel")
        }
        .padding(.top, Theme.Space.xs)
        .accessibilityElement(children: .contain).accessibilityLabel(session.lines.first { !$0.answers.isEmpty }?.line ?? "")
    }

    /// The announcement: the credits once, plus how long it waits (or that it waits for an answer), plus the understood lines in ONE polite announcement. The ticking line stays hidden from VoiceOver (no chatter).
    private func announce() {
        guard !announced else { return }
        announced = true
        var parts = [session.waiting ? tr("create.confirm.title", credits.credits) + ". " + tr("create.confirm_choose")
                                     : tr("create.confirm.announce", tr("credits.count", credits.credits), Int(c.totalMs / 1000))]
        if !session.lines.isEmpty { parts.append(tr("create.understood_a11y", session.lines.map(\.line).joined(separator: ". "))) }
        UIAccessibility.post(notification: .announcement, argument: parts.joined(separator: " "))
    }

    /// The clock: real elapsed time (a throttled timer cannot make it late), every 100 ms; once a second under Reduce Motion (only the number changes).
    private func run() async {
        let clock = ContinuousClock()
        var last = clock.now
        let step: Duration = reduceMotion ? .seconds(1) : .milliseconds(100)
        while !Task.isCancelled {
            try? await Task.sleep(for: step)
            if Task.isCancelled { return }
            let now = clock.now
            let ms = Int((now - last).components.seconds * 1000 + (now - last).components.attoseconds / 1_000_000_000_000_000)
            last = now
            create.tickConfirm(ms)
            if create.confirm == nil { return }
        }
    }
}

/// R340: "You need 9 credits and have 4" (a warning tint, not an error): nothing was started and nothing was used. Get credits opens the top-up path; Edit request gives the form back.
struct CreditShortCard: View {
    let session: CreateModel.ShortSession
    let onGetCredits: () -> Void
    let onEdit: () -> Void
    @Environment(\.dynamicTypeSize) private var typeSize

    var body: some View {
        VStack(alignment: .leading, spacing: Theme.Space.s) {
            Text(tr("create.confirm.short_title", tr("credits.count", session.needed), session.balance)).font(.role(.title, weight: .semibold)).monospacedDigit().foregroundStyle(Theme.text)
                .fixedSize(horizontal: false, vertical: true).accessibilityIdentifier("shortTitle")
            Text(tr("create.confirm.short_body")).font(.role(.subhead)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true)
            let edit = Button(action: onEdit) {
                Text(tr("create.confirm.short_edit")).font(.role(.headline, weight: .medium)).foregroundStyle(Theme.text).padding(.horizontal, Theme.Space.l).frame(maxWidth: .infinity, minHeight: Theme.minTouch)
                    .overlay(Capsule().stroke(Theme.outline, lineWidth: 1))
            }.buttonStyle(.plain).accessibilityIdentifier("shortEdit")
            let get = Button(action: onGetCredits) { Text(tr("cx.get_credits")).frame(maxWidth: .infinity) }
                .buttonStyle(PrimaryButtonStyle(fullWidth: true, compact: true, height: Theme.minTouch)).accessibilityIdentifier("shortGetCredits")
            if typeSize >= .accessibility1 { VStack(spacing: Theme.Space.s) { get; edit } } else { HStack(spacing: Theme.Space.s) { edit; get } }
        }
        .padding(Theme.Space.l).frame(maxWidth: .infinity, alignment: .leading)
        .background(Theme.warningContainer, in: RoundedRectangle(cornerRadius: Theme.Radii.card, style: .continuous))
        .accessibilityElement(children: .contain).accessibilityIdentifier("creditShort")
        .onAppear { Haptics.play(.warning); UIAccessibility.post(notification: .announcement, argument: tr("create.confirm.short_title", tr("credits.count", session.needed), session.balance)) }
    }
}

/// Slice 5 (docs/UNDERSTOOD_LINES.md): the "We understood" lines inside the credit card. At most four, each a 16 pt symbol and a few words; an offer ends with its one text button ("Use").
/// One accessibility group labelled by the caption; the lines are worded by the server and never rebuilt here.
struct UnderstoodBlock: View {
    let lines: [UnderstoodLine]
    var stacked = false
    let onUse: (UnderstoodLine) -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: Theme.Space.xs) {
            if Understood.showsCaption(lines) {
                Text(tr("create.understood_title")).font(.role(.footnote, weight: .semibold)).foregroundStyle(Theme.textSecondary).accessibilityAddTraits(.isHeader).accessibilityIdentifier("understoodTitle")
            }
            ForEach(lines) { line in row(line) }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .accessibilityElement(children: .contain).accessibilityLabel(Understood.showsCaption(lines) ? tr("create.understood_title") : "").accessibilityIdentifier("understoodLines")
    }

    @ViewBuilder private func row(_ line: UnderstoodLine) -> some View {
        let text = HStack(alignment: .firstTextBaseline, spacing: Theme.Space.s) {
            Image(systemName: Self.symbol(line.kind)).font(.role(.subhead, weight: .semibold)).foregroundStyle(Self.tint(line.kind)).frame(width: 18).accessibilityHidden(true)
            Text(line.line).font(.role(.subhead, weight: line.kind == .ask ? .semibold : .regular)).foregroundStyle(Self.primaryText(line.kind) ? Theme.text : Theme.textSecondary)
                .fixedSize(horizontal: false, vertical: true)
        }
        if line.kind == .offer, let action = line.action {
            let use = Button { onUse(line) } label: { Text(action).font(.role(.subhead, weight: .semibold)).foregroundStyle(Theme.primary).padding(.horizontal, Theme.Space.s).frame(minWidth: Theme.minTouch, minHeight: Theme.minTouch).contentShape(Rectangle()) }
                .buttonStyle(.plain).accessibilityLabel("\(action), \(line.line)").accessibilityIdentifier("understoodUse")
            if stacked { VStack(alignment: .leading, spacing: 0) { text; use.padding(.leading, 18 + Theme.Space.s - Theme.Space.s) } }
            else { HStack(alignment: .center, spacing: Theme.Space.s) { text; Spacer(minLength: Theme.Space.xs); use } }
        } else {
            text.frame(minHeight: 24).accessibilityElement(children: .combine).accessibilityIdentifier("understood_\(line.code)")
        }
    }

    static func symbol(_ k: UnderstoodLine.Kind) -> String {
        switch k { case .applied, .noted: "checkmark"; case .setting: "slider.horizontal.3"; case .notAvailable: "info.circle"; case .offer, .ask: "sparkles" }
    }
    static func tint(_ k: UnderstoodLine.Kind) -> Color {
        switch k { case .applied, .noted: Theme.success; case .offer, .ask: Theme.primary; default: Theme.textSecondary }
    }
    static func primaryText(_ k: UnderstoodLine.Kind) -> Bool { k == .applied || k == .noted || k == .offer || k == .ask }
}
