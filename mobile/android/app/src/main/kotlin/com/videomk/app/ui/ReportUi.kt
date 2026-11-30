package com.videomk.app.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.ui.semantics.selected
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Text
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.testTagsAsResourceId
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import com.videomk.app.R
import com.videomk.app.core.DesignTokens
import com.videomk.app.core.ReportApi
import com.videomk.app.core.ReportFlow
import com.videomk.app.core.ReportReason
import com.videomk.app.core.ReportRules
import com.videomk.app.core.ReportStage
import kotlinx.coroutines.launch

/**
 * "Report this video" (R269, docs/AI_CONSENT_AND_REPORT_2026-11-30.md; Google Play AI-generated content, Apple 1.2). One question (what is the problem, nothing chosen beforehand), an optional line of
 * detail, Send, a calm thank-you that says a person reviews it within 2 working days. A failure keeps what was typed and offers Try again.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ReportSheet(api: ReportApi?, videoId: String, onClose: () -> Unit) {
    val flow = remember(videoId) { ReportFlow(api, videoId) }
    val stage by flow.stage.collectAsState()
    var reason by remember { mutableStateOf<ReportReason?>(null) }
    var text by remember { mutableStateOf("") }
    val scope = rememberCoroutineScope()
    val haptics = rememberHaptics()
    val sending = stage is ReportStage.Sending
    ModalBottomSheet(
        onDismissRequest = { if (!sending) onClose() },
        sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true, confirmValueChange = { !sending }),
        shape = RoundedCornerShape(topStart = 30.dp, topEnd = 30.dp), containerColor = Vmk.colors.surface,
    ) {
        Column(
            Modifier.fillMaxWidth().imePadding().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp).padding(bottom = 16.dp).navigationBarsPadding()
                .semantics { if (com.videomk.app.BuildConfig.DEBUG) testTagsAsResourceId = true }.testTag("reportSheet"),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            if (stage is ReportStage.Sent) {
                Column(Modifier.fillMaxWidth().padding(top = 8.dp), horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    Box(Modifier.size(64.dp).clip(CircleShape).background(Vmk.colors.successContainer), contentAlignment = Alignment.Center) {
                        Icon(Sym.Check, stringResource(R.string.report_sent_a11y), tint = Vmk.colors.success, modifier = Modifier.size(36.dp))
                    }
                    Text(stringResource(R.string.report_thanks_title), style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.Bold, color = Vmk.colors.text, textAlign = TextAlign.Center, modifier = Modifier.semantics { heading(); liveRegion = LiveRegionMode.Polite }.testTag("reportThanks"))
                    Text(stringResource(R.string.report_thanks_body), style = MaterialTheme.typography.bodyLarge, color = Vmk.colors.textSecondary, textAlign = TextAlign.Center)
                    PrimaryButton(stringResource(R.string.common_done), onClose, Modifier.padding(top = 12.dp).testTag("reportDone"))   // room between the words and the button
                }
                return@Column
            }
            SheetHeader(stringResource(R.string.report_title), { if (!sending) onClose() }, closeTag = "reportClose")
            Text(stringResource(R.string.report_intro), style = MaterialTheme.typography.bodyLarge, color = Vmk.colors.textSecondary)
            Text(stringResource(R.string.report_why), style = MaterialTheme.typography.titleSmall, color = Vmk.colors.textSecondary, modifier = Modifier.semantics { heading() })
            Column(verticalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {   // one under the other: a plain list of four, never a row that wraps unevenly
                for ((r, res) in listOf(ReportReason.Harmful to R.string.report_reason_harmful, ReportReason.Misleading to R.string.report_reason_misleading, ReportReason.Privacy to R.string.report_reason_privacy, ReportReason.Other to R.string.report_reason_other)) {
                    ReasonRow(stringResource(res), reason == r, Modifier.testTag("reportReason-${r.wire}")) { reason = r; flow.pick(r) }
                }
            }
            val label = stringResource(R.string.report_field_label)
            VmkField(text, { text = ReportRules.clamp(it); flow.edit(text) }, Modifier.semantics { contentDescription = label }.testTag("reportField"), placeholder = stringResource(R.string.report_field_hint), singleLine = false, minHeight = 96.dp, enabled = !sending, keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.Sentences))
            val counterA11y = stringResource(R.string.feedback_counter_a11y, text.length, ReportRules.MAX)
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End) {
                Text(stringResource(R.string.feedback_counter, text.length, ReportRules.MAX), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary,
                    modifier = Modifier.semantics { contentDescription = counterA11y }.testTag("reportCounter"))
            }
            (stage as? ReportStage.Failed)?.let { f ->
                Text(ReportFlow.errorText(f.reason), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.text,
                    modifier = Modifier.fillMaxWidth().clip(RoundedCornerShape(12.dp)).background(Vmk.colors.dangerContainer).padding(12.dp).semantics { liveRegion = LiveRegionMode.Polite }.testTag("reportError"))
            }
            val failed = stage is ReportStage.Failed
            val title = stringResource(if (sending) R.string.feedback_sending else if (failed) R.string.common_try_again else R.string.report_send)
            PrimaryButton(title, onClick = { haptics.play(DesignTokens.Haptic.Send); scope.launch { flow.send() } }, enabled = reason != null && !sending, modifier = Modifier.testTag("reportSend")) {
                if (sending) { CircularProgressIndicator(Modifier.size(20.dp), color = androidx.compose.material3.LocalContentColor.current, strokeWidth = 2.dp); androidx.compose.foundation.layout.Spacer(Modifier.padding(4.dp)) }
                Text(title, style = MaterialTheme.typography.titleMedium, color = androidx.compose.material3.LocalContentColor.current, textAlign = TextAlign.Center)
            }
            if (reason == null) Text(stringResource(R.string.report_pick_hint), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, textAlign = TextAlign.Center, modifier = Modifier.fillMaxWidth())
        }
    }
}

/** One reason of the report: a full-width radio row (the chosen one tints and gets a check at its end, so nothing shifts when it is chosen). At least 52 dp high. */
@Composable
private fun ReasonRow(label: String, selected: Boolean, modifier: Modifier = Modifier, onClick: () -> Unit) {
    val haptics = rememberHaptics()
    androidx.compose.foundation.layout.Row(
        modifier.fillMaxWidth().heightIn(min = 52.dp).clip(RoundedCornerShape(16.dp)).background(if (selected) Vmk.colors.primaryContainer else Vmk.colors.surfaceRaised)
            .clickable(role = androidx.compose.ui.semantics.Role.RadioButton) { haptics.play(DesignTokens.Haptic.Selection); onClick() }.semantics { this.selected = selected }.padding(horizontal = 16.dp, vertical = 8.dp),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Text(label, style = MaterialTheme.typography.labelLarge, color = if (selected) Vmk.colors.primary else Vmk.colors.text, modifier = Modifier.weight(1f))
        if (selected) Icon(Sym.Check, null, tint = Vmk.colors.primary, modifier = Modifier.size(20.dp))
    }
}
