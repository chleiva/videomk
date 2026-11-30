package com.videomk.app.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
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
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.media3.common.C
import androidx.media3.common.MediaItem
import androidx.media3.common.Player
import androidx.media3.common.util.UnstableApi
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.ui.AspectRatioFrameLayout
import androidx.media3.ui.PlayerView
import coil3.compose.AsyncImage
import coil3.request.ImageRequest
import com.videomk.app.R
import com.videomk.app.core.EditorBeat
import com.videomk.app.core.ScenePlayback
import com.videomk.app.core.ScenePoster
import com.videomk.app.core.ScenePreviews
import com.videomk.app.core.SceneKind

/** What TalkBack says of a scene's picture: "Scene 3 of 22, photo gallery, 9 seconds, preview". */
@Composable
internal fun scenePreviewDescription(beat: EditorBeat, position: Int, total: Int): String {
    val secs = beat.duration?.let { Math.round(it).toInt() }
    return if (secs != null) pluralStringResource(R.plurals.editor_preview_scene_desc, secs, secs, position, total, beat.label)
    else stringResource(R.string.editor_preview_scene_desc_no_length, position, total, beat.label)
}

/** The image cache key of a picture: the file behind the signed link, so a new link to the same picture is still a cache hit. */
@Composable
private fun posterRequest(url: String, prefix: String, placeholder: String? = null): ImageRequest {
    val context = LocalContext.current
    return remember(url) {
        val key = ScenePreviews.cacheKey(prefix, url)
        ImageRequest.Builder(context).data(url).memoryCacheKey(key).diskCacheKey(key).apply { if (placeholder != null) placeholderMemoryCacheKey(ScenePreviews.cacheKey("scene-s", placeholder)) }.build()
    }
}

/**
 * The leading tile of a scene card: the scene's own small picture (or, for a photo scene without one, its photo) on the same 64 x 44 dp tile and radius as the kind icon it replaces, the kind icon
 * as a small badge in the corner, a shimmer while it loads, and the plain kind icon when there is none (or it cannot be loaded). Small pictures only, so a list of 100 scenes stays light.
 */
@Composable
internal fun SceneTile(beat: EditorBeat, loading: Boolean, modifier: Modifier = Modifier) {
    val url = beat.poster?.small ?: beat.photo?.url?.takeIf { beat.kind == SceneKind.Image }
    Box(modifier.size(64.dp, 44.dp).clip(RoundedCornerShape(8.dp)).background(Vmk.colors.surfaceRaised).testTag("sceneTile"), contentAlignment = Alignment.Center) {
        var loaded by remember(url) { mutableStateOf(false) }
        var failed by remember(url) { mutableStateOf(false) }
        if (url != null && !failed) {
            AsyncImage(
                posterRequest(url, if (beat.poster != null) "scene-s" else "scene-photo"), null, contentScale = ContentScale.Crop, modifier = Modifier.fillMaxSize(),
                onSuccess = { loaded = true }, onError = { failed = true },
            )
            if (!loaded) MakingShimmer(Modifier.fillMaxSize())
            if (loaded) KindBadge(beat.kind, Modifier.align(Alignment.BottomStart).padding(3.dp))
        } else {
            Icon(beat.kind.icon(), null, tint = MaterialTheme.colorScheme.primary)
            if (url == null && loading) MakingShimmer(Modifier.fillMaxSize())
        }
    }
}

@Composable
private fun KindBadge(kind: SceneKind?, modifier: Modifier = Modifier) {
    Box(modifier.size(18.dp).clip(CircleShape).background(Color.Black.copy(alpha = 0.62f)), contentAlignment = Alignment.Center) {
        Icon(kind.icon(), null, tint = Color.White, modifier = Modifier.size(12.dp))
    }
}

/** The tile of a scene that has a picture is a button of its own (a 64 x 48 dp target) that opens the enlarged view; the rest of the card still opens the scene. */
@Composable
internal fun SceneTileButton(beat: EditorBeat, position: Int, total: Int, onOpen: () -> Unit, modifier: Modifier = Modifier) {
    val desc = scenePreviewDescription(beat, position, total)
    Box(
        modifier.size(64.dp, 48.dp).clickable(onClickLabel = stringResource(R.string.editor_preview_open), role = Role.Button, onClick = onOpen).semantics { contentDescription = desc }.testTag("sceneTileButton"),
        contentAlignment = Alignment.Center,
    ) { SceneTile(beat, loading = false) }
}

/**
 * The enlarged view of one scene (R260): the picture large (a play button on it when the published video can play just that scene, muted until the sound is switched on), previous and next arrows,
 * the scene's narration under it and "Edit words", which closes the view and opens the scene's own screen. A scene whose words were changed here still shows the picture of the published video, and says so.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun ScenePreviewSheet(
    beats: List<EditorBeat>, startId: String, edited: (String) -> Boolean, playback: (EditorBeat) -> ScenePlayback?,
    onEditWords: (String) -> Unit, onDismiss: () -> Unit,
) {
    var id by rememberSaveable { mutableStateOf(startId) }
    val beat = beats.firstOrNull { it.id == id }
    LaunchedEffect(beat == null) { if (beat == null) onDismiss() }
    if (beat == null) return
    val (pos, total) = ScenePreviews.position(beats, id) ?: (1 to beats.size)
    val prev = ScenePreviews.neighbour(beats, id, -1)
    val next = ScenePreviews.neighbour(beats, id, 1)
    ModalBottomSheet(
        onDismissRequest = onDismiss, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true), containerColor = Vmk.colors.surface,
        shape = RoundedCornerShape(topStart = Vmk.radii.sheet, topEnd = Vmk.radii.sheet),
    ) {
        Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(horizontal = Vmk.space.sheet).padding(bottom = Vmk.space.xxl).testTag("scenePreviewSheet"), verticalArrangement = Arrangement.spacedBy(Vmk.space.m)) {
            SheetHeader(stringResource(R.string.editor_preview_title, pos, total), onDismiss, closeTag = "scenePreviewClose")
            androidx.compose.runtime.key(beat.id) { ScenePicture(beat, pos, playback(beat)) }
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
                GlassIconButton(Sym.ArrowBack, stringResource(R.string.editor_preview_prev), { prev?.let { id = it } }, Modifier.testTag("scenePrev"), enabled = prev != null)
                Column(Modifier.weight(1f), horizontalAlignment = Alignment.CenterHorizontally) {
                    Text(beat.label, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold, color = MaterialTheme.colorScheme.primary, maxLines = 2, overflow = TextOverflow.Ellipsis)
                    Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        beat.duration?.let { Text(stringResource(R.string.len_short_seconds, Math.round(it).toInt()), style = MaterialTheme.typography.labelMedium, color = Vmk.colors.textSecondary) }
                        if (edited(beat.id)) Text(stringResource(R.string.editor_edited), style = MaterialTheme.typography.labelMedium, fontWeight = FontWeight.SemiBold, color = Vmk.colors.warning)
                    }
                }
                GlassIconButton(Sym.ArrowForward, stringResource(R.string.editor_preview_next), { next?.let { id = it } }, Modifier.testTag("sceneNext"), enabled = next != null)
            }
            Text(
                beat.narration.ifEmpty { stringResource(R.string.editor_preview_no_words) },
                style = MaterialTheme.typography.bodyLarge, color = Vmk.colors.text, modifier = Modifier.fillMaxWidth().testTag("sceneNarration"),
            )
            if (edited(beat.id) && beat.poster != null) Text(stringResource(R.string.editor_preview_before_edit), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary)
            PrimaryButton(stringResource(R.string.editor_preview_edit_words), onClick = { onEditWords(beat.id) }, modifier = Modifier.testTag("sceneEditWords"))
        }
    }
}

/** The large picture with its play button; while playing, the published video's own range of this scene. */
@androidx.annotation.OptIn(UnstableApi::class)
@Composable
private fun ScenePicture(beat: EditorBeat, position: Int, range: ScenePlayback?) {
    val context = LocalContext.current
    val poster: ScenePoster? = beat.poster
    var player by remember { mutableStateOf<ExoPlayer?>(null) }
    var shown by remember { mutableStateOf(false) }       // the video is on screen (playing or paused), not the picture
    var isPlaying by remember { mutableStateOf(false) }
    var muted by remember { mutableStateOf(true) }
    DisposableEffect(Unit) { onDispose { player?.release(); player = null } }
    androidx.lifecycle.compose.LifecycleEventEffect(androidx.lifecycle.Lifecycle.Event.ON_PAUSE) { player?.pause() }

    val attrs = remember { androidx.media3.common.AudioAttributes.Builder().setUsage(C.USAGE_MEDIA).setContentType(C.AUDIO_CONTENT_TYPE_MOVIE).build() }
    fun play(r: ScenePlayback) {
        val p = player ?: ExoPlayer.Builder(context).setAudioAttributes(attrs, false).build().also { np ->   // no audio focus while it is muted: a person's own music is not interrupted by a silent preview
            np.volume = 0f
            np.setMediaItem(MediaItem.Builder().setUri(r.url).setClippingConfiguration(MediaItem.ClippingConfiguration.Builder().setStartPositionMs(r.startMs).setEndPositionMs(r.endMs).build()).build())
            np.addListener(object : Player.Listener {
                override fun onIsPlayingChanged(playing: Boolean) { isPlaying = playing }
                override fun onPlaybackStateChanged(state: Int) { if (state == Player.STATE_ENDED) { np.pause(); np.seekTo(0); shown = false } }
            })
            np.prepare()
            player = np
        }
        p.seekTo(0)
        p.playWhenReady = true
        shown = true
    }
    fun setSound(on: Boolean) {
        muted = !on
        player?.let { it.setAudioAttributes(attrs, on); it.volume = if (on) 1f else 0f }
    }

    BoxWithConstraints(Modifier.fillMaxWidth(), contentAlignment = Alignment.Center) {
        val ratio = poster?.aspect ?: (16f / 9f)
        val frame = if (ratio >= 1f) Modifier.fillMaxWidth().aspectRatio(ratio) else Modifier.height(minOf(maxWidth / ratio, MAX_PREVIEW_TALL_DP.dp)).aspectRatio(ratio)
        Box(frame.clip(RoundedCornerShape(Vmk.radii.videoCard)).background(Color.Black).testTag("scenePicture"), contentAlignment = Alignment.Center) {
            val pl = player
            if (shown && pl != null) {
                AndroidView(
                    factory = { ctx -> PlayerView(ctx).apply { useController = false; resizeMode = AspectRatioFrameLayout.RESIZE_MODE_FIT; setShowBuffering(PlayerView.SHOW_BUFFERING_NEVER); this.player = pl } },
                    update = { if (it.player !== pl) it.player = pl }, onRelease = { it.player = null }, modifier = Modifier.fillMaxSize(),
                )
            } else if (poster != null) {
                AsyncImage(
                    posterRequest(poster.large, "scene-l", placeholder = poster.small), stringResource(R.string.editor_preview_image_desc, position),
                    contentScale = ContentScale.Fit, modifier = Modifier.fillMaxSize(),
                )
            } else {
                Icon(beat.kind.icon(), null, tint = Color.White.copy(alpha = 0.8f), modifier = Modifier.size(56.dp))
            }
            if (range != null) {
                GlassIconButton(
                    if (shown && isPlaying) Sym.Pause else Sym.PlayArrow,
                    stringResource(if (shown && isPlaying) R.string.editor_preview_pause else R.string.editor_preview_play),
                    { if (shown && isPlaying) player?.pause() else if (shown) player?.play() else play(range) },
                    (if (shown) Modifier.align(Alignment.BottomStart).padding(6.dp) else Modifier).testTag("scenePlay"), onDark = true, size = if (shown) 48.dp else 56.dp,
                )
                if (shown) GlassIconButton(
                    if (muted) Sym.VolumeOff else Sym.VolumeUp, stringResource(if (muted) R.string.editor_preview_sound_on else R.string.editor_preview_sound_off), { setSound(muted) },
                    Modifier.align(Alignment.BottomEnd).padding(6.dp).testTag("sceneSound"), onDark = true,
                )
            }
        }
    }
}

private const val MAX_PREVIEW_TALL_DP = 360
