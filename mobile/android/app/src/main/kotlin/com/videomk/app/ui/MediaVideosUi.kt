package com.videomk.app.ui

import android.graphics.BitmapFactory
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.SegmentedButton
import androidx.compose.material3.SegmentedButtonDefaults
import androidx.compose.material3.SingleChoiceSegmentedButtonRow
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.lifecycle.repeatOnLifecycle
import kotlinx.coroutines.delay
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.CustomAccessibilityAction
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.customActions
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.role
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.semantics.testTagsAsResourceId
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import androidx.media3.common.MediaItem
import java.io.File
import androidx.media3.common.Player
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.ui.PlayerView
import com.videomk.app.R
import com.videomk.app.core.RawBatch
import com.videomk.app.core.RawUi
import com.videomk.app.core.RawStripItem
import com.videomk.app.core.RawFailureGroup
import com.videomk.app.core.PaceReason
import com.videomk.app.core.RawFailure
import com.videomk.app.core.RawItem
import com.videomk.app.core.RawPhase
import com.videomk.app.core.RawProblem
import com.videomk.app.core.RawWords
import com.videomk.app.data.RawVideoController
import com.videomk.app.core.AddVideoEntry
import com.videomk.app.core.AddMenu
import com.videomk.app.core.ByKind
import com.videomk.app.core.KindChips
import com.videomk.app.core.MediaCounts
import com.videomk.app.core.MediaKind
import com.videomk.app.core.MediaPhoto
import com.videomk.app.core.VideoLabels
import com.videomk.app.core.VideoLibrary
import com.videomk.app.core.VideoUploadCaps

// ---- the segmented filter: All | Photos | Videos, with counts, under the search bar

/** Material 3 single-choice segmented buttons. The numbers wrap under the names at large text (never cut); the selected segment says so to TalkBack. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun KindSegments(kind: MediaKind, counts: MediaCounts?, onSelect: (MediaKind) -> Unit, modifier: Modifier = Modifier) {
    val kinds = listOf(MediaKind.All, MediaKind.Photo, MediaKind.Video)
    val stacked = LocalDensity.current.fontScale >= 1.3f
    val group = stringResource(R.string.mvid_filter_group)
    SingleChoiceSegmentedButtonRow(modifier.fillMaxWidth().semantics { contentDescription = group }.testTag("kindFilter")) {
        kinds.forEachIndexed { i, k ->
            val selected = k == kind
            val desc = KindChips.description(k, counts, selected)
            SegmentedButton(
                selected = selected, onClick = { onSelect(k) }, shape = SegmentedButtonDefaults.itemShape(i, kinds.size),
                modifier = Modifier.heightIn(min = Vmk.minTouch).semantics { contentDescription = desc }.testTag("kind-${k.wire}"),
                colors = SegmentedButtonDefaults.colors(
                    activeContainerColor = Vmk.colors.primaryContainer, activeContentColor = Vmk.colors.primary, activeBorderColor = Vmk.colors.primary.copy(alpha = 0.4f),
                    inactiveContainerColor = Vmk.colors.surface, inactiveContentColor = Vmk.colors.text, inactiveBorderColor = Vmk.colors.outline,
                ),
                icon = {},
                label = {
                    val name = KindChips.name(k); val n = KindChips.countText(k, counts)
                    val weight = if (selected) FontWeight.SemiBold else FontWeight.Medium
                    if (stacked) Column(horizontalAlignment = Alignment.CenterHorizontally) {
                        Text(name, style = MaterialTheme.typography.labelLarge, fontWeight = weight, maxLines = 1)
                        if (n.isNotEmpty()) Text(n, style = MaterialTheme.typography.labelMedium, color = Vmk.colors.textSecondary, maxLines = 1)
                    } else Row(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalAlignment = Alignment.CenterVertically) {
                        Text(name, style = MaterialTheme.typography.labelLarge, fontWeight = weight, maxLines = 1)
                        if (n.isNotEmpty()) Text(n, style = MaterialTheme.typography.labelMedium, color = Vmk.colors.textSecondary, maxLines = 1)
                    }
                },
            )
        }
    }
}

// ---- the one Add button: a menu, Photos or Videos

/** The big "Add" pill (same prominence as the old "Add photos"): ONE tap opens the phone's picker with photos and videos together (R203); a video the plan cannot take is answered after the pick. */
@Composable
fun AddMenuButton(onAdd: () -> Unit, modifier: Modifier = Modifier) {
    val label = stringResource(R.string.mvid_add)
    Row(
        modifier.fillMaxWidth().heightIn(min = Vmk.primaryButton).clip(CircleShape).background(Vmk.colors.primaryContainer).clickable(role = Role.Button, onClick = onAdd)
            .padding(horizontal = Vmk.space.xxl, vertical = Vmk.space.m).testTag("addMedia"),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Vmk.space.s, Alignment.CenterHorizontally),
    ) {
        Icon(Sym.Add, null, Modifier.size(22.dp), tint = Vmk.colors.primary)
        Text(label, style = VmkType.cta, color = Vmk.colors.primary)
    }
}

// ---- tiles

/** What a video tile adds to the poster: a small translucent play badge, the length chip, and the sound mark (kept: speaker; dropped: muted speaker). Nothing else. */
@Composable
fun VideoTileBadges(p: MediaPhoto, modifier: Modifier = Modifier) {
    Box(modifier.fillMaxSize().clearAndSetSemantics { }) {
        Box(Modifier.align(Alignment.Center).size(28.dp).clip(CircleShape).background(Color.Black.copy(alpha = 0.45f)), contentAlignment = Alignment.Center) {
            Icon(Sym.PlayArrow, null, tint = Color.White, modifier = Modifier.size(18.dp))
        }
        val dur = VideoLabels.duration(p.duration)
        // a video stored as it is carries no sound choice (that is asked when it is used in a video): no speaker mark
        val mark = when { p.original -> null; p.sound -> Sym.VolumeUp; p.hasAudio -> Sym.VolumeOff; else -> null }
        if (dur.isNotEmpty() || mark != null) Row(
            Modifier.align(Alignment.BottomStart).padding(5.dp).clip(RoundedCornerShape(50)).background(Color.Black.copy(alpha = 0.6f)).padding(horizontal = 6.dp, vertical = 2.dp).testTag("videoChip"),
            verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(3.dp),
        ) {
            if (dur.isNotEmpty()) Text(dur, style = MaterialTheme.typography.labelSmall.copy(fontSize = 12.sp, fontWeight = FontWeight.SemiBold), color = Color.White, maxLines = 1, softWrap = false)
            if (mark != null) Icon(mark, null, tint = Color.White, modifier = Modifier.size(13.dp))
        }
    }
}

/** A soft light sweeping across a tile while the server prepares the clip (no number to show). Still, and faint, with reduced motion. */
@Composable
private fun TileShimmer(modifier: Modifier = Modifier) {
    val still = reduceMotion(LocalContext.current)
    val x = if (still) 0.5f else rememberInfiniteTransition(label = "shimmer").animateFloat(-0.4f, 1.4f, infiniteRepeatable(tween(1500, easing = androidx.compose.animation.core.LinearEasing), RepeatMode.Restart), label = "x").value
    Box(modifier.fillMaxSize().clearAndSetSemantics { }.drawBehind {
        val w = size.width
        val band = if (still) 0.12f else 0.30f
        drawRect(androidx.compose.ui.graphics.Brush.linearGradient(listOf(Color.Transparent, Color.White.copy(alpha = band), Color.Transparent), start = androidx.compose.ui.geometry.Offset(w * x - w * 0.35f, 0f), end = androidx.compose.ui.geometry.Offset(w * x + w * 0.35f, size.height * 0.35f)))
    })
}

/**
 * R284: a big add as ONE small panel instead of hundreds of tiles. A header (how many are being added, how many are done, how many need attention, one progress bar, Pause and Cancel all that act at once),
 * a short strip of the videos that are moving right now (at most 12, in a lazy row, posters made only for them), the failures gathered by kind with Try again, and a quiet line when the phone slows the
 * work down. It watches the queue's summary, which changes at most four times a second, so a tick recomposes this panel and nothing else; the Media grid below stays scrollable throughout.
 * (The old screen composed one tile for EVERY video, 355 at a time, recomposed them with the whole screen, and decoded each poster on the main thread.)
 */
@Composable
fun RawAddPanel(rawVideos: RawVideoController, modifier: Modifier = Modifier) {
    val ui by rawVideos.queue.ui.collectAsState()
    com.videomk.app.DebugHooks.count("RawAddPanel recompositions")
    if (!ui.visible) return
    val ids = ui.strip.joinToString(",") { it.id }
    LaunchedEffect(ids) { rawVideos.ensurePosters(ui.strip.map { it.id }) }
    Column(modifier.fillMaxWidth().testTag("addingTiles"), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        RawHeader(ui, onPause = { rawVideos.pauseUploads() }, onResume = { rawVideos.resumeUploads() }, onCancelAll = { rawVideos.cancelAll() }, onMobileData = { rawVideos.useMobileData() }, onTryNow = { rawVideos.queue.tryNow(); rawVideos.start() })
        if (ui.strip.isNotEmpty()) RawStrip(ui)
        RawFailureCards(ui.failures, onRetry = { p -> rawVideos.queue.retryAll(p); rawVideos.start() }, onRemove = { p -> rawVideos.queue.removeFailed(p) })
    }
}

@Composable
internal fun RawHeader(ui: RawUi, onPause: () -> Unit, onResume: () -> Unit, onCancelAll: () -> Unit, onMobileData: () -> Unit, onTryNow: () -> Unit = {}) {
    val heldOnly = ui.held > 0 && !ui.active && ui.left <= ui.held
    val title = if (heldOnly) stringResource(R.string.mvid_status_wifi) else pluralStringResource(R.plurals.rawpanel_title, maxOf(1, ui.total), maxOf(1, ui.total))
    val parts = buildList {
        if (ui.done + ui.duplicates > 0) add(pluralStringResource(R.plurals.rawpanel_done_line, ui.done + ui.duplicates, ui.done + ui.duplicates))
        if (ui.failed > 0) add(pluralStringResource(R.plurals.rawpanel_attention, ui.failed, ui.failed))
    }
    val line = when (parts.size) { 2 -> stringResource(R.string.rawpanel_join, parts[0], parts[1]); 1 -> parts[0]; else -> "" }
    // R294: videos waiting for their next automatic try say when ("A problem on our side. Trying again in 30 seconds"), counting down once a second while the panel is on screen and the app in front
    var clock by androidx.compose.runtime.remember { androidx.compose.runtime.mutableLongStateOf(System.currentTimeMillis()) }
    val lifecycle = androidx.lifecycle.compose.LocalLifecycleOwner.current.lifecycle
    val retryAt = if (ui.retrying > 0 && !ui.paused) ui.retryAt else 0L
    if (retryAt > 0) LaunchedEffect(retryAt) {
        lifecycle.repeatOnLifecycle(androidx.lifecycle.Lifecycle.State.STARTED) { while (true) { clock = System.currentTimeMillis(); if (clock >= retryAt) break; delay(1000) } }
    }
    val counting = retryAt > clock
    val retryLine = if (retryAt > 0) com.videomk.app.core.QueueWords.retryLine(com.videomk.app.core.QueueWords.secondsLeft(retryAt, clock)) else ""
    val note = when {
        retryAt > 0 -> retryLine
        ui.paused -> stringResource(R.string.rawpanel_paused)
        ui.pace == PaceReason.Heat -> stringResource(R.string.rawpanel_pace_heat)
        ui.pace == PaceReason.LowBattery -> stringResource(R.string.rawpanel_pace_battery)
        ui.pace == PaceReason.BatterySaver -> stringResource(R.string.rawpanel_pace_saver)
        ui.pace == PaceReason.MobileData -> stringResource(R.string.rawpanel_pace_mobile)
        else -> ""
    }
    // the one polite line for a screen reader: it changes when a count changes, never for a percent
    val spoken = listOf(title, line, note).filter { it.isNotEmpty() }.joinToString(". ")
    Column(Modifier.fillMaxWidth().padding(horizontal = Vmk.space.screen).clip(RoundedCornerShape(Vmk.radii.card)).background(Vmk.colors.surfaceRaised).padding(start = 14.dp, top = 10.dp, end = 6.dp, bottom = 4.dp).testTag("addingStatus")) {
        Column(Modifier.semantics(mergeDescendants = true) { contentDescription = spoken; liveRegion = LiveRegionMode.Polite }) {
            Text(title, style = MaterialTheme.typography.titleSmall, color = Vmk.colors.text)
            if (line.isNotEmpty()) Text(line, style = MaterialTheme.typography.bodyMedium, color = if (ui.failed > 0) Vmk.colors.warning else Vmk.colors.textSecondary, modifier = Modifier.padding(top = 2.dp))
            if (note.isNotEmpty()) Text(note, style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, modifier = Modifier.padding(top = 2.dp))
        }
        if (!heldOnly) LinearProgressIndicator(progress = { ui.fraction }, modifier = Modifier.fillMaxWidth().padding(top = 8.dp, end = 8.dp).clip(RoundedCornerShape(50)), trackColor = Vmk.colors.surface3)
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End, verticalAlignment = Alignment.CenterVertically) {
            if (counting) TextButton(onClick = onTryNow, modifier = Modifier.heightIn(min = 48.dp).testTag("addTryNow")) { Text(stringResource(R.string.queue_try_now)) }
            if (heldOnly) TextButton(onClick = onMobileData, modifier = Modifier.heightIn(min = 48.dp).testTag("addMobileData")) { Text(stringResource(R.string.cx_up_mobile)) }
            else {
                if (ui.paused) TextButton(onClick = onResume, modifier = Modifier.heightIn(min = 48.dp).testTag("addResume")) { Text(stringResource(R.string.rawpanel_resume)) }
                else TextButton(onClick = onPause, modifier = Modifier.heightIn(min = 48.dp).testTag("addPause")) { Text(stringResource(R.string.rawpanel_pause)) }
            }
            TextButton(onClick = onCancelAll, modifier = Modifier.heightIn(min = 48.dp).testTag("addCancelAll")) { Text(stringResource(R.string.rawpanel_cancel_all), color = Vmk.colors.danger) }
        }
    }
}

/**
 * The few videos that are moving right now, in one row that fits the screen (4 to 8 tiles) and does not scroll: what is uploading, what the server is finishing, the next in line, and a last tile that
 * says how many more are waiting. Nothing is composed for the other videos, so the strip costs the same for 5 videos and for 5,000.
 */
@Composable
private fun RawStrip(ui: RawUi) {
    androidx.compose.foundation.layout.BoxWithConstraints(Modifier.fillMaxWidth().padding(horizontal = Vmk.space.screen).testTag("addingStrip")) {
        val slots = (maxWidth / 72.dp).toInt().coerceIn(4, 8)
        val hidden = (ui.left - minOf(ui.strip.size, slots - 1)).coerceAtLeast(0)
        val tiles = if (hidden > 0) slots - 1 else minOf(slots, ui.strip.size)
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            for (t in ui.strip.take(tiles)) androidx.compose.runtime.key(t.id) { RawStripTile(t, Modifier.weight(1f)) }
            if (hidden > 0) {
                val more = pluralStringResource(R.plurals.rawpanel_waiting_more, hidden, hidden)
                Box(Modifier.weight(1f).aspectRatio(1f).clip(RoundedCornerShape(10.dp)).background(Vmk.colors.surface3).semantics { contentDescription = more }.testTag("addingMore"), contentAlignment = Alignment.Center) {
                    Text("+$hidden", style = MaterialTheme.typography.titleSmall, color = Vmk.colors.text, maxLines = 1, softWrap = false, modifier = Modifier.clearAndSetSemantics { })
                }
            }
            repeat(slots - tiles - (if (hidden > 0) 1 else 0)) { Spacer(Modifier.weight(1f)) }
        }
    }
}

@Composable
private fun RawStripTile(t: RawStripItem, modifier: Modifier = Modifier) {
    com.videomk.app.DebugHooks.count("RawStripTile recompositions")
    val context = LocalContext.current
    val base = listOfNotNull(stringResource(R.string.mvid_a11y_video), VideoLabels.spokenDuration(t.durationMs?.let { it / 1000.0 })).joinToString(", ")
    val desc = when (t.phase) {
        RawPhase.Uploading -> stringResource(R.string.mvid_raw_a11y_uploading, base, t.percent)
        RawPhase.Processing, RawPhase.Ready, RawPhase.Duplicate -> stringResource(R.string.mvid_raw_a11y_finishing, base)
        else -> stringResource(R.string.mvid_raw_a11y_waiting, base)
    }
    // the poster is loaded by Coil (off the main thread, the size of the tile, cached); until it exists the tile is a plain dark square
    val model = remember(t.poster) { t.poster?.let { coil3.request.ImageRequest.Builder(context).data(File(it)).size(200).build() } }
    Box(modifier.aspectRatio(1f).clip(RoundedCornerShape(10.dp)).background(Vmk.colors.surface3).semantics { contentDescription = desc }.testTag("addingTile"), contentAlignment = Alignment.Center) {
        if (model != null) coil3.compose.AsyncImage(model, null, contentScale = ContentScale.Crop, modifier = Modifier.fillMaxSize())
        Box(Modifier.fillMaxSize().background(Color.Black.copy(alpha = if (t.phase == RawPhase.Waiting) 0.45f else 0.30f)))
        when (t.phase) {
            RawPhase.Uploading -> Box(contentAlignment = Alignment.Center) {
                CircularProgressIndicator(progress = { t.percent / 100f }, modifier = Modifier.size(34.dp).clearAndSetSemantics { }, color = Color.White, trackColor = Color.White.copy(alpha = 0.3f), strokeWidth = 3.dp)
                Text("${t.percent}", style = MaterialTheme.typography.labelSmall, color = Color.White, modifier = Modifier.clearAndSetSemantics { })
            }
            // finishing on the server: a still mark, never an endless animation (every animated tile redraws the screen 60 times a second for as long as a big add lasts)
            RawPhase.Processing, RawPhase.Ready, RawPhase.Duplicate -> Icon(Sym.CloudUpload, null, tint = Color.White, modifier = Modifier.size(20.dp))
            else -> Icon(Sym.HourglassTop, null, tint = Color.White.copy(alpha = 0.9f), modifier = Modifier.size(20.dp))
        }
        val dur = VideoLabels.duration(t.durationMs?.let { it / 1000.0 })
        if (dur.isNotEmpty()) Text(dur, style = MaterialTheme.typography.labelSmall.copy(fontSize = 11.sp, fontWeight = FontWeight.SemiBold), color = Color.White, maxLines = 1, softWrap = false,
            modifier = Modifier.align(Alignment.BottomStart).padding(3.dp).clip(RoundedCornerShape(50)).background(Color.Black.copy(alpha = 0.6f)).padding(horizontal = 5.dp, vertical = 1.dp).clearAndSetSemantics { })
    }
}

/** One card for each kind of problem (a few at most, however many videos failed): how many, what failed in plain words, Try again for all of them, and Remove. */
@Composable
private fun RawFailureCards(groups: List<RawFailureGroup>, onRetry: (RawProblem) -> Unit, onRemove: (RawProblem) -> Unit) {
    for (g in groups) {
        val title = pluralStringResource(R.plurals.mvid_raw_failed_n, g.count, g.count)
        Column(
            Modifier.fillMaxWidth().padding(horizontal = Vmk.space.screen).clip(RoundedCornerShape(Vmk.radii.card)).background(Vmk.colors.surfaceRaised).padding(start = 14.dp, top = 10.dp, end = 6.dp, bottom = 2.dp)
                .semantics { contentDescription = "$title. ${g.text}"; liveRegion = LiveRegionMode.Polite }.testTag("addFailure"),
        ) {
            Text(title, style = MaterialTheme.typography.titleSmall, color = Vmk.colors.text, modifier = Modifier.clearAndSetSemantics { })
            Text(g.text, style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary, modifier = Modifier.padding(top = 2.dp).clearAndSetSemantics { })
            Row(horizontalArrangement = Arrangement.End, modifier = Modifier.fillMaxWidth()) {
                if (g.canRetry) TextButton(onClick = { onRetry(g.problem) }, modifier = Modifier.heightIn(min = 48.dp).testTag("addRetry")) { Text(stringResource(R.string.mvid_retry)) }
                TextButton(onClick = { onRemove(g.problem) }, modifier = Modifier.heightIn(min = 48.dp).testTag("addRemove")) { Text(stringResource(R.string.common_remove)) }
            }
        }
    }
}

/** The paused note above the grid: adding is off for a while, nothing else changes. */
@Composable
fun VideosPausedNote(modifier: Modifier = Modifier) {
    Row(modifier.fillMaxWidth().clip(RoundedCornerShape(Vmk.radii.card)).background(Vmk.colors.surfaceRaised).padding(horizontal = 14.dp, vertical = 10.dp).testTag("videosPausedNote"), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        Icon(Sym.HourglassTop, null, tint = Vmk.colors.textSecondary, modifier = Modifier.size(20.dp))
        Text(stringResource(R.string.mvid_paused_line), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.text)
    }
}

// ---- the delete confirmation with the numbers by kind

/** "Delete 3 photos and 1 video?" Shown when videos are among what goes. */
@Composable
fun DeleteByKindDialog(photos: Int, videos: Int, onConfirm: () -> Unit, onDismiss: () -> Unit) {
    val title = ByKind.deleteTitle(photos, videos)
    AlertDialog(
        onDismissRequest = onDismiss, containerColor = Vmk.colors.surface,
        title = { Text(title, style = MaterialTheme.typography.titleLarge, color = Vmk.colors.text, modifier = Modifier.testTag("deleteByKindTitle")) },
        confirmButton = { TextButton(onClick = onConfirm, modifier = Modifier.heightIn(min = 48.dp).testTag("deleteByKindConfirm")) { Text(stringResource(R.string.mvid_delete_confirm), color = Vmk.colors.danger) } },
        dismissButton = { TextButton(onClick = onDismiss, modifier = Modifier.heightIn(min = 48.dp)) { Text(stringResource(R.string.mvid_delete_cancel)) } },
    )
}

// ---- playing

/** A player for one stored copy: [muted] and [loop] for previews, sound as kept for the viewer. Released when it leaves the screen; paused when the app is. [active] false pauses it (another page of the viewer). */
@Composable
fun rememberVideoPlayer(url: String?, muted: Boolean, loop: Boolean, play: Boolean): Pair<Player?, Boolean> {
    val context = LocalContext.current
    var firstFrame by remember(url) { mutableStateOf(false) }
    val player = remember(url) {
        url?.let { u ->
            ExoPlayer.Builder(context).build().apply {
                setMediaItem(MediaItem.fromUri(u)); repeatMode = if (loop) Player.REPEAT_MODE_ONE else Player.REPEAT_MODE_OFF
                volume = if (muted) 0f else 1f; playWhenReady = false; prepare()
                addListener(object : Player.Listener { override fun onRenderedFirstFrame() { firstFrame = true } })
            }
        }
    }
    DisposableEffect(player) { onDispose { player?.release() } }
    LaunchedEffect(player, play) { player?.playWhenReady = play }
    androidx.lifecycle.compose.LifecycleEventEffect(androidx.lifecycle.Lifecycle.Event.ON_PAUSE) { player?.pause() }
    androidx.lifecycle.compose.LifecycleEventEffect(androidx.lifecycle.Lifecycle.Event.ON_RESUME) { if (play) player?.play() }
    return player to firstFrame
}

@Composable
fun VideoSurface(player: Player?, controls: Boolean, modifier: Modifier = Modifier) {
    AndroidView(
        factory = { ctx -> (android.view.LayoutInflater.from(ctx).inflate(if (controls) R.layout.vmk_player_controls else R.layout.vmk_player_texture, null) as PlayerView).also { it.player = player } },
        update = { it.player = player }, modifier = modifier,
    )
}

/** The poster, then the moving picture once its first frame is on screen. With reduced motion (or a slow link the person chose) the poster stays with a play button; a tap starts it. */
@Composable
fun VideoPlayback(p: MediaPhoto, url: String?, muted: Boolean, loop: Boolean, active: Boolean, controls: Boolean, modifier: Modifier = Modifier) {
    val still = reduceMotion(LocalContext.current)
    var started by remember(p.id) { mutableStateOf(!still) }
    val (player, firstFrame) = rememberVideoPlayer(url, muted, loop, play = active && started)
    Box(modifier.testTag("videoPlayback"), contentAlignment = Alignment.Center) {
        VideoSurface(player, controls && started, Modifier.fillMaxSize())
        val fade by animateFloatAsState(if (firstFrame && started) 0f else 1f, tween(220), label = "poster")
        if (fade > 0.01f) PosterImage(p, Modifier.fillMaxSize().alpha(fade))
        if (!started) Box(
            Modifier.fillMaxSize().clickable(role = Role.Button, onClickLabel = stringResource(R.string.mvid_viewer_play)) { started = true }.testTag("videoPlayButton"), contentAlignment = Alignment.Center,
        ) {
            Box(Modifier.size(64.dp).clip(CircleShape).background(Color.Black.copy(alpha = 0.55f)), contentAlignment = Alignment.Center) { Icon(Sym.PlayArrow, null, tint = Color.White, modifier = Modifier.size(36.dp)) }
        }
    }
}

/** Long-press on a video tile: a muted, looping preview of the stored copy (the link is fetched as the press opens; the poster shows until the first frame) with the actions a long press offers. */
@Composable
fun VideoPreviewDialog(p: MediaPhoto, vm: MediaViewModel, selecting: Boolean, onOpen: () -> Unit, onSelect: () -> Unit, onDismiss: () -> Unit) {
    var url by remember(p.id) { mutableStateOf<String?>(null) }
    LaunchedEffect(p.id) { url = vm.fullPhoto(p.id)?.url }
    val ratio = if (p.w > 0 && p.h > 0) (p.w.toFloat() / p.h).coerceIn(0.6f, 1.8f) else 16f / 9f
    val label = VideoLabels.tile(p)
    Dialog(onDismissRequest = onDismiss, properties = DialogProperties(usePlatformDefaultWidth = false)) {
        Column(
            Modifier.padding(horizontal = 28.dp).widthIn(max = 420.dp).clip(RoundedCornerShape(Vmk.radii.sheet)).background(Vmk.colors.surface).semantics { if (com.videomk.app.BuildConfig.DEBUG) testTagsAsResourceId = true }.testTag("videoPreview"),
        ) {
            VideoPlayback(p, url, muted = true, loop = true, active = true, controls = false, modifier = Modifier.fillMaxWidth().aspectRatio(ratio).background(Color.Black).semantics { contentDescription = label })
            p.description?.let { Text(it, style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary, maxLines = 2, modifier = Modifier.padding(horizontal = 16.dp, vertical = 10.dp)) }
            Row(Modifier.fillMaxWidth().padding(horizontal = 8.dp, vertical = 4.dp), horizontalArrangement = Arrangement.End) {
                TextButton(onClick = onSelect, modifier = Modifier.heightIn(min = 48.dp).testTag("previewSelect")) { Text(stringResource(if (selecting) R.string.media_deselect else R.string.media_select)) }
                TextButton(onClick = onOpen, modifier = Modifier.heightIn(min = 48.dp).testTag("previewOpen")) { Text(stringResource(R.string.mvid_open_video)) }
            }
        }
    }
}

/** A video page of the viewer: the stored mp4 looping (sound as kept; tap for the controls), and under it the second-by-second lines, folded by default. */
@Composable
fun VideoViewerPage(p: MediaPhoto, vm: MediaViewModel, active: Boolean, modifier: Modifier = Modifier) {
    var full by remember(p.id) { mutableStateOf<MediaPhoto?>(null) }
    LaunchedEffect(p.id) { full = vm.fullPhoto(p.id) }   // the link (valid 10 minutes) and the lines: fetched when the page is reached, never stored
    var open by remember(p.id) { mutableStateOf(false) }
    val lines = full?.lines ?: emptyList()
    val label = VideoLabels.tile(p)
    Column(modifier.fillMaxSize().testTag("videoPage")) {
        Spacer(Modifier.size(64.dp))
        VideoPlayback(p, full?.url, muted = !(p.sound || p.original), loop = true, active = active, controls = true, modifier = Modifier.weight(1f).fillMaxWidth().semantics { contentDescription = label })
        if (p.original) Text(pluralStringResource(R.plurals.mvid_viewer_used_note, p.usedSeconds ?: 5, p.usedSeconds ?: 5), style = MaterialTheme.typography.bodySmall, color = Color.White.copy(alpha = 0.85f), modifier = Modifier.fillMaxWidth().background(Color.Black.copy(alpha = 0.55f)).padding(horizontal = Vmk.space.screen, vertical = 8.dp).testTag("videoUsedNote"))
        if (lines.isNotEmpty()) Column(Modifier.fillMaxWidth().background(Color.Black.copy(alpha = 0.55f)).testTag("videoLines")) {
            Row(
                Modifier.fillMaxWidth().heightIn(min = 48.dp).clickable(role = Role.Button, onClickLabel = stringResource(R.string.mvid_what_happens)) { open = !open }.padding(horizontal = Vmk.space.screen),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text(stringResource(R.string.mvid_what_happens), style = MaterialTheme.typography.titleSmall, color = Color.White, modifier = Modifier.weight(1f))
                Icon(if (open) Sym.ExpandMore else Sym.ExpandLess, null, tint = Color.White)
            }
            if (open) Column(Modifier.padding(horizontal = Vmk.space.screen).padding(bottom = 8.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                lines.forEachIndexed { i, l -> Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    Text("0:%02d".format(i), style = MaterialTheme.typography.labelMedium, color = Color.White.copy(alpha = 0.7f), modifier = Modifier.width(32.dp))
                    Text(l, style = MaterialTheme.typography.bodyMedium, color = Color.White, modifier = Modifier.weight(1f))
                } }
            }
        }
        Spacer(Modifier.size(104.dp))   // room for the action bar
    }
}

// ---- empty states per filter

@Composable
fun VideosEmptyState(onAdd: (() -> Unit)?, modifier: Modifier = Modifier) {
    Column(modifier.fillMaxSize().padding(32.dp).testTag("mediaState"), verticalArrangement = Arrangement.Center, horizontalAlignment = Alignment.CenterHorizontally) {
        Box(Modifier.size(88.dp).clip(CircleShape).background(Vmk.colors.primaryContainer), contentAlignment = Alignment.Center) { Icon(Sym.Videocam, null, tint = Vmk.colors.primary, modifier = Modifier.size(40.dp)) }
        Text(stringResource(R.string.mvid_empty_videos_title), style = MaterialTheme.typography.titleMedium, color = Vmk.colors.text, modifier = Modifier.padding(top = 16.dp))
        Text(stringResource(R.string.mvid_empty_videos_text), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary, textAlign = androidx.compose.ui.text.style.TextAlign.Center, modifier = Modifier.padding(top = 4.dp))
        Spacer(Modifier.size(Vmk.space.l))
        if (onAdd != null) TonalButton(stringResource(R.string.mvid_empty_videos_button), onAdd, Modifier.testTag("stateAction"), icon = Sym.Videocam)
    }
}

/** The poster of a video on a dark stage (no tile background behind it), loaded by the same cache key as its tile. */
@Composable
fun PosterImage(p: MediaPhoto, modifier: Modifier = Modifier) {
    val context = LocalContext.current
    val key = "media-thumb:${p.id}"
    val model = remember(p.id, p.thumbUrl) { coil3.request.ImageRequest.Builder(context).data(p.thumbUrl ?: "https://media.invalid/thumb/${p.id}").memoryCacheKey(key).diskCacheKey(key).build() }
    coil3.compose.AsyncImage(model, contentDescription = null, contentScale = ContentScale.Fit, modifier = modifier)
}
