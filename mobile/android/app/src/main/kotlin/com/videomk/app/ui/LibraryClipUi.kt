package com.videomk.app.ui

import android.graphics.BitmapFactory
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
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
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Slider
import androidx.compose.material3.SliderDefaults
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
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.semantics.testTagsAsResourceId
import androidx.compose.ui.unit.dp
import com.videomk.app.R
import com.videomk.app.core.AttachedItem
import com.videomk.app.core.ItemState
import com.videomk.app.core.LibraryCut
import com.videomk.app.core.VideoLabels
import com.videomk.app.core.VideoRules

/**
 * The sheet of one attached video (spec 3.7): its picture (a My media video plays muted), what is known about it on one line, and the things a person may do: Trim (optional, never asked for, for a
 * My media video: it picks the moment the used seconds start at), Try again (a phone video that did not upload), Keep in VideoMK library, and Remove. The first seconds are used by default:
 * nothing here is a question and nothing here says how many seconds (the server's number is used).
 */
@OptIn(ExperimentalMaterial3Api::class, androidx.compose.ui.ExperimentalComposeUiApi::class)
@Composable
internal fun VideoItemSheet(composer: ComposerViewModel, item: AttachedItem, onRemove: (AttachedItem) -> Unit, onDismiss: () -> Unit) {
    val container = LocalContainerOrNull.current
    val used = composer.caps.videoUpload?.usedSeconds ?: VideoRules.USED_SECONDS
    val library = composer.libraryClips.firstOrNull { it.id == item.id }
    val clip = composer.clips.firstOrNull { it.id == item.id }
    val whole = composer.wholeItems.firstOrNull { it.id == item.id }   // R253: a phone video that goes up whole (no Trim: the producer understands the whole video and picks its moments)
    val video = library?.video
    val dur = video?.duration ?: item.seconds
    val maxStart = LibraryCut.maxStart(dur, used).toFloat()
    val canTrim = library != null && LibraryCut.canChoose(dur, used)
    var trimming by remember(item.id) { mutableStateOf(false) }
    var start by remember(item.id) { mutableFloatStateOf((library?.choice?.start ?: 0.0).toFloat().coerceIn(0f, maxOf(0f, maxStart))) }
    var seekTo by remember(item.id) { mutableFloatStateOf(start) }
    var url by remember(item.id) { mutableStateOf<String?>(null) }
    LaunchedEffect(item.id) { if (library != null) url = runCatching { container?.mediaApi?.item(item.id)?.url }.getOrNull() }
    val usingText = if (library != null && start > 0f) stringResource(R.string.cx_video_using, VideoLabels.duration(start.toDouble()), VideoLabels.duration(minOf(start + used.toDouble(), dur ?: (start.toDouble() + used)))) else null
    ModalBottomSheet(onDismissRequest = onDismiss, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true), shape = RoundedCornerShape(topStart = Vmk.radii.sheet, topEnd = Vmk.radii.sheet), containerColor = Vmk.colors.surface) {
        Column(
            Modifier.fillMaxWidth().padding(horizontal = Vmk.space.sheet).navigationBarsPadding().semantics { if (com.videomk.app.BuildConfig.DEBUG) testTagsAsResourceId = true }.testTag("videoItemSheet"),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(stringResource(R.string.cx_tile_video_plain), style = MaterialTheme.typography.titleLarge, color = Vmk.colors.text, modifier = Modifier.weight(1f).semantics { heading() })
                GlassIconButton(Sym.Close, stringResource(R.string.common_close), onDismiss, Modifier.testTag("videoItemClose"))
            }
            val ratio = when {
                video != null && video.w > 0 && video.h > 0 -> (video.w.toFloat() / video.h).coerceIn(0.56f, 1.8f)
                clip != null -> clip.aspect.coerceIn(0.56f, 1.8f)
                else -> 16f / 9f
            }
            Box(Modifier.fillMaxWidth().heightIn(max = 260.dp).aspectRatio(ratio).align(Alignment.CenterHorizontally).clip(RoundedCornerShape(Vmk.radii.card)).background(Color.Black).testTag("videoItemPreview")) {
                if (video != null) {
                    val (player, firstFrame) = rememberVideoPlayer(url, muted = true, loop = false, play = false)
                    LaunchedEffect(player, seekTo) { player?.seekTo((seekTo * 1000).toLong()) }
                    VideoSurface(player, controls = false, modifier = Modifier.fillMaxSize())
                    if (!firstFrame) PosterImage(video, Modifier.fillMaxSize())
                } else {
                    val bmp = remember(clip?.thumb, whole?.poster) { clip?.thumb?.let { runCatching { BitmapFactory.decodeByteArray(it, 0, it.size) }.getOrNull() } ?: whole?.poster?.let { runCatching { BitmapFactory.decodeFile(it) }.getOrNull() } }
                    if (bmp != null) Image(bmp.asImageBitmap(), null, contentScale = ContentScale.Fit, modifier = Modifier.fillMaxSize())
                }
            }
            val facts = listOfNotNull(dur?.let { VideoLabels.duration(it) }, usingText, whole?.let { com.videomk.app.core.RawUploadAdvice.sizeText(it.size) }).joinToString(" · ")
            if (facts.isNotEmpty()) Text(facts, style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary, modifier = Modifier.testTag("videoItemFacts"))
            // a whole video that did not upload says why in the app's own words (the strip only says that it did not upload)
            whole?.failure?.let { f -> Text(f.text(), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.text, modifier = Modifier.semantics { liveRegion = LiveRegionMode.Polite }.testTag("videoItemFailure")) }
            // a phone video that did not work says why in its own words and what to do (the strip and the counter only say that it did not upload)
            (clip?.phase as? com.videomk.app.core.ClipPhase.Failed)?.failure?.let { f ->
                Text(f.title() + ". " + f.body(composer.caps.videoUpload), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.text, modifier = Modifier.semantics { liveRegion = LiveRegionMode.Polite }.testTag("videoItemFailure"))
            }
            if (trimming && canTrim) {
                val range = LibraryCut.range(start.toDouble(), dur, used)
                val spoken = stringResource(R.string.cx_video_trim) + ", " + range
                Slider(
                    value = start, onValueChange = { start = Math.round(it * 2) / 2f }, onValueChangeFinished = { seekTo = start; composer.trimLibrary(item.id, start.toDouble()) }, valueRange = 0f..maxStart,
                    colors = SliderDefaults.colors(thumbColor = Vmk.colors.primary, activeTrackColor = Vmk.colors.primary, inactiveTrackColor = Vmk.colors.surface3),
                    modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp).semantics { contentDescription = spoken; stateDescription = range }.testTag("videoItemSlider"),
                )
            }
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                if (canTrim) TextAction(if (trimming) stringResource(R.string.cx_grid_done) else stringResource(R.string.cx_video_trim), { trimming = !trimming }, Modifier.heightIn(min = Vmk.minTouch).testTag("videoItemTrim"))
                if ((item.state as? ItemState.Failed)?.canRetry == true) TextAction(stringResource(R.string.cx_up_retry), { composer.retryItem(item); onDismiss() }, Modifier.heightIn(min = Vmk.minTouch).testTag("videoItemRetry"))
                if (clip != null && clip.ready && clip.serverId != null && container?.mediaApi != null) {
                    val st = composer.keepUi(clip)
                    val label = stringResource(when (st) { ComposerViewModel.KeepUi.Kept -> R.string.mvid_kept; ComposerViewModel.KeepUi.Keeping -> R.string.mvid_keeping; else -> R.string.mvid_keep })
                    TextAction(label, { composer.keepClip(container.mediaApi, clip.id) }, Modifier.heightIn(min = Vmk.minTouch).testTag("videoItemKeep"), enabled = st == null || st == ComposerViewModel.KeepUi.Failed)
                }
                Box(Modifier.weight(1f)) {}
                TextAction(stringResource(R.string.cx_video_remove), { onRemove(item) }, Modifier.heightIn(min = Vmk.minTouch).testTag("videoItemRemove"), color = Vmk.colors.danger)
            }
            Box(Modifier.padding(bottom = 12.dp))
        }
    }
}
