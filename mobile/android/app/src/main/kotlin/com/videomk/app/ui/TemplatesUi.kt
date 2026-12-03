package com.videomk.app.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.videomk.app.R
import com.videomk.app.core.TemplateRules
import com.videomk.app.core.TplItem
import com.videomk.app.core.TplSlot
import com.videomk.app.core.V2Rules
import com.videomk.app.core.DesignTokens
import com.videomk.app.core.ExperimentalRules
import kotlinx.coroutines.delay

/*
 * Templates on Create (docs/TEMPLATES_R387.md; the web's Templates.tsx): the quiet "Start from a template" link, the gallery sheet (a grid of cards, then the template's detail), the "Started from" strip with its
 * "Change this" rows and Remove, the dashed slot tiles, the one suggestion line and the one notes line. Pure drawing: the ComposerViewModel owns the state and every rule is in core/Templates.kt.
 * Nothing here is drawn unless the server lists templates and the Create v2 sheet is on.
 */

@Composable
internal fun templateLengthText(l: TemplateRules.Length): String = when (l) {
    TemplateRules.Length.Recording -> stringResource(R.string.tpl_len_recording)
    TemplateRules.Length.Media -> stringResource(R.string.tpl_len_media)
    TemplateRules.Length.Deck -> stringResource(R.string.tpl_len_deck)
    TemplateRules.Length.Auto -> stringResource(R.string.tpl_len_auto)
    is TemplateRules.Length.About -> stringResource(R.string.tpl_len_about, l.text)
}

@Composable
internal fun templateFieldLabel(field: String): String = stringResource(when (field) {
    "look" -> R.string.tpl_field_look; "ingredients" -> R.string.tpl_field_ingredients; "sketch_style" -> R.string.tpl_field_sketch_style; "layout" -> R.string.tpl_field_layout
    "cutout" -> R.string.tpl_field_cutout; "voice_polish" -> R.string.tpl_field_voice_polish; "aspect" -> R.string.tpl_field_aspect; "length" -> R.string.tpl_field_length
    "music" -> R.string.tpl_field_music; "captions" -> R.string.tpl_field_captions; else -> R.string.tpl_field_own_media_only
})

@Composable
private fun templateValueText(row: TemplateRules.SettingRow, aspectName: (String) -> String): String {
    val v = row.value
    return when {
        row.length != null -> templateLengthText(row.length)
        v.startsWith("aspect:") -> aspectName(v.removePrefix("aspect:"))
        row.field == "look" -> {
            val base = stringResource(when (v) { "sketchboard" -> R.string.tpl_val_sketchboard; "real" -> R.string.tpl_val_real; "cartoon" -> R.string.tpl_val_cartoon; else -> R.string.tpl_val_auto })
            val style = row.style?.let { stringResource(when (it) { "neon" -> R.string.tpl_val_neon; "paper" -> R.string.tpl_val_paper; else -> R.string.tpl_val_night }) }
            if (style != null) "$base · $style" else base
        }
        else -> stringResource(when (v) {
            "own_media" -> R.string.tpl_val_own_media; "split" -> R.string.tpl_val_split; "person" -> R.string.tpl_val_person; "key" -> R.string.tpl_val_key; "polished" -> R.string.tpl_val_polished
            "on" -> R.string.tpl_val_on; "off" -> R.string.tpl_val_off; else -> R.string.tpl_val_auto
        })
    }
}

/** "A video of you talking is needed. Nothing is charged until then." / "Fill in [audience], then create." */
@Composable
internal fun templateBlockLine(b: TemplateRules.Block): String = when (b) {
    is TemplateRules.Block.Placeholder -> stringResource(R.string.tpl_fill_in, b.token)
    is TemplateRules.Block.Slot -> if (b.have > 0 && b.need > 1) stringResource(R.string.tpl_need_more, b.slot.label, b.have, b.need) else stringResource(R.string.tpl_need_slot, b.slot.label)
}

/** The suggestion line for a local rule, in the app's language (the server's quote brings its own line). */
@Composable
internal fun templateSuggestionLine(): (String, String) -> String {
    val a1 = R.string.tpl_sug_a1; val a2 = R.string.tpl_sug_a2; val a3 = R.string.tpl_sug_a3; val t1 = R.string.tpl_sug_t1
    val context = androidx.compose.ui.platform.LocalContext.current
    return { rule, name -> context.getString(when (rule) { "A1" -> a1; "A2" -> a2; "A3" -> a3; else -> t1 }, name) }
}

// ---------------------------------------------------------------- art

/** A placeholder drawing per template id (the server's real still replaces it). Decorative: the name is next to it. Drawn, so it works in light and dark and needs no image. */
@Composable
internal fun TemplateArt(item: TplItem, modifier: Modifier = Modifier) {
    val still = item.preview.image?.takeIf { !item.preview.placeholder }
    if (still != null) { coil3.compose.AsyncImage(still, null, contentScale = ContentScale.Crop, modifier = modifier); return }
    val ink = Vmk.colors.primary; val soft = Vmk.colors.primaryContainer; val text = Vmk.colors.textSecondary
    Canvas(modifier.background(Vmk.colors.surfaceRaised)) {
        val w = size.width; val h = size.height
        fun bar(x: Float, y: Float, bw: Float, bh: Float, c: Color) = drawRoundRect(c, Offset(x * w, y * h), Size(bw * w, bh * h), CornerRadius(h * 0.03f))
        when (item.id) {
            "lightboard" -> {
                drawRect(Color(0xFF000000))
                drawCircle(Color(0xFF9AA0AA), h * 0.14f, Offset(w * 0.26f, h * 0.36f)); bar(0.12f, 0.55f, 0.28f, 0.45f, Color(0xFF9AA0AA))
                val p = Path().apply { moveTo(w * 0.52f, h * 0.7f); quadraticBezierTo(w * 0.62f, h * 0.15f, w * 0.74f, h * 0.55f); quadraticBezierTo(w * 0.82f, h * 0.8f, w * 0.92f, h * 0.3f) }
                drawPath(p, Color(0xFF39F0FF), style = Stroke(h * 0.035f, cap = StrokeCap.Round)); drawPath(p, Color(0x66FF3DDA), style = Stroke(h * 0.08f, cap = StrokeCap.Round))
            }
            "family_trip" -> {
                val cols = listOf(soft, ink.copy(alpha = 0.35f), soft, ink.copy(alpha = 0.2f), soft, ink.copy(alpha = 0.45f))
                for (i in 0 until 6) bar(0.08f + (i % 3) * 0.30f, 0.14f + (i / 3) * 0.40f, 0.26f, 0.34f, cols[i])
            }
            "slides" -> { bar(0.2f, 0.12f, 0.6f, 0.76f, Color.White); bar(0.28f, 0.22f, 0.26f, 0.1f, ink); bar(0.28f, 0.42f, 0.44f, 0.06f, Color(0xFFCBD0D8)); bar(0.28f, 0.54f, 0.44f, 0.06f, Color(0xFFCBD0D8)); bar(0.28f, 0.66f, 0.3f, 0.06f, Color(0xFFCBD0D8)) }
            "explainer" -> {
                drawRect(Color(0xFFFAF6EE))
                val p = Path().apply { moveTo(w * 0.12f, h * 0.7f); quadraticBezierTo(w * 0.28f, h * 0.15f, w * 0.46f, h * 0.55f); quadraticBezierTo(w * 0.6f, h * 0.85f, w * 0.78f, h * 0.3f) }
                drawPath(p, Color(0xFF2B2B2B), style = Stroke(h * 0.03f, cap = StrokeCap.Round)); drawCircle(Color(0xFF2B2B2B), h * 0.13f, Offset(w * 0.82f, h * 0.62f), style = Stroke(h * 0.03f))
            }
            "quick_tips" -> for (i in 0 until 3) { bar(0.14f, 0.12f + i * 0.28f, 0.12f, 0.2f, ink); bar(0.32f, 0.16f + i * 0.28f, 0.52f, 0.05f, text); bar(0.32f, 0.26f + i * 0.28f, 0.34f, 0.05f, text.copy(alpha = 0.5f)) }
            "promo" -> { bar(0.33f, 0.08f, 0.34f, 0.84f, soft); bar(0.39f, 0.16f, 0.22f, 0.32f, ink.copy(alpha = 0.5f)); bar(0.39f, 0.58f, 0.22f, 0.08f, ink) }
            else -> drawCircle(ink.copy(alpha = 0.5f), h * 0.18f, Offset(w / 2, h / 2))
        }
    }
}

// ---------------------------------------------------------------- entry, strip, tiles, lines

/** The quiet link under the prompt: opens the gallery. 48 dp tall, a real button for TalkBack. */
@Composable
internal fun TemplateStartLink(onOpen: () -> Unit, modifier: Modifier = Modifier) {
    val desc = stringResource(R.string.tpl_start_desc)
    Row(
        modifier.heightIn(min = Vmk.minTouch).clip(CircleShape).clickable(role = Role.Button, onClickLabel = desc, onClick = onOpen).padding(horizontal = Vmk.space.s, vertical = Vmk.space.s).semantics(mergeDescendants = true) { contentDescription = desc }.testTag("tplStart"),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Vmk.space.s),
    ) {
        Sparkle(size = 16.dp)
        Text(stringResource(R.string.tpl_start), style = MaterialTheme.typography.titleSmall, color = Vmk.colors.primary, modifier = Modifier.clearAndSetSemantics { })
    }
}

/** "Started from Talking head on black [Experimental]  Remove template", then "Change this" with at most three rows (each opens the settings sheet at its section). */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun TemplateStrip(item: TplItem, experimental: String, onChange: (String) -> Unit, onRemove: () -> Unit, modifier: Modifier = Modifier) {
    val shape = RoundedCornerShape(Vmk.radii.card)
    Column(modifier.fillMaxWidth().clip(shape).background(Vmk.colors.surface).padding(horizontal = Vmk.space.l, vertical = Vmk.space.s).testTag("tplStrip"), verticalArrangement = Arrangement.spacedBy(Vmk.space.xs)) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
            Sparkle(size = 16.dp)
            FlowRow(Modifier.weight(1f).semantics(mergeDescendants = true) { }, itemVerticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
                Text(stringResource(R.string.tpl_started_from, item.name), style = MaterialTheme.typography.titleSmall, color = Vmk.colors.text)
                if (item.experimental) ExperimentalTag(experimental)
            }
        }
        // R411: what it will use for sound and background, in plain words ("Music: Off · Background: Black with neon drawings")
        Text(com.videomk.app.core.TemplateRules.soundText(item), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, modifier = Modifier.fillMaxWidth().testTag("tplSoundLine"))
        // "Change this" with at most three rows, then the way out: nothing squeezes the name above, a row wraps at large text
        val change = stringResource(R.string.tpl_change_this)
        FlowRow(Modifier.fillMaxWidth().testTag("tplChange"), itemVerticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
            if (item.changeable.isNotEmpty()) Text(change, style = MaterialTheme.typography.labelMedium, color = Vmk.colors.textSecondary)
            for (f in item.changeable) {
                val label = templateFieldLabel(f)
                FixChip(label, stringResource(R.string.tpl_change_row_a11y, label), Modifier.testTag("tplChg-$f")) { onChange(f) }
            }
            TextAction(stringResource(R.string.tpl_remove), onRemove, Modifier.testTag("tplRemove"))
        }
    }
}

/** The dashed tiles for the required things not attached yet ("A video of you talking"): a tap opens the one attach control. */
@Composable
internal fun TemplateSlotTiles(slots: List<TplSlot>, onAdd: () -> Unit, modifier: Modifier = Modifier) {
    if (slots.isEmpty()) return
    val line = Vmk.colors.outline
    Column(modifier.fillMaxWidth().testTag("tplSlots"), verticalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
        for (s in slots) {
            val desc = stringResource(R.string.tpl_slot_add, s.label)
            Row(
                Modifier.fillMaxWidth().heightIn(min = 56.dp).clip(RoundedCornerShape(Vmk.radii.card)).clickable(role = Role.Button, onClickLabel = desc, onClick = onAdd)
                    .drawBehind { drawRoundRect(line, cornerRadius = CornerRadius(Vmk.radii.card.toPx()), style = Stroke(1.5.dp.toPx(), pathEffect = PathEffect.dashPathEffect(floatArrayOf(14f, 10f)))) }
                    .padding(horizontal = Vmk.space.l, vertical = Vmk.space.s).semantics(mergeDescendants = true) { contentDescription = desc }.testTag("tplSlot-${s.id}"),
                verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Vmk.space.m),
            ) {
                Icon(Sym.AddPhotoAlternate, null, tint = Vmk.colors.primary, modifier = Modifier.size(22.dp))
                Text(s.label, style = MaterialTheme.typography.bodyLarge, color = Vmk.colors.text, modifier = Modifier.clearAndSetSemantics { })
            }
        }
    }
}

/** The one suggestion line: "Looks like a presentation. Use Slides to video?  Use  No thanks". A polite status that never takes focus and applies nothing until Use is tapped. */
@Composable
internal fun TemplateSuggestionLine(line: String, onUse: () -> Unit, onNo: () -> Unit, modifier: Modifier = Modifier) {
    val shape = RoundedCornerShape(Vmk.radii.card)
    val large = isLargeText()
    val words: @Composable (Modifier) -> Unit = { m -> Text(line, style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.text, modifier = m.semantics { liveRegion = LiveRegionMode.Polite }) }
    val actions: @Composable () -> Unit = {
        TextAction(stringResource(R.string.tpl_sug_use), onUse, Modifier.testTag("tplSugUse"))
        TextAction(stringResource(R.string.tpl_sug_no), onNo, Modifier.testTag("tplSugNo"), color = Vmk.colors.textSecondary)
    }
    val body = modifier.fillMaxWidth().clip(shape).background(Vmk.colors.surface).padding(horizontal = Vmk.space.l, vertical = Vmk.space.xs).testTag("tplSuggest")
    if (large) Column(body) { words(Modifier.padding(top = Vmk.space.s)); Row(horizontalArrangement = Arrangement.spacedBy(Vmk.space.s)) { actions() } }
    else Row(body, verticalAlignment = Alignment.CenterVertically) { words(Modifier.weight(1f).padding(vertical = Vmk.space.s)); actions() }
}

/** One quiet line: a server note such as `template_hard_kept`, what is missing (a block) or a refusal. */
@Composable
internal fun TemplateNoteLine(text: String, tag: String, modifier: Modifier = Modifier) {
    Text(text, style = MaterialTheme.typography.bodySmall, color = Vmk.colors.text, modifier = modifier.fillMaxWidth().semantics { liveRegion = LiveRegionMode.Polite }.testTag(tag))
}

/**
 * Everything the Create dock shows about templates except the gallery: the strip, the dashed slot tiles, what is missing, the server's note, a refusal and the one suggestion (600 ms after typing stops).
 * [onAddMedia] opens the one attach control; [onOpenSheet] opens the settings sheet (Change this); [offeredLink] draws the quiet "Start from a template" link.
 */
@Composable
internal fun TemplateDock(composer: ComposerViewModel, offeredLink: Boolean, onOpenGallery: () -> Unit, onAddMedia: () -> Unit, onChange: (String) -> Unit, modifier: Modifier = Modifier) {
    val caps = composer.templatesCaps ?: return
    val item = composer.templateItem
    val haptics = rememberHaptics()
    var typed by remember { mutableStateOf("") }
    LaunchedEffect(composer.text) { delay(600L); typed = composer.text }
    val changed = V2Rules.changedCount(composer.options, composer.v2Ready())
    val uploading = composer.loading > 0 || composer.clips.any { !it.ready && it.phase !is com.videomk.app.core.ClipPhase.Failed }
    val lineOf = templateSuggestionLine()
    val sug = if (item == null) composer.templateSuggestion(typed, changed, uploading, lineOf) else null
    Column(modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
        if (item != null) {
            TemplateStrip(item, ExperimentalRules.label(composer.caps.experimentalLooks), onChange = onChange, onRemove = { haptics.play(DesignTokens.Haptic.Selection); composer.removeTemplate() })
            TemplateSlotTiles(composer.templateEmptySlots, onAddMedia)
            composer.templateBlock?.let { TemplateNoteLine(templateBlockLine(it), "tplBlock") }
            val note = composer.quoteView.result?.template?.line ?: composer.templateNote
            note?.let { TemplateNoteLine(it, "tplNote") }
        }
        composer.templateError?.let { TemplateNoteLine(it, "tplError") }
        sug?.let { (id, line) ->
            val it = caps.find(id)
            if (it != null) TemplateSuggestionLine(line, onUse = { haptics.play(DesignTokens.Haptic.Selection); composer.chooseTemplate(it) }, onNo = { haptics.play(DesignTokens.Haptic.Selection); composer.dismissTemplateSuggestion(id) })
        }
        if (item == null && offeredLink && sug == null) TemplateStartLink(onOpenGallery)
    }
}

// ---------------------------------------------------------------- the gallery

/** The gallery: a grid of cards (real buttons whose name is the template and its promise), then the detail of the one tapped (what you need, what it sets, an example, Use this template). */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun TemplateGallerySheet(items: List<TplItem>, experimental: String, aspectName: (String) -> String, onUse: (TplItem) -> Unit, onDismiss: () -> Unit) {
    var openId by remember { mutableStateOf<String?>(null) }
    val item = items.firstOrNull { it.id == openId }
    PickerSheet(item?.name ?: stringResource(R.string.tpl_gallery_title), "tplSheet", "tplDone", onDismiss) { close ->
        if (item == null) {
            Column(verticalArrangement = Arrangement.spacedBy(Vmk.space.m)) {
                Text(stringResource(R.string.tpl_gallery_intro), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary)
                val columns = if (isLargeText()) 1 else 2
                Column(Modifier.fillMaxWidth().selectableGroup().testTag("tplGrid"), verticalArrangement = Arrangement.spacedBy(Vmk.space.m)) {
                    for (row in items.chunked(columns)) Row(horizontalArrangement = Arrangement.spacedBy(Vmk.space.m)) {
                        for (i in row) TemplateCard(i, experimental, Modifier.weight(1f)) { openId = i.id }
                        repeat(columns - row.size) { androidx.compose.foundation.layout.Spacer(Modifier.weight(1f)) }
                    }
                }
            }
        } else TemplateDetail(item, experimental, aspectName, onUse = { onUse(item); close() }, onBack = { openId = null }, onCancel = close)
    }
}

@Composable
private fun TemplateCard(item: TplItem, experimental: String, modifier: Modifier, onOpen: () -> Unit) {
    val haptics = rememberHaptics()
    val spoken = listOfNotNull(stringResource(R.string.tpl_card_a11y, item.name, item.promise), if (item.experimental) experimental else null).joinToString(", ")
    Column(
        modifier.clip(RoundedCornerShape(Vmk.radii.card)).background(Vmk.colors.surfaceRaised).clickable(role = Role.Button) { haptics.play(DesignTokens.Haptic.Selection); onOpen() }
            .semantics(mergeDescendants = true) { contentDescription = spoken }.padding(Vmk.space.s).testTag("tplCard-${item.id}"),
        verticalArrangement = Arrangement.spacedBy(Vmk.space.s),
    ) {
        TemplateArt(item, Modifier.fillMaxWidth().aspectRatio(1.6f).clip(RoundedCornerShape(Vmk.radii.thumb)))
        Column(Modifier.clearAndSetSemantics { }.padding(horizontal = Vmk.space.xs), verticalArrangement = Arrangement.spacedBy(2.dp)) {
            FlowRow(itemVerticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Vmk.space.s), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                Text(item.name, style = MaterialTheme.typography.titleSmall, color = Vmk.colors.text)
                if (item.experimental) ExperimentalTag(experimental)
            }
            Text(item.promise, style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, maxLines = 4, overflow = TextOverflow.Ellipsis)
        }
    }
}

@Composable
private fun TemplateDetail(item: TplItem, experimental: String, aspectName: (String) -> String, onUse: () -> Unit, onBack: () -> Unit, onCancel: () -> Unit) {
    val rows = remember(item) { TemplateRules.rows(item) }
    Column(Modifier.fillMaxWidth().testTag("tplDetail"), verticalArrangement = Arrangement.spacedBy(Vmk.space.m)) {
        TextAction(stringResource(R.string.tpl_back), onBack, Modifier.testTag("tplBack"))
        Box(Modifier.fillMaxWidth()) {
            TemplateArt(item, Modifier.fillMaxWidth().aspectRatio(1.9f).clip(RoundedCornerShape(Vmk.radii.card)))
            Text(
                stringResource(if (item.preview.placeholder) R.string.tpl_preview_soon else R.string.tpl_preview_badge), style = MaterialTheme.typography.labelSmall, color = Vmk.colors.text,
                modifier = Modifier.align(Alignment.TopStart).padding(Vmk.space.s).clip(CircleShape).background(Vmk.colors.surface).padding(horizontal = Vmk.space.s, vertical = 2.dp),
            )
        }
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
            Text(item.promise, style = MaterialTheme.typography.bodyLarge, color = Vmk.colors.text, modifier = Modifier.weight(1f, fill = false))
            if (item.experimental) ExperimentalTag(experimental)
        }
        PrimaryButton(stringResource(R.string.tpl_use), onUse, Modifier.testTag("tplUse"))
        Overline(stringResource(R.string.tpl_you_need))
        Column(Modifier.testTag("tplNeeds"), verticalArrangement = Arrangement.spacedBy(Vmk.space.xs)) {
            for (s in item.slots.filter { it.kind != "number" }) Text("• " + if (s.required) s.label else stringResource(R.string.tpl_slot_optional, s.label), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.text)
        }
        if (rows.isNotEmpty()) {
            Overline(stringResource(R.string.tpl_it_sets))
            Column(Modifier.testTag("tplSets"), verticalArrangement = Arrangement.spacedBy(Vmk.space.xs)) {
                for (r in rows) {
                    val label = templateFieldLabel(r.field); val value = templateValueText(r, aspectName)
                    Row(Modifier.fillMaxWidth().heightIn(min = 32.dp).semantics(mergeDescendants = true) { contentDescription = "$label: $value" }, verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Vmk.space.m)) {
                        Text(label, style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary, modifier = Modifier.weight(1f).clearAndSetSemantics { })
                        Text(value, style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.text, textAlign = androidx.compose.ui.text.style.TextAlign.End, modifier = Modifier.weight(1.4f).clearAndSetSemantics { })
                    }
                }
            }
        }
        Text(stringResource(R.string.tpl_change_note), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary)
        if (item.scaffold.isNotBlank()) {
            Overline(stringResource(R.string.tpl_example))
            Text("“${item.scaffold}”", style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary, modifier = Modifier.testTag("tplExample"))
        }
        TonalButton(stringResource(R.string.tpl_cancel), onCancel, Modifier.fillMaxWidth().testTag("tplCancel"), fill = true)
    }
}

// ---------------------------------------------------------------- settings sheet rows

/** The top of the Video settings sheet while a template is chosen: "Started from X" and "Reset to the template". */
@Composable
internal fun TemplateSheetTop(item: TplItem, onReset: () -> Unit, modifier: Modifier = Modifier) {
    Row(modifier.fillMaxWidth().testTag("tplTop"), verticalAlignment = Alignment.CenterVertically) {
        Text(stringResource(R.string.tpl_started_from, item.name), style = MaterialTheme.typography.titleSmall, color = Vmk.colors.text, modifier = Modifier.weight(1f).semantics { heading() })
        TextAction(stringResource(R.string.tpl_reset), onReset, Modifier.testTag("tplReset"))
    }
}

/**
 * A switch row with the small Experimental tag beside its title (Polish my voice, Soften skin), at least 56 dp, the whole row is the target. [nested]: the sub-switch under Polish (indented).
 * TalkBack reads the title, "Experimental", the one line and On or Off.
 */
@Composable
internal fun ExperimentalSwitchRow(title: String, hint: String, checked: Boolean, onChange: (Boolean) -> Unit, tag: String, modifier: Modifier = Modifier, experimental: String? = null, nested: Boolean = false, icon: androidx.compose.ui.graphics.vector.ImageVector? = null) {
    val on = stringResource(R.string.create_state_on); val off = stringResource(R.string.create_state_off)
    Row(
        modifier.fillMaxWidth().heightIn(min = 56.dp).clip(RoundedCornerShape(Vmk.radii.thumb)).let { if (nested) it.padding(start = Vmk.space.xl) else it }
            .clickable(role = Role.Switch) { onChange(!checked) }.semantics(mergeDescendants = true) { stateDescription = if (checked) on else off }
            .padding(horizontal = Vmk.space.l, vertical = Vmk.space.s).testTag(tag),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Vmk.space.m),
    ) {
        if (icon != null) Icon(icon, null, tint = Vmk.colors.textSecondary, modifier = Modifier.size(22.dp))
        Column(Modifier.weight(1f)) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
                Text(title, style = MaterialTheme.typography.bodyLarge, color = Vmk.colors.text, modifier = Modifier.weight(1f, fill = false))
                if (experimental != null) ExperimentalTag(experimental)
            }
            Text(hint, style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary)
        }
        androidx.compose.material3.Switch(checked, onCheckedChange = null, colors = vmkSwitchColors())
    }
}
