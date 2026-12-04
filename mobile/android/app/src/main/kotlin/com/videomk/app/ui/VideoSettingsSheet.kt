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
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Text
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.layout.onGloballyPositioned
import androidx.compose.ui.layout.positionInParent
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.disabled
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.semantics.testTagsAsResourceId
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.videomk.app.R
import com.videomk.app.core.AutoLength
import com.videomk.app.core.CreatePlatforms
import com.videomk.app.core.DeckState
import com.videomk.app.core.DesignTokens
import com.videomk.app.core.ExperimentalRules
import com.videomk.app.core.LookOption
import com.videomk.app.core.LookRules
import com.videomk.app.core.OptionsRules
import com.videomk.app.core.TemplateRules
import com.videomk.app.core.V2Choice
import com.videomk.app.core.V2Rules
import com.videomk.app.core.VideoLook
import com.videomk.app.core.displayName
import kotlinx.coroutines.launch

/*
 * R362 / R363 Alt A: ONE chip on Create and ONE Video settings sheet (docs/CREATE_UX_R362.md). Sections in this order: Look, Your recording (only with a video attached), Size and length,
 * Sound, Extras. A control that cannot change the video is hidden; one blocked by something the person can fix is dimmed with the reason spoken. No credit number anywhere here:
 * 4K, cut-out and dubbing say "uses more credits" and the number is only on the countdown card (R340). All rules live in core/CreateSettingsV2.kt.
 */

/** The one line the chip says: "Shorts · about 30 s", "YouTube · 2 min · Sketch neon", "Shorts · about 30 s · Mix paper · 2 changed". */
@Composable
internal fun v2SummaryText(composer: ComposerViewModel): String {
    val caps = composer.caps
    val o = composer.options
    val deck = composer.deckState
    val auto = composer.autoOn
    val length = when {
        o.useSuggestedLength && deck is DeckState.Ready -> stringResource(R.string.deck_suggested)
        auto -> AutoLength.menuDetail(composer.quoteView.result) ?: stringResource(R.string.len_auto)
        else -> com.videomk.app.core.Lengths.short(o.minutes)
    }
    val own = composer.attached.photos
    val tile = composer.tile
    // a template is chosen: "Talking head on black · about 30 s · 2 changed" (the length stays the template's until the person picks one; "N changed" counts what the PERSON changed)
    composer.templateItem?.let { item ->
        val touchedN = o.template?.touched?.size ?: 0
        val len = if (o.template?.touched?.contains("length") == true) length else templateLengthText(TemplateRules.length(item.text("length")))
        return V2Rules.summary(item.name, len, null, if (touchedN > 0) pluralStringResource(R.plurals.v2_chip_changed, touchedN, touchedN) else null)
    }
    val styleLabel = o.v2.sketchStyle?.let { id -> caps.v2.sketchStyle?.options?.firstOrNull { it.id == id }?.label ?: styleFallback(id) }
    val look = V2Rules.lookPart(tile, tileLabel(tile), styleLabel.takeIf { V2Rules.showsStyle(o.lookChoice, o.v2, caps.v2, own) })
    val ready = composer.v2Ready()
    val n = V2Rules.changedCount(o, ready) + soundChanged(composer) + (if (!o.brandOn && caps.brand?.exists == true) 1 else 0)   // 4 Dec 2026: Voice, Mood and Pace count once each; "Use my brand" off counts
    val changed = if (n > 0) pluralStringResource(R.plurals.v2_chip_changed, n, n) else null
    return V2Rules.summary(platformPillValue(o, caps), length, look, changed)
}

@Composable private fun tileLabel(t: V2Rules.Tile): String = stringResource(when (t) { V2Rules.Tile.Auto -> R.string.v2_tile_auto; V2Rules.Tile.Real -> R.string.v2_tile_real; V2Rules.Tile.Sketch -> R.string.v2_tile_sketch; V2Rules.Tile.Mix -> R.string.v2_tile_mix; V2Rules.Tile.Cartoon -> R.string.v2_tile_cartoon })
@Composable private fun styleFallback(id: String): String = stringResource(when (id) { "night" -> R.string.v2_style_night; "neon" -> R.string.v2_style_neon; else -> R.string.v2_style_paper })

/** The chip on Create: options icon, the live summary (two lines at most, the platform name is never cut), chevron. 48 dp tall at least; one sheet opens. */
@Composable
internal fun SummaryChip(summary: String, enabled: Boolean, onClick: () -> Unit, modifier: Modifier = Modifier) {
    val desc = stringResource(R.string.v2_chip_desc, V2Rules.spoken(summary))
    val shape = RoundedCornerShape(Vmk.radii.card)
    Row(
        modifier.fillMaxWidth().heightIn(min = 48.dp).clip(shape).background(Vmk.colors.surfaceRaised).border(1.dp, Vmk.colors.outline, shape)
            .clickable(enabled = enabled, role = Role.Button, onClickLabel = stringResource(R.string.v2_chip_label), onClick = onClick)
            .padding(horizontal = Vmk.space.l, vertical = Vmk.space.s).semantics(mergeDescendants = true) { contentDescription = desc }.testTag("summaryChip"),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Vmk.space.m),
    ) {
        Icon(Sym.Tune, null, tint = Vmk.colors.primary, modifier = Modifier.size(20.dp))
        Text(summary, style = MaterialTheme.typography.titleSmall, color = Vmk.colors.text, maxLines = 2, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f).clearAndSetSemantics { }.testTag("summaryText"))
        val rtl = androidx.compose.ui.platform.LocalLayoutDirection.current == androidx.compose.ui.unit.LayoutDirection.Rtl
        Icon(Sym.ChevronRight, null, tint = Vmk.colors.textSecondary, modifier = Modifier.size(20.dp).graphicsLayer { scaleX = if (rtl) -1f else 1f })
    }
}

/** One choice among a few, or one ingredient among several: a pill, chosen = tonal fill + tick (never colour alone). [dim]: shown, cannot be changed, its reason is spoken. */
@Composable
private fun V2Chip(label: String, selected: Boolean, role: Role, modifier: Modifier = Modifier, dim: String? = null, tag: String? = null, trailing: String? = null, onClick: () -> Unit) {
    val haptics = rememberHaptics()
    val selectedWord = stringResource(R.string.v2_state_selected)
    val dimmedSpoken = dim?.let { stringResource(R.string.v2_ing_dimmed_desc, label, it) }
    val spoken = if (dimmedSpoken != null) dimmedSpoken else listOfNotNull(label, if (selected) selectedWord else null, trailing).joinToString(", ")
    Box(
        modifier.heightIn(min = Vmk.minTouch).clip(CircleShape).alpha(if (dim != null) 0.4f else 1f)
            .let { m -> if (role == Role.Checkbox) m.toggleable(value = selected, role = role) { haptics.play(DesignTokens.Haptic.Selection); onClick() } else m.selectable(selected = selected, role = role) { haptics.play(DesignTokens.Haptic.Selection); onClick() } }
            .semantics { contentDescription = spoken; if (dim != null) disabled() }.then(if (tag != null) Modifier.testTag(tag) else Modifier),
        contentAlignment = Alignment.Center,
    ) {
        Row(
            Modifier.heightIn(min = Vmk.iconButton).clip(CircleShape).background(if (selected) Vmk.colors.primaryContainer else Vmk.colors.surfaceRaised).padding(horizontal = Vmk.space.l, vertical = Vmk.space.s),
            verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            if (selected) Icon(Sym.Check, null, tint = Vmk.colors.primary, modifier = Modifier.size(18.dp))
            Text(label, style = MaterialTheme.typography.labelLarge, color = if (selected) Vmk.colors.primary else Vmk.colors.text, maxLines = 2, overflow = TextOverflow.Ellipsis)
            if (trailing != null) PlanTag(trailing)
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class, androidx.compose.ui.ExperimentalComposeUiApi::class, ExperimentalLayoutApi::class)
@Composable
fun VideoSettingsSheet(composer: ComposerViewModel, onOpenCast: () -> Unit, onDismiss: () -> Unit) {
    val caps = composer.caps
    val o = composer.options
    val state = rememberModalBottomSheetState(skipPartiallyExpanded = true)
    val scope = rememberCoroutineScope()
    val context = LocalContext.current
    val still = reduceMotion(context)
    val view = LocalView.current
    val close: () -> Unit = { scope.launch { runCatching { state.hide() } }.invokeOnCompletion { onDismiss() } }
    val scroll = rememberScrollState()
    val offsets = remember { mutableStateMapOf<String, Int>() }
    val own = composer.attached.photos
    val video = composer.videoCount > 0
    val tile = composer.tile
    val summary = v2SummaryText(composer)
    val showRecording = video
    val player = rememberSamplePlayer()   // ONE sample player for the sheet (stops when the sheet closes or the app is left)
    // "Change this" of a template opens the sheet at the section of that setting (once the sections are laid out)
    val jump = composer.templateJump
    LaunchedEffect(jump) {
        if (jump != null) { kotlinx.coroutines.delay(300); offsets[jump]?.let { y -> if (still) scroll.scrollTo(y) else scroll.animateScrollTo(y) }; composer.templateJump = null }
    }
    ModalBottomSheet(
        onDismissRequest = onDismiss, sheetState = state,
        shape = RoundedCornerShape(topStart = Vmk.radii.sheet, topEnd = Vmk.radii.sheet), containerColor = Vmk.colors.surface,
    ) {
        Column(Modifier.fillMaxWidth().navigationBarsPadding().semantics { if (com.videomk.app.BuildConfig.DEBUG) testTagsAsResourceId = true }.testTag("videoSettingsSheet")) {
            SheetHeader(stringResource(R.string.v2_title), close, Modifier.padding(horizontal = Vmk.space.sheet), closeTag = "videoSettingsDone", closeLabel = stringResource(R.string.common_done))
            // the live summary line (polite): what the chip will say
            Text(stringResource(R.string.v2_summary_live, summary), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, maxLines = 3, overflow = TextOverflow.Ellipsis,
                modifier = Modifier.fillMaxWidth().padding(horizontal = Vmk.space.sheet).semantics { liveRegion = LiveRegionMode.Polite }.testTag("settingsSummary"))
            // jump chips: Look, Recording (only with a video), Size, Sound, Extras
            FlowRow(Modifier.fillMaxWidth().padding(horizontal = Vmk.space.sheet).padding(top = Vmk.space.s), horizontalArrangement = Arrangement.spacedBy(Vmk.space.s), verticalArrangement = Arrangement.spacedBy(0.dp)) {
                val jumps = buildList {
                    add("look" to R.string.v2_jump_look); if (showRecording) add("recording" to R.string.v2_jump_recording)
                    add("size" to R.string.v2_jump_size); add("sound" to R.string.v2_jump_sound); add("extras" to R.string.v2_jump_extras)
                }
                for ((key, res) in jumps) JumpChip(stringResource(res), Modifier.testTag("jump-$key")) {
                    val y = offsets[key] ?: return@JumpChip
                    scope.launch { if (still) scroll.scrollTo(y) else scroll.animateScrollTo(y) }
                }
            }
            composer.templateItem?.let { item -> TemplateSheetTop(item, onReset = { composer.resetToTemplate(); view.announceForAccessibility(com.videomk.app.core.Txt.s(R.string.tpl_reset)) }, modifier = Modifier.padding(horizontal = Vmk.space.sheet)) }
            Column(Modifier.weight(1f, fill = false).verticalScroll(scroll).padding(horizontal = Vmk.space.sheet).padding(top = Vmk.space.m, bottom = Vmk.space.xxl), verticalArrangement = Arrangement.spacedBy(Vmk.space.xl)) {
                // ---- Look
                Column(Modifier.onGloballyPositioned { offsets["look"] = it.positionInParent().y.toInt() }, verticalArrangement = Arrangement.spacedBy(Vmk.space.m)) { LookSection(composer, tile, own, onOpenCast) }
                // ---- Your recording
                if (showRecording) Column(Modifier.onGloballyPositioned { offsets["recording"] = it.positionInParent().y.toInt() }, verticalArrangement = Arrangement.spacedBy(Vmk.space.m)) { RecordingSection(composer, own) }
                // ---- Size and length
                Column(Modifier.onGloballyPositioned { offsets["size"] = it.positionInParent().y.toInt() }, verticalArrangement = Arrangement.spacedBy(Vmk.space.m)) { SizeSection(composer) }
                // ---- Sound
                Column(Modifier.onGloballyPositioned { offsets["sound"] = it.positionInParent().y.toInt() }, verticalArrangement = Arrangement.spacedBy(Vmk.space.m)) { SoundSection(composer, video, player) }
                // ---- Extras
                Column(Modifier.onGloballyPositioned { offsets["extras"] = it.positionInParent().y.toInt() }, verticalArrangement = Arrangement.spacedBy(Vmk.space.m)) {
                    ExtrasSection(composer)
                }
            }
        }
    }
}

@Composable
private fun JumpChip(label: String, modifier: Modifier, onClick: () -> Unit) {
    Box(modifier.heightIn(min = Vmk.minTouch).clip(CircleShape).clickable(role = Role.Button, onClick = onClick).semantics { contentDescription = label }, contentAlignment = Alignment.Center) {
        Text(label, style = MaterialTheme.typography.labelLarge, color = Vmk.colors.primary, modifier = Modifier.heightIn(min = 36.dp).clip(CircleShape).background(Vmk.colors.primaryContainer).padding(horizontal = Vmk.space.l, vertical = 8.dp).clearAndSetSemantics { })
    }
}

// ---- Look

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun LookSection(composer: ComposerViewModel, tile: V2Rules.Tile, own: Boolean, onOpenCast: () -> Unit) {
    val caps = composer.caps
    val o = composer.options
    val picker = caps.lookPicker
    val view = LocalView.current
    val haptics = rememberHaptics()
    Overline(stringResource(R.string.v2_sec_look))
    composer.capsNotice?.let { n -> CapsLine(n, onTryAgain = composer::retryCapabilities) }
    if (picker != null) {
        val tiles = LookRules.tiles(picker, composer.lookAttached)
        fun tileOf(id: String) = tiles.firstOrNull { it.id == id }
        val ing = caps.v2.ingredients
        val mixOk = ing != null && ing.mixAvailable && tileOf("real")?.locked == false && tileOf("whiteboard")?.locked == false && ing.option(V2Rules.SKETCH)?.available != false
        val entries = buildList {
            tileOf("auto")?.let { add(V2Rules.Tile.Auto to it) }
            tileOf("real")?.let { add(V2Rules.Tile.Real to it) }
            tileOf("whiteboard")?.let { add(V2Rules.Tile.Sketch to it) }
            if (ing != null && tileOf("real") != null && tileOf("whiteboard") != null) add(V2Rules.Tile.Mix to (tileOf("real")!!))
            tileOf("cartoon")?.let { add(V2Rules.Tile.Cartoon to it) }
        }
        val large = isLargeText()
        val experimental = caps.experimentalLooks
        val mixTag = ing?.mixExperimental == true
        val onPick: (V2Rules.Tile, Boolean) -> Unit = { t, dimmed ->
            haptics.play(DesignTokens.Haptic.Selection)
            if (!dimmed) composer.pickTile(t)?.let { view.announceForAccessibility(it) }
        }
        @Composable fun one(t: V2Rules.Tile, base: LookRules.Tile, modifier: Modifier) {
            val label = tileLabel(t)
            val dimmed = base.locked || (t == V2Rules.Tile.Mix && !mixOk)
            val tag = ExperimentalRules.LOOK_TAGS_SHOWN && ((t == V2Rules.Tile.Cartoon && ExperimentalRules.isExperimental(experimental, "cartoon")) || (t == V2Rules.Tile.Mix && mixTag))   // R511: no chip
            val option = if (t == V2Rules.Tile.Mix) LookOption("mix", label) else base.option.copy(label = label)
            val note = stringResource(when (t) { V2Rules.Tile.Auto -> R.string.v2_note_auto; V2Rules.Tile.Real -> R.string.v2_note_real; V2Rules.Tile.Sketch -> R.string.v2_note_sketch; V2Rules.Tile.Mix -> R.string.v2_note_mix; V2Rules.Tile.Cartoon -> R.string.v2_note_cartoon })
            V2Tile(option, label, selected = tile == t, dimmed = dimmed, reason = if (t == V2Rules.Tile.Mix && !mixOk) stringResource(R.string.v2_mix_dimmed_desc) else LookRules.reason(base), experimental = if (tag) ExperimentalRules.label(experimental) else null, row = large, modifier = modifier.testTag("v2Tile-${t.id}"), note = note) { onPick(t, dimmed) }
        }
        Column(Modifier.selectableGroup(), verticalArrangement = Arrangement.spacedBy(Vmk.space.m)) {
            if (large) for ((t, b) in entries) one(t, b, Modifier.fillMaxWidth())
            else for (group in entries.chunked(3)) Row(horizontalArrangement = Arrangement.spacedBy(Vmk.space.m)) {
                for ((t, b) in group) one(t, b, Modifier.weight(1f))
                repeat(3 - group.size) { androidx.compose.foundation.layout.Spacer(Modifier.weight(1f)) }
            }
        }
        // one line under the tiles that says what the choice means (polite live region, so TalkBack hears a change)
        val line = when (tile) {
            V2Rules.Tile.Auto -> stringResource(R.string.v2_note_auto); V2Rules.Tile.Real -> stringResource(R.string.v2_note_real); V2Rules.Tile.Sketch -> stringResource(R.string.v2_note_sketch)
            V2Rules.Tile.Mix -> stringResource(R.string.v2_note_mix); V2Rules.Tile.Cartoon -> stringResource(R.string.v2_note_cartoon)
        }
        Text(line, style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, modifier = Modifier.fillMaxWidth().semantics { liveRegion = LiveRegionMode.Polite }.testTag("v2LookNote"))
        if (ing != null && entries.any { it.first == V2Rules.Tile.Mix } && !mixOk) Text(stringResource(R.string.v2_mix_unavailable), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, modifier = Modifier.testTag("v2MixUnavailable"))
        if (ExperimentalRules.LOOK_TAGS_SHOWN && tile == V2Rules.Tile.Mix && ing?.mixExperimental == true) ing.mixNote?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, modifier = Modifier.fillMaxWidth().semantics { liveRegion = LiveRegionMode.Polite }.testTag("v2MixNote")) }
        ExperimentalLine(o.lookChoice.look, picker, experimental, Modifier.testTag("v2ExperimentalLine"))
        // Cartoon with a length under its minimum moves the length and says so ("Length changed to 45 s. Cartoon needs 45 s or more.")
        composer.lookNotice?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = Vmk.colors.text, modifier = Modifier.fillMaxWidth().semantics { liveRegion = LiveRegionMode.Polite }.testTag("lookNotice")) }
        // ingredients: under Real, Sketch and Mix (hidden under Auto and Cartoon)
        if (ing != null && (tile == V2Rules.Tile.Real || tile == V2Rules.Tile.Sketch || tile == V2Rules.Tile.Mix)) IngredientsBlock(composer, ing, own)
        if (tile == V2Rules.Tile.Cartoon && composer.lookHasCast) {
            val spoken = LookRules.castSpoken(o.lookChoice, picker)
            VmkGroup(onSheet = true) { VmkRow(stringResource(R.string.looks_cast), Modifier.testTag("v2Characters"), icon = Sym.Person, value = spoken, trailing = Sym.ChevronRight, onClick = onOpenCast, onClickLabel = stringResource(R.string.looks_cast)) }
        }
        BackdropTiles(composer)   // R485/R511: the Background picture, right under Characters (draws nothing unless the server offers it)
        // the older server rows for how it looks: Colors and Background (hidden where the look cannot show them)
        val sections = OptionsRules.sections(o.lookChoice, caps, composer.attached)
        if (sections.colors) ColorsBlock(composer)
        if (sections.background) BackgroundBlock(composer)   // R511: "Moving background" (a phrase for the animated background), never confused with the Background picture above
    } else {
        // an older server: no look picker; the Colors the server always had
        ColorsBlock(composer)
        caps.looks?.takeIf { it.hasStyleChoice }?.let { looks ->
            FlowRow(horizontalArrangement = Arrangement.spacedBy(Vmk.space.s), verticalArrangement = Arrangement.spacedBy(Vmk.space.s), modifier = Modifier.fillMaxWidth().selectableGroup().testTag("styleChips")) {
                for (st in looks.styles.filter { it.available }) V2Chip(st.label, o.style == st.id, Role.RadioButton, tag = "style-${st.id}") { composer.updateOptions(o.copy(style = st.id)) }
            }
        }
    }
}

@Composable
private fun V2Tile(option: LookOption, label: String, selected: Boolean, dimmed: Boolean, reason: String?, experimental: String?, row: Boolean, modifier: Modifier, note: String, onClick: () -> Unit) {
    val spoken = listOfNotNull(label, if (dimmed) null else note, experimental, reason.takeIf { dimmed }, if (selected) stringResource(R.string.v2_state_selected) else null).joinToString(", ")
    val body = modifier.let { m -> if (dimmed) m.alpha(0.4f).clickable(role = Role.RadioButton, onClick = onClick).semantics(mergeDescendants = true) { contentDescription = spoken; disabled() }
        else m.selectable(selected = selected, role = Role.RadioButton, onClick = onClick).semantics(mergeDescendants = true) { contentDescription = spoken } }
    val words: @Composable () -> Unit = {
        Column(Modifier.clearAndSetSemantics { }, verticalArrangement = Arrangement.spacedBy(2.dp)) {
            // R511: the label owns its line (one line, never broken mid-word: "Cart / oon" beside the chip on a 360 dp Samsung); a chip, when shown, goes on its own line below
            Text(label, style = MaterialTheme.typography.titleSmall, color = Vmk.colors.text, maxLines = 1, softWrap = false, overflow = TextOverflow.Ellipsis)
            if (experimental != null) ExperimentalTag(experimental)
        }
    }
    if (row) Row(body.heightIn(min = Vmk.minTouch), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Vmk.space.l)) { LookPicture(option, selected, row = true, Modifier.size(96.dp, 60.dp)); Box(Modifier.weight(1f)) { words() } }
    else Column(body, verticalArrangement = Arrangement.spacedBy(Vmk.space.s)) { LookPicture(option, selected, row = false, Modifier.fillMaxWidth().aspectRatio(1.4f)); words() }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun IngredientsBlock(composer: ComposerViewModel, ing: com.videomk.app.core.IngredientCaps, own: Boolean) {
    val caps = composer.caps
    val o = composer.options
    val view = LocalView.current
    val on = V2Rules.effective(o.lookChoice, o.v2, caps.v2, own)
    var blocked by remember { mutableStateOf<V2Rules.Toggle.Blocked?>(null) }
    val lastS = stringResource(R.string.v2_ing_last); val needS = stringResource(R.string.v2_ing_need_media); val lockedS = stringResource(R.string.v2_ing_locked)
    fun say(b: V2Rules.Toggle.Blocked?): String? = when (b) { V2Rules.Toggle.Blocked.Last -> lastS; V2Rules.Toggle.Blocked.NeedMedia -> needS; V2Rules.Toggle.Blocked.Locked -> lockedS; else -> null }
    val blockedText = say(blocked)
    Column(verticalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
        Overline(ing.title ?: stringResource(R.string.v2_ing_title))
        FlowRow(Modifier.fillMaxWidth().testTag("v2Ingredients"), horizontalArrangement = Arrangement.spacedBy(Vmk.space.s), verticalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
            for (opt in ing.options.filter { it.id in V2Rules.ALL }) {
                val needsMedia = opt.id == V2Rules.OWN_MEDIA && !own
                val dim = when { !opt.available -> stringResource(R.string.v2_mix_unavailable); needsMedia -> stringResource(R.string.v2_ing_need_media); else -> null }
                val label = opt.label.ifBlank { stringResource(when (opt.id) { V2Rules.STOCK_VIDEO -> R.string.v2_ing_stock_video; V2Rules.STOCK_PHOTO -> R.string.v2_ing_stock_photo; V2Rules.OWN_MEDIA -> R.string.v2_ing_own_media; else -> R.string.v2_ing_sketch }) }
                V2Chip(label, opt.id in on, Role.Checkbox, dim = dim, tag = "v2Ing-${opt.id}") {
                    val r = composer.toggleIngredient(opt.id)
                    blocked = r
                    say(r)?.let { view.announceForAccessibility(it) }
                }
            }
        }
        (blockedText)?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = Vmk.colors.text, modifier = Modifier.fillMaxWidth().semantics { liveRegion = LiveRegionMode.Polite }.testTag("v2IngNote")) }
        ing.note?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary) }
        if (V2Rules.showsStyle(o.lookChoice, o.v2, caps.v2, own)) SketchStyleBlock(composer)
    }
}

@Composable
private fun SketchStyleBlock(composer: ComposerViewModel) {
    val caps = composer.caps
    val o = composer.options
    val styles = caps.v2.sketchStyle?.options.orEmpty()
    if (styles.isEmpty()) return
    val default = caps.v2.sketchStyle?.default ?: "paper"
    Column(Modifier.padding(top = Vmk.space.s), verticalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
        Overline(caps.v2.sketchStyle?.title ?: stringResource(R.string.v2_style_title))
        Row(Modifier.fillMaxWidth().selectableGroup(), horizontalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
            for (st in styles) {
                val selected = o.v2.sketchStyle == st.id
                val label = st.label.ifBlank { styleFallback(st.id) }
                // tapping the chosen swatch again hands the choice back to the agent (untouched = nothing sent)
                Column(
                    Modifier.weight(1f).heightIn(min = Vmk.minTouch).clip(RoundedCornerShape(Vmk.radii.thumb)).selectable(selected = selected, role = Role.RadioButton) {
                        composer.setV2(o.v2.copy(sketchStyle = if (selected) null else st.id))
                    }.semantics(mergeDescendants = true) { contentDescription = listOfNotNull(label, st.note, if (selected) "selected" else null).joinToString(", ") }.testTag("v2Style-${st.id}"),
                    verticalArrangement = Arrangement.spacedBy(4.dp), horizontalAlignment = Alignment.CenterHorizontally,
                ) {
                    StylePreview(st.id, Modifier.fillMaxWidth().aspectRatio(1.6f).border(if (selected) 2.dp else 1.dp, if (selected) Vmk.colors.primary else Vmk.colors.outline, RoundedCornerShape(Vmk.radii.thumb)).padding(if (selected) 3.dp else 1.dp).clip(RoundedCornerShape(Vmk.radii.thumb - 2.dp)))
                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                        if (selected) Icon(Sym.Check, null, tint = Vmk.colors.primary, modifier = Modifier.size(16.dp))
                        Text(label, style = MaterialTheme.typography.labelLarge, color = if (selected) Vmk.colors.primary else Vmk.colors.text, maxLines = 2, overflow = TextOverflow.Ellipsis)
                    }
                }
            }
        }
        // the larger preview of the chosen (or the agent's default) style
        val shown = o.v2.sketchStyle ?: default
        val shownLabel = styles.firstOrNull { it.id == shown }?.label ?: styleFallback(shown)
        val previewDesc = stringResource(R.string.v2_style_preview_desc, shownLabel)
        StylePreview(shown, Modifier.fillMaxWidth().aspectRatio(16f / 7f).clip(RoundedCornerShape(Vmk.radii.card)).semantics { contentDescription = previewDesc }.testTag("v2StylePreview"))
        styles.firstOrNull { it.id == shown }?.note?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary) }
    }
}

/** Invented preview of a sketch style: paper (dark marker on cream), night (light ink on a dark board), neon (glowing lines on black). Drawn, so it works dark and light and needs no image. */
@Composable
internal fun StylePreview(style: String, modifier: Modifier) {
    val bg: Color; val ink: Color; val glow: Color?
    when (style) {
        "night" -> { bg = Color(0xFF141B3A); ink = Color(0xFFE6EAFF); glow = null }
        "neon" -> { bg = Color(0xFF000000); ink = Color(0xFF39F0FF); glow = Color(0xFFFF3DDA) }
        else -> { bg = Color(0xFFFAF6EE); ink = Color(0xFF2B2B2B); glow = null }
    }
    Canvas(modifier.background(bg)) {
        val w = size.width; val h = size.height
        fun strokes(color: Color, width: Float, alpha: Float) {
            val s = Stroke(width, cap = StrokeCap.Round)
            val p = Path().apply { moveTo(w * 0.10f, h * 0.70f); quadraticBezierTo(w * 0.28f, h * 0.15f, w * 0.46f, h * 0.55f); quadraticBezierTo(w * 0.60f, h * 0.85f, w * 0.78f, h * 0.30f) }
            drawPath(p, color.copy(alpha = alpha), style = s)
            drawCircle(color.copy(alpha = alpha), radius = h * 0.16f, center = Offset(w * 0.80f, h * 0.62f), style = s)
            drawLine(color.copy(alpha = alpha), Offset(w * 0.12f, h * 0.88f), Offset(w * 0.55f, h * 0.88f), strokeWidth = width, cap = StrokeCap.Round)
        }
        if (glow != null) { strokes(glow, h * 0.10f, 0.25f); strokes(glow, h * 0.05f, 0.5f) }
        strokes(ink, h * 0.028f, 1f)
    }
}

@Composable
private fun ColorsBlock(composer: ComposerViewModel) {
    val caps = composer.caps
    val o = composer.options
    val view = LocalView.current
    Column(verticalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
        Overline(stringResource(R.string.looks_colours))
        val looks = listOf<VideoLook?>(null) + VideoLook.entries
        val resetLine = stringResource(R.string.opt_background_reset)
        for (row in if (isLargeText()) looks.chunked(2) else listOf(looks)) Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
            for (l in row) LookSwatch(l?.displayName() ?: stringResource(R.string.create_look_auto), l?.displayName() ?: stringResource(R.string.create_look_auto_desc), l, o.look == l, Modifier.weight(1f).testTag("look-${l?.wire ?: "auto"}")) {
                val picked = OptionsRules.pickColors(o, l, caps.looks?.wishes.orEmpty())
                composer.updateOptions(picked.options)
                if (picked.reset) view.announceForAccessibility(resetLine)
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun BackgroundBlock(composer: ComposerViewModel) {
    val caps = composer.caps
    val o = composer.options
    val wishes = caps.looks?.wishes ?: return
    Column(verticalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
        Overline(stringResource(R.string.opt_background))
        FlowRow(horizontalArrangement = Arrangement.spacedBy(Vmk.space.s), verticalArrangement = Arrangement.spacedBy(Vmk.space.s), modifier = Modifier.fillMaxWidth().selectableGroup().testTag("backgroundChips")) {
            V2Chip(stringResource(R.string.create_look_auto), o.backgroundWish == null, Role.RadioButton, tag = "wish-auto") { composer.updateOptions(o.copy(backgroundWish = null)) }
            for (w in OptionsRules.fit(wishes, o.look)) V2Chip(w.label, o.backgroundWish == w.say, Role.RadioButton, tag = "wish-${w.id}") { composer.updateOptions(o.copy(backgroundWish = w.say)) }
        }
    }
}

// ---- Your recording

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun RecordingSection(composer: ComposerViewModel, own: Boolean) {
    val caps = composer.caps
    val o = composer.options
    Overline(stringResource(R.string.v2_sec_recording))
    VmkGroup(onSheet = true) {
        VmkRow(stringResource(R.string.cx_opt_sound), Modifier.testTag("soundOfVideosRow"), icon = Sym.VolumeUp, subtitle = stringResource(R.string.cx_opt_sound_help), checked = composer.soundOfVideos, onCheckedChange = { composer.chooseSoundOfVideos(it) })
    }
    if (V2Rules.showsCutout(o.lookChoice, o.v2, caps.v2, own, true)) {
        Column(verticalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
            Text(stringResource(R.string.v2_cutout_title), style = MaterialTheme.typography.titleSmall, color = Vmk.colors.text, modifier = Modifier.semantics { heading() })
            FlowRow(Modifier.fillMaxWidth().selectableGroup().testTag("v2Cutout"), horizontalArrangement = Arrangement.spacedBy(Vmk.space.s), verticalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
                for (c in caps.v2.cutoutModes()) {
                    val label = caps.v2.cutoutLabel(c) ?: stringResource(when (c) { "key" -> R.string.v2_cutout_key; "person" -> R.string.v2_cutout_person; else -> R.string.v2_cutout_off })
                    V2Chip(label, o.v2.cutout == c, Role.RadioButton, tag = "v2Cutout-$c", trailing = if (caps.v2.cutoutExperimental(c)) ExperimentalRules.label(caps.experimentalLooks) else null) { composer.setV2(o.v2.copy(cutout = c)) }
                }
            }
            if (o.v2.cutout != "off") {
                Text(stringResource(R.string.v2_cutout_more), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, modifier = Modifier.fillMaxWidth().semantics { liveRegion = LiveRegionMode.Polite }.testTag("v2CutoutMore"))
                if (caps.v2.cutoutExperimental(o.v2.cutout)) caps.v2.cutoutNote?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, modifier = Modifier.testTag("v2CutoutNote")) }
            }
        }
        composer.quoteView.result?.editNote?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, modifier = Modifier.fillMaxWidth().semantics { liveRegion = LiveRegionMode.Polite }.testTag("v2EditNote")) }   // R364: the server's plain line (e.g. the cut-out needs the split layout)
        VmkGroup(onSheet = true) { VmkRow(caps.v2.splitLabel() ?: stringResource(R.string.v2_split), Modifier.testTag("v2Split"), icon = Sym.Movie, checked = o.v2.split, onCheckedChange = { composer.setV2(o.v2.copy(split = it)) }) }
    }
    // R392: "Soften skin" (Experimental, free, default off): with the person's own recording, whatever the look, where the server lists it
    if (composer.softenShown) VmkGroup(onSheet = true) {
        ExperimentalSwitchRow(stringResource(R.string.v2_soften_title), stringResource(R.string.v2_soften_hint), o.v2.soften, { composer.setSoften(it) }, "v2Soften", experimental = ExperimentalRules.label(caps.experimentalLooks), icon = Sym.AutoAwesome)
    }
}

// ---- Size and length

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun SizeSection(composer: ComposerViewModel) {
    val caps = composer.caps
    val o = composer.options
    val deck = composer.deckState
    Overline(stringResource(R.string.v2_sec_size))
    Text(stringResource(R.string.v2_size_format), style = MaterialTheme.typography.titleSmall, color = Vmk.colors.text, modifier = Modifier.semantics { heading() })
    val chips = remember(caps) { CreatePlatforms.chips(caps).filter { it.enabled } }
    FlowRow(Modifier.fillMaxWidth().selectableGroup().testTag("v2Formats"), horizontalArrangement = Arrangement.spacedBy(Vmk.space.s), verticalArrangement = Arrangement.spacedBy(Vmk.space.s), maxItemsInEachRow = if (isLargeText()) 2 else 3) {
        for (c in chips) {
            val selected = c.id == o.platform && !CreatePlatforms.isCustom(o, caps)
            val name = if (c.id == "shorts") "Shorts" else c.label
            val desc = stringResource(R.string.v2_format_desc, name, c.aspect)
            val haptics = rememberHaptics()
            Column(
                Modifier.heightIn(min = 76.dp).widthIn(min = 96.dp).clip(RoundedCornerShape(Vmk.radii.thumb)).background(if (selected) Vmk.colors.primaryContainer else Vmk.colors.surfaceRaised)
                    .selectable(selected = selected, role = Role.RadioButton) { haptics.play(DesignTokens.Haptic.Selection); composer.selectPlatform(c) }
                    .semantics(mergeDescendants = true) { contentDescription = desc + if (selected) ", " + "selected" else "" }.padding(horizontal = Vmk.space.m, vertical = Vmk.space.m).testTag("v2Format-${c.id}"),
                horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(4.dp, Alignment.CenterVertically),
            ) {
                FormatGlyph(c.aspect)
                Text(name, style = MaterialTheme.typography.labelLarge, color = if (selected) Vmk.colors.primary else Vmk.colors.text, maxLines = 2, overflow = TextOverflow.Ellipsis, textAlign = androidx.compose.ui.text.style.TextAlign.Center, modifier = Modifier.clearAndSetSemantics { })
                Text(c.aspect, style = MaterialTheme.typography.labelSmall, color = Vmk.colors.textSecondary, modifier = Modifier.clearAndSetSemantics { })
            }
        }
    }
    Text(stringResource(R.string.v2_size_length), style = MaterialTheme.typography.titleSmall, color = Vmk.colors.text, modifier = Modifier.padding(top = Vmk.space.s).semantics { heading() })
    val maxMinutes = CreatePlatforms.chip(caps, o.platform)?.takeIf { it.enabled }?.maxMinutes
    val autoOn = composer.autoOn
    val result = composer.quoteView.result
    FlowRow(Modifier.fillMaxWidth().selectableGroup().testTag("v2Lengths"), horizontalArrangement = Arrangement.spacedBy(Vmk.space.s), verticalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
        (deck as? DeckState.Ready)?.let { ready ->
            V2Chip(stringResource(R.string.deck_suggested) + " · " + com.videomk.app.core.Lengths.short(ready.info.suggestedMinutes), o.useSuggestedLength, Role.RadioButton, tag = "v2Length-suggested") { composer.useSuggestedLength() }
        }
        if (AutoLength.offered(caps) && deck !is DeckState.Ready) {
            val detail = AutoLength.menuDetail(result).takeIf { autoOn }
            V2Chip(stringResource(R.string.v2_length_auto) + (detail?.let { " · $it" } ?: ""), autoOn, Role.RadioButton, tag = "v2Length-auto") { composer.setAutoLength() }
        }
        val longerPlan = caps.planName(caps.longerPlan)
        for (mi in caps.presets) {
            val over = maxMinutes != null && mi > maxMinutes + 1e-9
            val onPlan = caps.lengthAllowed(mi)
            val sel = !o.useSuggestedLength && !autoOn && Math.abs(o.minutes - mi) < 1e-9
            val reason = when { over -> stringResource(R.string.create_over_max, CreatePlatforms.chip(caps, o.platform)?.label ?: "", com.videomk.app.core.Lengths.clock(maxMinutes ?: mi)); !onPlan -> longerPlan; else -> null }
            val blocked = over || !onPlan
            V2Chip(com.videomk.app.core.Lengths.short(mi), sel, Role.RadioButton, dim = if (blocked) (reason ?: "") else null, trailing = longerPlan.takeIf { !onPlan && !over }, tag = "v2Length-${if (mi == Math.floor(mi)) mi.toInt().toString() else mi.toString()}") { if (!onPlan && !over) Nudge.length(caps) else if (!blocked) composer.setLength(mi) }
        }
    }
    // a one-line note when the platform limits the length, or what Auto does
    val om = CreatePlatforms.overMax(o, caps)
    if (om != null) Text(om.text, style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, modifier = Modifier.testTag("v2LengthNote"))
    else if (autoOn && !deck.attached) Text(AutoLength.note(result, caps.planMaxSeconds?.let { it / 60.0 }), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, modifier = Modifier.testTag("v2LengthNote"))
    else if (maxMinutes != null) Text(stringResource(R.string.create_over_max, CreatePlatforms.chip(caps, o.platform)?.label ?: "", com.videomk.app.core.Lengths.clock(maxMinutes)), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, modifier = Modifier.testTag("v2LengthNote"))
}

// ---- Sound

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun SoundSection(composer: ComposerViewModel, video: Boolean, player: SamplePlayer) {
    val caps = composer.caps
    val o = composer.options
    var languageMenu by remember { mutableStateOf(false) }
    var dubMenu by remember { mutableStateOf(false) }
    Overline(stringResource(R.string.v2_sec_sound))
    VmkGroup(onSheet = true) {
        Box {
            VmkRow(stringResource(R.string.create_language), Modifier.testTag("languageRow"), icon = Sym.Language, value = CreatePlatforms.languageLabel(o, caps), trailing = Sym.ExpandMore, onClick = { languageMenu = true }, onClickLabel = stringResource(R.string.create_language_desc))
            VmkMenu(languageMenu, { languageMenu = false }) {
                for ((id, label) in listOf("auto" to stringResource(R.string.create_same_as_description)) + caps.languages.map { it.id to it.label })
                    VmkMenuItem(label, null, Modifier.testTag("language-$id"), selected = o.language == id) { languageMenu = false; composer.updateOptions(o.copy(language = id)) }
            }
        }
        if (video && caps.languages.any { it.id.length == 2 }) {
            val dubLabel = caps.languages.firstOrNull { it.id == o.v2.dub }?.label
            Box {
                VmkRow(stringResource(R.string.v2_dub_title), Modifier.testTag("v2Dub"), icon = Sym.Mic, subtitle = if (o.v2.dub != null) stringResource(R.string.v2_dub_more) else null, value = dubLabel ?: stringResource(R.string.v2_dub_none), trailing = Sym.ExpandMore, onClick = { dubMenu = true })
                VmkMenu(dubMenu, { dubMenu = false }) {
                    VmkMenuItem(stringResource(R.string.v2_dub_none), null, Modifier.testTag("v2Dub-none"), selected = o.v2.dub == null) { dubMenu = false; composer.setV2(o.v2.copy(dub = null)) }
                    for (l in caps.languages.filter { it.id.length == 2 }) VmkMenuItem(l.label, null, Modifier.testTag("v2Dub-${l.id}"), selected = o.v2.dub == l.id) { dubMenu = false; composer.setV2(o.v2.copy(dub = l.id)) }
                }
            }
        }
        // Voice: chosen for you (read only) where the server offers no voice picker; with the picker (R476) it is its own group below
        if (caps.sound == null) caps.v2.voice?.let { v -> VmkRow(v.title ?: stringResource(R.string.v2_voice_title), Modifier.testTag("v2Voice"), icon = Sym.GraphicEq, value = stringResource(R.string.v2_voice_chosen), subtitle = v.note) }
    }
    // R476 / slice 8: Voice (with No narration) that opens in place, and Pace
    if (caps.sound != null) VoiceAndPace(composer, player)
    // R378 / R388: "Polish my voice" (Experimental, free, default off) with the sub-switch "Trim pauses and fillers" (off per video): only with the person's own recording and its sound kept
    if (composer.polishShown) VmkGroup(onSheet = true) {
        ExperimentalSwitchRow(stringResource(R.string.v2_polish_title), stringResource(R.string.v2_polish_hint), o.v2.polish, { composer.setPolish(it) }, "v2Polish", experimental = ExperimentalRules.label(caps.experimentalLooks), icon = Sym.GraphicEq)
        if (composer.tightenShown) ExperimentalSwitchRow(stringResource(R.string.v2_tighten_title), stringResource(R.string.v2_tighten_hint), o.v2.tighten, { composer.setTighten(it) }, "v2Tighten", nested = true)
    }
    // Music: Auto or Off (`music: off` is sent only when Off)
    caps.v2.music?.let { m ->
        Column(verticalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
            Text(m.title ?: stringResource(R.string.v2_music_title), style = MaterialTheme.typography.titleSmall, color = Vmk.colors.text, modifier = Modifier.semantics { heading() })
            FlowRow(Modifier.fillMaxWidth().selectableGroup().testTag("v2Music"), horizontalArrangement = Arrangement.spacedBy(Vmk.space.s), verticalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
                for (opt in m.options.filter { it.id == "auto" || it.id == "off" }) {
                    val off = opt.id == "off"
                    V2Chip(opt.label.ifBlank { stringResource(if (off) R.string.v2_music_off else R.string.v2_music_auto) }, o.v2.musicOff == off, Role.RadioButton, tag = "v2Music-${opt.id}") { composer.setV2(o.v2.copy(musicOff = off)) }
                }
            }
            m.options.firstOrNull { it.id == if (o.v2.musicOff) "off" else "auto" }?.note?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, modifier = Modifier.fillMaxWidth().semantics { liveRegion = LiveRegionMode.Polite }.testTag("v2MusicNote")) }
        }
    }
    // R477: Mood and Track, only while Music is Auto
    MoodAndTrack(composer, player)
    // R435: Upload quality: Optimised (a smaller copy of a video attached to one Create, faster to send; the default) or Original. A choice of this phone, never sent with the request; My media always keeps the original. Hidden where the server does not offer it.
    if (caps.uploadOptimise.available) {
        Column(verticalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
            Text(stringResource(R.string.v2_upload_quality_title), style = MaterialTheme.typography.titleSmall, color = Vmk.colors.text, modifier = Modifier.semantics { heading() })
            FlowRow(Modifier.fillMaxWidth().selectableGroup().testTag("v2UploadQuality"), horizontalArrangement = Arrangement.spacedBy(Vmk.space.s), verticalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
                V2Chip(stringResource(R.string.v2_upload_quality_optimised), composer.uploadQuality == com.videomk.app.core.UploadQuality.Optimised, Role.RadioButton, tag = "v2UploadQuality-optimised") { composer.chooseUploadQuality(com.videomk.app.core.UploadQuality.Optimised) }
                V2Chip(stringResource(R.string.v2_upload_quality_original), composer.uploadQuality == com.videomk.app.core.UploadQuality.Original, Role.RadioButton, tag = "v2UploadQuality-original") { composer.chooseUploadQuality(com.videomk.app.core.UploadQuality.Original) }
            }
            Text(stringResource(R.string.v2_upload_quality_note), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, modifier = Modifier.fillMaxWidth())
        }
    }
    // R341: Motion: Calm / Dynamic. Hidden entirely where the server does not offer it. R530: the Dynamic chip is greyed (dim, with the reason) only when the phone asks for reduced motion, the one case it cannot apply; the note under it is the server's `capabilities.motion_style` text. With the phone's reduced-motion setting on the row shows Calm (the choice is kept, a Dynamic goes out as `reduced_motion`) and says why.
    if (composer.motionShown) caps.v2.motion?.let { m ->
        val reduced = composer.reducedMotion
        val dynamic = o.v2.motionDynamic && !reduced
        Column(verticalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
            Text(stringResource(R.string.v2_motion_title), style = MaterialTheme.typography.titleSmall, color = Vmk.colors.text, modifier = Modifier.semantics { heading() })
            FlowRow(Modifier.fillMaxWidth().selectableGroup().testTag("v2Motion"), horizontalArrangement = Arrangement.spacedBy(Vmk.space.s), verticalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
                V2Chip(m.option("calm")?.label?.takeIf { it != "calm" } ?: stringResource(R.string.v2_motion_calm), !dynamic, Role.RadioButton, tag = "v2Motion-calm") { composer.setMotion(false) }
                V2Chip(m.option("dynamic")?.label?.takeIf { it != "dynamic" } ?: stringResource(R.string.v2_motion_dynamic), dynamic, Role.RadioButton, dim = if (reduced) stringResource(R.string.v2_motion_reduced) else null, tag = "v2Motion-dynamic", trailing = ExperimentalRules.label(caps.experimentalLooks)) { composer.setMotion(true) }
            }
            val note = if (reduced) stringResource(R.string.v2_motion_reduced) else m.option(if (dynamic) "dynamic" else "calm")?.note
            note?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, modifier = Modifier.fillMaxWidth().semantics { liveRegion = LiveRegionMode.Polite }.testTag("v2MotionNote")) }
        }
    }
}

// ---- Extras

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun ExtrasSection(composer: ComposerViewModel) {
    val caps = composer.caps
    val o = composer.options
    var watermarkMenu by remember { mutableStateOf(false) }
    var presenceMenu by remember { mutableStateOf(false) }
    Overline(stringResource(R.string.v2_sec_extras))
    val ownMedia = OptionsRules.ownMediaShown(composer.attached)
    VmkGroup(onSheet = true) {
        VmkRow(stringResource(R.string.create_subtitles), Modifier.testTag("subtitlesRow"), icon = Sym.ClosedCaption, checked = o.captions, onCheckedChange = { composer.updateOptions(o.copy(captions = it)) })
        VmkRow(stringResource(R.string.create_cold_open), Modifier.testTag("coldOpenRow"), icon = Sym.Bolt, subtitle = stringResource(R.string.create_cold_open_hint), checked = o.coldOpen, onCheckedChange = { composer.updateOptions(o.copy(coldOpen = it)) })
        // R474: "Use my brand", only for an account that saved a brand (`brand: false` is sent only when off)
        if (caps.brand?.exists == true) VmkRow(stringResource(R.string.nf_brand_title), Modifier.testTag("brandRow"), icon = Sym.Palette, subtitle = stringResource(R.string.nf_brand_hint), checked = o.brandOn, onCheckedChange = { composer.updateOptions(o.copy(brandOn = it)) })
        if (ownMedia) VmkRow(stringResource(R.string.opt_own_media), Modifier.testTag("ownMediaRow"), icon = Sym.PhotoLibrary, subtitle = stringResource(if (composer.ownMediaOnly) R.string.opt_own_media_on else R.string.opt_own_media_off), checked = composer.ownMediaOnly, onCheckedChange = { composer.chooseOwnMediaOnly(it) })
    }
    // Quality: the server's list; a higher one says "uses more credits" and never a number (R340)
    if (caps.resolutions.size > 1) Column(verticalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
        Text(stringResource(R.string.create_quality), style = MaterialTheme.typography.titleSmall, color = Vmk.colors.text, modifier = Modifier.semantics { heading() })
        FlowRow(Modifier.fillMaxWidth().selectableGroup().testTag("v2Quality"), horizontalArrangement = Arrangement.spacedBy(Vmk.space.s), verticalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
            for (r in caps.resolutions) {
                val label = if (r.id.lowercase() == "2160p") "4K" else r.label.ifBlank { r.id }
                V2Chip(label, o.resolution == r.id, Role.RadioButton, dim = if (!r.available) (caps.planName(r.requiresPlan) ?: "") else null, trailing = caps.planName(r.requiresPlan).takeIf { !r.available }, tag = "resolution-${r.id}") { if (r.available) composer.updateOptions(o.copy(resolution = r.id)) else Nudge.resolution(caps, r) }
            }
        }
        if (caps.resolutions.any { it.multiplier > 1 && it.available }) Text(stringResource(R.string.v2_quality_4k), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, modifier = Modifier.testTag("v2Quality4k"))
    }
    caps.watermark?.let { wm ->
        VmkGroup(onSheet = true) {
            val brand = stringResource(R.string.brand_name)
            fun name(c: com.videomk.app.core.WatermarkChoice) = if (c.id == "videomk") brand else c.label
            if (wm.forced) {
                VmkRow(stringResource(R.string.opt_watermark), Modifier.testTag("watermarkRow"), icon = Sym.Shield, subtitle = wm.forcedNote, value = brand)
            } else {
                val modes = wm.modes.filter { it.id != "custom" }
                val current = modes.firstOrNull { it.id == o.watermarkMode }
                Box {
                    VmkRow(stringResource(R.string.opt_watermark), Modifier.testTag("watermarkRow"), icon = Sym.Shield, value = current?.let { name(it) } ?: stringResource(R.string.opt_watermark_default), trailing = Sym.ExpandMore, onClick = { watermarkMenu = true })
                    VmkMenu(watermarkMenu, { watermarkMenu = false }) {
                        VmkMenuItem(stringResource(R.string.opt_watermark_default), null, Modifier.testTag("watermark-default"), selected = o.watermarkMode == null) { watermarkMenu = false; composer.updateOptions(o.copy(watermarkMode = null, watermarkPresence = null)) }
                        for (m in modes) VmkMenuItem(name(m), null, Modifier.testTag("watermark-${m.id}"), selected = o.watermarkMode == m.id, trailing = caps.planName(m.requiresPlan).takeIf { !m.available }) {
                            watermarkMenu = false; if (!m.available) { Nudge.watermark(caps, m); return@VmkMenuItem }; composer.updateOptions(o.copy(watermarkMode = m.id, watermarkPresence = if (m.id == "videomk") o.watermarkPresence ?: wm.defaultPresence else null))
                        }
                    }
                }
                if (o.watermarkMode == "videomk" && wm.presences.count { it.available } > 1) Box {
                    val p = wm.presences.firstOrNull { it.id == o.watermarkPresence } ?: wm.presences.firstOrNull { it.id == wm.defaultPresence }
                    VmkRow(stringResource(R.string.opt_presence), Modifier.testTag("presenceRow"), subtitle = p?.note, value = p?.label, trailing = Sym.ExpandMore, onClick = { presenceMenu = true })
                    VmkMenu(presenceMenu, { presenceMenu = false }) {
                        for (c in wm.presences.filter { it.available }) VmkMenuItem(c.label, null, Modifier.testTag("presence-${c.id}"), selected = p?.id == c.id) { presenceMenu = false; composer.updateOptions(o.copy(watermarkPresence = c.id)) }
                    }
                }
            }
        }
    }
    // the way back: everything in this sheet to what is suggested
    Box(Modifier.fillMaxWidth(), contentAlignment = Alignment.Center) {
        TextAction(stringResource(R.string.v2_reset), { composer.resetSettings() }, Modifier.testTag("v2Reset"))
    }
}
