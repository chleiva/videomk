package com.videomk.app.ui

import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.layout.statusBarsPadding
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import androidx.compose.ui.draw.alpha
import com.videomk.app.core.FirstRun
import android.content.Intent
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.testTagsAsResourceId
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.draw.clip
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.FlowRow
import android.os.Build
import com.videomk.app.core.DesignTokens
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.core.content.FileProvider
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LifecycleEventEffect
import com.videomk.app.R
import com.videomk.app.core.Txt
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.foundation.layout.width
import com.videomk.app.core.VideoItem
import com.videomk.app.core.Remix
import com.videomk.app.core.obj
import com.videomk.app.core.RemixKind
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.shape.RoundedCornerShape
import com.videomk.app.core.VideoStatus
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.Request
import java.io.File

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun VideoDetailScreen(
    app: AppViewModel, detail: VideoDetailViewModel, http: OkHttpClient, onBack: () -> Unit, onEdit: () -> Unit, onMakeAnother: () -> Unit = {}, onFeedback: () -> Unit = {}, onReport: () -> Unit = {}, onFixWord: (String) -> Unit = {}, shareApi: com.videomk.app.core.ShareLinkApi? = null,
    caps: com.videomk.app.core.Capabilities = com.videomk.app.core.Capabilities.FALLBACK, onRemix: (String, RemixKind?, String?) -> Unit = { _, _, _ -> }, onEditAndSend: ((String, com.videomk.app.core.RestoreSnapshot) -> Unit)? = null,
    /** W3.2 / W3.3: a started reuse opens its video; started shorts go to Videos. */ onOpenVideo: (String) -> Unit = {}, onOpenVideos: () -> Unit = {},
) {
    val state by app.state.collectAsState()
    val video = state.video(detail.videoId)
    val playback by detail.playback.collectAsState()
    val editRevision by app.editRevision.collectAsState()
    val initialRevision = rememberSaveable { editRevision }

    // PollWhileRunning reads the list every time this page becomes visible (also after the phone was locked), so a Making page turns into the player by itself
    PollWhileRunning(app)
    // back on a finished video: a link that has expired meanwhile (they are signed for a limited time) is replaced before the person taps anything
    LifecycleEventEffect(Lifecycle.Event.ON_START) { detail.onVisible() }
    LaunchedEffect(video?.status) { if (video?.status == VideoStatus.Complete) detail.load() }
    LaunchedEffect(editRevision) { if (editRevision != initialRevision && video?.status == VideoStatus.Complete) { app.refresh(); detail.reload() } }
    LifecycleEventEffect(Lifecycle.Event.ON_STOP) { detail.pause() }
    // why Continue or Start again could not be done (the server's own words): said once, here as on the list
    LaunchedEffect(state.retryNotice) { state.retryNotice?.let { app.undo.say(it); app.dismissRetryNotice() } }

    // deleted from here (or cancelled and removed): the page has nothing left to show
    LaunchedEffect(video?.id, state.hidden) { if (video != null && video.id in state.hidden) onBack() }
    var makingMenu by remember { mutableStateOf(false) }
    var confirmCancel by remember { mutableStateOf(false) }
    // spec 3.12: one confirmation, then the credits come back
    if (confirmCancel && video != null) androidx.compose.material3.AlertDialog(
        onDismissRequest = { confirmCancel = false },
        title = { Text(stringResource(R.string.cx_cancel_title)) }, text = { Text(stringResource(R.string.cx_cancel_body)) },
        confirmButton = { TextAction(stringResource(R.string.making_cancel), { confirmCancel = false; app.cancel(video) }, Modifier.testTag("cancelConfirm"), color = Vmk.colors.danger) },
        dismissButton = { TextAction(stringResource(R.string.cx_cancel_keep), { confirmCancel = false }, Modifier.testTag("cancelKeep")) },
    )
    Scaffold(
        containerColor = Vmk.colors.background,
        // only the way back, and while it is being made the one way out: More > Cancel video
        topBar = {
            VmkTopBar(onBack = onBack) {
                if (video?.status is VideoStatus.Running) Box {
                    GlassIconButton(Sym.MoreHoriz, stringResource(R.string.action_more), { makingMenu = true }, Modifier.testTag("makingMore"), enabled = video.id !in state.cancelling)
                    VmkMenu(makingMenu, { makingMenu = false }) {
                        VmkMenuItem(stringResource(R.string.making_cancel), Sym.Stop, Modifier.testTag("cancelVideo")) { makingMenu = false; confirmCancel = true }
                    }
                }
            }
        },
    ) { padding ->
        Box(Modifier.fillMaxSize().padding(padding)) {
            if (video == null) { FullScreenSpinner(); return@Box }
            val kind = when (video.status) { VideoStatus.Complete -> 1; is VideoStatus.Running -> 0; VideoStatus.Failed -> 2; VideoStatus.Rejected -> 3; VideoStatus.Cancelled -> 4 }
            // Making settles into the player with a cross-fade (the same component as the home card, in its roomier layout)
            SettleCrossfade(kind, Modifier.fillMaxSize()) { k ->
                Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(Vmk.space.l)) {
                    when (k) {
                        1 -> {
                            // R196: a first video that is opened for the first time is revealed (full screen, sound, a gentle haptic); one suggested next video stands under Share
                            val reveal = remember(video.id, video.status) { FirstRun.shouldReveal(video, state.firstVideoIds, state.revealed) }
                            val second = FirstRun.secondChip(video, caps, state.firstVideoIds, state.secondStarted)
                            PlayerSection(video, detail, playback, http, onEdit = { detail.pause(); onEdit() }, onMakeAnother = { detail.pause(); onMakeAnother() }, onFeedback = onFeedback, onReport = { detail.pause(); onReport() }, onFixWord = { detail.pause(); onFixWord(video.id) }, shareApi = shareApi, remixPrompt = Remix.prompt(state.briefs[video.id], video.title), caps = caps, onRemix = { p, k, a -> detail.pause(); onRemix(p, k, a) }, onOpenVideo = onOpenVideo, onOpenVideos = onOpenVideos, onDelete = { detail.pause(); app.delete(video) }, look = video.look ?: state.startedLooks[video.id], lookNote = state.lookNotes[video.id],
                                reveal = reveal, onRevealed = { app.markRevealed(video.id) }, second = second, secondBusy = video.id in state.startingSecond, onSecond = { app.startSecond(video) { detail.pause(); onBack() } },
                                refund = com.videomk.app.core.ExperimentalRefundRules.view(video.experimental, caps.experimentalLooks.refund, video.experimentalRefund, state.refundUsed), refundBusy = state.refundBusy, onRefund = { app.takeRefund(video) })
                        }
                        0 -> MakingBody(rememberMakingSnapshot(video, state), video.id, video.frameRatio, LocalContainerOrNull.current?.readyNotifier, Modifier.testTag("progressCard"),
                            phases = com.videomk.app.core.ProgressPhases.rows(video, video.id in state.watching), onCancel = if (video.id !in state.cancelling) ({ confirmCancel = true }) else null)
                        // a video that did not finish names itself and keeps its two ways on: the same card as on the list
                        else -> Column(Modifier.padding(horizontal = Vmk.space.screen)) {
                            ProblemCard(app, video, state, Modifier, "problemPage", onEditAndSend = onEditAndSend)
                        }
                    }
                }
            }
        }
    }
}

/** "1:20 · 1080p": the duration and the quality are the only metadata under the video. */
private fun captionOf(video: VideoItem): String? = listOfNotNull(video.durationSeconds?.let { duration(it) }, video.resolution?.takeIf { it.isNotBlank() }).joinToString(" · ").ifEmpty { null }

@OptIn(androidx.compose.foundation.layout.ExperimentalLayoutApi::class, ExperimentalMaterial3Api::class)
@Composable
private fun PlayerSection(
    video: VideoItem, detail: VideoDetailViewModel, playback: PlaybackState, http: OkHttpClient, onEdit: () -> Unit, onMakeAnother: () -> Unit, onFeedback: () -> Unit, onReport: () -> Unit = {}, onFixWord: () -> Unit = {}, shareApi: com.videomk.app.core.ShareLinkApi? = null,
    remixPrompt: String?, caps: com.videomk.app.core.Capabilities, onRemix: (String, RemixKind?, String?) -> Unit, onOpenVideo: (String) -> Unit = {}, onOpenVideos: () -> Unit = {}, onDelete: () -> Unit = {}, look: com.videomk.app.core.AppliedLook? = null, lookNote: String? = null,
    reveal: Boolean = false, onRevealed: () -> Unit = {}, second: FirstRun.Second? = null, secondBusy: Boolean = false, onSecond: () -> Unit = {},
    refund: com.videomk.app.core.RefundView? = null, refundBusy: Boolean = false, onRefund: () -> Unit = {},
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val fullScreen = rememberLauncherForActivityResult(FullScreenContract()) { r -> r?.let { detail.returnFromFullScreen(it.positionMs, it.playWhenReady, it.completed) } }
    val revealHaptics = rememberHaptics()
    // the reveal, once: the player opens full screen and starts (the sound follows the phone's media volume: nothing is forced on), a gentle haptic marks the moment, and it is never shown again
    LaunchedEffect(reveal, playback) {
        if (!reveal || playback !is PlaybackState.Ready || detail.player == null) return@LaunchedEffect
        onRevealed()
        val audio = context.getSystemService(Context.AUDIO_SERVICE) as? android.media.AudioManager
        detail.player?.volume = FirstRun.revealVolume(audio?.getStreamVolume(android.media.AudioManager.STREAM_MUSIC) ?: 1)
        revealHaptics.play(DesignTokens.Haptic.UploadDone)
        detail.enterFullScreen(video.isTall)?.let { fullScreen.launch(it.copy(playWhenReady = true)) }
    }

    // the picture is a rounded card a little wider than the text gutter; a tall video keeps its own shape
    Box(Modifier.padding(horizontal = Vmk.space.m)) {
        when (playback) {
            is PlaybackState.Ready -> InlinePlayer(detail.player, onFullScreen = { detail.enterFullScreen(video.isTall)?.let { fullScreen.launch(it) } }, ratio = video.frameRatio, onNew = onMakeAnother)
            is PlaybackState.Error -> Column(
                Modifier.fillMaxWidth().aspectRatio(maxOf(video.frameRatio, 1f)).clip(RoundedCornerShape(Vmk.radii.videoCard)).background(Vmk.colors.surface).padding(Vmk.space.xxl).testTag("playbackError"),
                horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(Vmk.space.m, Alignment.CenterVertically),
            ) {
                Icon(Sym.CloudOff, null, tint = Vmk.colors.textSecondary, modifier = Modifier.size(28.dp))
                Text(playback.message, style = MaterialTheme.typography.bodyLarge, color = Vmk.colors.text, textAlign = TextAlign.Center)
                TonalButton(stringResource(R.string.common_try_again), { detail.reload() }, icon = Sym.Refresh)
            }
            // the picture's place is kept while the link loads: nothing jumps when it arrives
            else -> Box(Modifier.fillMaxWidth().aspectRatio(maxOf(video.frameRatio, 1f)).clip(RoundedCornerShape(Vmk.radii.videoCard)).background(Vmk.colors.surfaceRaised), contentAlignment = Alignment.Center) { LiveRing(size = 28.dp) }
        }
    }

    Column(Modifier.padding(horizontal = Vmk.space.screen).padding(bottom = Vmk.space.xxl), verticalArrangement = Arrangement.spacedBy(Vmk.space.l)) {
        if (reveal) Text(stringResource(R.string.first_reveal_title), style = MaterialTheme.typography.titleMedium, color = Vmk.colors.primary, modifier = Modifier.semantics { heading(); liveRegion = androidx.compose.ui.semantics.LiveRegionMode.Polite }.testTag("revealTitle"))
        val liveAnnounce = stringResource(R.string.making_ready_announce, video.displayTitle)
        Column(verticalArrangement = Arrangement.spacedBy(Vmk.space.xs)) {
            Text(video.displayTitle, style = MaterialTheme.typography.titleLarge, color = Vmk.colors.text, maxLines = 4, overflow = androidx.compose.ui.text.style.TextOverflow.Ellipsis, modifier = Modifier.semantics { heading() }.testTag("videoTitle"))
            // the caption also carries the "ready" announcement for screen readers
            captionOf(video)?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, modifier = Modifier.semantics { contentDescription = "$liveAnnounce $it"; liveRegion = androidx.compose.ui.semantics.LiveRegionMode.Polite }.testTag("videoCaption")) }
            // R249 (spec 3.14): what the video used, once, in the server's words and only when something was left out: quiet secondary text, never a warning
            if (video.status is com.videomk.app.core.VideoStatus.Complete) video.leftOutLine?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, modifier = Modifier.testTag("leftOutLine")) }
            if (video.skippedMedia > 0) Text(androidx.compose.ui.res.pluralStringResource(R.plurals.lib_made_without, video.skippedMedia, video.skippedMedia), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, modifier = Modifier.testTag("madeWithoutDetail"))
        }

        val description = (playback as? PlaybackState.Ready)?.description
        var sharing by remember { mutableStateOf(false) }
        var shareOpen by rememberSaveable { mutableStateOf(false) }
        var shareError by remember { mutableStateOf<String?>(null) }
        var saving by remember { mutableStateOf(false) }
        var saved by remember { mutableStateOf(false) }
        var infoOpen by rememberSaveable { mutableStateOf(false) }
        var moreOpen by remember { mutableStateOf(false) }
        val url = (playback as? PlaybackState.Ready)?.url
        val shareFailedText = stringResource(R.string.share_failed)
        val saveFailedText = stringResource(R.string.video_save_failed)
        val savedText = stringResource(R.string.video_saved)
        val haptics = rememberHaptics()

        // Share is the one labelled primary; Save, Edit, Info and More are quiet icons. They wrap to a second row at large text sizes, never clip.
        FlowRow(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(Vmk.space.s), verticalArrangement = Arrangement.spacedBy(Vmk.space.s), itemVerticalAlignment = Alignment.CenterVertically) {
            val shareLabel = stringResource(if (sharing) R.string.share_preparing else R.string.share_action)
            PrimaryButton(shareLabel, onClick = {
                if (url == null || sharing) return@PrimaryButton
                shareOpen = true   // R349: the share sheet (Share link, Share video file, Download); the file share is the sheet's own choice now
            }, modifier = Modifier.testTag("shareButton"), enabled = url != null, fill = false) {
                if (sharing) LiveRing(size = 20.dp, track = Color.White.copy(alpha = 0.3f), color = Color.White) else Icon(Sym.Share, null, Modifier.size(20.dp), tint = androidx.compose.material3.LocalContentColor.current)
                Text(shareLabel, style = VmkType.cta, color = androidx.compose.material3.LocalContentColor.current)
            }
            if (Build.VERSION.SDK_INT >= 29) {
                if (saving) Box(Modifier.size(Vmk.minTouch).semantics { contentDescription = Txt.s(R.string.video_saving) }, contentAlignment = Alignment.Center) { LiveRing() }
                else GlassIconButton(
                    if (saved) Sym.Check else Sym.Download, stringResource(R.string.video_save), enabled = url != null,
                    onClick = {
                        val u = url ?: return@GlassIconButton
                        saving = true; shareError = null; saved = false
                        scope.launch {
                            try { saveVideoToGallery(context, http, u, video.displayTitle); saved = true; haptics.play(DesignTokens.Haptic.UploadDone); android.widget.Toast.makeText(context, savedText, android.widget.Toast.LENGTH_SHORT).show() } catch (e: Exception) { shareError = saveFailedText; haptics.play(DesignTokens.Haptic.Warning) }
                            saving = false
                        }
                    },
                    modifier = Modifier.testTag("saveButton"),
                )
            }
            if (video.editable) GlassIconButton(Sym.Edit, stringResource(R.string.video_edit_desc), onEdit, Modifier.testTag("editButton"))
            GlassIconButton(Sym.Info, stringResource(R.string.action_info), { infoOpen = true }, Modifier.testTag("infoButton"), enabled = description != null)
            Box {
                GlassIconButton(Sym.MoreHoriz, stringResource(R.string.action_more), { moreOpen = true }, Modifier.testTag("moreButton"))
                // New video already lives on the end card and the tab bar: More holds what has no other place
                VmkMenu(moreOpen, { moreOpen = false }) {
                    // R406: only when the server says this finished video can have a word fixed (`can_fix_word`)
                    if (com.videomk.app.core.FixWord.offered(video.canFixWord, video.status == VideoStatus.Complete)) VmkMenuItem(stringResource(R.string.fix_menu), Sym.Edit, Modifier.testTag("fixWordMenu")) { moreOpen = false; onFixWord() }
                    VmkMenuItem(stringResource(R.string.feedback_title), Sym.ChatBubbleOutline, Modifier.testTag("feedbackLink")) { moreOpen = false; onFeedback() }
                    VmkMenuItem(stringResource(R.string.report_title), Sym.Warning, Modifier.testTag("reportVideo")) { moreOpen = false; onReport() }   // R269: "Report this video" (docs/AI_CONSENT_AND_REPORT_2026-11-30.md)
                    VmkMenuItem(stringResource(R.string.video_delete), Sym.Delete, Modifier.testTag("deleteVideo"), danger = true) { moreOpen = false; onDelete() }
                }
            }
        }
        if (shareOpen) ShareLinkSheet(
            api = shareApi, videoId = video.id, title = video.displayTitle, owner = video.editable, fileReady = url != null, sharingFile = sharing, saving = saving, canDownload = Build.VERSION.SDK_INT >= 29,
            onShareFile = {
                val u = url ?: return@ShareLinkSheet
                if (sharing) return@ShareLinkSheet
                sharing = true; shareError = null
                scope.launch {
                    try { shareVideo(context, http, u, video.displayTitle); haptics.play(DesignTokens.Haptic.UploadDone) } catch (e: Exception) { shareError = shareFailedText; haptics.play(DesignTokens.Haptic.Warning) }
                    sharing = false
                }
            },
            onDownload = {
                val u = url ?: return@ShareLinkSheet
                saving = true; shareError = null; saved = false
                scope.launch {
                    try { saveVideoToGallery(context, http, u, video.displayTitle); saved = true; haptics.play(DesignTokens.Haptic.UploadDone); android.widget.Toast.makeText(context, savedText, android.widget.Toast.LENGTH_SHORT).show() }
                    catch (e: Exception) { shareError = saveFailedText; haptics.play(DesignTokens.Haptic.Warning) }
                    saving = false
                }
            },
            onShareLink = { link -> shareLinkText(context, link, video.displayTitle) },
            onClose = { shareOpen = false },
        )
        shareError?.let {
            Row(Modifier.fillMaxWidth().semantics { liveRegion = androidx.compose.ui.semantics.LiveRegionMode.Assertive }, verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
                Icon(Sym.Warning, null, tint = Vmk.colors.danger, modifier = Modifier.size(18.dp))
                Text(it, color = Vmk.colors.text, style = MaterialTheme.typography.bodyMedium)
            }
        }

        // R196: the one suggested next video of a first video: the same idea in the other look, one tap (`generate {"from_video"}`); it stands in place of the Make another chips
        if (second != null) SparkleChip(
            stringResource(if (second == FirstRun.Second.Real) R.string.first_second_real else R.string.first_second_sketch),
            { if (!secondBusy) { haptics.play(DesignTokens.Haptic.Selection); onSecond() } },
            Modifier.alpha(if (secondBusy) 0.5f else 1f).padding(top = Vmk.space.s).testTag("secondVideo"), onClickLabel = stringResource(R.string.lib_new_video),
        )

        // "Make another": the same idea with one choice changed. A chip opens Create filled from the video's whole request (W2.3: `GET videos/{id}/draft`; nothing is sent there until the person taps
        // Create); only what this server can make is offered. W3.2 / W3.3: with the server's offers, the shape and language chips open the reuse sheet and "Make shorts" comes first.
        val features = LocalContainerOrNull.current?.features
        var reuse by remember(video.id) { mutableStateOf<com.videomk.app.core.ReuseOffer?>(null) }
        var shorts by remember(video.id) { mutableStateOf<com.videomk.app.core.ShortsOffer?>(null) }
        var reuseOpen by remember(video.id) { mutableStateOf<Pair<com.videomk.app.core.ReuseKind, String>?>(null) }
        var shortsOpen by remember(video.id) { mutableStateOf(false) }
        LaunchedEffect(video.id, video.status) {
            if (features == null || video.status != VideoStatus.Complete || second != null) return@LaunchedEffect
            reuse = features.reuseOffer(video.id)   // once per screen; no model call
            shorts = runCatching { features.shortsOffer(video.id, peek = true) }.getOrNull()   // peek: no model call
            if (com.videomk.app.DebugHooks.enabled) com.videomk.app.DebugHooks.note("NF", "reuse=${reuse != null} shorts=${shorts?.offered}")
        }
        val appLang = Txt.localeTag.take(2)
        val shortsOffered = shorts?.offered == true
        // with the server's reuse offer the language chip names the language the offer would make (it knows the video's own language: an English video in the Spanish app is offered in Spanish)
        val reuseLangKind = reuse?.language?.let { com.videomk.app.core.ReuseOffer.languageTarget(appLang, reuse) }?.let { t -> if (t == "es") RemixKind.Spanish else if (t == "en") RemixKind.English else null }
        val offers = remember(video, caps, remixPrompt, shortsOffered, reuseLangKind) {
            Remix.offers(video, caps, appLang, remixPrompt != null).filter { !(it == RemixKind.Short && shortsOffered && !video.isTall) }
                .map { k -> if (reuseLangKind != null && (k == RemixKind.Spanish || k == RemixKind.English)) reuseLangKind else k }
        }
        val wide = reuse?.shape != null && video.isTall   // a tall video gets "Landscape version"
        // no header: the sparkle already says "a suggestion" (the video page's budget is 8 words)
        if (second == null && remixPrompt != null && (offers.isNotEmpty() || shortsOffered || wide)) FlowRow(Modifier.padding(top = Vmk.space.s).testTag("remix"), horizontalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
            if (shortsOffered) SparkleChip(stringResource(R.string.watch_shorts_chip), { haptics.play(DesignTokens.Haptic.Selection); detail.pause(); shortsOpen = true }, Modifier.testTag("remix-shorts"))
            for (k in offers) SparkleChip(
                stringResource(when (k) { RemixKind.Short -> R.string.remix_short; RemixKind.Spanish -> R.string.remix_spanish; RemixKind.English -> R.string.remix_english; RemixKind.Cut30 -> R.string.remix_cut30 }),
                {
                    haptics.play(DesignTokens.Haptic.Selection)
                    val r = reuse
                    when {
                        k == RemixKind.Short && r?.shape != null -> reuseOpen = com.videomk.app.core.ReuseKind.Shape to com.videomk.app.core.ReuseOffer.shapeTarget(video.aspect).first
                        (k == RemixKind.Spanish || k == RemixKind.English) && r?.language != null -> reuseOpen = com.videomk.app.core.ReuseKind.Language to com.videomk.app.core.ReuseOffer.languageTarget(appLang, r)
                        else -> onRemix(remixPrompt, k, null)
                    }
                }, Modifier.testTag("remix-${k.name}"), onClickLabel = stringResource(R.string.lib_new_video),
            )
            if (wide) SparkleChip(stringResource(R.string.watch_another_wide), { haptics.play(DesignTokens.Haptic.Selection); reuseOpen = com.videomk.app.core.ReuseKind.Shape to "16:9" }, Modifier.testTag("remix-wide"))
        }
        reuse?.let { r -> if (second == null && remixPrompt != null) ReuseLines(r, appLang, video.aspect) }
        if (reuseOpen != null && features != null) reuse?.let { r ->
            val (kind, target) = reuseOpen!!
            ReuseSheet(features, r, kind, target,
                onInCreate = { choice -> reuseOpen = null; onRemix(remixPrompt ?: video.displayTitle, if (kind == com.videomk.app.core.ReuseKind.Language) (if (choice == "es") RemixKind.Spanish else RemixKind.English) else null, if (kind == com.videomk.app.core.ReuseKind.Shape) choice else null) },
                onStarted = { id -> reuseOpen = null; onOpenVideo(id) }, onClose = { reuseOpen = null })
        }
        if (shortsOpen && features != null) ShortsSheet(features, video.id, (playback as? PlaybackState.Ready)?.url, onOpenVideos = { shortsOpen = false; onOpenVideos() }, onClose = { shortsOpen = false })
        // slice 5: "What we did with your request" (only with the video's record)
        // debug screenshots only (`vmk_debug_open video:<id>:delivery`): the real server record of src/test fixtures, for a video made before the record existed
        val debugDelivery = if (com.videomk.app.DebugHooks.enabled && com.videomk.app.DebugHooks.lastOpen?.endsWith(":delivery") == true) remember {
            runCatching { val all = com.videomk.app.core.parseObject(context.assets.open("delivery_adapted.json").bufferedReader().readText()); com.videomk.app.core.DeliveryView.parse(all.obj(Txt.localeTag.take(2)) ?: all.obj("en")) }.getOrNull()
        } else null
        ((playback as? PlaybackState.Ready)?.delivery ?: debugDelivery)?.let { DeliverySection(it) }

        // R277: ONE confirmation for the one-time courtesy, then a calm line (the server decides; nothing is asked before this)
        var refundAsk by rememberSaveable { mutableStateOf(false) }
        if (refundAsk && refund is com.videomk.app.core.RefundView.Offer) androidx.compose.material3.AlertDialog(
            onDismissRequest = { if (!refundBusy) refundAsk = false },
            title = { Text(Txt.n(R.plurals.xref_confirm_title, refund.credits)) }, text = { Text(refund.confirmBody, modifier = Modifier.testTag("refundConfirmBody")) },   // R412: the server's text
            confirmButton = { TextAction(stringResource(R.string.xref_confirm), { refundAsk = false; onRefund() }, Modifier.testTag("refundConfirm")) },
            dismissButton = { TextAction(stringResource(R.string.xref_keep), { refundAsk = false }, Modifier.testTag("refundKeep")) },
        )
        if (infoOpen && description != null) InfoSheet(description, look?.infoLine(caps.lookPicker), listOfNotNull(look?.why, lookNote).distinct(), experimentalTag = video.experimental.takeIf { it }?.let { com.videomk.app.core.ExperimentalRules.label(caps.experimentalLooks) }, refund = refund, refundBusy = refundBusy, onRefundAsk = { refundAsk = true }, onDismiss = { infoOpen = false })
    }
}

/**
 * Info, in three short groups: About (made with AI, captions are part of the picture), the description, and the sources and credits with their links.
 * One Copy button for the description with its credits.
 */
@OptIn(ExperimentalMaterial3Api::class, androidx.compose.ui.ExperimentalComposeUiApi::class)
@Composable
private fun InfoSheet(description: String, lookLine: String?, lookWhy: List<String>, experimentalTag: String? = null, refund: com.videomk.app.core.RefundView? = null, refundBusy: Boolean = false, onRefundAsk: () -> Unit = {}, onDismiss: () -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var copied by remember { mutableStateOf(false) }
    val parts = remember(description) { com.videomk.app.core.InfoText.split(description) }
    androidx.compose.material3.ModalBottomSheet(onDismissRequest = onDismiss, containerColor = Vmk.colors.surface, shape = RoundedCornerShape(topStart = Vmk.radii.sheet, topEnd = Vmk.radii.sheet), modifier = Modifier.testTag("infoSheet")) {
        Column(Modifier.padding(horizontal = Vmk.space.sheet).padding(bottom = Vmk.space.xxl).verticalScroll(rememberScrollState()).semantics { if (com.videomk.app.BuildConfig.DEBUG) testTagsAsResourceId = true }, verticalArrangement = Arrangement.spacedBy(Vmk.space.l)) {
            SheetHeader(stringResource(R.string.video_info_title), onDismiss)
            Column(verticalArrangement = Arrangement.spacedBy(Vmk.space.xs)) {
                Overline(stringResource(R.string.info_about))
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Vmk.space.s)) { Sparkle(size = 16.dp); Text(stringResource(R.string.info_made_with_ai), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.text) }
                Text(stringResource(R.string.info_captions), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary)
            }
            // the look the video was made in, and why (the director's reason, or the server's sentence when the chosen look was adapted)
            if (lookLine != null) Column(Modifier.semantics(mergeDescendants = true) { }.testTag("infoLook"), verticalArrangement = Arrangement.spacedBy(Vmk.space.xs)) {
                Overline(stringResource(R.string.create_look))
                // R275: a video whose record says its look is experimental carries the small tag (read aloud after the look)
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
                    Text(lookLine, style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.text, modifier = Modifier.weight(1f, fill = false))
                    if (experimentalTag != null) ExperimentalTag(experimentalTag, Modifier.testTag("infoExperimental"))
                }
                for (w in lookWhy) Text(w, style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary)
            }
            // R277: the quiet row of the one-time refund: the offer (one action) or the plain fact that it was used
            when (refund) {
                is com.videomk.app.core.RefundView.Offer -> Column(Modifier.semantics(mergeDescendants = true) { }.testTag("infoRefund"), verticalArrangement = Arrangement.spacedBy(Vmk.space.xs)) {
                    Text(stringResource(R.string.xref_title), style = MaterialTheme.typography.titleSmall, color = Vmk.colors.text)
                    Text(refund.body, style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary, modifier = Modifier.testTag("refundBody"))   // R412: the server's text, never a Cartoon line of ours
                    TonalButton(stringResource(R.string.xref_action), { if (!refundBusy) onRefundAsk() }, Modifier.testTag("refundAction").alpha(if (refundBusy) 0.5f else 1f))
                }
                is com.videomk.app.core.RefundView.Used -> Text(stringResource(R.string.xref_used, com.videomk.app.core.ExperimentalRefundRules.date(refund.at)), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary, modifier = Modifier.testTag("infoRefundUsed"))
                null -> Unit
            }
            if (parts.about.isNotBlank()) androidx.compose.foundation.text.selection.SelectionContainer { Text(parts.about, style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.text) }
            if (parts.credits.isNotBlank()) Column(verticalArrangement = Arrangement.spacedBy(Vmk.space.xs)) {
                Overline(stringResource(R.string.info_sources))
                androidx.compose.foundation.text.selection.SelectionContainer { Text(linkified(parts.credits, MaterialTheme.colorScheme.primary), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary) }
            }
            TonalButton(
                stringResource(if (copied) R.string.share_copied else R.string.video_copy), { copyText(context, Txt.s(R.string.share_clip_label_description), description); copied = true; scope.launch { delay(2000); copied = false } },
                Modifier.testTag("copyDescription"), icon = if (copied) Sym.Check else Sym.ContentCopy,
            )
        }
    }
}

private fun Modifier.androidAspect(): Modifier = this.then(Modifier.heightIn(min = 200.dp))

private fun copyText(context: Context, label: String, text: String) {
    runCatching { (context.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager).setPrimaryClip(ClipData.newPlainText(label, text)) }
}

/** Copies the video into the phone's gallery (Movies/VideoMK) through MediaStore: no storage permission is needed from Android 10; older versions do not offer Save. */
@androidx.annotation.RequiresApi(29)
internal suspend fun saveVideoToGallery(context: Context, http: OkHttpClient, url: String, name: String) {
    withContext(Dispatchers.IO) {
        val safe = name.replace(Regex("[^\\p{L}\\p{N} _.-]"), "-").trim().ifEmpty { "video" }.take(80)
        val values = android.content.ContentValues().apply {
            put(android.provider.MediaStore.Video.Media.DISPLAY_NAME, "$safe.mp4")
            put(android.provider.MediaStore.Video.Media.MIME_TYPE, "video/mp4")
            put(android.provider.MediaStore.Video.Media.RELATIVE_PATH, "Movies/VideoMK")
            put(android.provider.MediaStore.Video.Media.IS_PENDING, 1)
        }
        val resolver = context.contentResolver
        val uri = resolver.insert(android.provider.MediaStore.Video.Media.EXTERNAL_CONTENT_URI, values) ?: throw java.io.IOException("no gallery")
        try {
            http.newCall(Request.Builder().url(url).build()).execute().use { r ->
                if (!r.isSuccessful) throw java.io.IOException("download failed")
                resolver.openOutputStream(uri)?.use { out -> r.body.byteStream().use { it.copyTo(out) } } ?: throw java.io.IOException("no output")
            }
            resolver.update(uri, android.content.ContentValues().apply { put(android.provider.MediaStore.Video.Media.IS_PENDING, 0) }, null, null)
        } catch (e: Exception) { runCatching { resolver.delete(uri, null, null) }; throw e }
    }
}

/** R349: hands the LINK (text only, no file) to the system share sheet, (the page it opens says what it is). */
internal fun shareLinkText(context: Context, link: String, title: String) {
    val send = Intent(Intent.ACTION_SEND).apply { type = "text/plain"; putExtra(Intent.EXTRA_SUBJECT, title); putExtra(Intent.EXTRA_TEXT, link) }
    context.startActivity(Intent.createChooser(send, Txt.s(R.string.sharel_chooser_title)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
}

/** Downloads the MP4 only when the user actually shares it, then hands the file to the share sheet. */
internal suspend fun shareVideo(context: Context, http: OkHttpClient, url: String, name: String) {
    val file = withContext(Dispatchers.IO) {
        val dir = File(context.cacheDir, "shared").apply { mkdirs(); listFiles()?.forEach { it.delete() } }
        val safe = name.replace(Regex("[^\\p{L}\\p{N} _.-]"), "-").trim().ifEmpty { "video" }.take(80)
        val out = File(dir, "$safe.mp4")
        http.newCall(Request.Builder().url(url).build()).execute().use { r ->
            if (!r.isSuccessful) throw java.io.IOException("download failed")
            r.body.byteStream().use { input -> out.outputStream().use { input.copyTo(it) } }
        }
        out
    }
    val uri = FileProvider.getUriForFile(context, "${context.packageName}.fileprovider", file)
    val send = Intent(Intent.ACTION_SEND).apply {
        type = "video/mp4"
        putExtra(Intent.EXTRA_STREAM, uri)
        putExtra(Intent.EXTRA_TITLE, name)
        addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
    }
    context.startActivity(Intent.createChooser(send, Txt.s(R.string.share_chooser_title)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
}

@Composable
private fun MessageCard(title: String, body: String, icon: androidx.compose.ui.graphics.vector.ImageVector, color: Color) {
    Card {
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Icon(icon, null, tint = color)
                Text(title, style = MaterialTheme.typography.titleMedium, color = color)
            }
            Text(body, color = Vmk.colors.textSecondary)
        }
    }
}

@Composable
fun ProgressCard(stage: VideoStatus.Stage) {
    val doneText = stringResource(R.string.video_step_done); val activeText = stringResource(R.string.video_step_active); val waitingText = stringResource(R.string.video_step_waiting)
    Card(Modifier.testTag("progressCard")) {
        Column(verticalArrangement = Arrangement.spacedBy(14.dp)) {
            Text(stringResource(R.string.lib_making_title), style = MaterialTheme.typography.titleMedium, color = Vmk.colors.text)
            Text(stringResource(R.string.video_progress_body), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary)
            for (s in VideoStatus.Stage.entries) {
                Row(
                    Modifier.semantics(mergeDescendants = true) { stateDescription = if (s < stage) doneText else if (s == stage) activeText else waitingText },
                    horizontalArrangement = Arrangement.spacedBy(10.dp), verticalAlignment = Alignment.CenterVertically,
                ) {
                    when {
                        s < stage -> Icon(Sym.CheckCircle, null, tint = Vmk.colors.success, modifier = Modifier.size(22.dp))
                        s == stage -> CircularProgressIndicator(Modifier.size(20.dp), strokeWidth = 2.dp)
                        else -> Icon(Sym.RadioButtonUnchecked, null, tint = Vmk.colors.textSecondary, modifier = Modifier.size(22.dp))
                    }
                    Text(s.title, color = if (s <= stage) Vmk.colors.text else Vmk.colors.textSecondary)
                }
            }
        }
    }
}
