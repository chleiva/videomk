package com.videomk.app.ui

import android.graphics.BitmapFactory
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Text
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.key
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.animation.core.animateFloat
import androidx.compose.runtime.getValue
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.testTag
import androidx.compose.ui.semantics.testTagsAsResourceId
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.videomk.app.R
import com.videomk.app.core.ClipEntry
import com.videomk.app.core.ClipFailure
import com.videomk.app.core.AttachMenu
import com.videomk.app.core.ClipPhase
import com.videomk.app.core.VideoEntry
import com.videomk.app.core.VideoProblem
import com.videomk.app.core.VideoRules
import com.videomk.app.core.VideoUploadCaps

/**
 * The "From your phone" row of the attach menu: photos AND videos from the system picker. When videos cannot be added right now (paused, plan, today's count, this video is full)
 * the row stays tappable for photos and says why in one line under it; where the server does not offer clips it is just the label.
 */
@Composable
fun PhoneMenuRow(entry: VideoEntry, caps: VideoUploadCaps?, capReached: Boolean = false, longVideo: Boolean = false, longVideoFullAt: Int? = null, onClick: () -> Unit) {
    // R228: where videos are summarized the row is only its label (the clip rules do not apply); a full set of videos says so in the design's own words
    val reason: String? = if (longVideo) (longVideoFullAt?.let { stringResource(R.string.lv_max_videos, it) }) else if (capReached) com.videomk.app.core.VideoCap.message() else when (entry) {
        is VideoEntry.Disabled -> when (entry.reason) {
            VideoEntry.Reason.Paused -> stringResource(R.string.vclip_reason_paused)
            VideoEntry.Reason.DailyLimit -> stringResource(R.string.vclip_reason_daily)
            VideoEntry.Reason.RequiresPlan -> stringResource(R.string.vclip_reason_plan, entry.plan?.replaceFirstChar { it.uppercase() } ?: "")
            VideoEntry.Reason.VideoFull -> (caps?.clipsPerVideo ?: 2).let { pluralStringResource(R.plurals.vclip_reason_full, it, it) }
        }
        VideoEntry.Unknown -> stringResource(R.string.caps_loading)   // R209: not loaded is not "off"
        else -> null
    }
    val label = stringResource(R.string.photo_menu_phone)
    androidx.compose.material3.DropdownMenuItem(
        text = {
            Column(Modifier.widthIn(max = 260.dp)) {
                Text(label, style = MaterialTheme.typography.bodyLarge, color = Vmk.colors.text)
                if (reason != null) Text(reason, style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary)
            }
        },
        leadingIcon = { Icon(Sym.PhoneAndroid, null, tint = Vmk.colors.textSecondary, modifier = Modifier.size(22.dp)) },
        onClick = onClick,
        modifier = Modifier.heightIn(min = Vmk.minTouch).semantics { contentDescription = if (reason != null) "$label. $reason" else label }.testTag(AttachMenu.Item.FromPhone.tag),
    )
}

/** The status line of a group of clips: one clip says its own words (with its percent); several say how many are on their way. */
@Composable
private fun groupLine(group: List<ClipEntry>): String? {
    val sending = group.filter { it.phase is ClipPhase.Queued || it.phase is ClipPhase.Preparing || it.phase is ClipPhase.Uploading }
    val finishing = group.filter { it.phase is ClipPhase.Analysing }
    val all = sending + finishing
    if (all.isEmpty()) return null
    if (all.size == 1) return when (val p = all.single().phase) {
        is ClipPhase.Uploading -> stringResource(R.string.vclip_status_uploading, p.percent)
        is ClipPhase.Queued -> stringResource(R.string.vclip_status_waiting)
        else -> stringResource(R.string.vclip_status_preparing)
    }
    return if (sending.any { it.phase is ClipPhase.Uploading }) pluralStringResource(R.plurals.vclip_status_uploading_many, all.size, all.size)
    else pluralStringResource(R.plurals.vclip_status_preparing_many, all.size, all.size)
}

/** The tile of a clip that is only slow (never red): its upload is done and it is still being prepared for a long while. */
private fun ClipEntry.stalled(): Boolean = (phase as? ClipPhase.Failed)?.failure?.problem == VideoProblem.Stalled

/** A soft light that sweeps across a tile while its clip is being prepared (no number to show, so no bar). Still, and faint, with reduce motion. */
@Composable
private fun PrepShimmer(modifier: Modifier = Modifier) {
    val still = reduceMotion(androidx.compose.ui.platform.LocalContext.current)
    val x = if (still) 0.5f else androidx.compose.animation.core.rememberInfiniteTransition(label = "shimmer").animateFloat(
        -0.4f, 1.4f, androidx.compose.animation.core.infiniteRepeatable(androidx.compose.animation.core.tween(1500, easing = androidx.compose.animation.core.LinearEasing), androidx.compose.animation.core.RepeatMode.Restart), label = "x",
    ).value
    Box(modifier.fillMaxSize().clearAndSetSemantics { }.drawBehind {
        val w = size.width
        val band = if (still) 0.12f else 0.30f
        drawRect(androidx.compose.ui.graphics.Brush.linearGradient(listOf(Color.Transparent, Color.White.copy(alpha = band), Color.Transparent), start = androidx.compose.ui.geometry.Offset(w * x - w * 0.35f, 0f), end = androidx.compose.ui.geometry.Offset(w * x + w * 0.35f, size.height * 0.35f)))
    })
}

/** A clip in the strip: 64 dp tall at its own shape, a play badge, the length chip, the sound mark and a close button. Tap changes the sound. */
@Composable
fun ClipTile(e: ClipEntry, onRemove: () -> Unit, onTap: () -> Unit, modifier: Modifier = Modifier) {
    val bmp = remember(e.thumb) { e.thumb?.let { runCatching { BitmapFactory.decodeByteArray(it, 0, it.size) }.getOrNull() } }
    val width = (64f * e.aspect).coerceIn(72f, 104f).dp
    val shape = RoundedCornerShape(12.dp)
    val stalled = e.stalled()
    val failed = e.phase is ClipPhase.Failed && !stalled   // the red triangle is for real failures only
    val dim = e.phase is ClipPhase.Queued || e.phase is ClipPhase.Preparing || e.phase is ClipPhase.Uploading || e.phase is ClipPhase.Analysing || stalled
    val sound = e.soundOn
    val chipText = stringResource(if (e.longer && width >= 88.dp) R.string.vclip_chip_first5 else R.string.vclip_chip_5s)
    val soundText = stringResource(if (sound) R.string.vclip_sound_on else R.string.vclip_sound_off)
    val remove = stringResource(R.string.vclip_remove)
    val desc = when (val p = e.phase) {
        is ClipPhase.Ready -> stringResource(R.string.vclip_a11y_ready, chipText, soundText)
        is ClipPhase.Uploading -> stringResource(R.string.vclip_a11y_uploading, p.percent)
        is ClipPhase.Queued -> stringResource(R.string.vclip_a11y_waiting)
        is ClipPhase.Preparing, is ClipPhase.Analysing -> stringResource(R.string.vclip_a11y_preparing)
        is ClipPhase.Failed -> if (stalled) stringResource(R.string.vclip_a11y_preparing) else stringResource(R.string.vclip_a11y_failed, p.failure.title())
        else -> stringResource(R.string.vclip_a11y_asking)
    }
    Box(modifier.size(width = width, height = 64.dp).testTag("clipTile")) {
        Box(
            Modifier.fillMaxSize().clip(shape).background(if (failed) Vmk.colors.dangerContainer else Vmk.colors.surface3)
                .clickable(role = Role.Button, enabled = e.ready || e.phase is ClipPhase.Failed, onClick = onTap).semantics { contentDescription = desc },
            contentAlignment = Alignment.Center,
        ) {
            if (bmp != null && !failed) Image(bmp.asImageBitmap(), null, contentScale = ContentScale.Crop, modifier = Modifier.fillMaxSize())
            if (failed) Icon(Sym.Warning, null, tint = Vmk.colors.danger, modifier = Modifier.size(26.dp))
            if (dim || e.phase is ClipPhase.AskSound || e.phase is ClipPhase.Inspecting) Box(Modifier.fillMaxSize().background(Color.Black.copy(alpha = if (e.phase is ClipPhase.Uploading) 0.42f else 0.32f)))
            when (val p = e.phase) {
                is ClipPhase.Uploading -> {
                    val progress by androidx.compose.animation.core.animateFloatAsState(p.percent / 100f, androidx.compose.animation.core.tween(350, easing = androidx.compose.animation.core.LinearEasing), label = "upload")
                    CircularProgressIndicator(progress = { progress }, modifier = Modifier.size(30.dp).clearAndSetSemantics { }, color = Color.White, trackColor = Color.White.copy(alpha = 0.3f), strokeWidth = 3.dp)
                }
                is ClipPhase.Preparing, is ClipPhase.Analysing -> PrepShimmer()
                is ClipPhase.Queued -> Icon(Sym.HourglassTop, null, tint = Color.White.copy(alpha = 0.9f), modifier = Modifier.size(22.dp))
                is ClipPhase.Failed -> if (stalled) { PrepShimmer(); Icon(Sym.HourglassTop, null, tint = Color.White.copy(alpha = 0.9f), modifier = Modifier.size(22.dp)) }
                is ClipPhase.Ready -> Box(Modifier.size(26.dp).clip(CircleShape).background(Color.Black.copy(alpha = 0.55f)), contentAlignment = Alignment.Center) { Icon(Sym.PlayArrow, null, tint = Color.White, modifier = Modifier.size(16.dp)) }
                else -> Unit
            }
            if (e.ready) {
                // length chip bottom start, sound mark top start (the close button owns the top end corner)
                Text(chipText, style = MaterialTheme.typography.labelSmall.copy(fontSize = 10.sp), color = Color.White, maxLines = 1, softWrap = false,
                    modifier = Modifier.align(Alignment.BottomStart).padding(4.dp).clip(CircleShape).background(Color.Black.copy(alpha = 0.6f)).padding(horizontal = 6.dp, vertical = 2.dp).clearAndSetSemantics { testTag = "clipChip" })
                Box(Modifier.align(Alignment.TopStart).padding(4.dp).size(20.dp).clip(CircleShape).background(Color.Black.copy(alpha = 0.6f)).clearAndSetSemantics { testTag = if (sound) "clipSoundOn" else "clipSoundOff" }, contentAlignment = Alignment.Center) {
                    Icon(if (sound) Sym.VolumeUp else Sym.VolumeOff, null, tint = Color.White, modifier = Modifier.size(13.dp))
                }
            }
        }
        Box(Modifier.align(Alignment.TopEnd).offset(x = 8.dp, y = (-8).dp).size(Vmk.minTouch).clickable(role = Role.Button, onClickLabel = remove, onClick = onRemove).semantics { contentDescription = remove }.testTag("removeClip"), contentAlignment = Alignment.TopEnd) {
            Box(Modifier.padding(10.dp).size(22.dp).clip(CircleShape).background(Color.Black.copy(alpha = 0.65f)), contentAlignment = Alignment.Center) { Icon(Sym.Close, null, tint = Color.White, modifier = Modifier.size(14.dp)) }
        }
    }
}

/**
 * Under the strip, only where something needs saying: ONE line for the clips on their way (Uploading 42%, Preparing 3 clips), one calm hint when some are slow,
 * and a row for each clip that did not work (with its one action and Remove). Polite live regions announce each change.
 */
@Composable
fun ClipStatus(entries: List<ClipEntry>, caps: VideoUploadCaps?, onRetry: (String) -> Unit, onKeepWaiting: (String) -> Unit, onRemove: (String) -> Unit, onUploadAnyway: (String) -> Unit = {}) {
    val slow = entries.count { (it.phase as? ClipPhase.Analysing)?.slow == true }
    // when the only thing going on is a slow preparation, its hint says it: no second line saying the same
    val line = groupLine(entries).takeUnless { slow > 0 && entries.none { it.phase is ClipPhase.Uploading || it.phase is ClipPhase.Queued || it.phase is ClipPhase.Preparing } }
    val stalled = entries.filter { it.stalled() }
    val failures = entries.filter { it.phase is ClipPhase.Failed && !it.stalled() }
    val dropped = entries.any { it.info?.soundDropped == true && it.ready }
    if (line == null && slow == 0 && stalled.isEmpty() && failures.isEmpty() && !dropped) return
    Column(Modifier.fillMaxWidth().testTag("clipStatus"), verticalArrangement = Arrangement.spacedBy(6.dp)) {
        if (line != null) {
            Row(Modifier.fillMaxWidth().heightIn(min = 28.dp).semantics { contentDescription = line; liveRegion = LiveRegionMode.Polite }.testTag("clipStatusLine"), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                if (entries.none { it.phase is ClipPhase.Uploading }) LiveRing(size = 16.dp, stroke = 2.dp)
                Text(line, style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, modifier = Modifier.clearAndSetSemantics { })
            }
        } else if (dropped) {
            Text(stringResource(R.string.vclip_status_dropped), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, modifier = Modifier.heightIn(min = 28.dp).semantics { liveRegion = LiveRegionMode.Polite }.testTag("clipStatusLine"))
        }
        if (slow > 0) {
            val text = pluralStringResource(R.plurals.vclip_status_slow, slow)
            CalmNote(text, Modifier.testTag("clipSlowHint")) {}
        }
        for (e in stalled) key(e.id) { ClipStalledRow(e.id, onKeepWaiting, onRemove) }
        for (e in failures) key(e.id) { ClipFailureRow(e.id, (e.phase as ClipPhase.Failed).failure, caps, onRetry, onRemove, onUploadAnyway) }
    }
}

/** An info note: neutral surface, a calm hourglass, never the colours of an error. */
@Composable
private fun CalmNote(text: String, modifier: Modifier = Modifier, actions: @Composable () -> Unit) {
    Column(modifier.fillMaxWidth().clip(RoundedCornerShape(Vmk.radii.field)).background(Vmk.colors.surfaceRaised).padding(horizontal = 12.dp, vertical = 8.dp).semantics(mergeDescendants = true) { contentDescription = text; liveRegion = LiveRegionMode.Polite }) {
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
            Icon(Sym.HourglassTop, null, tint = Vmk.colors.textSecondary, modifier = Modifier.size(18.dp))
            Text(text, style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary)
        }
        actions()
    }
}

@Composable
private fun ClipStalledRow(id: String, onKeepWaiting: (String) -> Unit, onRemove: (String) -> Unit) {
    val text = stringResource(R.string.vclip_err_stalled_title) + ". " + stringResource(R.string.vclip_err_stalled_body)
    CalmNote(text, Modifier.testTag("clipStalled")) {
        Row(horizontalArrangement = Arrangement.spacedBy(4.dp), modifier = Modifier.offset(x = (-12).dp)) {
            TextAction(stringResource(R.string.vclip_keep_waiting), { onKeepWaiting(id) }, Modifier.testTag("clipKeepWaiting"))
            TextAction(stringResource(R.string.vclip_remove), { onRemove(id) }, color = Vmk.colors.textSecondary, modifier = Modifier.testTag("clipRemoveText"))
        }
    }
}

@Composable
private fun ClipFailureRow(id: String, f: ClipFailure, caps: VideoUploadCaps?, onRetry: (String) -> Unit, onRemove: (String) -> Unit, onUploadAnyway: (String) -> Unit) {
    val spoken = f.title() + ". " + f.body(caps)
    Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(Vmk.radii.field)).background(Vmk.colors.warningContainer).padding(horizontal = 12.dp, vertical = 8.dp).semantics(mergeDescendants = true) { contentDescription = spoken; liveRegion = LiveRegionMode.Polite }.testTag("clipFailure")) {
        Text(f.title(), style = MaterialTheme.typography.titleSmall, color = Vmk.colors.text)
        Text(f.body(caps), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary)
        Row(horizontalArrangement = Arrangement.spacedBy(4.dp), modifier = Modifier.offset(x = (-12).dp)) {
            if (f.problem.retry) TextAction(stringResource(R.string.vclip_try_again), { onRetry(id) }, Modifier.testTag("clipRetry"))
            if (f.uploadAnyway) TextAction(stringResource(R.string.vclip_upload_anyway), { onUploadAnyway(id) }, Modifier.testTag("clipUploadAnyway"))
            TextAction(stringResource(R.string.vclip_remove), { onRemove(id) }, color = Vmk.colors.textSecondary, modifier = Modifier.testTag("clipRemoveText"))
        }
    }
}

/**
 * Pick, then at once ONE question: "Use this clip's sound?" for one clip, "Use these clips' sound?" for a batch (one answer for all of them: "use for all").
 * A single clip tapped later reopens it with its own answer marked. Both answers are equal in weight; neither is preselected for a new clip.
 */
@OptIn(ExperimentalMaterial3Api::class, androidx.compose.ui.ExperimentalComposeUiApi::class)
@Composable
fun ClipSoundSheet(clips: List<ClipEntry>, onAnswer: (Boolean) -> Unit, onDismiss: () -> Unit) {
    val first = clips.firstOrNull() ?: return
    val many = clips.size > 1
    val notice = VideoRules.notice(first.durationMs)
    val current = if (!many && first.info != null) first.soundOn else null
    val view = LocalView.current
    ModalBottomSheet(onDismissRequest = onDismiss, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true), shape = RoundedCornerShape(topStart = Vmk.radii.sheet, topEnd = Vmk.radii.sheet), containerColor = Vmk.colors.surface) {
        Column(Modifier.fillMaxWidth().padding(horizontal = Vmk.space.sheet).navigationBarsPadding().semantics { if (com.videomk.app.BuildConfig.DEBUG) testTagsAsResourceId = true }.testTag("clipSoundSheet"), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                SheetThumbs(clips.take(4))
                Column(Modifier.weight(1f)) {
                    Text(pluralStringResource(R.plurals.vclip_sheet_title, clips.size), style = MaterialTheme.typography.titleLarge, color = Vmk.colors.text, modifier = Modifier.semantics { heading() })
                }
                GlassIconButton(Sym.Close, stringResource(R.string.common_close), onDismiss, Modifier.testTag("clipSheetClose"))
            }
            if (many && clips.size > 4) Text("+${clips.size - 4}", style = MaterialTheme.typography.labelMedium, color = Vmk.colors.textTertiary)
            // what to know, once: the first seconds are used, and where they appear; the file's own length when it is longer
            Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(Vmk.radii.field)).background(Vmk.colors.surfaceRaised).padding(12.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                    Icon(Sym.Schedule, null, tint = Vmk.colors.textSecondary, modifier = Modifier.size(18.dp))
                    Text(stringResource(R.string.vclip_notice_first), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.text, modifier = Modifier.testTag("clipNotice"))
                }
                if (!many) notice.longerSeconds?.let { Text(stringResource(R.string.vclip_notice_longer, it), style = MaterialTheme.typography.bodySmall, fontWeight = FontWeight.SemiBold, color = Vmk.colors.textSecondary, modifier = Modifier.padding(start = 26.dp).testTag("clipNoticeLonger")) }
                Text(stringResource(R.string.vclip_usage_note), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, modifier = Modifier.padding(start = 26.dp).testTag("clipUsage"))
            }
            SoundChoice(Sym.VolumeUp, stringResource(R.string.vclip_sheet_keep), pluralStringResource(R.plurals.vclip_sheet_keep_help, clips.size), current == true, Modifier.testTag("clipKeepSound")) { view.announceForAccessibility(""); onAnswer(true) }
            SoundChoice(Sym.VolumeOff, stringResource(R.string.vclip_sheet_none), pluralStringResource(R.plurals.vclip_sheet_none_help, clips.size), current == false, Modifier.testTag("clipNoSound")) { onAnswer(false) }
            Text(stringResource(R.string.vclip_privacy), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textTertiary, modifier = Modifier.padding(bottom = 16.dp))
        }
    }
}

/** The posters of the clips the question is about, side by side (one clip: its poster at its own shape). */
@Composable
private fun SheetThumbs(clips: List<ClipEntry>) {
    Row(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
        for (c in clips) {
            val bmp = remember(c.thumb) { c.thumb?.let { runCatching { BitmapFactory.decodeByteArray(it, 0, it.size) }.getOrNull() } }
            val w = if (clips.size == 1) (48f * c.aspect).coerceIn(40f, 72f) else 34f
            if (bmp != null) Image(bmp.asImageBitmap(), null, contentScale = ContentScale.Crop, modifier = Modifier.size(width = w.dp, height = 48.dp).clip(RoundedCornerShape(8.dp)))
        }
    }
}

@Composable
private fun SoundChoice(icon: androidx.compose.ui.graphics.vector.ImageVector, title: String, help: String, selected: Boolean, modifier: Modifier, onClick: () -> Unit) {
    val shape = RoundedCornerShape(Vmk.radii.card)
    Row(
        modifier.fillMaxWidth().heightIn(min = 64.dp).clip(shape).background(if (selected) Vmk.colors.primaryContainer else Vmk.colors.surfaceRaised)
            .clickable(role = Role.Button, onClick = onClick).padding(horizontal = 16.dp, vertical = 10.dp).semantics(mergeDescendants = true) { this.selected = selected; contentDescription = "$title. $help" },
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        Icon(icon, null, tint = Vmk.colors.primary, modifier = Modifier.size(24.dp))
        Column(Modifier.weight(1f)) {
            Text(title, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold, color = Vmk.colors.text)
            Text(help, style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary)
        }
        if (selected) Icon(Sym.Check, null, tint = Vmk.colors.primary, modifier = Modifier.size(22.dp))
    }
}
