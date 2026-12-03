package com.videomk.app.ui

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
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.videomk.app.R
import com.videomk.app.core.DeckAction
import com.videomk.app.core.DeckProblem
import com.videomk.app.core.DeckState
import com.videomk.app.core.DocMode
import com.videomk.app.core.Docs

/** The sentence of a document problem: the document words where there are some (web docProblemKey), else the presentation's own. */
@Composable
private fun docErrorText(f: com.videomk.app.core.DeckFailure): String = when (f.problem) {
    DeckProblem.TooLarge -> stringResource(R.string.deck_doc_err_too_large)
    DeckProblem.NoText -> stringResource(R.string.deck_doc_err_no_text)
    DeckProblem.Empty -> stringResource(R.string.deck_doc_err_empty)
    DeckProblem.Encrypted -> stringResource(R.string.deck_doc_err_encrypted)
    DeckProblem.Macro -> stringResource(R.string.deck_doc_err_macro)
    DeckProblem.Unsafe -> stringResource(R.string.deck_doc_err_unsafe)
    DeckProblem.Corrupt, DeckProblem.ConvertFailed -> stringResource(R.string.deck_doc_err_corrupt)
    DeckProblem.Unsupported -> stringResource(R.string.deck_doc_err_unsupported)
    else -> stringResource(f.problem.bodyRes).takeIf { f.problem != DeckProblem.Other } ?: f.serverMessage?.takeIf { it.isNotBlank() } ?: stringResource(f.problem.bodyRes)
}

/**
 * R407 / R408: the attached text of a video (a pasted text, a .txt/.md/.rtf/.docx, or a PDF that reads as text) as ONE quiet chip on Create: what it is, how it will be used, a switch between
 * "Use as script" (narrate as written) and "Use as notes" (tell the story from it), preview, edit (a pasted text), remove. Nothing here blocks Create and nothing asks a question: the defaults just
 * work (the text is the story, the photos are the pictures). Same words and behaviour as the web DocChip.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun DocChip(
    state: DeckState, pasted: String?, preview: String?, mode: DocMode, resolved: DocMode?, onMode: (DocMode) -> Unit,
    canSlides: Boolean, onSlides: () -> Unit, onRemove: () -> Unit, onRetry: () -> Unit, onChooseOther: () -> Unit, onKeepWaiting: () -> Unit, onSaveText: (String) -> Unit,
    modifier: Modifier = Modifier,
) {
    if (state == DeckState.Idle) return
    val shape = RoundedCornerShape(20.dp)
    val failed = state as? DeckState.Failed
    val pastedTitle = pasted?.let { stringResource(R.string.deck_doc_pasted, "%,d".format(it.length)) }
    Column(
        modifier.fillMaxWidth().clip(shape).background(Vmk.colors.surface).border(1.dp, if (failed != null) Vmk.colors.warning else Vmk.colors.outline, shape).padding(12.dp).testTag("docChip"),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        when (state) {
            is DeckState.Copying -> DocWorking(pastedTitle ?: state.name, stringResource(R.string.deck_doc_reading), null, onRemove)
            is DeckState.Uploading -> DocWorking(pastedTitle ?: state.name, stringResource(R.string.deck_uploading, state.percent), state.percent / 100f, onRemove)
            is DeckState.Processing -> DocWorking(pastedTitle ?: state.name, stringResource(R.string.deck_doc_reading), null, onRemove)
            is DeckState.Failed -> {
                val f = state.failure
                Column(Modifier.semantics(mergeDescendants = true) { liveRegion = LiveRegionMode.Polite }, verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    Row(verticalAlignment = Alignment.Top, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Icon(Sym.Warning, null, tint = Vmk.colors.warning, modifier = Modifier.size(20.dp).padding(top = 2.dp))
                        Text(docErrorText(f), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.text, modifier = Modifier.testTag("docErrorBody"))
                    }
                    Text(stringResource(R.string.stop_nothing_charged), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary)
                }
                FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(4.dp), itemVerticalAlignment = Alignment.CenterVertically) {
                    val retry = f.problem.action == DeckAction.Retry
                    if (f.problem.action == DeckAction.KeepWaiting) PillButton(stringResource(R.string.deck_keep_waiting), onKeepWaiting, "docKeepWaiting")
                    if (retry) PillButton(stringResource(R.string.common_try_again), onRetry, "docRetry")
                    TextButton(onClick = onChooseOther, modifier = Modifier.heightIn(min = Vmk.minTouch).testTag("docChooseOther")) { Text(stringResource(R.string.deck_choose_another), fontWeight = FontWeight.SemiBold) }
                    TextButton(onClick = onRemove, modifier = Modifier.heightIn(min = Vmk.minTouch).testTag("docRemove")) { Text(stringResource(R.string.deck_doc_remove), color = Vmk.colors.textSecondary, fontWeight = FontWeight.SemiBold) }
                }
            }
            is DeckState.Ready -> ReadyBody(state, pasted, pastedTitle, preview, mode, resolved, onMode, canSlides, onSlides, onRemove, onSaveText)
            DeckState.Idle -> {}
        }
    }
}

@Composable
private fun DocWorking(title: String, line: String, progress: Float?, onCancel: () -> Unit) {
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        DocIcon()
        Text(title, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold, color = Vmk.colors.text, maxLines = 2, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f).testTag("docName"))
    }
    Working(line, progress, null, onCancel)
}

@Composable
private fun DocIcon() {
    Box(Modifier.size(44.dp).clip(RoundedCornerShape(14.dp)).background(Vmk.colors.primaryContainer), contentAlignment = Alignment.Center) { Icon(Sym.TextSnippet, null, tint = Vmk.colors.primary) }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun ReadyBody(
    state: DeckState.Ready, pasted: String?, pastedTitle: String?, preview: String?, mode: DocMode, resolved: DocMode?, onMode: (DocMode) -> Unit,
    canSlides: Boolean, onSlides: () -> Unit, onRemove: () -> Unit, onSaveText: (String) -> Unit,
) {
    val doc = state.info.doc
    val pages = maxOf(1, doc?.pages ?: 1); val words = doc?.words ?: 0; val credits = doc?.credits ?: 0
    val title = pastedTitle ?: if (state.name == Docs.PASTED_NAME) stringResource(R.string.deck_doc_pasted, "%,d".format(doc?.chars ?: 0)) else state.name
    val body = pasted ?: preview
    val shown = if (mode == DocMode.Auto) (resolved ?: DocMode.Brief) else mode
    var open by remember { mutableStateOf("") }
    var draft by remember(pasted) { mutableStateOf(pasted.orEmpty()) }
    val removeLabel = stringResource(R.string.deck_doc_remove)
    Row(verticalAlignment = Alignment.Top, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        DocIcon()
        Column(Modifier.weight(1f).padding(top = 2.dp).semantics(mergeDescendants = true) { liveRegion = LiveRegionMode.Polite }) {
            Text(title, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold, color = Vmk.colors.text, maxLines = 2, overflow = TextOverflow.Ellipsis, modifier = Modifier.testTag("docName"))
            Text(stringResource(R.string.deck_doc_facts, "%,d".format(words), pages), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, modifier = Modifier.testTag("docFacts"))
        }
        Box(
            Modifier.size(48.dp).clip(CircleShape).clickable(role = Role.Button, onClickLabel = removeLabel, onClick = onRemove).semantics { contentDescription = removeLabel }.testTag("docRemoveX"),
            contentAlignment = Alignment.Center,
        ) { Icon(Sym.Close, null, tint = Vmk.colors.textSecondary) }
    }
    val groupLabel = stringResource(R.string.deck_doc_mode_label)
    Row(Modifier.fillMaxWidth().semantics { contentDescription = groupLabel }, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        ModeButton(stringResource(R.string.deck_doc_script), shown == DocMode.Verbatim, Modifier.weight(1f).testTag("docModeScript")) { onMode(DocMode.Verbatim) }
        ModeButton(stringResource(R.string.deck_doc_notes), shown == DocMode.Brief, Modifier.weight(1f).testTag("docModeNotes")) { onMode(DocMode.Brief) }
    }
    Text(stringResource(if (shown == DocMode.Verbatim) R.string.deck_doc_script_hint else R.string.deck_doc_notes_hint), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, modifier = Modifier.testTag("docHint"))
    Text(
        if (credits > 0) stringResource(R.string.deck_doc_cost, pages.toString(), credits.toString()) else stringResource(R.string.deck_doc_included, pages.toString()),
        style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, modifier = Modifier.testTag("docCost"),
    )
    if (open == "preview" && !body.isNullOrBlank()) Text(Docs.previewOf(body, 600), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.text, modifier = Modifier.testTag("docPreview"))
    if (open == "edit" && pasted != null) {
        OutlinedTextField(value = draft, onValueChange = { draft = it }, label = { Text(stringResource(R.string.deck_doc_edit_label)) }, minLines = 5, maxLines = 12, modifier = Modifier.fillMaxWidth().testTag("docEditField"))
        PillButton(stringResource(R.string.deck_doc_save), { if (draft.isNotBlank()) { open = ""; onSaveText(draft) } }, "docSave")
    }
    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(4.dp), itemVerticalAlignment = Alignment.CenterVertically) {
        if (!body.isNullOrBlank() && open != "edit") TextButton(onClick = { open = if (open == "preview") "" else "preview" }, modifier = Modifier.heightIn(min = Vmk.minTouch).testTag("docPreviewToggle")) {
            Text(stringResource(if (open == "preview") R.string.deck_doc_hide else R.string.deck_doc_preview), fontWeight = FontWeight.SemiBold)
        }
        if (pasted != null && open != "edit") TextButton(onClick = { open = "edit" }, modifier = Modifier.heightIn(min = Vmk.minTouch).testTag("docEdit")) { Text(stringResource(R.string.deck_doc_edit), fontWeight = FontWeight.SemiBold) }
        if (canSlides) TextButton(onClick = onSlides, modifier = Modifier.heightIn(min = Vmk.minTouch).testTag("docAsSlides")) { Text(stringResource(R.string.deck_doc_as_slides), fontWeight = FontWeight.SemiBold) }
        TextButton(onClick = onRemove, modifier = Modifier.heightIn(min = Vmk.minTouch).testTag("docRemove")) { Text(removeLabel, color = Vmk.colors.textSecondary, fontWeight = FontWeight.SemiBold) }
    }
}

/** One half of the Script / Notes switch: a 48 dp radio-style choice that TalkBack reads as "selected". */
@Composable
private fun ModeButton(label: String, selected: Boolean, modifier: Modifier, onClick: () -> Unit) {
    val shape = RoundedCornerShape(24.dp)
    Box(
        modifier.heightIn(min = Vmk.minTouch).clip(shape).then(if (selected) Modifier.background(Vmk.gradientNow) else Modifier.border(1.dp, Vmk.colors.outline, shape))
            .selectable(selected = selected, role = Role.RadioButton, onClick = onClick).padding(horizontal = 12.dp),
        contentAlignment = Alignment.Center,
    ) { Text(label, style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.Bold, color = if (selected) Vmk.colors.onPrimary else Vmk.colors.text, maxLines = 2) }
}
