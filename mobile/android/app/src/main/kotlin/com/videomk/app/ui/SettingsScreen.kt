package com.videomk.app.ui

import androidx.compose.foundation.layout.wrapContentHeight
import androidx.compose.ui.semantics.heading
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Switch
import androidx.compose.foundation.selection.toggleable
import androidx.compose.ui.semantics.Role
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.foundation.background
import androidx.compose.ui.draw.clip
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import com.videomk.app.BuildConfig
import androidx.compose.ui.res.stringResource
import com.videomk.app.R
import com.videomk.app.core.DeletionState

/**
 * Settings on the shared kit: groups of ONE row style (an icon, the words, then a value, a switch or a chevron), one switch colour, no dialogs. Signing out asks
 * nothing (it deletes nothing); what the photo switches mean is one sentence under them; only deleting the account opens a confirmation, as rule 8 says.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun SettingsScreen(
    email: String?, onBack: () -> Unit, onSignOut: () -> Unit, onFeedback: (() -> Unit)? = null, onAiConsent: (() -> Unit)? = null,
    deletion: DeletionState = DeletionState.Idle, onDeleteAccount: ((String) -> Unit)? = null, onCancelDeletion: () -> Unit = {}, onDeletionClosed: () -> Unit = {},
    initialSheetOpen: Boolean = false, initialTyped: String = "",
    /** R474: Settings > Brand (the row shows only where the server has the brand kit). */ onBrand: (() -> Unit)? = null,
) {
    var deleteSheet by rememberSaveable { mutableStateOf(initialSheetOpen) }
    var typed by rememberSaveable { mutableStateOf(initialTyped) }
    val uri = LocalUriHandler.current
    Scaffold(
        containerColor = Vmk.colors.background,
        topBar = { VmkTopBar(title = stringResource(R.string.settings_title), onBack = onBack) },
    ) { padding ->
        Column(Modifier.fillMaxSize().padding(padding).verticalScroll(rememberScrollState()).padding(horizontal = Vmk.space.screen).padding(bottom = Vmk.space.xxl), verticalArrangement = Arrangement.spacedBy(Vmk.space.l)) {
            VmkGroup {
                if (email != null) VmkRow(email, Modifier.testTag("accountEmail"), icon = Sym.Person)
                VmkRow(stringResource(R.string.settings_sign_out), Modifier.testTag("signOutButton"), icon = Sym.Logout, onClick = onSignOut)
            }
            VmkGroup { LanguageSetting() }
            if (onBrand != null) BrandRow(com.videomk.app.ui.LocalContainerOrNull.current?.features, onBrand)
            val context = androidx.compose.ui.platform.LocalContext.current
            // R362: Better dictation is an app preference, not a video option: it lives here when the redesigned Create is on (the Options sheet keeps it while the flag is off)
            var v2On by remember { mutableStateOf(CreateV2Flag.enabled(context)) }
            if (v2On) BetterDictationSetting()
            val photoSettings = remember { com.videomk.app.data.PhotoSettings(context) }
            val consents = com.videomk.app.ui.LocalContainerOrNull.current?.consents
            val organize = com.videomk.app.ui.LocalContainerOrNull.current?.organize
            Column(verticalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
                Overline(stringResource(R.string.settings_photos), Modifier.padding(horizontal = Vmk.space.l))
                VmkGroup {
                    // R351: ONE switch for the time and place of photos and videos, OFF until the person says yes; the server keeps the record. The switch is the withdraw path.
                    if (consents != null) PhotoMetaRows(consents)
                    organize?.let { OrganizeSetting(it) }
                }
            }
            if (consents != null) VmkGroup { MarketingRow(consents) }   // R351: news and offers by email, off until chosen; the switch is the unsubscribe path
            // R249 (spec 3.6): the one row about uploads on mobile data: wait for Wi-Fi for big files (the default) or always upload
            val uploadGate = com.videomk.app.ui.LocalContainerOrNull.current?.uploadGate
            var waitForWifi by remember { mutableStateOf(!photoSettings.uploadsAlways) }
            Column(verticalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
                Overline(stringResource(R.string.cx_settings_mobile), Modifier.padding(horizontal = Vmk.space.l))
                VmkGroup {
                    VmkRow(stringResource(R.string.cx_settings_wait), Modifier.testTag("uploadsWifiSwitch"), subtitle = if (!waitForWifi) stringResource(R.string.cx_settings_always) else null, checked = waitForWifi, onCheckedChange = { waitForWifi = it; photoSettings.uploadsAlways = !it; uploadGate?.bump() })
                }
            }
            // R269: the AI data consent: the status, the same text as the first-use sheet, and "Withdraw permission" (docs/AI_CONSENT_AND_REPORT_2026-11-30.md)
            val consent = com.videomk.app.ui.LocalContainerOrNull.current?.aiConsent
            if (consent != null && onAiConsent != null) VmkGroup { AiConsentRow(consent, onAiConsent) }
            VmkGroup {
                if (onFeedback != null) VmkRow(stringResource(R.string.feedback_title), Modifier.testTag("feedbackRow"), icon = Sym.Chat, trailing = Sym.ChevronRight, onClick = onFeedback, onClickLabel = stringResource(R.string.feedback_open))
                val mailto = stringResource(R.string.settings_support_mailto)
                VmkRow(stringResource(R.string.settings_support), Modifier.testTag("supportLink"), icon = Sym.Mail, trailing = Sym.ChevronRight, onClick = { runCatching { uri.openUri(mailto) } }, onClickLabel = stringResource(R.string.settings_support_open))
                VmkRow(stringResource(R.string.settings_privacy_policy), icon = Sym.Shield, trailing = Sym.ChevronRight, onClick = { runCatching { uri.openUri("https://videomk.com/privacy") } }, onClickLabel = stringResource(R.string.settings_privacy_open))
                val termsUrl = stringResource(R.string.settings_terms_url)
                VmkRow(stringResource(R.string.settings_terms), icon = Sym.TextSnippet, trailing = Sym.ChevronRight, onClick = { runCatching { uri.openUri(termsUrl) } }, onClickLabel = stringResource(R.string.settings_terms_open))
            }
            // hidden developer setting: seven taps flip the redesigned Create (flag `create_settings_v2`), announced once; it applies the next time Create opens
            var aboutTaps by remember { mutableStateOf(0) }
            val devView = androidx.compose.ui.platform.LocalView.current
            val devOn = stringResource(R.string.v2_dev_on); val devOff = stringResource(R.string.v2_dev_off)
            VmkGroup {
                VmkRow(stringResource(R.string.settings_about), Modifier.testTag("aboutRow"), icon = Sym.Info, value = BuildConfig.VERSION_NAME, onClick = {
                    val t = com.videomk.app.core.CreateSettingsFlag.tap(aboutTaps, v2On)
                    aboutTaps = t.count
                    t.flipTo?.let { on -> CreateV2Flag.set(context, on); v2On = on; val msg = if (on) devOn else devOff; devView.announceForAccessibility(msg); android.widget.Toast.makeText(context, msg, android.widget.Toast.LENGTH_SHORT).show() }
                })
            }
            // the confirmation sheet lists what is lost, so the row is just the words
            if (onDeleteAccount != null) VmkGroup { VmkRow(stringResource(R.string.deletion_card_button), Modifier.testTag("deleteAccountButton"), icon = Sym.DeleteForever, danger = true, onClick = { deleteSheet = true }) }
        }
    }
    if (deleteSheet && onDeleteAccount != null) {
        DeleteAccountSheet(
            state = deletion, typed = typed, onTyped = { typed = it }, onStart = onDeleteAccount, onCancelReauth = onCancelDeletion,
            onClose = { deleteSheet = false; typed = ""; onDeletionClosed() },
        )
    }
}

/** R362: the Better dictation switch (it was on the Options sheet): on by default where the plan has it; a small line about Pro where it does not. Reads and writes the same preference the Create screen uses. */
@Composable
private fun BetterDictationSetting() {
    val context = androidx.compose.ui.platform.LocalContext.current
    val d = com.videomk.app.ui.LocalContainerOrNull.current?.intake?.cachedCapabilities()?.dictation ?: return
    val prefs = remember { context.getSharedPreferences("better_dictation", android.content.Context.MODE_PRIVATE) }
    var on by remember { mutableStateOf(runCatching { prefs.getBoolean(com.videomk.app.core.BetterDictationRules.PREFERENCE_KEY, true) }.getOrDefault(true)) }
    if (d.isUsable) Column(verticalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
        Overline(stringResource(R.string.v2_better_settings_title), Modifier.padding(horizontal = Vmk.space.l))
        VmkGroup { VmkRow(stringResource(R.string.better_title), Modifier.testTag("betterDictationRow"), icon = Sym.GraphicEq, subtitle = stringResource(R.string.better_hint), checked = on, onCheckedChange = { on = it; runCatching { prefs.edit().putBoolean(com.videomk.app.core.BetterDictationRules.PREFERENCE_KEY, it).apply() } }) }
    } else if (d.showsUpgradeHint) androidx.compose.material3.Text(stringResource(R.string.better_pro), style = androidx.compose.material3.MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, modifier = Modifier.padding(horizontal = Vmk.space.l).testTag("betterDictationPro"))
}

/** "Organize new uploads": a row with its value (Ask, Always, Never) and a menu. Reads and writes the server preference. */
@Composable
private fun OrganizeSetting(controller: com.videomk.app.data.OrganizeController) {
    val pref by controller.pref.collectAsState()
    androidx.compose.runtime.LaunchedEffect(Unit) { controller.refreshPref() }
    var open by remember { mutableStateOf(false) }
    androidx.compose.foundation.layout.Box(Modifier.fillMaxWidth().testTag("organizeSetting")) {
        VmkRow(stringResource(R.string.settings_organize_title), value = pref.label, trailing = Sym.ExpandMore, onClick = { open = true })
        VmkMenu(open, { open = false }) {
            for (o in com.videomk.app.core.OrganizePref.entries) VmkMenuItem(o.label, null, Modifier.testTag("organizePref-${o.wire}"), selected = o == pref) { open = false; controller.setPref(o) }
        }
    }
}
