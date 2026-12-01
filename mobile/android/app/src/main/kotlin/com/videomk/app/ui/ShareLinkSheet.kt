package com.videomk.app.ui

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Text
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
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.semantics.testTagsAsResourceId
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.videomk.app.R
import com.videomk.app.core.DesignTokens
import com.videomk.app.core.ShareChoice
import com.videomk.app.core.ShareLinkApi
import com.videomk.app.core.ShareLinkChoices
import com.videomk.app.core.ShareLinkFlow
import com.videomk.app.core.ShareProblem
import com.videomk.app.core.ShareStage
import com.videomk.app.core.Txt
import kotlinx.coroutines.launch

/**
 * The share sheet (R349, docs/SHARE_LINK_R349.md): three choices, "Share link" first and recommended, "Share video file", "Download" (the owner's own). The link panel shows the warning in plain
 * words BEFORE a link is made and in every state, and the link's state (on / off) every time the sheet opens (the flow reads the server in a LaunchedEffect). Turning the link off asks once, with a
 * way back that is just as easy. Logic: [ShareLinkFlow] (core/ShareLink.kt).
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ShareLinkSheet(
    api: ShareLinkApi?, videoId: String, title: String, owner: Boolean, fileReady: Boolean, sharingFile: Boolean, saving: Boolean, canDownload: Boolean,
    onShareFile: () -> Unit, onDownload: () -> Unit, onShareLink: (String) -> Unit, onClose: () -> Unit,
) {
    val flow = remember(videoId) { ShareLinkFlow(api, videoId) }
    val stage by flow.stage.collectAsState()
    val linkAvailable = api != null
    val choices = ShareLinkChoices.available(linkAvailable, owner && canDownload)
    var choice by remember { mutableStateOf(choices.first()) }
    val scope = rememberCoroutineScope()
    val haptics = rememberHaptics()
    val context = LocalContext.current
    var copied by remember { mutableStateOf(false) }
    val busy = stage is ShareStage.Creating || stage is ShareStage.TurningOff
    LaunchedEffect(videoId) { if (linkAvailable) flow.load() }   // the link's state is read EVERY time the sheet opens
    LaunchedEffect(copied) { if (copied) { kotlinx.coroutines.delay(2500); copied = false } }
    ModalBottomSheet(
        onDismissRequest = { if (!busy) onClose() },
        sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true, confirmValueChange = { !busy }),
        shape = RoundedCornerShape(topStart = 30.dp, topEnd = 30.dp), containerColor = Vmk.colors.surface,
    ) {
        Column(
            Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp).padding(bottom = 16.dp).navigationBarsPadding()
                .semantics { if (com.videomk.app.BuildConfig.DEBUG) testTagsAsResourceId = true }.testTag("shareSheet"),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            SheetHeader(stringResource(R.string.sharel_title), { if (!busy) onClose() }, closeTag = "shareClose")
            if (choices.size > 1) Column(Modifier.fillMaxWidth().semantics { contentDescription = Txt.s(R.string.sharel_choose) }, verticalArrangement = Arrangement.spacedBy(8.dp)) {
                for (c in choices) ChoiceRow(c, choice == c) { haptics.play(DesignTokens.Haptic.Selection); choice = c }
            }
            when (choice) {
                ShareChoice.Link -> if (linkAvailable) LinkPanel(
                    stage, copied, busy,
                    onCreate = { scope.launch { flow.create() } }, onAsk = { flow.askTurnOff() }, onKeep = { flow.keepOn() }, onTurnOff = { scope.launch { flow.confirmTurnOff() } }, onRetry = { scope.launch { flow.retry() } },
                    onCopy = { url ->
                        val cm = context.getSystemService(android.content.Context.CLIPBOARD_SERVICE) as android.content.ClipboardManager
                        cm.setPrimaryClip(android.content.ClipData.newPlainText(Txt.s(R.string.sharel_link_label), url)); copied = true; haptics.play(DesignTokens.Haptic.Selection)
                    },
                    onShare = onShareLink,
                )
                ShareChoice.File -> TonalButton(stringResource(if (sharingFile) R.string.share_preparing else R.string.sharel_opt_file), onShareFile, Modifier.testTag("shareFile"), fill = true, enabled = fileReady && !sharingFile)
                ShareChoice.Download -> TonalButton(stringResource(R.string.sharel_opt_download), onDownload, Modifier.testTag("shareDownload"), fill = true, enabled = fileReady && !saving)
            }
        }
    }
}

@Composable
private fun ChoiceRow(c: ShareChoice, selected: Boolean, onClick: () -> Unit) {
    val name = stringResource(when (c) { ShareChoice.Link -> R.string.sharel_opt_link; ShareChoice.File -> R.string.sharel_opt_file; ShareChoice.Download -> R.string.sharel_opt_download })
    val hint = stringResource(when (c) { ShareChoice.Link -> R.string.sharel_opt_link_hint; ShareChoice.File -> R.string.sharel_opt_file_hint; ShareChoice.Download -> R.string.sharel_opt_download_hint })
    val rec = stringResource(R.string.sharel_recommended)
    val spoken = listOfNotNull(name, rec.takeIf { c == ShareChoice.Link }, hint).joinToString(". ")
    Row(
        Modifier.fillMaxWidth().heightIn(min = Vmk.minTouch).clip(RoundedCornerShape(Vmk.radii.field)).background(if (selected) Vmk.colors.primaryContainer else Vmk.colors.surfaceRaised)
            .then(if (selected) Modifier.border(BorderStroke(1.5.dp, Vmk.colors.primary), RoundedCornerShape(Vmk.radii.field)) else Modifier)
            .clickable(role = Role.RadioButton, onClick = onClick).semantics(mergeDescendants = true) { this.selected = selected; contentDescription = spoken }.padding(horizontal = 16.dp, vertical = 8.dp)
            .testTag("shareChoice-${c.name.lowercase()}"),
        verticalAlignment = if (selected) Alignment.Top else Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Box(Modifier.padding(top = if (selected) 2.dp else 0.dp).size(20.dp).clip(CircleShape).border(2.dp, if (selected) Vmk.colors.primary else Vmk.colors.textSecondary, CircleShape).padding(4.dp).background(if (selected) Vmk.colors.primary else Vmk.colors.primaryContainer.copy(alpha = 0f), CircleShape))
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(name, style = MaterialTheme.typography.titleSmall, color = Vmk.colors.text)
                if (c == ShareChoice.Link) Text(rec, style = MaterialTheme.typography.labelSmall, color = Vmk.colors.success, modifier = Modifier.clip(CircleShape).background(Vmk.colors.successContainer).padding(horizontal = 8.dp, vertical = 2.dp))
            }
            if (selected) Text(hint, style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary)   // only the chosen one explains itself: three paragraphs push the link off the screen
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun LinkPanel(
    stage: ShareStage, copied: Boolean, busy: Boolean, onCreate: () -> Unit, onAsk: () -> Unit, onKeep: () -> Unit, onTurnOff: () -> Unit, onRetry: () -> Unit, onCopy: (String) -> Unit, onShare: (String) -> Unit,
) {
    val shown = (stage as? ShareStage.Failed)?.back ?: stage
    Column(verticalArrangement = Arrangement.spacedBy(12.dp), modifier = Modifier.testTag("shareLinkPanel")) {
        // the warning: on screen in EVERY state, before any link exists
        Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(Vmk.radii.card)).background(Vmk.colors.warningContainer).padding(16.dp).semantics(mergeDescendants = true) {}.testTag("shareNotice"), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            Icon(Sym.Info, null, tint = Vmk.colors.warning, modifier = Modifier.size(22.dp))
            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text(stringResource(R.string.sharel_notice_title), style = MaterialTheme.typography.titleSmall, color = Vmk.colors.text)
                Text(stringResource(R.string.sharel_notice), style = MaterialTheme.typography.bodyLarge, color = Vmk.colors.text)
            }
        }
        val on = shown is ShareStage.On || shown is ShareStage.ConfirmOff || shown is ShareStage.TurningOff
        when (shown) {
            ShareStage.Loading -> Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically, modifier = Modifier.semantics { liveRegion = LiveRegionMode.Polite }) {
                CircularProgressIndicator(Modifier.size(20.dp), strokeWidth = 2.dp); Text(stringResource(R.string.sharel_checking), color = Vmk.colors.textSecondary)
            }
            else -> Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.semantics(mergeDescendants = true) {}.testTag("shareStatus")) {
                Box(Modifier.size(10.dp).clip(CircleShape).background(if (on) Vmk.colors.success else Vmk.colors.textSecondary))
                Text(stringResource(if (on) R.string.sharel_status_on else R.string.sharel_status_off), style = MaterialTheme.typography.titleSmall, color = if (on) Vmk.colors.success else Vmk.colors.textSecondary)
            }
        }
        when (shown) {
            is ShareStage.Off, ShareStage.Creating -> {
                val creating = shown is ShareStage.Creating
                val label = stringResource(if (creating) R.string.sharel_creating else if ((shown as? ShareStage.Off)?.wasOn == true) R.string.sharel_create_new else R.string.sharel_create)
                PrimaryButton(label, onCreate, Modifier.testTag("shareCreate"), enabled = !creating)
            }
            is ShareStage.On, is ShareStage.TurningOff -> {
                val url = (shown as? ShareStage.On)?.url ?: (shown as ShareStage.TurningOff).url
                LinkActions(url, copied, busy, onCopy, onShare, onAsk)
            }
            is ShareStage.ConfirmOff -> Column(
                Modifier.fillMaxWidth().clip(RoundedCornerShape(Vmk.radii.card)).background(Vmk.colors.surfaceRaised).padding(16.dp).testTag("shareConfirm"), verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                Text(stringResource(R.string.sharel_confirm_title), style = MaterialTheme.typography.titleMedium, color = Vmk.colors.text, modifier = Modifier.semantics { heading() })
                Text(stringResource(R.string.sharel_confirm_body), style = MaterialTheme.typography.bodyLarge, color = Vmk.colors.textSecondary)
                // not a trap: two plain buttons of the same size, "Keep link on" first
                FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    TonalButton(stringResource(R.string.sharel_keep_on), onKeep, Modifier.testTag("shareKeepOn"))
                    TonalButton(stringResource(R.string.sharel_turn_off), onTurnOff, Modifier.testTag("shareConfirmOff"), danger = true)
                }
            }
            ShareStage.Loading, is ShareStage.Failed -> {}
        }
        (stage as? ShareStage.Failed)?.let { f ->
            Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(Vmk.radii.card)).background(Vmk.colors.warningContainer).padding(12.dp).semantics { liveRegion = LiveRegionMode.Assertive }.testTag("shareError"), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(stringResource(when (f.problem) { ShareProblem.Load -> R.string.sharel_err_load; ShareProblem.Create -> R.string.sharel_err_create; ShareProblem.TurnOff -> R.string.sharel_err_turnoff; ShareProblem.NotReady -> R.string.sharel_err_notready }),
                    style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.text)
                if (f.problem != ShareProblem.NotReady) TonalButton(stringResource(R.string.sharel_retry), onRetry, Modifier.testTag("shareRetry"))
            }
        }
        if (shown is ShareStage.Off && shown.wasOn) Text(stringResource(R.string.sharel_off_done), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary, modifier = Modifier.semantics { liveRegion = LiveRegionMode.Polite }.testTag("shareOffDone"))
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun LinkActions(url: String, copied: Boolean, busy: Boolean, onCopy: (String) -> Unit, onShare: (String) -> Unit, onAsk: () -> Unit) {
    val label = stringResource(R.string.sharel_link_label)
    Text(url, style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.text, maxLines = 2, overflow = TextOverflow.Ellipsis,
        modifier = Modifier.fillMaxWidth().heightIn(min = Vmk.minTouch).clip(RoundedCornerShape(Vmk.radii.field)).background(Vmk.colors.surfaceRaised).padding(horizontal = 16.dp, vertical = 12.dp)
            .semantics { contentDescription = "$label: $url" }.testTag("shareUrl"))
    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
        TonalButton(stringResource(if (copied) R.string.sharel_copied else R.string.sharel_copy), { onCopy(url) }, Modifier.semantics { contentDescription = Txt.s(R.string.sharel_copy_a11y) }.testTag("shareCopy"), enabled = !busy)
        TonalButton(stringResource(R.string.sharel_share_btn), { onShare(url) }, Modifier.semantics { contentDescription = Txt.s(R.string.sharel_share_a11y) }.testTag("shareLinkSystem"), enabled = !busy)
    }
    TextAction(stringResource(if (busy) R.string.sharel_turning_off else R.string.sharel_turn_off), onAsk, Modifier.fillMaxWidth().testTag("shareTurnOff"), color = Vmk.colors.danger, enabled = !busy)
}
