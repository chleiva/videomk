import SwiftUI
import VideoMKCore

/// Settings: the account, the language, what photos tell the video, help and legal, and deleting the account. One row style on opaque cards,
/// the app's own header, no system list. Sign out asks nothing (signing in again undoes it); only deleting the account confirms.
struct SettingsView: View {
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    @Environment(\.openURL) private var openURL
    @State private var showDelete = false
    @State private var showFeedback = false
    @State private var showConsent = false
    @State private var aboutTaps = 0                 // R363: seven taps on the version row flip the redesigned Create (the hidden developer setting)
    @State private var v2On = CreateV2App.isOn
    @State private var devNotice: String?            // the visible confirmation of the hidden switch (a short banner, also spoken)
    @State private var devNoticeTask: Task<Void, Never>?
    @AppStorage(BetterDictationPreference.key) private var betterOn = true
    @AppStorage(MobilePolicy.defaultsKey) private var mobilePolicy = MobilePolicy.waitForWifi.rawValue

    @State private var showBrand = false

    var body: some View {
        NavigationStack { page.toolbar(.hidden, for: .navigationBar).navigationDestination(isPresented: $showBrand) { BrandSettingsView(brand: model.brand) } }
            .presentationBackground(Theme.background).presentationDragIndicator(.visible)
    }

    private var page: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: Theme.Space.xl) {
                SheetHeader(title: tr("settings.title"), closeLabel: tr("common.done"), closeID: "settingsDone") { dismiss() }

                SettingsCard {
                    if case .signedIn(let email) = model.phase, let email {
                        // the whole address, on two lines if it needs them (never cut in the middle)
                        SettingsRow(symbol: "person.crop.circle") { Text(verbatim: Self.breakable(email)).font(.role(.body)).foregroundStyle(Theme.text).lineLimit(3).fixedSize(horizontal: false, vertical: true) }
                            .accessibilityLabel(email)
                            .accessibilityIdentifier("accountEmail")
                        SettingsDivider()
                    }
                    Button { dismiss(); Task { await model.signOut() } } label: { SettingsRow(symbol: "rectangle.portrait.and.arrow.right") { Text(tr("settings.sign_out")).font(.role(.body)).foregroundStyle(Theme.text) } }
                        .buttonStyle(.plain).accessibilityIdentifier("signOutButton")
                }

                SettingsCard {
                    Menu {
                        Picker(tr("settings.language"), selection: Binding(get: { Localization.shared.choice }, set: { model.setLanguage($0) })) {
                            Text(tr("settings.language_system")).tag(LanguageChoice.system)
                            Text(AppLanguage.en.nativeName).tag(LanguageChoice.en)
                            Text(AppLanguage.es.nativeName).tag(LanguageChoice.es)
                            Text(AppLanguage.ko.nativeName).tag(LanguageChoice.ko)
                            Text(AppLanguage.ja.nativeName).tag(LanguageChoice.ja)
                        }
                    } label: {
                        SettingsRow(symbol: "globe", value: languageValue, trailing: "chevron.up.chevron.down") { Text(tr("settings.language")).font(.role(.body)).foregroundStyle(Theme.text) }
                    }
                    .accessibilityIdentifier("languagePicker")
                }

                VStack(alignment: .leading, spacing: Theme.Space.s) {
                    SectionLabel(tr("settings.photos"))
                    SettingsCard {
                        // R351: ONE switch for the time and place of photos and videos, OFF until the person says yes; the server keeps the record (wording version, date, platform). The switch is the withdraw path.
                        Toggle(isOn: Binding(get: { model.consents.photoMeta }, set: { on in Task { _ = await model.consents.setPhotoMeta(on) } })) { Text(tr("settings.photo_meta")).font(.role(.body)).foregroundStyle(Theme.text) }
                            .tint(Theme.primary).padding(.horizontal, Theme.Space.l).frame(minHeight: 52).disabled(model.consents.phase == .working)
                            .accessibilityHint(model.consents.photoMetaLine).accessibilityIdentifier("usePhotoMeta")
                        Text(model.consents.photoMetaLine).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).padding(.horizontal, Theme.Space.l).padding(.bottom, Theme.Space.s)
                            .frame(maxWidth: .infinity, alignment: .leading).fixedSize(horizontal: false, vertical: true).accessibilityHidden(true)
                        SettingsDivider()
                        // R351: news and offers by email: an unticked, separate choice with proof on the server (when, wording version, channel, IP); off until chosen; the switch is the unsubscribe path
                        Toggle(isOn: Binding(get: { model.consents.marketing }, set: { on in Task { _ = await model.consents.setMarketing(on) } })) { Text(tr("settings.marketing")).font(.role(.body)).foregroundStyle(Theme.text) }
                            .tint(Theme.primary).padding(.horizontal, Theme.Space.l).frame(minHeight: 52).disabled(model.consents.phase == .working)
                            .accessibilityHint(model.consents.marketingLine).accessibilityIdentifier("marketingEmail")
                        Text(model.consents.marketingLine).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).padding(.horizontal, Theme.Space.l).padding(.bottom, Theme.Space.s)
                            .frame(maxWidth: .infinity, alignment: .leading).fixedSize(horizontal: false, vertical: true).accessibilityHidden(true)
                        if let media = model.media {
                            SettingsDivider()
                            Menu {
                                Picker(tr("settings.organize"), selection: Binding(get: { media.organizePref }, set: { media.setOrganizePref($0) })) {
                                    ForEach(OrganizePref.allCases, id: \.self) { Text($0.title).tag($0) }
                                }
                            } label: {
                                SettingsRow(value: media.organizePref.title, trailing: "chevron.up.chevron.down") { Text(tr("settings.organize")).font(.role(.body)).foregroundStyle(Theme.text) }
                            }
                            .accessibilityIdentifier("organizePref")
                        }
                    }
                    // one sentence, always in view (a popover in a list header was cut off)
                    Text(tr("settings.photos_info")).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true).padding(.horizontal, Theme.Space.xs).accessibilityIdentifier("photosInfo")
                }

                // R474: Settings > Brand, only where the server has the brand kit (`capabilities.brand`)
                if model.createModel.caps.brand != nil {
                    SettingsCard { Button { showBrand = true } label: { BrandSettingsRow(brand: model.brand) }.buttonStyle(.plain) }
                }

                // R363: Better dictation is an app preference, not a video option: it moved here from the Options sheet (with the redesigned Create)
                betterDictationSetting

                // R252: "Uploads on mobile data": big files wait for Wi-Fi (default) or always go (the one network rule of the uploads)
                VStack(alignment: .leading, spacing: Theme.Space.s) {
                    SettingsCard {
                        Menu {
                            Picker(tr("cx.settings.mobile"), selection: Binding(get: { mobilePolicy }, set: { mobilePolicy = $0; UploadCenter.shared.policyChanged() })) {
                                Text(tr("cx.settings.wait")).tag(MobilePolicy.waitForWifi.rawValue)
                                Text(tr("cx.settings.always")).tag(MobilePolicy.always.rawValue)
                            }
                        } label: {
                            SettingsRow(symbol: "antenna.radiowaves.left.and.right", value: tr(mobilePolicy == MobilePolicy.always.rawValue ? "cx.settings.always" : "cx.settings.wait"), trailing: "chevron.up.chevron.down") { Text(tr("cx.settings.mobile")).font(.role(.body)).foregroundStyle(Theme.text) }
                        }
                        .accessibilityIdentifier("mobileUploadsPolicy")
                    }
                    Text(tr("cx.settings.mobile_foot")).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true).padding(.horizontal, Theme.Space.xs)
                }

                // R269: the AI data consent: the status, the same text as the first-use sheet, and "Withdraw permission" (docs/AI_CONSENT_AND_REPORT_2026-11-30.md)
                SettingsCard {
                    Button { showConsent = true } label: {
                        SettingsRow(symbol: "sparkles", value: model.aiConsent.isKnown ? tr(model.aiConsent.isGranted ? "consent.settings.on" : "consent.settings.off") : nil, trailing: "chevron.right") { Text(tr("consent.settings.title")).font(.role(.body)).foregroundStyle(Theme.text) }
                    }
                    .buttonStyle(.plain).accessibilityIdentifier("aiConsentRow")
                }

                SettingsCard {
                    Button { showFeedback = true } label: { SettingsRow(symbol: "bubble.left", trailing: "chevron.right") { Text(tr("feedback.title")).font(.role(.body)).foregroundStyle(Theme.text) } }
                        .buttonStyle(.plain).accessibilityIdentifier("sendFeedbackRow")
                    SettingsDivider()
                    link(tr("settings.support"), "lifepreserver", "mailto:hello@videomk.com", id: "supportLink")
                    SettingsDivider()
                    link(tr("legal.terms"), "doc.text", tr("legal.terms_url"), id: "termsLink")
                    SettingsDivider()
                    link(tr("legal.privacy"), "hand.raised", tr("legal.privacy_url"), id: "privacyLink")
                    SettingsDivider()
                    SettingsRow(symbol: "info.circle", value: Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? "") { Text(tr("settings.about")).font(.role(.body)).foregroundStyle(Theme.text) }
                        .accessibilityElement(children: .combine)
                        .onTapGesture { tapVersion() }
                }

                SettingsCard {
                    Button { showDelete = true } label: { SettingsRow(symbol: "trash", tint: Theme.danger) { Text(tr("settings.delete_account")).font(.role(.body)).foregroundStyle(Theme.danger) } }
                        .buttonStyle(.plain).accessibilityIdentifier("deleteAccountButton")
                }
            }
            .padding(.horizontal, Theme.gutter).padding(.bottom, Theme.Space.xxl)
            .frame(maxWidth: 640).frame(maxWidth: .infinity)
        }
        .background(Theme.background.ignoresSafeArea())
        .overlay(alignment: .bottom) { devBanner }
        .sheet(isPresented: $showDelete) { DeleteAccountView() }
        .sheet(isPresented: $showFeedback) { FeedbackSheet(composer: model.makeFeedback(.settings)) }
        .sheet(isPresented: $showConsent) { AIConsentSheet(mode: .settings) { _ in showConsent = false } }
        #if DEBUG
        .onAppear { if ProcessInfo.processInfo.environment["VMK_DEBUG_SHEET"] == "delete" { showDelete = true }
            if ProcessInfo.processInfo.environment["VMK_DEBUG_SHEET"] == "feedback" { showFeedback = true }
            if ProcessInfo.processInfo.environment["VMK_DEBUG_SHEET"] == "consent" { showConsent = true }
            if ProcessInfo.processInfo.environment["VMK_DEBUG_SHEET"] == "brand" { showBrand = true } }
        #endif
        .task { if model.media?.summary == nil { await model.media?.loadSummary() } }
        .task { await model.refreshAIConsent(); await model.consents.refresh() }
    }

    /// R363: the hidden developer setting. Seven taps on the version row flip `create_settings_v2` (the redesigned Create); it is announced once and applies the next time Create opens.
    private func tapVersion() {
        let t = CreateV2Flag.tap(count: aboutTaps, current: v2On)
        aboutTaps = t.count
        guard let on = t.flipTo else {
            if t.count >= 4 { showDevNotice(tr("v2.dev_taps_left", CreateV2Flag.taps - t.count)) }      // the last three taps say how many are left
            return
        }
        CreateV2Flag.set(on); v2On = on; model.createModel.refreshV2()
        Haptics.play(.selection)
        showDevNotice(tr(on ? "v2.dev_toast_on" : "v2.dev_toast_off"))
        UIAccessibility.post(notification: .announcement, argument: tr(on ? "v2.dev_on" : "v2.dev_off"))
    }

    private func showDevNotice(_ text: String) {
        withAnimation(Theme.Motion.select) { devNotice = text }
        devNoticeTask?.cancel()
        devNoticeTask = Task { try? await Task.sleep(for: .seconds(4)); if !Task.isCancelled { withAnimation(Theme.Motion.select) { devNotice = nil } } }
    }

    /// A short, visible confirmation of the seven-tap switch (it only used to be spoken).
    @ViewBuilder private var devBanner: some View {
        if let text = devNotice {
            Text(text).font(.role(.subhead, weight: .semibold)).foregroundStyle(Theme.text).multilineTextAlignment(.leading).fixedSize(horizontal: false, vertical: true)
                .padding(.horizontal, Theme.Space.l).padding(.vertical, Theme.Space.m)
                .background(Theme.surfaceRaised, in: RoundedRectangle(cornerRadius: Theme.Radii.card, style: .continuous))
                .overlay(RoundedRectangle(cornerRadius: Theme.Radii.card, style: .continuous).strokeBorder(Theme.outline, lineWidth: 1))
                .padding(.horizontal, Theme.gutter).padding(.bottom, Theme.Space.xl)
                .transition(.opacity).accessibilityIdentifier("devBanner")
        }
    }

    /// R363: the Better dictation switch (it was on the Options sheet): on by default where the plan has it; a small line about Pro where it does not. Only with the redesigned Create (Options still has it otherwise).
    @ViewBuilder private var betterDictationSetting: some View {
        if v2On, let d = model.createModel.caps.dictation, d.isUsable {
            VStack(alignment: .leading, spacing: Theme.Space.s) {
                SectionLabel(tr("v2.better_settings_title"))
                SettingsCard {
                    Toggle(isOn: $betterOn) { Label(tr("better.title"), systemImage: "waveform").font(.role(.body)).foregroundStyle(Theme.text) }
                        .tint(Theme.primary).padding(.horizontal, Theme.Space.l).frame(minHeight: 52).accessibilityIdentifier("betterDictationToggle")
                    Text(tr("better.hint")).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).padding(.horizontal, Theme.Space.l).padding(.bottom, Theme.Space.s)
                        .frame(maxWidth: .infinity, alignment: .leading).fixedSize(horizontal: false, vertical: true).accessibilityHidden(true)
                }
            }
        } else if v2On, let d = model.createModel.caps.dictation, d.showsUpgradeHint {
            Text(tr("better.pro")).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).padding(.horizontal, Theme.Space.xs).accessibilityIdentifier("betterDictationPro")
        }
    }

    /// An address may break after "@" and after a dot (invisible break points), so it wraps whole, without a hyphen and without losing its middle.
    static func breakable(_ email: String) -> String { email.replacingOccurrences(of: "@", with: "@\u{200B}").replacingOccurrences(of: ".", with: ".\u{200B}") }

    private var languageValue: String {
        switch Localization.shared.choice { case .system: tr("settings.language_system"); case .en: AppLanguage.en.nativeName; case .es: AppLanguage.es.nativeName; case .ko: AppLanguage.ko.nativeName; case .ja: AppLanguage.ja.nativeName }
    }

    private func link(_ title: String, _ symbol: String, _ url: String, id: String) -> some View {
        Button { if let u = URL(string: url) { openURL(u) } } label: { SettingsRow(symbol: symbol, trailing: "arrow.up.right") { Text(title).font(.role(.body)).foregroundStyle(Theme.text) } }
            .buttonStyle(.plain).accessibilityAddTraits(.isLink).accessibilityIdentifier(id)
    }
}

/// An opaque card that holds rows.
struct SettingsCard<Content: View>: View {
    @ViewBuilder var content: Content
    var body: some View {
        VStack(spacing: 0) { content }
            .background(Theme.surface, in: RoundedRectangle(cornerRadius: Theme.Radii.card, style: .continuous))
    }
}

struct SettingsDivider: View {
    var body: some View { Rectangle().fill(Theme.outline).frame(height: 0.5).padding(.leading, Theme.Space.l) }
}

/// The one row: an optional glyph, the label in the text colour, an optional value and an optional trailing glyph (a chevron for "opens here",
/// an arrow for "opens elsewhere"). At the largest text sizes the value goes under the label.
struct SettingsRow<Label: View>: View {
    var symbol: String?
    var tint: Color = Theme.textSecondary
    var value: String?
    var trailing: String?
    @ViewBuilder var label: Label
    @Environment(\.dynamicTypeSize) private var typeSize

    var body: some View {
        HStack(spacing: Theme.Space.m) {
            if let symbol { Image(systemName: symbol).font(.role(.body)).foregroundStyle(tint).frame(width: 28).accessibilityHidden(true) }
            if typeSize.isAccessibilitySize {
                VStack(alignment: .leading, spacing: 2) { label.multilineTextAlignment(.leading); if let value { Text(value).font(.role(.subhead)).foregroundStyle(Theme.textSecondary) } }
                Spacer(minLength: Theme.Space.s)
            } else {
                label.multilineTextAlignment(.leading)
                Spacer(minLength: Theme.Space.s)
                if let value { Text(value).font(.role(.subhead)).foregroundStyle(Theme.textSecondary).lineLimit(1) }
            }
            if let trailing { Image(systemName: trailing).font(.role(.footnote, weight: .semibold)).foregroundStyle(Theme.textSecondary).accessibilityHidden(true) }
        }
        .padding(.horizontal, Theme.Space.l).padding(.vertical, Theme.Space.s).frame(minHeight: 52).contentShape(Rectangle())
    }
}
