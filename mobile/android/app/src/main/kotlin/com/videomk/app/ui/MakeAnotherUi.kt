package com.videomk.app.ui

import android.graphics.Bitmap
import android.media.MediaMetadataRetriever
import android.os.SystemClock
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.foundation.Image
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
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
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
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.blur
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.videomk.app.R
import com.videomk.app.core.ConfirmPhase
import com.videomk.app.core.ConfirmState
import com.videomk.app.core.DeliveryRow
import com.videomk.app.core.DeliveryView
import com.videomk.app.core.FeatureApi
import com.videomk.app.core.ReuseKind
import com.videomk.app.core.ReuseOffer
import com.videomk.app.core.ReuseRules
import com.videomk.app.core.ShortClip
import com.videomk.app.core.ShortsOffer
import com.videomk.app.core.ShortsRules
import com.videomk.app.core.StartAnswer
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

// ---- slice 5: "What we did with your request" (docs/UNDERSTOOD_LINES.md section 8)

/** Under the actions: one row button (the state), open by itself only when the video was adapted; changed rows first, each with its reason. Nothing without a record. */
@Composable
internal fun DeliverySection(d: DeliveryView) {
    var open by rememberSaveable(d) { mutableStateOf(d.adapted) }
    val state = stringResource(if (open) R.string.common_expanded else R.string.common_collapsed)
    Column(Modifier.fillMaxWidth().testTag("delivery"), verticalArrangement = Arrangement.spacedBy(Vmk.space.xs)) {
        Overline(stringResource(R.string.watch_did_title))
        Row(
            Modifier.fillMaxWidth().heightIn(min = Vmk.minTouch).clip(RoundedCornerShape(Vmk.radii.card)).clickable(role = Role.Button) { open = !open }
                .semantics { stateDescription = state }.padding(vertical = Vmk.space.s).testTag("deliveryToggle"),
            verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Vmk.space.s),
        ) {
            Icon(if (d.adapted) Sym.SwapHoriz else Sym.Check, null, tint = if (d.adapted) Vmk.colors.primary else Vmk.colors.success, modifier = Modifier.size(20.dp))
            Text(stringResource(if (d.adapted) R.string.watch_did_adapted else R.string.watch_did_as_asked), style = MaterialTheme.typography.bodyLarge, color = Vmk.colors.text, modifier = Modifier.weight(1f))
            Icon(if (open) Sym.ExpandLess else Sym.ExpandMore, null, tint = Vmk.colors.textSecondary, modifier = Modifier.size(22.dp))
        }
        val still = reduceMotion(LocalContext.current)
        val rows: @Composable () -> Unit = {
            Column(Modifier.fillMaxWidth().padding(start = Vmk.space.xs), verticalArrangement = Arrangement.spacedBy(Vmk.space.m)) {
                for (r in d.rows) {
                    val st = stringResource(when (r.status) { DeliveryRow.Status.Applied -> R.string.watch_did_st_applied; DeliveryRow.Status.Adapted -> R.string.watch_did_st_adapted; DeliveryRow.Status.NotAvailable -> R.string.watch_did_st_not_available; DeliveryRow.Status.NotChecked -> R.string.watch_did_st_not_checked; DeliveryRow.Status.Ignored -> R.string.watch_did_st_ignored })
                    val spoken = "$st: ${r.title}" + (r.line?.let { ". $it" } ?: "")
                    Row(Modifier.fillMaxWidth().semantics(mergeDescendants = true) { contentDescription = spoken }, horizontalArrangement = Arrangement.spacedBy(Vmk.space.s), verticalAlignment = Alignment.Top) {
                        val (icon, tint) = when (r.status) {
                            DeliveryRow.Status.Applied -> Sym.Check to Vmk.colors.success
                            DeliveryRow.Status.Adapted -> Sym.SwapHoriz to Vmk.colors.primary
                            DeliveryRow.Status.NotAvailable -> Sym.RemoveCircle to Vmk.colors.textSecondary
                            else -> Sym.Info to Vmk.colors.textSecondary
                        }
                        Icon(icon, null, tint = tint, modifier = Modifier.padding(top = 2.dp).size(18.dp))
                        Column(Modifier.weight(1f)) {
                            Text(r.title, style = MaterialTheme.typography.bodyMedium, fontWeight = if (r.changed) FontWeight.Medium else FontWeight.Normal, color = Vmk.colors.text)
                            r.line?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary) }
                        }
                    }
                }
            }
        }
        if (still) { if (open) rows() } else AnimatedVisibility(open) { rows() }
    }
}

// ---- W3.2 / W3.3: the lines under the chips

/** "Vertical: same pictures and script · 1 credit": quiet lines under the chips, only with the server's offer. */
@Composable
internal fun ReuseLines(offer: ReuseOffer, appLanguage: String, fromAspect: String?) {
    Column(Modifier.fillMaxWidth().testTag("reuseLines"), verticalArrangement = Arrangement.spacedBy(2.dp)) {
        offer.shape?.let { p ->
            val target = ReuseOffer.shapeTarget(fromAspect).first
            val label = p.options.firstOrNull { it.id == target }?.label ?: shapeName(target)
            Text(stringResource(R.string.watch_reuse_shape_line, label, pluralStringResource(R.plurals.options_credits, p.credits, p.credits)), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary)
        }
        offer.language?.let { p ->
            val t = ReuseOffer.languageTarget(appLanguage, offer)
            Text(stringResource(R.string.watch_reuse_language_line, p.options.firstOrNull { it.id == t }?.label ?: t, pluralStringResource(R.plurals.options_credits, p.credits, p.credits)), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary)
        }
    }
}

@Composable
internal fun shapeName(aspect: String): String = stringResource(when (aspect) { "9:16" -> R.string.watch_shape_tall; "1:1" -> R.string.watch_shape_square; "4:5" -> R.string.watch_shape_portrait; else -> R.string.watch_shape_wide })

// ---- the countdown card shared by reuse and shorts (the same confirmation as Create: a price is always confirmed the same way)

private sealed interface StartUi {
    data object Choosing : StartUi
    data class Counting(val credits: Int, val state: ConfirmState) : StartUi
    data object Starting : StartUi
    data class Short(val needed: Int, val balance: Int) : StartUi
    data class Line(val res: Int) : StartUi
}

@Composable
private fun Countdown(title: String, ui: StartUi.Counting, onTick: (Long) -> Unit, onPause: () -> Unit, onResume: () -> Unit, onCancel: () -> Unit, onNow: () -> Unit) {
    val reduced = reduceMotion(LocalContext.current)
    LaunchedEffect(ui.credits) {
        var last = SystemClock.elapsedRealtime()
        while (true) { delay(if (reduced) 1000L else 100L); val now = SystemClock.elapsedRealtime(); onTick(now - last); last = now }
    }
    val paused = ui.state.phase == ConfirmPhase.Paused
    Column(
        Modifier.fillMaxWidth().clip(RoundedCornerShape(Vmk.radius)).background(Vmk.colors.surfaceRaised).border(1.dp, Vmk.colors.outline, RoundedCornerShape(Vmk.radius)).padding(Vmk.space.l).testTag("startConfirm"),
        verticalArrangement = Arrangement.spacedBy(Vmk.space.s),
    ) {
        Text(title, style = MaterialTheme.typography.titleMedium, color = Vmk.colors.text, modifier = Modifier.semantics { liveRegion = LiveRegionMode.Polite })
        Text(if (paused) stringResource(R.string.create_confirm_paused) else stringResource(R.string.create_confirm_starts_in, ui.state.secondsLeft.coerceAtLeast(1)), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary)
        if (!reduced) Box(Modifier.fillMaxWidth().height(4.dp).clip(CircleShape).background(Vmk.colors.surface3)) { Box(Modifier.fillMaxWidth(ui.state.drained).height(4.dp).clip(CircleShape).background(Vmk.gradient)) }
        val cancel: @Composable () -> Unit = { OutlinedButton(onClick = onCancel, modifier = Modifier.heightIn(min = 48.dp).testTag("startCancel")) { Text(stringResource(R.string.create_confirm_cancel), color = Vmk.colors.text) } }
        val pause: @Composable () -> Unit = { TextAction(stringResource(if (paused) R.string.create_confirm_resume else R.string.create_confirm_pause), if (paused) onResume else onPause, Modifier.testTag("startPause"), color = Vmk.colors.textSecondary) }
        val now: @Composable () -> Unit = { PrimaryButton(stringResource(R.string.create_confirm_start_now), onNow, Modifier.testTag("startNow"), fill = false) }
        // the same arrangement as Create's card: Cancel and Pause on the left, Start now on the right; stacked at large text
        if (androidx.compose.ui.platform.LocalDensity.current.fontScale >= 1.3f) Column(verticalArrangement = Arrangement.spacedBy(Vmk.space.xs)) { now(); cancel(); pause() }
        else Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Vmk.space.s)) { cancel(); pause(); Box(Modifier.weight(1f)); now() }
    }
}

/** The state machine of a priced start: Choosing -> Counting -> (Started | PriceChanged -> Counting | Short | Gone | Error). [start] is the call; debug hold never starts anything. */
private class Starter(val run: suspend (credits: Int) -> StartAnswer) {
    var ui by mutableStateOf<StartUi>(StartUi.Choosing)
    var priceChanged by mutableStateOf<Int?>(null)
    var started by mutableStateOf<StartAnswer.Started?>(null)
    fun count(credits: Int) { ui = StartUi.Counting(credits, ConfirmState.start(ConfirmState.seconds(false))) }
    fun event(e: ConfirmState.Event, go: () -> Unit) {
        val c = ui as? StartUi.Counting ?: return
        if (com.videomk.app.DebugHooks.holdCountdown && (e is ConfirmState.Event.Tick || e == ConfirmState.Event.Now)) return   // debug screenshots: never a paid start
        val n = c.state.reduce(e)
        when (n.phase) { ConfirmPhase.Started -> go(); ConfirmPhase.Cancelled -> ui = StartUi.Choosing; else -> ui = c.copy(state = n) }
    }
    suspend fun go() {
        val credits = (ui as? StartUi.Counting)?.credits ?: return
        ui = StartUi.Starting
        when (val r = run(credits)) {
            is StartAnswer.Started -> started = r
            is StartAnswer.PriceChanged -> { priceChanged = r.credits; count(r.credits) }
            is StartAnswer.NeedsCredits -> ui = StartUi.Short(r.needed, r.balance)
            StartAnswer.Gone -> ui = StartUi.Line(R.string.watch_reuse_gone)
            StartAnswer.Error -> ui = StartUi.Line(R.string.watch_reuse_error)
        }
    }
}

/** W3.2: the same video in another shape or language. Title, what stays, the choices as pills, the countdown card, and the way to Create instead. Start opens the new video. */
@OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)
@Composable
internal fun ReuseSheet(api: FeatureApi, offer: ReuseOffer, kind: ReuseKind, wanted: String, onInCreate: (String) -> Unit, onStarted: (String) -> Unit, onClose: () -> Unit) {
    val part = offer.part(kind) ?: return
    var choice by rememberSaveable { mutableStateOf(part.initial(wanted) ?: wanted) }
    var showAll by rememberSaveable { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    val starter = remember { Starter { credits -> api.startReuse(ReuseRules.body(offer.videoId, kind, choice, credits, java.util.UUID.randomUUID().toString())) } }
    LaunchedEffect(starter.started) { starter.started?.let { onStarted(it.videoIds.first()) } }
    // the countdown starts as the sheet opens (the same confirmation as Create: a touch on a choice pauses it); Cancel closes the sheet
    var counted by remember { mutableStateOf(false) }
    LaunchedEffect(Unit) { starter.count(part.credits); counted = true }
    LaunchedEffect(starter.ui) { if (counted && starter.ui == StartUi.Choosing) onClose() }
    ModalBottomSheet(onDismissRequest = onClose, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true), containerColor = Vmk.colors.surface, shape = RoundedCornerShape(topStart = Vmk.radii.sheet, topEnd = Vmk.radii.sheet)) {
        Column(Modifier.fillMaxWidth().navigationBarsPadding().verticalScroll(rememberScrollState()).padding(horizontal = Vmk.space.sheet).padding(bottom = Vmk.space.xl).testTag("reuseSheet"), verticalArrangement = Arrangement.spacedBy(Vmk.space.m)) {
            SheetHeader(stringResource(if (kind == ReuseKind.Shape) R.string.watch_reuse_title_shape else R.string.watch_reuse_title_language), onClose)
            val label = part.options.firstOrNull { it.id == choice }?.label ?: choice
            Text(if (kind == ReuseKind.Shape) stringResource(R.string.watch_reuse_shape_lead) else stringResource(R.string.watch_reuse_language_lead, label), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary)
            Overline(stringResource(if (kind == ReuseKind.Shape) R.string.watch_reuse_pick_shape else R.string.watch_reuse_pick_language))
            val shown = if (showAll || part.options.size <= 4) part.options else part.options.take(3) + part.options.filter { it.id == choice && part.options.indexOf(it) >= 3 }
            FlowRow(Modifier.fillMaxWidth().selectableGroup(), horizontalArrangement = Arrangement.spacedBy(Vmk.space.s), verticalArrangement = Arrangement.spacedBy(Vmk.space.xs)) {
                for (o in shown) PillChoice(o.label, o.id == choice, "reuseOption_${o.id}") {
                    choice = o.id
                    (starter.ui as? StartUi.Counting)?.let { starter.event(ConfirmState.Event.Pause) {} }   // a touch pauses the countdown
                }
                if (!showAll && part.options.size > 4) TextAction(pluralStringResource(R.plurals.watch_reuse_more_languages, part.options.size - 3, part.options.size - 3), { showAll = true }, Modifier.testTag("reuseMore"))
            }
            when (val u = starter.ui) {
                StartUi.Choosing -> PrimaryButton(pluralStringResource(R.plurals.create_confirm_title, part.credits, part.credits), { starter.count(starter.priceChanged ?: part.credits) }, Modifier.fillMaxWidth().testTag("reuseContinue"))
                is StartUi.Counting -> {
                    starter.priceChanged?.let { Text(pluralStringResource(R.plurals.watch_reuse_price_changed, it, it), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.text, modifier = Modifier.semantics { liveRegion = LiveRegionMode.Polite }) }
                    Countdown(pluralStringResource(R.plurals.create_confirm_title, u.credits, u.credits), u, { starter.event(ConfirmState.Event.Tick(it)) { scope.launch { starter.go() } } },
                        { starter.event(ConfirmState.Event.Pause) {} }, { starter.event(ConfirmState.Event.Resume) {} }, { starter.event(ConfirmState.Event.Cancel) {} }, { starter.event(ConfirmState.Event.Now) { scope.launch { starter.go() } } })
                }
                StartUi.Starting -> Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Vmk.space.s)) { LiveRing(size = 20.dp); Text(stringResource(R.string.watch_reuse_starting), color = Vmk.colors.text) }
                is StartUi.Short -> ShortLine(u.needed, u.balance)
                is StartUi.Line -> Text(stringResource(u.res), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.text, modifier = Modifier.semantics { liveRegion = LiveRegionMode.Polite }.testTag("reuseLine"))
            }
            Box(Modifier.fillMaxWidth(), contentAlignment = Alignment.Center) { TextAction(stringResource(R.string.watch_reuse_in_create), { onInCreate(choice) }, Modifier.testTag("reuseInCreate")) }
        }
    }
}

@Composable
private fun ShortLine(needed: Int, balance: Int) {
    Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(Vmk.radius)).background(Vmk.colors.warningContainer).padding(Vmk.space.l), verticalArrangement = Arrangement.spacedBy(Vmk.space.xs)) {
        Text(pluralStringResource(R.plurals.create_confirm_short_title, needed, needed, balance), style = MaterialTheme.typography.titleMedium, color = Vmk.colors.text, modifier = Modifier.semantics { liveRegion = LiveRegionMode.Polite })
        Text(stringResource(R.string.watch_reuse_short_body), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.text)
    }
}

@Composable
private fun PillChoice(label: String, selected: Boolean, tag: String, onClick: () -> Unit) {
    Box(Modifier.heightIn(min = Vmk.minTouch).clip(CircleShape).selectable(selected, role = Role.RadioButton, onClick = onClick).testTag(tag), contentAlignment = Alignment.Center) {
        Row(Modifier.clip(CircleShape).background(if (selected) Vmk.colors.primaryContainer else Vmk.colors.surfaceRaised).padding(horizontal = Vmk.space.l, vertical = Vmk.space.s), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            if (selected) Icon(Sym.Check, null, tint = Vmk.colors.primary, modifier = Modifier.size(18.dp))
            Text(label, style = MaterialTheme.typography.labelLarge, color = if (selected) Vmk.colors.primary else Vmk.colors.text)
        }
    }
}

// ---- W3.3: Make shorts

/** Peek (no model call) once per screen; the sheet's first open asks for the moments (ONE selection call on the server, kept there). */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun ShortsSheet(api: FeatureApi, videoId: String, videoUrl: String?, onOpenVideos: () -> Unit, onClose: () -> Unit) {
    var offer by remember { mutableStateOf<ShortsOffer?>(null) }
    var loading by remember { mutableStateOf(true) }
    var failed by remember { mutableStateOf(false) }
    var attempt by remember { mutableStateOf(0) }
    LaunchedEffect(attempt) {
        loading = true; failed = false
        offer = try { api.shortsOffer(videoId, peek = false) } catch (e: kotlinx.coroutines.CancellationException) { throw e } catch (e: Exception) { failed = true; null }
        loading = false
    }
    val ready = offer as? ShortsOffer.Ready
    var ticked by remember(ready) { mutableStateOf(ready?.let { ShortsRules.defaultTicked(it.clips).toSet() } ?: emptySet()) }
    var captions by rememberSaveable { mutableStateOf(true) }
    var titleCard by rememberSaveable { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    val total = ready?.let { ShortsRules.total(it.clips, it.selectCredits, ticked) } ?: 0
    val starter = remember(ready) { Starter { credits -> api.makeShorts(ShortsRules.body(videoId, ShortsRules.ordered(ready?.clips.orEmpty(), ticked), captions, titleCard, credits, java.util.UUID.randomUUID().toString())) } }
    ModalBottomSheet(onDismissRequest = onClose, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true), containerColor = Vmk.colors.surface, shape = RoundedCornerShape(topStart = Vmk.radii.sheet, topEnd = Vmk.radii.sheet)) {
        // full height from the first frame: the list arrives after the sheet has opened, and a sheet sized for the loading state would keep the bottom bar below the screen
        Column(Modifier.fillMaxWidth().fillMaxHeight(0.94f).navigationBarsPadding().padding(horizontal = Vmk.space.sheet).testTag("shortsSheet")) {
            SheetHeader(stringResource(R.string.watch_shorts_title), onClose)
            Column(Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(bottom = Vmk.space.m), verticalArrangement = Arrangement.spacedBy(Vmk.space.m)) {
                val s = starter.started
                when {
                    s != null -> {
                        Text(pluralStringResource(R.plurals.watch_shorts_started_title, s.videoIds.size, s.videoIds.size), style = MaterialTheme.typography.titleMedium, color = Vmk.colors.text, modifier = Modifier.semantics { heading(); liveRegion = LiveRegionMode.Polite })
                        Text(stringResource(R.string.watch_shorts_started_body), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary)
                        if (s.stopped != null) Text(pluralStringResource(R.plurals.watch_shorts_partial, s.videoIds.size, s.videoIds.size), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary)
                        PrimaryButton(stringResource(R.string.watch_shorts_open_videos), onOpenVideos, Modifier.fillMaxWidth().testTag("shortsOpenVideos"))
                        Box(Modifier.fillMaxWidth(), contentAlignment = Alignment.Center) { TextAction(stringResource(R.string.watch_shorts_done), onClose) }
                    }
                    loading -> {
                        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Vmk.space.s), modifier = Modifier.semantics(mergeDescendants = true) { liveRegion = LiveRegionMode.Polite }) {
                            LiveRing(size = 20.dp); Text(stringResource(R.string.watch_shorts_finding), style = MaterialTheme.typography.titleSmall, color = Vmk.colors.text)
                        }
                        Text(stringResource(R.string.watch_shorts_finding_sub), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary)
                        repeat(2) { Box(Modifier.fillMaxWidth().height(96.dp).clip(RoundedCornerShape(Vmk.radii.card)).background(Vmk.colors.surfaceRaised)) }
                    }
                    failed -> {
                        Text(stringResource(R.string.watch_shorts_error), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.text, modifier = Modifier.semantics { liveRegion = LiveRegionMode.Polite }.testTag("shortsError"))
                        TonalButton(stringResource(R.string.watch_shorts_try_again), { attempt++ }, icon = Sym.Refresh)
                    }
                    offer == null || offer is ShortsOffer.Available -> Text(stringResource(R.string.watch_shorts_gone), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.text)
                    offer is ShortsOffer.None -> {
                        Text(stringResource(R.string.watch_shorts_none_title), style = MaterialTheme.typography.titleMedium, color = Vmk.colors.text, modifier = Modifier.semantics { heading() })
                        Text(stringResource(R.string.watch_shorts_none_body), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary)
                    }
                    ready != null -> {
                        Text(stringResource(R.string.watch_shorts_lead), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary)
                        Overline(stringResource(R.string.watch_shorts_pick))
                        for (c in ready.clips) ClipRow(c, videoUrl, c.id in ticked) { on -> ticked = if (on) ticked + c.id else ticked - c.id }
                        VmkGroup(onSheet = true) {
                            VmkRow(stringResource(R.string.watch_shorts_captions), Modifier.testTag("shortsCaptions"), icon = Sym.ClosedCaption, subtitle = stringResource(R.string.watch_shorts_captions_hint), checked = captions, onCheckedChange = { captions = it })
                            VmkRow(stringResource(R.string.watch_shorts_title_card), Modifier.testTag("shortsTitleCard"), icon = Sym.TextFields, subtitle = stringResource(R.string.watch_shorts_title_card_hint), checked = titleCard, onCheckedChange = { titleCard = it })
                        }
                    }
                }
            }
            // the bottom bar: "Make 2 shorts · 2 credits", then the countdown card
            if (ready != null && starter.started == null) Column(Modifier.fillMaxWidth().padding(vertical = Vmk.space.m), verticalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
                when (val u = starter.ui) {
                    StartUi.Choosing -> {
                        val n = ticked.size
                        PrimaryButton(pluralStringResource(R.plurals.watch_shorts_make, n, n) + " · " + pluralStringResource(R.plurals.options_credits, total, total), { starter.count(total) }, Modifier.fillMaxWidth().testTag("shortsMake"), enabled = n > 0)
                        Text(stringResource(R.string.watch_shorts_price_note), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary)
                    }
                    is StartUi.Counting -> Countdown(pluralStringResource(R.plurals.watch_shorts_confirm, u.credits, u.credits), u, { starter.event(ConfirmState.Event.Tick(it)) { scope.launch { starter.go() } } },
                        { starter.event(ConfirmState.Event.Pause) {} }, { starter.event(ConfirmState.Event.Resume) {} }, { starter.event(ConfirmState.Event.Cancel) {} }, { starter.event(ConfirmState.Event.Now) { scope.launch { starter.go() } } })
                    StartUi.Starting -> Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Vmk.space.s)) { LiveRing(size = 20.dp); Text(stringResource(R.string.watch_reuse_starting), color = Vmk.colors.text) }
                    is StartUi.Short -> ShortLine(u.needed, u.balance)
                    is StartUi.Line -> Text(stringResource(if (u.res == R.string.watch_reuse_gone) R.string.watch_shorts_gone else u.res), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.text)
                }
            }
        }
    }
}

/** A moment: its frame of the finished video (whole, over its own blur, as the short will look), the length on it, title, why, "0:27 · from 0:08 · 1 credit", a check circle. */
@Composable
private fun ClipRow(c: ShortClip, videoUrl: String?, ticked: Boolean, onTick: (Boolean) -> Unit) {
    val frame by produceFrame(videoUrl, c.previewT)
    val meta = stringResource(R.string.watch_shorts_clip_meta, ShortsRules.clock(c.seconds), ShortsRules.clock(c.start)) + " · " + pluralStringResource(R.plurals.options_credits, c.credits, c.credits)
    Row(
        Modifier.fillMaxWidth().clip(RoundedCornerShape(Vmk.radii.card)).background(if (ticked) Vmk.colors.primaryContainer else Vmk.colors.surfaceRaised)
            .toggleable(ticked, role = Role.Checkbox, onValueChange = onTick).semantics(mergeDescendants = true) { contentDescription = "${c.title}. ${c.why}. $meta" }.padding(Vmk.space.s).testTag("clip_${c.id}"),
        horizontalArrangement = Arrangement.spacedBy(Vmk.space.m), verticalAlignment = Alignment.CenterVertically,
    ) {
        Box(Modifier.width(72.dp).aspectRatio(9f / 16f).clip(RoundedCornerShape(10.dp)).background(Vmk.colors.surface3), contentAlignment = Alignment.Center) {
            frame?.let { b ->
                Image(b.asImageBitmap(), null, Modifier.fillMaxSize().blur(12.dp), contentScale = ContentScale.Crop)
                Image(b.asImageBitmap(), null, Modifier.fillMaxSize(), contentScale = ContentScale.Fit)
            }
            Text(ShortsRules.clock(c.seconds), style = MaterialTheme.typography.labelSmall, color = androidx.compose.ui.graphics.Color.White,
                modifier = Modifier.align(Alignment.BottomEnd).padding(4.dp).clip(RoundedCornerShape(4.dp)).background(androidx.compose.ui.graphics.Color.Black.copy(alpha = 0.6f)).padding(horizontal = 4.dp))
        }
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
            Text(c.title, style = MaterialTheme.typography.titleSmall, color = Vmk.colors.text)
            if (c.why.isNotBlank()) Text(c.why, style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary)
            Text(meta, style = MaterialTheme.typography.labelMedium, color = Vmk.colors.textSecondary)
        }
        Icon(if (ticked) Sym.CheckCircle else Sym.RadioButtonUnchecked, null, tint = if (ticked) Vmk.colors.primary else Vmk.colors.textTertiary, modifier = Modifier.size(26.dp))
    }
}

/** A frame of the finished video at [t] seconds (the signed link of this screen); null when it cannot be had (a neutral tile). */
@Composable
private fun produceFrame(url: String?, t: Double?) = androidx.compose.runtime.produceState<Bitmap?>(null, url, t) {
    if (url == null || t == null) return@produceState
    value = withContext(Dispatchers.IO) {
        runCatching {
            val r = MediaMetadataRetriever()
            try { r.setDataSource(url, HashMap()); r.getScaledFrameAtTime((t * 1_000_000).toLong(), MediaMetadataRetriever.OPTION_CLOSEST_SYNC, 360, 640) } finally { r.release() }
        }.getOrNull()
    }
}
