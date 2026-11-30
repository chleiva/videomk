package com.videomk.app.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.semantics.testTagsAsResourceId
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.videomk.app.R
import com.videomk.app.core.AiConsentController
import kotlinx.coroutines.launch

/**
 * "Your content and AI" (R269, docs/AI_CONSENT_AND_REPORT_2026-11-30.md; Google Play AI-generated content, Apple 5.1.2(i)). Four plain lines (what is sent, to whom, for what, what we promise), the
 * privacy policy, "Agree and continue" and "Not now". Nothing is ticked beforehand and nothing is hidden: Not now is as easy to reach as Agree, and sends nothing. Swiping the sheet away is Not now.
 * [settings] is the same text with the status and "Withdraw permission"; [onClose] closes it (the first-use sheet answers through [AiConsentController.decide]).
 */
@OptIn(ExperimentalMaterial3Api::class, androidx.compose.ui.ExperimentalComposeUiApi::class)
@Composable
fun AiConsentSheet(consent: AiConsentController, settings: Boolean = false, onClose: () -> Unit = {}) {
    val phase by consent.phase.collectAsState()
    val status by consent.status.collectAsState()
    val working = phase is AiConsentController.Phase.Working
    val scope = rememberCoroutineScope()
    val haptics = rememberHaptics()
    val uri = LocalUriHandler.current
    var confirmWithdraw by remember { mutableStateOf(false) }
    val granted = consent.isGranted
    val privacy = consent.privacyUrl ?: stringResource(R.string.consent_privacy_url)
    LaunchedEffect(settings) { if (settings) consent.refresh() }
    fun dismiss() { if (settings) onClose() else consent.decide(false) }
    ModalBottomSheet(
        onDismissRequest = { if (!working) dismiss() },
        sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true, confirmValueChange = { !working }),
        shape = RoundedCornerShape(topStart = 30.dp, topEnd = 30.dp), containerColor = Vmk.colors.surface,
    ) {
        Column(Modifier.fillMaxWidth().navigationBarsPadding().padding(horizontal = 20.dp).padding(bottom = 16.dp).semantics { if (com.videomk.app.BuildConfig.DEBUG) testTagsAsResourceId = true }.testTag("consentSheet")) {
            Column(Modifier.weight(1f, fill = false).verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                if (settings) SheetHeader(stringResource(R.string.consent_settings_title), { dismiss() }, closeTag = "consentClose", closeLabel = stringResource(R.string.common_done))
                else Text(stringResource(R.string.consent_title), style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.Bold, color = Vmk.colors.text, modifier = Modifier.padding(top = 8.dp).semantics { heading() }.testTag("consentTitle"))
                if (settings) Row(
                    Modifier.fillMaxWidth().clip(RoundedCornerShape(12.dp)).background(Vmk.colors.surfaceRaised).padding(16.dp).semantics(mergeDescendants = true) {}.testTag("consentStatus"),
                    horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically,
                ) {
                    Icon(if (granted) Sym.Check else Sym.Info, null, tint = if (granted) Vmk.colors.success else Vmk.colors.textSecondary, modifier = Modifier.size(22.dp))
                    Column {
                        Text(stringResource(if (granted) R.string.consent_settings_on else R.string.consent_settings_off), style = MaterialTheme.typography.titleMedium, color = Vmk.colors.text)
                        val line = if (granted) consent.agreedLine else stringResource(R.string.consent_settings_not_agreed)
                        if (line != null) Text(line, style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary)
                    }
                }
                val names = com.videomk.app.core.AiConsentCopy.names(consent.providers)
                Text(stringResource(R.string.consent_what), style = MaterialTheme.typography.bodyLarge, color = Vmk.colors.text, modifier = Modifier.testTag("consentWhat"))
                Text(stringResource(R.string.consent_who, names), style = MaterialTheme.typography.bodyLarge, color = Vmk.colors.text, modifier = Modifier.testTag("consentWho"))
                var details by remember { mutableStateOf(false) }
                val expanded = stringResource(R.string.consent_state_open); val collapsed = stringResource(R.string.consent_state_closed)
                Row(
                    Modifier.fillMaxWidth().heightIn(min = 48.dp).clickable(role = Role.Button) { details = !details }.semantics { stateDescription = if (details) expanded else collapsed }.testTag("consentDetails"),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text(stringResource(R.string.consent_who_details), style = MaterialTheme.typography.titleSmall, color = Vmk.colors.primary, modifier = Modifier.weight(1f, fill = false))
                    Icon(if (details) Sym.ExpandLess else Sym.ExpandMore, null, tint = Vmk.colors.primary, modifier = Modifier.padding(start = 4.dp).size(20.dp))   // the row opens and closes: say so with a chevron
                }
                if (details) Column(Modifier.padding(bottom = 8.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {   // the list of three stays apart from the closing lines
                    for (p in consent.providers) Column(Modifier.semantics(mergeDescendants = true) {}) {
                        Text(p.name, style = MaterialTheme.typography.titleSmall, color = Vmk.colors.text)
                        Text(p.what, style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary)
                    }
                }
                Text(stringResource(R.string.consent_why), style = MaterialTheme.typography.bodyLarge, color = Vmk.colors.text, modifier = Modifier.testTag("consentWhy"))
                Text(stringResource(R.string.consent_control), style = MaterialTheme.typography.bodyLarge, color = Vmk.colors.text, modifier = Modifier.testTag("consentControl"))
                TextButton(onClick = { runCatching { uri.openUri(privacy) } }, modifier = Modifier.heightIn(min = 48.dp).testTag("consentPrivacy"), contentPadding = androidx.compose.foundation.layout.PaddingValues(horizontal = 0.dp, vertical = 8.dp)) {   // flush with the text above
                    Text(stringResource(R.string.consent_privacy_link), style = MaterialTheme.typography.titleSmall, color = Vmk.colors.primary)
                }
                (phase as? AiConsentController.Phase.Failed)?.let { f ->
                    Text(f.message, style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.text,
                        modifier = Modifier.fillMaxWidth().clip(RoundedCornerShape(12.dp)).background(Vmk.colors.dangerContainer).padding(12.dp).semantics { liveRegion = LiveRegionMode.Polite }.testTag("consentError"))
                }
            }
            Spacer(Modifier.size(12.dp))
            if (!settings) {
                AgreeButton(stringResource(R.string.consent_agree), working, "consentAgree") { scope.launch { if (consent.agree()) { haptics.play(com.videomk.app.core.DesignTokens.Haptic.Selection); consent.decide(true) } } }
                TextButton(onClick = { consent.decide(false) }, enabled = !working, modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp).testTag("consentNotNow")) {
                    Text(stringResource(R.string.consent_not_now), style = MaterialTheme.typography.titleMedium, color = Vmk.colors.primary)
                }
            } else if (granted) {
                TextButton(onClick = { confirmWithdraw = true }, enabled = !working, modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp).testTag("consentWithdraw")) {
                    Text(stringResource(R.string.consent_withdraw), style = MaterialTheme.typography.titleMedium, color = Vmk.colors.danger)
                }
            } else {
                AgreeButton(stringResource(R.string.consent_agree_settings), working, "consentAgree") { scope.launch { if (consent.agree()) haptics.play(com.videomk.app.core.DesignTokens.Haptic.Selection) } }
            }
        }
    }
    if (confirmWithdraw) AlertDialog(
        onDismissRequest = { confirmWithdraw = false },
        title = { Text(stringResource(R.string.consent_withdraw_title)) },
        text = { Text(stringResource(R.string.consent_withdraw_message)) },
        confirmButton = { TextButton(onClick = { confirmWithdraw = false; scope.launch { consent.withdraw() } }, modifier = Modifier.testTag("consentWithdrawConfirm")) { Text(stringResource(R.string.consent_withdraw), color = Vmk.colors.danger) } },
        dismissButton = { TextButton(onClick = { confirmWithdraw = false }) { Text(stringResource(R.string.common_cancel)) } },
        containerColor = Vmk.colors.surface,
    )
}

@Composable
private fun AgreeButton(label: String, working: Boolean, tag: String, onClick: () -> Unit) {
    PrimaryButton(if (working) stringResource(R.string.consent_working) else label, onClick, Modifier.testTag(tag), enabled = !working) {
        if (working) { CircularProgressIndicator(Modifier.size(20.dp), color = androidx.compose.material3.LocalContentColor.current, strokeWidth = 2.dp); Spacer(Modifier.padding(4.dp)) }
        Text(if (working) stringResource(R.string.consent_working) else label, style = MaterialTheme.typography.titleMedium, color = androidx.compose.material3.LocalContentColor.current)
    }
}

/** The first-use sheet, over whatever screen asked: shown while the controller says it is asking. */
@Composable
fun AiConsentHost(consent: AiConsentController) {
    val asking by consent.asking.collectAsState()
    if (asking) AiConsentSheet(consent)
}

/** The Settings row: "AI data use" with its status; opens the sheet in its Settings form. */
@Composable
internal fun AiConsentRow(consent: AiConsentController, onOpen: () -> Unit) {
    val status by consent.status.collectAsState()   // read so the row redraws when the status changes
    LaunchedEffect(Unit) { consent.refresh() }
    val value = if (status != null || consent.isKnown) stringResource(if (consent.isGranted) R.string.consent_settings_on else R.string.consent_settings_off) else null
    VmkRow(stringResource(R.string.consent_settings_title), Modifier.testTag("aiConsentRow"), icon = Sym.AutoAwesome, value = value, trailing = Sym.ChevronRight, onClick = onOpen)
}
