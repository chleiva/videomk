package com.videomk.app.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.semantics.testTagsAsResourceId
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import com.videomk.app.R
import com.videomk.app.core.FixStep
import com.videomk.app.core.FixWord
import com.videomk.app.core.FixWordApi
import com.videomk.app.core.FixWordFlow
import com.videomk.app.core.SavedSpelling
import kotlinx.coroutines.launch

/**
 * R406: "A word or name is wrong" on a finished video (docs/FIX_A_WORD_R406.md sections 1 and 9; the web twin is FixWordSheet.tsx). Two fields (Wrong, Right), the case note, the "Remember this spelling" switch
 * (OFF by default, with its plain GDPR words), then a preview of how many places change and what it costs before the person confirms. After Fix it the video is re-made by the usual edit path; Undo
 * brings the earlier text back. The spellings the person asked us to remember are listed here, each with a delete button, and "Delete all".
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun FixWordSheet(api: FixWordApi?, videoId: String, onClose: () -> Unit, onStarted: () -> Unit = {}) {
    val flow = remember(videoId) { FixWordFlow(api, videoId) }
    val step by flow.stepFlow.collectAsState()
    val error by flow.errorFlow.collectAsState()
    var wrong by remember { mutableStateOf("") }
    var right by remember { mutableStateOf("") }
    var remember by remember { mutableStateOf(false) }   // off unless the person turns it on
    val mine = remember { mutableStateListOf<SavedSpelling>() }
    val scope = rememberCoroutineScope()
    val haptics = rememberHaptics()
    LaunchedEffect(videoId) { api?.let { mine.clear(); mine.addAll(it.fixSpellings()) } }
    val busy = flow.busy
    ModalBottomSheet(
        onDismissRequest = { if (!busy) onClose() },
        sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true, confirmValueChange = { !flow.busy }),
        shape = RoundedCornerShape(topStart = 30.dp, topEnd = 30.dp), containerColor = Vmk.colors.surface,
    ) {
        Column(
            Modifier.fillMaxWidth().imePadding().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp).padding(bottom = 16.dp).navigationBarsPadding()
                .semantics { if (com.videomk.app.BuildConfig.DEBUG) testTagsAsResourceId = true }.testTag("fixSheet"),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            SheetHeader(stringResource(R.string.fix_title), { if (!flow.busy) onClose() }, closeTag = "fixClose")
            val s = step
            when {
                s is FixStep.Edit || s is FixStep.Looking -> {
                    Text(stringResource(R.string.fix_intro), style = MaterialTheme.typography.bodyLarge, color = Vmk.colors.textSecondary)
                    val wrongErr = if (wrong.isNotBlank()) FixWord.validate(wrong) else null
                    val rightErr = if (right.isNotBlank()) FixWord.validate(right) else null
                    val same = wrong.isNotBlank() && right.isNotBlank() && wrong.trim() == right.trim()
                    val wrongLabel = stringResource(R.string.fix_wrong_label); val rightLabel = stringResource(R.string.fix_right_label)
                    // names: no autocorrect, no capitalisation, no spell check (the keyboard of a name)
                    val nameKeys = KeyboardOptions(capitalization = KeyboardCapitalization.None, autoCorrectEnabled = false, keyboardType = KeyboardType.Text)
                    Text(wrongLabel, style = MaterialTheme.typography.labelLarge, color = Vmk.colors.textSecondary)
                    VmkField(wrong, { wrong = it.take(FixWord.MAX_TERM + 10) }, Modifier.semantics { contentDescription = wrongLabel }.testTag("fixWrong"), placeholder = stringResource(R.string.fix_wrong_ph), enabled = s is FixStep.Edit, keyboardOptions = nameKeys)
                    wrongErr?.let { Text(stringResource(it.res), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.text, modifier = Modifier.semantics { liveRegion = LiveRegionMode.Polite }.testTag("fixWrongError")) }
                    Text(rightLabel, style = MaterialTheme.typography.labelLarge, color = Vmk.colors.textSecondary)
                    VmkField(right, { right = it.take(FixWord.MAX_TERM + 10) }, Modifier.semantics { contentDescription = rightLabel }.testTag("fixRight"), placeholder = stringResource(R.string.fix_right_ph), enabled = s is FixStep.Edit, keyboardOptions = nameKeys)
                    rightErr?.let { Text(stringResource(it.res), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.text, modifier = Modifier.semantics { liveRegion = LiveRegionMode.Polite }.testTag("fixRightError")) }
                    if (same) Text(stringResource(R.string.fix_err_same), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.text, modifier = Modifier.semantics { liveRegion = LiveRegionMode.Polite }.testTag("fixSameError"))
                    Text(stringResource(R.string.fix_case_note), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary)
                    RememberRow(remember) { remember = it }
                    if (mine.isNotEmpty()) {
                        Text(stringResource(R.string.fix_spellings_title), style = MaterialTheme.typography.titleSmall, color = Vmk.colors.textSecondary, modifier = Modifier.semantics { heading() })
                        for (m in mine.toList()) Row(Modifier.fillMaxWidth().heightIn(min = Vmk.minTouch).testTag("spelling-${m.wrong}"), verticalAlignment = Alignment.CenterVertically) {
                            Text("${m.wrong} → ${m.right}", style = MaterialTheme.typography.bodyLarge, color = Vmk.colors.text, modifier = Modifier.weight(1f))
                            val del = stringResource(R.string.fix_spellings_delete, m.wrong)
                            GlassIconButton(Sym.Delete, del, { scope.launch { if (api?.fixRemoveSpelling(m.wrong) == true) mine.remove(m) } }, Modifier.testTag("spellingDelete-${m.wrong}"))
                        }
                        if (mine.size > 1) TextButton(onClick = { scope.launch { if (api?.fixClearSpellings() == true) mine.clear() } }, modifier = Modifier.heightIn(min = Vmk.minTouch).testTag("spellingsClear")) { Text(stringResource(R.string.fix_spellings_clear), fontWeight = FontWeight.SemiBold) }
                    }
                    error?.let { ErrorLine(it) }
                    val ok = FixWord.canPreview(wrong, right)
                    val label = stringResource(if (s is FixStep.Looking) R.string.fix_working else R.string.fix_preview)
                    PrimaryButton(label, onClick = { haptics.play(com.videomk.app.core.DesignTokens.Haptic.Selection); scope.launch { flow.look(wrong, right) } }, enabled = ok && s is FixStep.Edit, modifier = Modifier.testTag("fixPreview")) {
                        if (s is FixStep.Looking) { CircularProgressIndicator(Modifier.size(20.dp), color = androidx.compose.material3.LocalContentColor.current, strokeWidth = 2.dp); androidx.compose.foundation.layout.Spacer(Modifier.padding(4.dp)) }
                        Text(label, style = MaterialTheme.typography.titleMedium, color = androidx.compose.material3.LocalContentColor.current)
                    }
                    TextButton(onClick = onClose, modifier = Modifier.fillMaxWidth().heightIn(min = Vmk.minTouch).testTag("fixCancel")) { Text(stringResource(R.string.fix_cancel), color = Vmk.colors.textSecondary, fontWeight = FontWeight.SemiBold) }
                }
                s is FixStep.Preview || s is FixStep.Confirming -> {
                    val p = (s as? FixStep.Preview)?.p ?: flow.preview
                    if (p != null) {
                        Text("${p.wrong} → ${p.right}", style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.Bold, color = Vmk.colors.text, modifier = Modifier.testTag("fixPair"))
                        Text(FixWord.placesLine(p.total, p.places), style = MaterialTheme.typography.bodyLarge, color = Vmk.colors.text, modifier = Modifier.semantics { liveRegion = LiveRegionMode.Polite }.testTag("fixPlaces"))
                        if (p.audioKept) Text(stringResource(R.string.fix_sound_kept), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary, modifier = Modifier.testTag("fixSoundKept"))
                        else if (p.revoiceLines > 0) Text(pluralStringResource(R.plurals.fix_voice_lines, p.revoiceLines, p.revoiceLines), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary, modifier = Modifier.testTag("fixVoiceLines"))
                        else Text(stringResource(R.string.fix_voice_kept), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary, modifier = Modifier.testTag("fixVoiceKept"))
                        if (p.dubNote) Text(stringResource(R.string.fix_dub_note), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary)
                        Text(
                            if (p.free) (if (p.freeLeft > 0) pluralStringResource(R.plurals.fix_free_left, p.freeLeft, p.freeLeft) else stringResource(R.string.fix_free_last)) else pluralStringResource(R.plurals.fix_price, p.credits, p.credits),
                            style = MaterialTheme.typography.bodyLarge, color = Vmk.colors.text, modifier = Modifier.testTag("fixPrice"),
                        )
                        if (remember) Text(stringResource(R.string.fix_remember), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary)
                        error?.let { ErrorLine(it) }
                        val confirm = if (s is FixStep.Confirming) stringResource(R.string.fix_working) else if (p.free) stringResource(R.string.fix_confirm) else pluralStringResource(R.plurals.fix_confirm_paid, p.credits, p.credits)
                        PrimaryButton(confirm, onClick = { haptics.play(com.videomk.app.core.DesignTokens.Haptic.Send); scope.launch { flow.confirm(remember); if (flow.step is FixStep.Done) onStarted() } }, enabled = s is FixStep.Preview, modifier = Modifier.testTag("fixConfirm")) {
                            if (s is FixStep.Confirming) { CircularProgressIndicator(Modifier.size(20.dp), color = androidx.compose.material3.LocalContentColor.current, strokeWidth = 2.dp); androidx.compose.foundation.layout.Spacer(Modifier.padding(4.dp)) }
                            Text(confirm, style = MaterialTheme.typography.titleMedium, color = androidx.compose.material3.LocalContentColor.current)
                        }
                        TextButton(onClick = { flow.back() }, enabled = s is FixStep.Preview, modifier = Modifier.fillMaxWidth().heightIn(min = Vmk.minTouch).testTag("fixBack")) { Text(stringResource(R.string.fix_back), color = Vmk.colors.textSecondary, fontWeight = FontWeight.SemiBold) }
                    }
                }
                else -> {   // Done, Undoing, Undone
                    val done = s as? FixStep.Done
                    Text(stringResource(if (s is FixStep.Undone) R.string.fix_undone else R.string.fix_started), style = MaterialTheme.typography.bodyLarge, color = Vmk.colors.text, modifier = Modifier.semantics { liveRegion = LiveRegionMode.Polite }.testTag("fixDoneLine"))
                    if (done?.remembered == true) Text(stringResource(R.string.fix_saved), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary, modifier = Modifier.testTag("fixSaved"))
                    error?.let { ErrorLine(it) }
                    if (s !is FixStep.Undone) {
                        val undo = stringResource(if (s is FixStep.Undoing) R.string.fix_working else R.string.fix_undo)
                        TextButton(onClick = { scope.launch { flow.undo(); if (flow.step is FixStep.Undone) onStarted() } }, enabled = done != null, modifier = Modifier.fillMaxWidth().heightIn(min = Vmk.minTouch).testTag("fixUndo")) { Text(undo, fontWeight = FontWeight.SemiBold) }
                    }
                    PrimaryButton(stringResource(R.string.common_done), onClose, modifier = Modifier.testTag("fixDone"))
                }
            }
        }
    }
}

@Composable
private fun ErrorLine(res: Int) {
    Text(
        stringResource(res), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.text,
        modifier = Modifier.fillMaxWidth().clip(RoundedCornerShape(12.dp)).background(Vmk.colors.dangerContainer).padding(12.dp).semantics { liveRegion = LiveRegionMode.Polite }.testTag("fixError"),
    )
}

/** "Remember this spelling for my future videos": OFF by default, with its plain words under it. A switch row, 52 dp, read by TalkBack as one switch. */
@Composable
private fun RememberRow(on: Boolean, onChange: (Boolean) -> Unit) {
    val stateOn = stringResource(R.string.create_state_on); val stateOff = stringResource(R.string.create_state_off)
    val label = stringResource(R.string.fix_remember); val note = stringResource(R.string.fix_remember_note)
    Row(
        Modifier.fillMaxWidth().heightIn(min = 52.dp).toggleable(value = on, interactionSource = null, indication = null, role = Role.Switch, onValueChange = onChange)
            .semantics(mergeDescendants = true) { contentDescription = "$label. $note"; stateDescription = if (on) stateOn else stateOff }.testTag("fixRemember"),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Vmk.space.m),
    ) {
        Column(Modifier.weight(1f).clearAndSetSemantics { }) {
            Text(label, style = MaterialTheme.typography.bodyLarge, color = Vmk.colors.text)
            Text(note, style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary)
        }
        Switch(on, onCheckedChange = null, colors = vmkSwitchColors())
    }
}
