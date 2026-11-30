package com.videomk.app.ui

import android.net.Uri
import android.os.Build
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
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
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.media3.common.MediaItem
import androidx.media3.common.PlaybackException
import androidx.media3.common.Player
import androidx.media3.exoplayer.ExoPlayer
import com.videomk.app.R
import com.videomk.app.core.DesignTokens
import com.videomk.app.core.LvAction
import com.videomk.app.core.LvCard
import com.videomk.app.core.LvChip
import com.videomk.app.core.LvCopy
import com.videomk.app.core.LvError
import com.videomk.app.core.LvFailureView
import com.videomk.app.core.LvFootage
import com.videomk.app.core.LvFootagePhase
import com.videomk.app.core.LvHub
import com.videomk.app.core.LvMoment
import com.videomk.app.core.LvNames
import com.videomk.app.core.LvPhase
import com.videomk.app.core.LvRules
import com.videomk.app.core.LvStepState
import com.videomk.app.core.LvStop
import com.videomk.app.core.LvText
import com.videomk.app.core.Txt
import com.videomk.app.data.AndroidLvMediaReader
import kotlinx.coroutines.launch
import okhttp3.OkHttpClient
import java.io.File

/**
 * R228 slice C: what one summary shows (docs/LONG_VIDEO_APP_SCREENS_2026-11-29.md 3.6 to 3.8; boards 3, 5): Progress while it works, then the Result or a failure, in the same place ("replaces itself").
 * Closing it with X leaves the job running. Nothing here decides: the card, the failure view and the sentences are pure data from core/LongVideo*.kt.
 */
@Composable
fun LvDetailScreen(
    hub: LvHub, key: String, http: OkHttpClient, trimOn: Boolean, onBack: () -> Unit, onChoose: () -> Unit, onWallet: () -> Unit, onSeePlans: () -> Unit, onList: () -> Unit,
) {
    val st by hub.state.collectAsState()
    val card = st.find(key)
    val haptics = rememberHaptics()
    val view = LocalView.current
    // one haptic and one announcement when the summary ends while this screen is open
    val seenEnded = remember { mutableIntStateOf(st.ended) }
    LaunchedEffect(st.ended) {
        if (st.ended > seenEnded.intValue) {
            val j = st.lastEnded
            if (j != null && card?.jobId == j.id) {
                val ok = j.status == "done" || j.status == "degraded"
                haptics.play(if (ok) DesignTokens.Haptic.VideoReady else DesignTokens.Haptic.Warning)
                view.announceForAccessibility(Txt.s(if (ok) R.string.lv_notify_ready_title else R.string.lv_notify_failed_title))
            }
        }
        seenEnded.intValue = st.ended
    }
    LaunchedEffect(key) { if (card == null) hub.refreshList() }
    when {
        card == null -> if (!st.list.loadedOnce) Box(Modifier.fillMaxSize().background(Vmk.colors.background)) { FullScreenSpinner() } else LaunchedEffect(Unit) { onBack() }
        card.active -> LvProgressScreen(hub, card, onBack, onWallet)
        card.finished -> LvResultScreen(hub, card, http, onBack)
        else -> LvFailureScreen(hub, card, trimOn, onBack, onChoose, onWallet, onSeePlans, onList)
    }
}

// ---- progress (boards 3a to 3d)

@Composable
private fun LvProgressScreen(hub: LvHub, card: LvCard, onBack: () -> Unit, onWallet: () -> Unit) {
    val container = LocalContainerOrNull.current
    val st by hub.state.collectAsState()
    val elapsed by rememberElapsed(hub, card.jobId)
    val still = reduceMotion(LocalContext.current)
    var stopOpen by remember { mutableStateOf(false) }
    var busy by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    val problem = card.jobId?.let { st.pollProblem[it] }
    val multi = card.rows.size > 1
    val title = LvCopy.title(card)
    Scaffold(containerColor = Vmk.colors.background, contentWindowInsets = androidx.compose.foundation.layout.WindowInsets(0), topBar = { VmkTopBar(title = stringResource(R.string.lv_progress_title), onBack = onBack, close = true) }) { pad ->
        Column(Modifier.fillMaxSize().padding(pad)) {
            Column(Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(horizontal = Vmk.space.screen).padding(bottom = Vmk.space.l), verticalArrangement = Arrangement.spacedBy(Vmk.space.l)) {
                if (multi) {
                    Column(Modifier.padding(top = Vmk.space.s), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                        Text(stringResource(R.string.lv_progress_multi_title, card.videos), style = MaterialTheme.typography.headlineSmall, color = Vmk.colors.text, modifier = Modifier.semantics { heading() })
                        card.credits?.let { Text(stringResource(R.string.lv_progress_multi_sub, LvText.credits(it)), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary) }
                    }
                    var open by remember { mutableStateOf<String?>(null) }
                    for (r in card.rows) LvVideoRowCard(card, r, expanded = open == r.videoId, elapsed = elapsed) { open = if (open == r.videoId) null else r.videoId }
                } else {
                    LvHero(card, title, elapsed, still)
                    LvSteps(card)
                }
                // states that need the person or say what is happening
                if (card.phase == LvPhase.PriceChanged) LvNotice(Txt.s(R.string.lv_price_changed, LvText.credits(card.credits ?: 0)))
                if (card.phase == LvPhase.WaitingCredits) {
                    LvNotice(Txt.s(R.string.lv_wait_credits))
                    card.request?.failureMessage?.let { Text(it, style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary) }   // the server's own sentence, as it came
                }
                if (card.phase == LvPhase.Uploading || card.phase == LvPhase.WaitingWifi || card.phase == LvPhase.Preparing) Text(stringResource(R.string.lv_nothing_charged_yet), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary)
                if (card.job?.etaLong == true && (card.phase == LvPhase.Queued || card.shown.step == LvRules.Step.Check)) card.job.etaNote?.let { Text(it, style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary) }
                if (problem != null && (problem.reconnecting || problem.stopped == LvStop.SignIn)) LvReconnecting(problem.problem, gaveUp = problem.stopped == LvStop.GaveUp, signIn = problem.stopped == LvStop.SignIn, onRetry = { card.jobId?.let { hub.retryPoll(it) } })
                if (card.phase == LvPhase.WaitingWifi) Text(stringResource(R.string.mvid_status_wifi), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary, modifier = Modifier.semantics { liveRegion = LiveRegionMode.Polite })
                Text(stringResource(R.string.lv_leave_note), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary)
                container?.readyNotifier?.let { NotifySwitch(it) }
            }
            // the bottom bar: one primary at most, Stop is a quiet text button (never red)
            Column(Modifier.fillMaxWidth().navigationBarsPadding().padding(horizontal = Vmk.space.screen).padding(bottom = Vmk.space.s), horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(Vmk.space.xs)) {
                when (card.phase) {
                    LvPhase.PriceChanged -> {
                        PrimaryButton(stringResource(R.string.lv_price_continue), { card.requestId?.let { hub.acceptPrice(it) } }, Modifier.testTag("lvPriceContinue"))
                    }
                    LvPhase.WaitingCredits -> PrimaryButton(stringResource(R.string.lv_get_credits), onWallet, Modifier.testTag("lvGetCredits"))
                    else -> Unit
                }
                val stopLabel = when {
                    multi && card.stoppable -> R.string.lv_stop_all
                    card.stoppable -> R.string.lv_stop_this
                    card.localOnly -> if (card.phase == LvPhase.PriceChanged) R.string.lv_stop else R.string.lv_stop_upload_confirm
                    else -> null
                }
                if (stopLabel != null) TextAction(stringResource(stopLabel), { stopOpen = true }, Modifier.testTag("lvStop"), color = Vmk.colors.text, enabled = !busy)
            }
        }
    }
    if (stopOpen) {
        if (card.stoppable) LvStopJobDialog(
            credits = card.job?.credits?.reserved ?: card.credits ?: 0, onKeep = { stopOpen = false },
            onStop = { del ->
                stopOpen = false; busy = true
                scope.launch { val e = card.jobId?.let { hub.cancelJob(it, del) }; busy = false; if (e != null) container?.undo?.say(e.message ?: Txt.s(if (e is LvError.Network) R.string.lv_err_conn else R.string.lv_err_server)) }
            },
        ) else LvStopUploadDialog(onKeep = { stopOpen = false }, onStop = { stopOpen = false; card.requestId?.let { hub.stopUpload(it) }; onBack() })
    }
}

/** The poster with the progress laid over its foot: the step and percent on the left, the size or time on the right (board 3a to 3c). */
@Composable
private fun LvHero(card: LvCard, title: String, elapsed: Int, still: Boolean) {
    val shape = RoundedCornerShape(Vmk.radii.making)
    val line = LvCopy.progressLine(card)
    val eta = LvCopy.eta(card, elapsed)
    val stepSaid = card.shown.step?.let { LvCopy.stepName(it) } ?: Txt.s(R.string.lv_waiting_start)
    Box(Modifier.fillMaxWidth().aspectRatio(16f / 9f).testTag("lvHero")) {
        // the screen reader hears the step when it CHANGES (and on the first read), never every percent: this node's text is the step name only
        Box(Modifier.size(1.dp).semantics { liveRegion = LiveRegionMode.Polite; contentDescription = stepSaid })
        Box(Modifier.matchParentSize().clip(shape).background(Vmk.makingGradient).semantics(mergeDescendants = true) { contentDescription = LvCopy.progressA11y(card, elapsed) }) {
            LvPoster(card.poster, Modifier.fillMaxSize(), radius = 0.dp, glyph = 48.dp)
            Box(Modifier.matchParentSize().background(Brush.verticalGradient(0.45f to Color.Transparent, 1f to Color.Black.copy(alpha = 0.72f))))
            Column(Modifier.align(Alignment.BottomStart).fillMaxWidth().padding(Vmk.space.l), verticalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
                LvBar(card.pct, Modifier.fillMaxWidth(), onBrand = true, still = still)
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(Vmk.space.m), verticalAlignment = Alignment.Top) {
                    Text(line, style = MaterialTheme.typography.bodyMedium, color = Color.White, modifier = Modifier.weight(1f))
                    if (eta != null) Text(eta, style = MaterialTheme.typography.bodyMedium, color = Color.White.copy(alpha = 0.92f), textAlign = TextAlign.End, modifier = Modifier.weight(1f))
                }
            }
        }
    }
}

/** The six steps in plain words: done = check, now = ring, later = hollow (icon and word). Announces nothing by itself: the group is one list. */
@Composable
private fun LvSteps(card: LvCard) {
    val steps = LvRules.Step.entries
    val states = card.steps()
    val listLabel = stringResource(R.string.lv_steps_a11y)
    Column(Modifier.fillMaxWidth().semantics { contentDescription = listLabel }.testTag("lvSteps"), verticalArrangement = Arrangement.spacedBy(Vmk.space.xs)) {
        for ((i, s) in steps.withIndex()) {
            val state = states[i]
            val name = LvCopy.stepName(s)
            val said = Txt.s(R.string.lv_step_state_a11y, name, stringResource(when (state) { LvStepState.Done -> R.string.lv_step_done_a11y; LvStepState.Now -> R.string.lv_step_now_a11y; LvStepState.Later -> R.string.lv_step_later_a11y }))
            Row(Modifier.fillMaxWidth().heightIn(min = 40.dp).semantics(mergeDescendants = true) { contentDescription = said }, horizontalArrangement = Arrangement.spacedBy(Vmk.space.m), verticalAlignment = Alignment.Top) {
                Box(Modifier.padding(top = 8.dp).size(24.dp), contentAlignment = Alignment.Center) {
                    when (state) {
                        LvStepState.Done -> Box(Modifier.size(24.dp).clip(CircleShape).background(Vmk.colors.primary), contentAlignment = Alignment.Center) { Icon(Sym.Check, null, tint = Vmk.colors.onPrimary, modifier = Modifier.size(16.dp)) }
                        LvStepState.Now -> Box(Modifier.size(24.dp).clip(CircleShape).background(Vmk.colors.primaryContainer), contentAlignment = Alignment.Center) { Box(Modifier.size(10.dp).clip(CircleShape).background(Vmk.colors.primary)) }
                        LvStepState.Later -> Icon(Sym.RadioButtonUnchecked, null, tint = Vmk.colors.textSecondary, modifier = Modifier.size(24.dp))
                    }
                }
                Column(Modifier.weight(1f).padding(vertical = 8.dp)) {
                    Text(name, style = MaterialTheme.typography.bodyLarge, color = if (state == LvStepState.Later) Vmk.colors.textSecondary else Vmk.colors.text, fontWeight = if (state == LvStepState.Now) androidx.compose.ui.text.font.FontWeight.Bold else null)
                    if (state == LvStepState.Now) Text(LvCopy.stepSub(s), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary)
                }
            }
        }
    }
}

/** One video of a job with several (board 3d): poster, name, "Cutting · 88% · about 1 min left", a mini bar; a tap shows that video's steps. */
@Composable
private fun LvVideoRowCard(card: LvCard, r: com.videomk.app.core.LvVideoRow, expanded: Boolean, elapsed: Int, onClick: () -> Unit) {
    val name = LvCopy.videoLabel(r.index, r.name)
    val step = r.shown.step?.let { LvCopy.stepName(it) } ?: Txt.s(R.string.lv_waiting_start)
    val line = listOfNotNull(if (r.shown.pct != null && r.shown.step != null) Txt.s(R.string.lv_progress_line, step, r.shown.pct!!) else step, if (r.index == 0) LvCopy.eta(card, elapsed) else null).joinToString(" · ")
    Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(Vmk.radii.card)).background(Vmk.colors.surface).clickable(role = Role.Button, onClick = onClick).semantics(mergeDescendants = true) { contentDescription = "$name. $line" }.padding(Vmk.space.m).testTag("lvVideoRow")) {
        Row(horizontalArrangement = Arrangement.spacedBy(Vmk.space.l), verticalAlignment = Alignment.CenterVertically) {
            LvPoster(r.poster, Modifier.width(72.dp).aspectRatio(1f), radius = 12.dp, glyph = 24.dp)
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text(name, style = MaterialTheme.typography.titleSmall, color = Vmk.colors.text, maxLines = 1, overflow = TextOverflow.Ellipsis)
                Text(line, style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, maxLines = 2)
                LvBar(r.shown.pct, Modifier.fillMaxWidth())
            }
        }
        if (expanded) {
            val per = card.copy(shown = r.shown)
            Spacer(Modifier.height(Vmk.space.m))
            LvSteps(per)
        }
    }
}

@Composable
private fun LvNotice(text: String) {
    Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(Vmk.radii.field)).background(Vmk.colors.primaryContainer).padding(Vmk.space.l).semantics { liveRegion = LiveRegionMode.Polite }, horizontalArrangement = Arrangement.spacedBy(Vmk.space.m), verticalAlignment = Alignment.Top) {
        Icon(Sym.Info, null, tint = Vmk.colors.primary, modifier = Modifier.size(20.dp))
        Text(text, style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.text)
    }
}

/** "Reconnecting…" with the class of the problem under it; never shown as a failed job. After 15 minutes of failures: the connection line with Try again (the job goes on, on the server). */
@Composable
private fun LvReconnecting(problem: LvError?, gaveUp: Boolean, signIn: Boolean, onRetry: () -> Unit) {
    val line = when (problem?.problem) {
        com.videomk.app.core.CapsProblem.Server -> stringResource(R.string.lv_err_server)
        com.videomk.app.core.CapsProblem.SignIn -> stringResource(R.string.lv_err_signin)
        else -> stringResource(R.string.lv_err_conn)
    }
    Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(Vmk.radii.field)).background(Vmk.colors.warningContainer).padding(Vmk.space.l).semantics { liveRegion = LiveRegionMode.Polite }.testTag("lvReconnecting"), verticalArrangement = Arrangement.spacedBy(Vmk.space.xs)) {
        if (!signIn) Text(stringResource(R.string.lv_reconnecting), style = MaterialTheme.typography.titleSmall, color = Vmk.colors.text)
        Text(line, style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary)
        if (gaveUp) TextAction(stringResource(R.string.common_try_again), onRetry)
    }
}

// ---- failures (boards 5b to 5d)

@Composable
private fun LvFailureScreen(hub: LvHub, card: LvCard, trimOn: Boolean, onBack: () -> Unit, onChoose: () -> Unit, onWallet: () -> Unit, onSeePlans: () -> Unit, onList: () -> Unit) {
    val container = LocalContainerOrNull.current
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val haptics = rememberHaptics()
    val view = LocalView.current
    val v: LvFailureView? = remember(card, trimOn) { hub.failureOf(card) }
    var message by remember { mutableStateOf<String?>(null) }
    var trimFor by remember { mutableStateOf<LvFootage?>(null) }
    var busy by remember { mutableStateOf(false) }
    if (card.phase == LvPhase.Expired) { LvExpiredScreen(card, onBack, onChoose); return }
    if (v == null) { LaunchedEffect(Unit) { onBack() }; return }
    val title = stringResource(v.titleRes)
    // on appearing: the title and the body once (assertive for a new failure) and the warning haptic
    LaunchedEffect(card.key, v.titleRes) { haptics.play(DesignTokens.Haptic.Warning); view.announceForAccessibility(title + ". " + (v.body ?: "")) }

    fun leave(after: () -> Unit) { hub.dismiss(card); after() }
    fun act(a: LvAction) {
        when (a) {
            LvAction.Continue -> { busy = true; scope.launch { val e = card.jobId?.let { hub.continueJob(it) }; busy = false; if (e != null) { message = e.message ?: Txt.s(if (e is LvError.Network) R.string.lv_err_conn else R.string.lv_err_server); if (e is LvError.InsufficientCredits || e is LvError.FreeNotAvailable) onWallet() } } }
            LvAction.TryAgain -> if (card.phase == LvPhase.RequestFailed) card.requestId?.let { hub.retryStart(it) } else if (!hub.tryAgain(card)) leave(onChoose)
            LvAction.UploadAgain -> if (card.phase == LvPhase.RequestFailed) card.requestId?.let { hub.uploadAgain(it) } else if (!hub.uploadAgainNew(card)) leave(onChoose)
            LvAction.TrimVideo -> {
                val r = card.request; val qv = r?.videos?.firstOrNull { it.facts != null }
                if (r != null && qv != null && card.phase == LvPhase.RequestFailed) trimFor = LvFootage(qv.id, Uri.parse(qv.uri), qv.name, qv.sizeBytes, qv.mime, LvFootagePhase.Ready, qv.facts, qv.poster?.let { p -> runCatching { File(p).readBytes() }.getOrNull() }, qv.trim)
                else leave(onChoose)
            }
            LvAction.ChooseAnother -> leave { onChoose() }
            LvAction.BackToList -> { hub.dismiss(card); onList() }
            LvAction.Ok -> leave(onBack)
            LvAction.NotNow -> onBack()
            LvAction.SeePlans -> onSeePlans()
            LvAction.DailyWait, LvAction.None -> Unit
        }
    }
    @Composable fun label(a: LvAction): String = when (a) {
        LvAction.Continue -> stringResource(R.string.lv_continue)
        LvAction.TryAgain -> stringResource(R.string.lv_try_again)
        LvAction.UploadAgain -> stringResource(R.string.lv_upload_again)
        LvAction.TrimVideo -> stringResource(R.string.lv_cta_trim)
        LvAction.ChooseAnother -> stringResource(if (card.phase == LvPhase.Cancelled) R.string.lv_empty_cta else R.string.lv_pick_another)
        LvAction.BackToList -> stringResource(R.string.lv_back_to_list)
        LvAction.Ok -> stringResource(R.string.lv_ok)
        LvAction.NotNow -> stringResource(R.string.lv_not_now)
        LvAction.SeePlans -> stringResource(R.string.lv_see_plans)
        LvAction.DailyWait -> stringResource(R.string.lv_daily_cta, v.waitTime.orEmpty())
        LvAction.None -> ""
    }

    Scaffold(containerColor = Vmk.colors.background, contentWindowInsets = androidx.compose.foundation.layout.WindowInsets(0), topBar = { VmkTopBar(title = stringResource(R.string.lv_progress_title), onBack = onBack) }) { pad ->
        Column(Modifier.fillMaxSize().padding(pad)) {
            Column(Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()).padding(horizontal = Vmk.space.screen), horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(Vmk.space.l, Alignment.CenterVertically)) {
                val (icon, tint, bg) = when (v.titleRes) {
                    R.string.lv_fail_not_made, R.string.lv_cancelled_title -> Triple(Sym.Info, Vmk.colors.text, Vmk.colors.surfaceRaised)
                    R.string.lv_fail_paused -> Triple(Sym.Pause, Vmk.colors.text, Vmk.colors.surfaceRaised)
                    else -> Triple(Sym.Warning, Vmk.colors.danger, Vmk.colors.dangerContainer)
                }
                Box(Modifier.size(80.dp).clip(CircleShape).background(bg).clearAndSetSemantics { }, contentAlignment = Alignment.Center) { Icon(icon, null, tint = tint, modifier = Modifier.size(36.dp)) }
                Text(title, style = MaterialTheme.typography.headlineSmall, color = Vmk.colors.text, textAlign = TextAlign.Center, modifier = Modifier.semantics { heading() }.testTag("lvFailTitle"))
                v.body?.let { Text(it, style = MaterialTheme.typography.bodyLarge, color = Vmk.colors.textSecondary, textAlign = TextAlign.Center, modifier = Modifier.testTag("lvFailBody")) }
                if (v.extraRes != null && v.price != null) Text(pluralStringResource(v.extraRes, v.price, v.price), style = MaterialTheme.typography.bodyLarge, color = Vmk.colors.textSecondary, textAlign = TextAlign.Center)
                when (v.chip) {
                    LvChip.Returned -> LvStatusPill(pluralStringResource(R.plurals.lv_chip_returned, v.chipN, v.chipN), good = true)
                    LvChip.NoCharge -> LvStatusPill(stringResource(R.string.lv_chip_none), good = false)
                    null -> Unit
                }
                message?.let { Text(it, style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.text, textAlign = TextAlign.Center, modifier = Modifier.semantics { liveRegion = LiveRegionMode.Polite }) }
            }
            Column(Modifier.fillMaxWidth().navigationBarsPadding().padding(horizontal = Vmk.space.screen).padding(bottom = Vmk.space.s), horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(Vmk.space.xs)) {
                val p = v.primary
                if (p == LvAction.DailyWait) {
                    PrimaryButton(label(p), {}, Modifier.testTag("lvFailPrimary"), enabled = false)
                    Text(stringResource(R.string.lv_daily_foot, v.waitTime.orEmpty()), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, textAlign = TextAlign.Center)
                } else if (p == LvAction.Ok || p == LvAction.NotNow) {
                    TonalButton(label(p), { act(p) }, Modifier.testTag("lvFailPrimary"), fill = true)
                } else if ((p == LvAction.Continue || p == LvAction.TryAgain) && v.price != null) {
                    PrimaryButton(label(p), { act(p) }, Modifier.testTag("lvFailPrimary"), enabled = !busy) {
                        Text(label(p), style = VmkType.cta, color = Vmk.colors.onPrimary)
                        Spacer(Modifier.weight(1f, fill = false).width(Vmk.space.l))
                        Icon(Sym.Bolt, null, tint = Vmk.colors.onPrimary, modifier = Modifier.size(18.dp))
                        Text("${v.price}", style = VmkType.cta, color = Vmk.colors.onPrimary)
                    }
                } else PrimaryButton(label(p), { act(p) }, Modifier.testTag("lvFailPrimary"), enabled = !busy)
                v.secondary?.let { s -> TextAction(label(s), { act(s) }, Modifier.testTag("lvFailSecondary")) }
            }
        }
    }
    trimFor?.let { f ->
        val reader = remember { AndroidLvMediaReader(context) }
        LvTrimScreen(f, reader, { facts -> hub.quoteOneFor(facts) }, onDone = { t -> trimFor = null; val qv = card.request?.videos?.firstOrNull { it.id == f.id }; if (qv != null) hub.retrim(card.requestId!!, qv.id, t, null) }, onClose = { trimFor = null })
    }
}

@Composable
private fun LvStatusPill(text: String, good: Boolean) {
    val fg = if (good) Vmk.colors.success else Vmk.colors.textSecondary
    val bg = if (good) Vmk.colors.successContainer else Vmk.colors.surfaceRaised
    Row(Modifier.clip(CircleShape).background(bg).padding(horizontal = Vmk.space.l, vertical = 8.dp).testTag("lvFailChip"), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        if (good) Icon(Sym.Check, null, tint = fg, modifier = Modifier.size(16.dp))
        Text(text, style = MaterialTheme.typography.labelMedium, color = fg)
    }
}

@Composable
private fun LvExpiredScreen(card: LvCard, onBack: () -> Unit, onChoose: () -> Unit) {
    Scaffold(containerColor = Vmk.colors.background, contentWindowInsets = androidx.compose.foundation.layout.WindowInsets(0), topBar = { VmkTopBar(title = LvCopy.title(card), onBack = onBack) }) { pad ->
        Column(Modifier.fillMaxSize().padding(pad).padding(horizontal = Vmk.space.screen), horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(Vmk.space.l, Alignment.CenterVertically)) {
            Text(stringResource(R.string.lv_expired), style = MaterialTheme.typography.bodyLarge, color = Vmk.colors.textSecondary, textAlign = TextAlign.Center, modifier = Modifier.testTag("lvExpired"))
            TonalButton(stringResource(R.string.lv_empty_cta), onChoose, fill = true)
        }
    }
}

// ---- the result (board 5a)

@Composable
private fun LvResultScreen(hub: LvHub, card: LvCard, http: OkHttpClient, onBack: () -> Unit) {
    val container = LocalContainerOrNull.current
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val st by hub.state.collectAsState()
    val job = card.job ?: return
    val videos = job.result?.videos.orEmpty()
    var selected by remember(card.key) { mutableIntStateOf(0) }
    val v = videos.getOrNull(selected)
    val res = card.jobId?.let { st.results[it] }
    val doc = v?.let { res?.docs?.get(it.videoId) }
    var showAll by remember(card.key) { mutableStateOf(false) }
    var menu by remember { mutableStateOf(false) }
    var confirmDelete by remember { mutableStateOf(false) }
    var working by remember { mutableStateOf(false) }
    LaunchedEffect(card.jobId) { card.jobId?.let { hub.loadResult(it) } }
    // the signed links live an hour: a screen opened long after the last answer asks again first
    LaunchedEffect(card.jobId) { val at = card.jobId?.let { st.polledAt[it] }; if (at != null && System.currentTimeMillis() - at > 45 * 60_000L) card.jobId?.let { hub.refreshJob(it) } }

    val player = remember { ExoPlayer.Builder(context).build() }
    DisposableEffect(player) { onDispose { player.release() } }
    androidx.lifecycle.compose.LifecycleEventEffect(androidx.lifecycle.Lifecycle.Event.ON_PAUSE) { player.pause() }
    val url = v?.summaryVideoUrl
    var refreshedAt by remember { mutableStateOf(0L) }
    LaunchedEffect(url, v?.videoId) {
        if (url == null) return@LaunchedEffect
        val at = player.currentPosition; val playing = player.playWhenReady
        player.setMediaItem(MediaItem.fromUri(url), if (at > 0 && player.mediaItemCount > 0) at else 0L); player.prepare(); player.playWhenReady = playing && at > 0
    }
    DisposableEffect(player, card.jobId) {
        val l = object : Player.Listener {
            override fun onPlayerError(error: PlaybackException) {
                // an expired or refused link: fresh ones are asked for (at most every 30 s) and the player carries on at the same position
                if (System.currentTimeMillis() - refreshedAt > 30_000L) { refreshedAt = System.currentTimeMillis(); card.jobId?.let { id -> scope.launch { hub.refreshJob(id) } } }
            }
        }
        player.addListener(l); onDispose { player.removeListener(l) }
    }
    val fullScreen = androidx.activity.compose.rememberLauncherForActivityResult(FullScreenContract()) { r -> r?.let { player.seekTo(it.positionMs); player.playWhenReady = it.playWhenReady } }

    val title = LvCopy.title(card)
    val moments = doc?.moments.orEmpty()
    val shown = if (showAll) moments else moments.take(3)
    val name = LvNames.fileBase(title)
    Scaffold(
        containerColor = Vmk.colors.background, contentWindowInsets = androidx.compose.foundation.layout.WindowInsets(0),
        topBar = {
            VmkTopBar(title = stringResource(R.string.lv_result_title), onBack = onBack) {
                Box {
                    GlassIconButton(Sym.MoreHoriz, stringResource(R.string.lv_more_a11y), { menu = true }, Modifier.testTag("lvMore"))
                    VmkMenu(menu, { menu = false }) { VmkMenuItem(stringResource(R.string.lv_delete_original), Sym.Delete, danger = true, onClick = { menu = false; confirmDelete = true }) }
                }
            }
        },
    ) { pad ->
        Column(Modifier.fillMaxSize().padding(pad).verticalScroll(rememberScrollState()).padding(horizontal = Vmk.space.screen).padding(bottom = Vmk.space.xxl + LocalBarSpace.current), verticalArrangement = Arrangement.spacedBy(Vmk.space.l)) {
            if (videos.size > 1) Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
                for ((i, rv) in videos.withIndex()) {
                    val on = i == selected
                    Box(
                        Modifier.heightIn(min = Vmk.minTouch).clip(CircleShape).background(if (on) Vmk.colors.primaryContainer else Vmk.colors.surfaceRaised).selectable(on, role = Role.Tab) { selected = i }.padding(horizontal = Vmk.space.l, vertical = Vmk.space.s).testTag("lvSegment-$i"),
                        contentAlignment = Alignment.Center,
                    ) { Text(LvCopy.videoLabel(i, null).let { l -> if (i == 0 && card.request?.videos?.size == videos.size) LvCopy.videoLabel(i, card.request?.videos?.getOrNull(i)?.name) else l }, style = MaterialTheme.typography.labelLarge, color = if (on) Vmk.colors.primary else Vmk.colors.textSecondary, maxLines = 1, overflow = TextOverflow.Ellipsis) }
                }
            }
            val failedVideo = v != null && v.status == "failed"
            if (url != null && !failedVideo) Box(Modifier.fillMaxWidth().clip(RoundedCornerShape(Vmk.radii.making)).testTag("lvPlayer")) {
                InlinePlayer(player, onFullScreen = { fullScreen.launch(FullScreenArgs(url, player.currentPosition, player.isPlaying)); player.pause() }, ratio = 16f / 9f)
            } else if (failedVideo) Text(job.userMessage ?: stringResource(R.string.lv_fail_unfinished), style = MaterialTheme.typography.bodyLarge, color = Vmk.colors.textSecondary)
            Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
                Text(title, style = MaterialTheme.typography.titleLarge, color = Vmk.colors.text, maxLines = 3, overflow = TextOverflow.Ellipsis, modifier = Modifier.semantics { heading() }.testTag("lvResultTitle"))
                if (doc != null && moments.isNotEmpty()) Text(LvCopy.resultMeta(doc.totalS, doc.srcSeconds ?: card.srcSeconds, moments.size), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary, modifier = Modifier.testTag("lvResultMeta"))
            }
            if (card.phase == LvPhase.Degraded) job.userMessage?.let { Text(it, style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.text, modifier = Modifier.fillMaxWidth().clip(RoundedCornerShape(Vmk.radii.field)).background(Vmk.colors.warningContainer).padding(Vmk.space.l).testTag("lvDegraded")) }   // the server's sentence, as it came
            // Share is the primary: the file, not the signed link (it dies in an hour); Save is the tonal twin
            val shareFailed = stringResource(R.string.lv_share_failed); val saveFailed = stringResource(R.string.lv_save_failed); val savedText = stringResource(R.string.lv_saved)
            if (url != null && !failedVideo) Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(Vmk.space.m)) {
                PrimaryButton(stringResource(R.string.lv_share), { if (!working) { working = true; scope.launch { try { shareVideo(context, http, url, name) } catch (e: kotlinx.coroutines.CancellationException) { throw e } catch (e: Exception) { container?.undo?.say(shareFailed) }; working = false } } }, Modifier.weight(1f).testTag("lvShare"), fill = true, enabled = !working) {
                    Icon(Sym.Share, null, tint = Vmk.colors.onPrimary, modifier = Modifier.size(20.dp)); Text(stringResource(R.string.lv_share), style = VmkType.cta, color = Vmk.colors.onPrimary)
                }
                if (Build.VERSION.SDK_INT >= 29) TonalButton(stringResource(R.string.lv_save), { if (!working) { working = true; scope.launch { try { if (Build.VERSION.SDK_INT >= 29) saveVideoToGallery(context, http, url, name); container?.undo?.say(savedText) } catch (e: kotlinx.coroutines.CancellationException) { throw e } catch (e: Exception) { container?.undo?.say(saveFailed) }; working = false } } }, Modifier.weight(1f).testTag("lvSave"), icon = Sym.Download, fill = true, enabled = !working)
            }
            if (moments.isNotEmpty()) {
                Text(stringResource(R.string.lv_moments), style = MaterialTheme.typography.titleMedium, color = Vmk.colors.text, modifier = Modifier.padding(top = Vmk.space.s).semantics { heading(); contentDescription = Txt.s(R.string.lv_moments) + ", " + moments.size })
                Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(Vmk.radii.card)).background(Vmk.colors.surface).testTag("lvMoments")) {
                    for (m in shown) LvMomentRow(m, moments.size) { player.seekTo((m.outStartS * 1000).toLong()); player.play() }
                    if (!showAll && moments.size > shown.size) TextAction(stringResource(R.string.lv_show_all, moments.size), { showAll = true }, Modifier.fillMaxWidth().testTag("lvShowAll"))
                }
            }
            LvCopy.creditsUsed(job.credits)?.let { Text(it, style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary, modifier = Modifier.testTag("lvCredits")) }
            Text(stringResource(R.string.lv_keep_note), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary)
        }
    }
    if (confirmDelete) androidx.compose.material3.AlertDialog(
        onDismissRequest = { confirmDelete = false }, containerColor = Vmk.colors.surface,
        title = { Text(stringResource(R.string.lv_delete_original), style = MaterialTheme.typography.titleLarge, color = Vmk.colors.text) },
        text = { Text(stringResource(R.string.lv_delete_original_body), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary) },
        confirmButton = { androidx.compose.material3.TextButton(onClick = { confirmDelete = false; scope.launch { val e = card.jobId?.let { hub.deleteOriginals(it) }; if (e != null) container?.undo?.say(e.message ?: Txt.s(R.string.lv_err_server)) } }, modifier = Modifier.heightIn(min = 48.dp)) { Text(stringResource(R.string.lv_delete_original), color = Vmk.colors.danger) } },
        dismissButton = { androidx.compose.material3.TextButton(onClick = { confirmDelete = false }, modifier = Modifier.heightIn(min = 48.dp)) { Text(stringResource(R.string.common_cancel)) } },
    )
}

/** A moment: the number, the model's reason (two lines), "{t} in your video · {d}". A tap plays the summary from that moment; TalkBack hears the whole row. 64 dp at least. */
@Composable
private fun LvMomentRow(m: LvMoment, of: Int, onPlay: () -> Unit) {
    val spoken = LvCopy.momentA11y(m, of)
    Row(
        Modifier.fillMaxWidth().heightIn(min = 64.dp).clickable(role = Role.Button, onClick = onPlay).semantics(mergeDescendants = true) { contentDescription = spoken }.padding(horizontal = Vmk.space.l, vertical = Vmk.space.m).testTag("lvMoment"),
        horizontalArrangement = Arrangement.spacedBy(Vmk.space.l), verticalAlignment = Alignment.CenterVertically,
    ) {
        Text("${m.n}", style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary, modifier = Modifier.width(24.dp), textAlign = TextAlign.Center)
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
            if (m.reason.isNotBlank()) Text(m.reason, style = MaterialTheme.typography.bodyLarge, color = Vmk.colors.text, maxLines = 2, overflow = TextOverflow.Ellipsis)
            Text(LvCopy.momentMeta(m), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary)
        }
    }
}

