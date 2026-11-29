package com.videomk.app.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Slider
import androidx.compose.material3.SliderDefaults
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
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
import androidx.compose.ui.semantics.toggleableState
import androidx.compose.ui.state.ToggleableState
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.videomk.app.R
import com.videomk.app.core.LibraryChoice
import com.videomk.app.core.LibraryClip
import com.videomk.app.core.LibraryCut
import com.videomk.app.core.LibraryPhase
import com.videomk.app.core.VideoLabels
import com.videomk.app.core.VideoUploadCaps

/**
 * A video of My media used in a new video: ONE question, once per video. Which 5 seconds (it starts at 0 and slides over the video; the picture under the slider is the frame at
 * that moment) and whether to use the video's own sound (off unless the person turns it on). Several videos ask one after the other; "use the same for all" answers the rest at once.
 * Closing the sheet without answering uses the first 5 seconds, no sound: nothing is ever left unanswered.
 */
@OptIn(ExperimentalMaterial3Api::class, androidx.compose.ui.ExperimentalComposeUiApi::class)
@Composable
fun LibraryChoiceSheet(composer: ComposerViewModel) {
    val asking = composer.libraryAsking.mapNotNull { id -> composer.libraryClips.firstOrNull { it.id == id } }
    val cur = asking.firstOrNull() ?: return
    val many = asking.size > 1
    val dur = cur.video.duration
    val maxStart = LibraryCut.maxStart(dur).toFloat()
    val canChoose = LibraryCut.canChoose(dur)
    var start by remember(cur.id) { mutableFloatStateOf(((cur.choice?.start ?: 0.0).toFloat()).coerceIn(0f, maxStart)) }
    var sound by remember(cur.id) { mutableStateOf(cur.choice?.sound ?: false) }
    var seekTo by remember(cur.id) { mutableFloatStateOf(start) }
    val position = remember(composer.libraryClips.size) { composer.library.filter { it.isVideo }.indexOfFirst { it.id == cur.id } + 1 }
    val range = LibraryCut.range(start.toDouble(), dur)
    val container = LocalContainerOrNull.current
    var url by remember(cur.id) { mutableStateOf<String?>(null) }
    LaunchedEffect(cur.id) { url = runCatching { container?.mediaApi?.item(cur.id)?.url }.getOrNull() }
    ModalBottomSheet(
        onDismissRequest = { composer.libraryClipper.dismiss() }, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true),
        shape = RoundedCornerShape(topStart = Vmk.radii.sheet, topEnd = Vmk.radii.sheet), containerColor = Vmk.colors.surface,
    ) {
        Column(
            Modifier.fillMaxWidth().padding(horizontal = Vmk.space.sheet).navigationBarsPadding().semantics { if (com.videomk.app.BuildConfig.DEBUG) testTagsAsResourceId = true }.testTag("libraryChoiceSheet"),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                Column(Modifier.weight(1f)) {
                    Text(stringResource(R.string.mvid_pick_title), style = MaterialTheme.typography.titleLarge, color = Vmk.colors.text, modifier = Modifier.semantics { heading() })
                    if (many) Text(stringResource(R.string.mvid_pick_position, maxOf(1, position), composer.library.count { it.isVideo }), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary)
                }
                GlassIconButton(Sym.Close, stringResource(R.string.common_close), { composer.libraryClipper.dismiss() }, Modifier.testTag("libraryChoiceClose"))
            }
            // the video at the chosen moment (its poster until the first frame is there)
            val ratio = if (cur.video.w > 0 && cur.video.h > 0) (cur.video.w.toFloat() / cur.video.h).coerceIn(0.56f, 1.8f) else 16f / 9f
            Box(Modifier.fillMaxWidth().heightIn(max = 260.dp).aspectRatio(ratio).align(Alignment.CenterHorizontally).clip(RoundedCornerShape(Vmk.radii.card)).background(Color.Black).testTag("libraryChoicePreview")) {
                val (player, firstFrame) = rememberVideoPlayer(url, muted = true, loop = false, play = false)
                LaunchedEffect(player, seekTo) { player?.seekTo((seekTo * 1000).toLong()) }
                VideoSurface(player, controls = false, modifier = Modifier.fillMaxSize())
                if (!firstFrame) PosterImage(cur.video, Modifier.fillMaxSize())
                Text(
                    stringResource(R.string.mvid_pick_range, VideoLabels.duration(start.toDouble()), VideoLabels.duration(minOf(start + 5.0, dur ?: (start + 5.0)))),
                    style = MaterialTheme.typography.labelMedium.copy(fontWeight = FontWeight.SemiBold), color = Color.White,
                    modifier = Modifier.align(Alignment.BottomStart).padding(8.dp).clip(RoundedCornerShape(50)).background(Color.Black.copy(alpha = 0.6f)).padding(horizontal = 10.dp, vertical = 3.dp).testTag("libraryChoiceRange"),
                )
            }
            if (canChoose) {
                val total = VideoLabels.duration(dur)
                val spoken = stringResource(R.string.mvid_pick_slider_desc, stringResource(R.string.mvid_pick_range, VideoLabels.duration(start.toDouble()), VideoLabels.duration(minOf(start + 5.0, dur ?: (start + 5.0)))))
                Column(Modifier.fillMaxWidth()) {
                    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                        Text(stringResource(R.string.mvid_pick_slider), style = MaterialTheme.typography.labelLarge, color = Vmk.colors.textSecondary)
                        Text(stringResource(R.string.mvid_pick_of_length, total), style = MaterialTheme.typography.labelLarge, color = Vmk.colors.textSecondary)
                    }
                    Slider(
                        value = start, onValueChange = { start = Math.round(it * 2) / 2f },   // half a second at a time
                        onValueChangeFinished = { seekTo = start }, valueRange = 0f..maxStart,
                        colors = SliderDefaults.colors(thumbColor = Vmk.colors.primary, activeTrackColor = Vmk.colors.primary, inactiveTrackColor = Vmk.colors.surface3),
                        modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp).semantics { contentDescription = spoken; stateDescription = range }.testTag("libraryChoiceSlider"),
                    )
                }
            } else {
                Text(stringResource(R.string.mvid_pick_whole), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary, modifier = Modifier.testTag("libraryChoiceWhole"))
            }
            if (cur.video.hasAudio) {
                val label = stringResource(R.string.mvid_pick_sound)
                val help = stringResource(R.string.mvid_pick_sound_help)
                Row(
                    Modifier.fillMaxWidth().heightIn(min = 64.dp).clip(RoundedCornerShape(Vmk.radii.card)).background(if (sound) Vmk.colors.primaryContainer else Vmk.colors.surfaceRaised)
                        .clickable(role = Role.Switch, onClickLabel = label) { sound = !sound }.padding(horizontal = 16.dp, vertical = 10.dp)
                        .semantics(mergeDescendants = true) { contentDescription = "$label. $help"; toggleableState = if (sound) ToggleableState.On else ToggleableState.Off }.testTag("libraryChoiceSound"),
                    verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(14.dp),
                ) {
                    Icon(if (sound) Sym.VolumeUp else Sym.VolumeOff, null, tint = Vmk.colors.primary, modifier = Modifier.size(24.dp))
                    Column(Modifier.weight(1f)) {
                        Text(label, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold, color = Vmk.colors.text)
                        Text(help, style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary)
                    }
                    Switch(checked = sound, onCheckedChange = null, modifier = Modifier.clearAndSetSemantics { })
                }
            } else {
                Text(stringResource(R.string.mvid_pick_no_sound), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary, modifier = Modifier.testTag("libraryChoiceNoSound"))
            }
            PrimaryButton(stringResource(R.string.mvid_pick_use), { composer.libraryClipper.choose(cur.id, LibraryChoice(if (canChoose) start.toDouble() else 0.0, sound && cur.video.hasAudio)) }, Modifier.testTag("libraryChoiceUse"))
            if (many) TextAction(pluralStringResource(R.plurals.mvid_pick_use_all, asking.size, asking.size), { composer.libraryClipper.chooseAll(LibraryChoice(if (canChoose) start.toDouble() else 0.0, sound && cur.video.hasAudio)) }, Modifier.align(Alignment.CenterHorizontally).testTag("libraryChoiceAll"))
            Text(stringResource(R.string.mvid_pick_note), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textTertiary, modifier = Modifier.padding(bottom = 16.dp))
        }
    }
}

/** What an attached My media video shows on its tile: a ring while the cut is prepared, a retry mark if it could not be, the sound mark once it is ready. Tapping it changes the 5 seconds. */
@Composable
fun LibraryClipOverlay(entry: LibraryClip?, modifier: Modifier = Modifier) {
    entry ?: return
    Box(modifier.fillMaxSize().clearAndSetSemantics { }, contentAlignment = Alignment.Center) {
        when (val p = entry.phase) {
            is LibraryPhase.Preparing, LibraryPhase.NeedsChoice -> {
                Box(Modifier.fillMaxSize().background(Color.Black.copy(alpha = 0.45f)))
                LiveRing(size = 24.dp, stroke = 2.5.dp, track = Color.White.copy(alpha = 0.3f), color = Color.White)
            }
            is LibraryPhase.Failed -> {
                Box(Modifier.fillMaxSize().background(Color.Black.copy(alpha = 0.55f)))
                Icon(if (p.failure.problem.retry) Sym.Refresh else Sym.Close, null, tint = Color.White, modifier = Modifier.size(24.dp))
            }
            LibraryPhase.Ready -> if (entry.choice?.sound == true) Box(Modifier.align(Alignment.BottomEnd).padding(4.dp).size(20.dp).clip(CircleShape).background(Color.Black.copy(alpha = 0.6f)), contentAlignment = Alignment.Center) {
                Icon(Sym.VolumeUp, null, tint = Color.White, modifier = Modifier.size(13.dp))
            }
        }
    }
}

/** The spoken label of an attached My media video: "From My media, video. Video, 40 seconds. Ready. 0:12 to 0:17. Sound off. Double tap to change." */
@Composable
fun libraryClipLabel(photo: com.videomk.app.core.MediaPhoto, entry: LibraryClip?): String {
    val base = stringResource(R.string.mvid_attached_video) + ". " + VideoLabels.tile(photo)
    return when (val p = entry?.phase) {
        null -> base
        is LibraryPhase.Preparing, LibraryPhase.NeedsChoice -> stringResource(R.string.mvid_prep_a11y_preparing, base)
        is LibraryPhase.Failed -> stringResource(R.string.mvid_prep_a11y_failed, base)
        LibraryPhase.Ready -> {
            val c = entry?.choice ?: LibraryChoice()
            val what = stringResource(R.string.mvid_pick_range, VideoLabels.duration(c.start), VideoLabels.duration(c.start + 5.0)) + ". " + stringResource(if (c.sound) R.string.mvid_prep_sound_on else R.string.mvid_prep_sound_off)
            stringResource(R.string.mvid_prep_a11y_ready, base, what)
        }
    }
}

/** Under the strip: how many videos are being prepared, and one card for any that could not be (Try again, Remove). */
@Composable
fun LibraryClipNotes(composer: ComposerViewModel, caps: VideoUploadCaps?, modifier: Modifier = Modifier) {
    val clips = composer.libraryClips
    val preparing = clips.count { it.phase is LibraryPhase.Preparing || it.phase is LibraryPhase.NeedsChoice }
    val failed = clips.filter { it.phase is LibraryPhase.Failed }
    Column(modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(6.dp)) {
        if (preparing > 0) {
            val text = pluralStringResource(R.plurals.mvid_prep_n, preparing, preparing)
            Row(Modifier.semantics { contentDescription = text; liveRegion = LiveRegionMode.Polite }.testTag("libraryPreparing"), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                LiveRing(size = 16.dp, stroke = 2.dp)
                Text(text, style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, modifier = Modifier.clearAndSetSemantics { })
            }
        }
        for (e in failed) {
            val f = (e.phase as LibraryPhase.Failed).failure
            val spoken = f.title() + ". " + f.body(caps)
            Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(Vmk.radii.field)).background(Vmk.colors.warningContainer).padding(horizontal = 12.dp, vertical = 8.dp).semantics(mergeDescendants = true) { contentDescription = spoken; liveRegion = LiveRegionMode.Polite }.testTag("libraryFailure")) {
                Text(f.title(), style = MaterialTheme.typography.titleSmall, color = Vmk.colors.text)
                Text(f.body(caps), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary)
                Row(horizontalArrangement = Arrangement.spacedBy(4.dp), modifier = Modifier.padding(start = 0.dp)) {
                    if (f.problem.retry) TextAction(stringResource(R.string.vclip_try_again), { composer.libraryClipper.retry(e.id) }, Modifier.testTag("libraryRetry"))
                    TextAction(stringResource(R.string.vclip_remove), { composer.removeLibrary(e.id) }, color = Vmk.colors.textSecondary, modifier = Modifier.testTag("libraryRemove"))
                }
            }
        }
    }
}
