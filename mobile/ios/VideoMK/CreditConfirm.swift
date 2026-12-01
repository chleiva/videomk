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
            Text(c.phase == .paused ? tr("create.confirm.paused") : tr("create.confirm.starts_in", c.secondsLeft)).font(.role(.subhead)).monospacedDigit().foregroundStyle(Theme.textSecondary)
                .accessibilityHidden(true).accessibilityIdentifier("confirmSub")
            if !reduceMotion {
                GeometryReader { geo in
                    ZStack(alignment: .leading) {
                        Capsule().fill(Theme.surface3)
                        Capsule().fill(Theme.gradient).frame(width: geo.size.width * c.drained).animation(.linear(duration: 0.12), value: c.drained)
                    }
                }
                .frame(height: 4).accessibilityHidden(true).accessibilityIdentifier("confirmBar")
            }
            actions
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

    /// The announcement: the credits once, plus how long it waits. The ticking line stays hidden from VoiceOver (no chatter).
    private func announce() {
        guard !announced else { return }
        announced = true
        UIAccessibility.post(notification: .announcement, argument: tr("create.confirm.announce", tr("credits.count", credits.credits), Int(ConfirmCountdown.seconds(assistive: session.assistive))))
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
