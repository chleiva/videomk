package com.videomk.app.ui

import android.graphics.BitmapFactory
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.State
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import com.videomk.app.R
import com.videomk.app.core.LvCard
import com.videomk.app.core.LvCopy
import com.videomk.app.core.LvHub
import com.videomk.app.core.LvPhase
import com.videomk.app.core.LvRules
import com.videomk.app.core.LvText
import com.videomk.app.core.RawAdvice
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

/**
 * R228 slice C: the pieces of the Videos tab and the list (docs/LONG_VIDEO_APP_SCREENS_2026-11-29.md 3.6 and 3.9; boards 4a to 4c): the running banner, the "Long videos" row, the list with its
 * poster, title, meta and status chip. Everything reads a [LvCard] (pure data); the sentences come from [com.videomk.app.core.LvCopy].
 */

/** The poster taken on the phone (a small JPEG file), else the neutral tile with the film glyph. Decorative: the row carries the words. */
@Composable
internal fun LvPoster(path: String?, modifier: Modifier = Modifier, radius: Dp = Vmk.radii.thumb, glyph: Dp = 28.dp) {
    val bmp = remember(path) { path?.let { p -> runCatching { BitmapFactory.decodeFile(p)?.asImageBitmap() }.getOrNull() } }
    Box(modifier.clip(RoundedCornerShape(radius)).background(Vmk.colors.surfaceRaised).clearAndSetSemantics { }, contentAlignment = Alignment.Center) {
        if (bmp != null) Image(bmp, null, contentScale = ContentScale.Crop, modifier = Modifier.fillMaxSize())
        else Icon(Sym.Movie, null, tint = Vmk.colors.textSecondary, modifier = Modifier.size(glyph))
    }
}

/** Seconds since the last answer of a job, counted locally between polls (the ETA counts down, never below one minute). Ticks every 10 s while shown. */
@Composable
internal fun rememberElapsed(hub: LvHub, jobId: String?): State<Int> {
    val st by hub.state.collectAsState()
    val at = jobId?.let { st.polledAt[it] }
    return produceState(0, at) {
        while (true) { value = if (at == null) 0 else ((System.currentTimeMillis() - at) / 1000).toInt().coerceAtLeast(0); delay(10_000) }
    }
}

/** The status chip: text always, icon always, colour second. */
@Composable
internal fun LvChipView(card: LvCard, modifier: Modifier = Modifier) {
    val (fg, bg, icon) = when (card.chip) {
        LvRules.Chip.Ready -> Triple(Vmk.colors.success, Vmk.colors.successContainer, Sym.Check)
        LvRules.Chip.ReadyPartly -> Triple(Vmk.colors.warning, Vmk.colors.warningContainer, Sym.Warning)
        LvRules.Chip.Failed -> Triple(Vmk.colors.danger, Vmk.colors.dangerContainer, Sym.Warning)
        LvRules.Chip.Running, LvRules.Chip.Uploading -> Triple(Vmk.colors.primary, Vmk.colors.primaryContainer, Sym.Schedule)
        LvRules.Chip.NeedsYou -> Triple(Vmk.colors.warning, Vmk.colors.warningContainer, Sym.Info)
        LvRules.Chip.WaitingWifi -> Triple(Vmk.colors.textSecondary, Vmk.colors.surfaceRaised, Sym.HourglassTop)
        else -> Triple(Vmk.colors.textSecondary, Vmk.colors.surfaceRaised, Sym.HourglassTop)
    }
    val text = LvCopy.chip(card)
    Row(modifier.clip(CircleShape).background(bg).padding(horizontal = Vmk.space.m, vertical = 6.dp).testTag("lvChip"), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        Icon(icon, null, tint = fg, modifier = Modifier.size(16.dp))
        Text(text, style = MaterialTheme.typography.labelMedium, color = fg, maxLines = 1, overflow = TextOverflow.Ellipsis)
    }
}

/** The running summary on Videos (board 4a): the brand card with the title, the time left, the bar and the step line. One tap opens Progress. */
@Composable
internal fun LvBanner(card: LvCard, elapsedS: Int, onClick: () -> Unit, modifier: Modifier = Modifier) {
    val shape = RoundedCornerShape(Vmk.radii.making)
    val still = reduceMotion(LocalContext.current)
    val title = if (card.videos > 1) stringResource(R.string.lv_progress_multi_title, card.videos) else stringResource(R.string.lv_banner_title)
    val line = LvCopy.progressLine(card)
    val eta = LvCopy.eta(card, elapsedS)
    val spoken = listOfNotNull(title, line, eta).joinToString(". ")
    Box(
        modifier.fillMaxWidth().vmkGlow(shape).clip(shape).clickable(role = Role.Button, onClick = onClick).semantics(mergeDescendants = true) { contentDescription = spoken }.testTag("lvBanner"),
    ) {
        Box(Modifier.matchParentSize().background(Vmk.makingGradient))
        Column(Modifier.fillMaxWidth().padding(Vmk.space.xl), verticalArrangement = Arrangement.spacedBy(Vmk.space.m)) {
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(Vmk.space.m), verticalAlignment = Alignment.Top) {
                Text(title, style = VmkType.makingTitle, color = Color.White, maxLines = 2, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f))
                if (eta != null) Text(eta, style = MaterialTheme.typography.bodyMedium, color = Color.White.copy(alpha = 0.86f), modifier = Modifier.padding(top = 2.dp), textAlign = TextAlign.End)
            }
            LvBar(card.pct, Modifier.fillMaxWidth(), onBrand = true, still = still)
            Row(horizontalArrangement = Arrangement.spacedBy(Vmk.space.s), verticalAlignment = Alignment.Top) {
                Sparkle(Modifier.padding(top = 2.dp), tint = Vmk.colors.live, size = 16.dp)
                Text(line, style = MaterialTheme.typography.bodyMedium, color = Color.White.copy(alpha = 0.94f), maxLines = 2, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f))
            }
        }
    }
}

/** The bar: the API's percent, never creeping between polls; reduced motion steps instead of easing (no animation here at all). Null: an empty track. */
@Composable
internal fun LvBar(pct: Int?, modifier: Modifier = Modifier, onBrand: Boolean = false, still: Boolean = true) {
    val track = if (onBrand) Color.White.copy(alpha = 0.28f) else Vmk.colors.surface3
    val fill = if (onBrand) Color.White else Vmk.colors.primary
    Box(modifier.height(6.dp).clip(CircleShape).background(track).clearAndSetSemantics { }) {
        val f = ((pct ?: 0).coerceIn(0, 100)) / 100f
        if (f > 0f) Box(Modifier.fillMaxWidth(f).height(6.dp).clip(CircleShape).background(fill))
    }
}

/** The "Long videos" row on Videos (board 4a). */
@Composable
internal fun LvRowCard(count: Int, onClick: () -> Unit, modifier: Modifier = Modifier) {
    val shape = RoundedCornerShape(Vmk.radii.card)
    val spoken = stringResource(R.string.lv_row_count_a11y, count)
    Row(
        modifier.fillMaxWidth().heightIn(min = 64.dp).clip(shape).background(Vmk.colors.surface).clickable(role = Role.Button, onClick = onClick).semantics(mergeDescendants = true) { contentDescription = spoken }
            .padding(horizontal = Vmk.space.xl, vertical = Vmk.space.m).testTag("lvRow"),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Vmk.space.m),
    ) {
        Icon(Sym.Movie, null, tint = Vmk.colors.primary, modifier = Modifier.size(24.dp))
        Text(stringResource(R.string.lv_row_title), style = MaterialTheme.typography.titleSmall, color = Vmk.colors.text, modifier = Modifier.weight(1f))
        Text("$count", style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary)
        Icon(Sym.ChevronRight, null, tint = Vmk.colors.textTertiary, modifier = Modifier.size(20.dp))
    }
}

/** What Videos draws above its list when long videos exist: a banner for each running summary (two at most, then one line) and the row. Nothing when there is none. */
@Composable
fun LvVideosHeader(hub: LvHub, onOpen: (LvCard) -> Unit, onOpenList: () -> Unit, modifier: Modifier = Modifier) {
    val st by hub.state.collectAsState()
    val cards = st.cards
    if (cards.isEmpty()) return
    val active = cards.filter { it.active }
    Column(modifier.fillMaxWidth().testTag("lvHeader"), verticalArrangement = Arrangement.spacedBy(Vmk.space.m)) {
        for (c in active.take(2)) {
            val el by rememberElapsed(hub, c.jobId)
            LvBanner(c, el, onClick = { onOpen(c) })
        }
        if (active.size > 2) Text(stringResource(R.string.lv_banner_multi, active.size), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, modifier = Modifier.padding(horizontal = Vmk.space.xs))
        LvRowCard(cards.size, onOpenList)
    }
}

// ---- the list (boards 4b and 4c)

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun LvListScreen(hub: LvHub, maxLabel: String?, onBack: () -> Unit, onOpen: (LvCard) -> Unit, onChoose: () -> Unit) {
    val st by hub.state.collectAsState()
    val scope = rememberCoroutineScope()
    var refreshing by remember { mutableStateOf(false) }
    LaunchedEffect(Unit) { hub.refreshList() }
    androidx.compose.runtime.DisposableEffect(Unit) { hub.listVisible(true); onDispose { hub.listVisible(false) } }
    val cards = st.cards
    Scaffold(containerColor = Vmk.colors.background, contentWindowInsets = androidx.compose.foundation.layout.WindowInsets(0), topBar = { VmkTopBar(title = stringResource(R.string.lv_list_title), onBack = onBack) }) { pad ->
        Box(Modifier.fillMaxSize().padding(pad)) {
            if (cards.isEmpty() && st.list.loadedOnce && st.list.problem == null) LvEmpty(maxLabel, onChoose)
            else PullToRefreshBox(isRefreshing = refreshing, onRefresh = { scope.launch { refreshing = true; hub.refreshList(); refreshing = false } }) {
                LazyColumn(
                    Modifier.fillMaxSize().testTag("lvList"),
                    contentPadding = PaddingValues(start = Vmk.space.screen, end = Vmk.space.screen, top = Vmk.space.s, bottom = Vmk.space.xxl + LocalBarSpace.current),
                    verticalArrangement = Arrangement.spacedBy(Vmk.space.m),
                ) {
                    val p = st.list.problem
                    if (p != null && cards.isNotEmpty()) item(key = "stale") {
                        val line = when (p.problem) {
                            com.videomk.app.core.CapsProblem.Connection -> stringResource(R.string.lv_err_conn)
                            com.videomk.app.core.CapsProblem.Server -> stringResource(R.string.lv_err_server)
                            com.videomk.app.core.CapsProblem.SignIn -> stringResource(R.string.lv_err_signin)
                            else -> p.message ?: stringResource(R.string.lv_list_stale)
                        }
                        Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(Vmk.radii.field)).background(Vmk.colors.warningContainer).padding(Vmk.space.l).semantics { liveRegion = LiveRegionMode.Polite }, verticalArrangement = Arrangement.spacedBy(Vmk.space.xs)) {
                            Text(line, style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.text)
                            Text(stringResource(R.string.lv_list_stale), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary)
                            TextAction(stringResource(R.string.common_try_again), { scope.launch { hub.refreshList() } })
                        }
                    }
                    items(cards, key = { it.key }) { c -> LvListItem(hub, c) { onOpen(c) } }
                    if (st.list.hasMore) item(key = "more") {
                        LaunchedEffect(st.list.nextCursor) { hub.loadMore() }   // the next page when the end of the list is reached
                        Box(Modifier.fillMaxWidth().padding(Vmk.space.l), contentAlignment = Alignment.Center) { androidx.compose.material3.CircularProgressIndicator(Modifier.size(24.dp), strokeWidth = 2.dp) }
                    }
                }
            }
        }
    }
}

/** One item: poster 128 x 72, the title, the meta line, the chip. 72 dp at least, the whole row is the target. */
@Composable
internal fun LvListItem(hub: LvHub, c: LvCard, onClick: () -> Unit) {
    val title = LvCopy.title(c)
    val el by rememberElapsed(hub, c.jobId)
    val st by hub.state.collectAsState()
    val meta = LvCopy.meta(c, c.jobId?.let { st.results[it] }?.docs?.values?.firstOrNull()?.totalS)
    val spoken = listOf(title, meta, LvCopy.chip(c), LvCopy.eta(c, el)).filterNotNull().joinToString(". ")
    Row(
        Modifier.fillMaxWidth().heightIn(min = 72.dp).clip(RoundedCornerShape(Vmk.radii.card)).background(Vmk.colors.surface).clickable(role = Role.Button, onClick = onClick).semantics(mergeDescendants = true) { contentDescription = spoken }
            .padding(Vmk.space.m).testTag("lvItem"),
        horizontalArrangement = Arrangement.spacedBy(Vmk.space.l), verticalAlignment = Alignment.CenterVertically,
    ) {
        LvPoster(c.poster, Modifier.width(128.dp).aspectRatio(16f / 9f), radius = 14.dp)
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
            Text(title, style = MaterialTheme.typography.titleSmall, color = Vmk.colors.text, maxLines = if (isLargeText()) 3 else 2, overflow = TextOverflow.Ellipsis)
            Text(meta, style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, maxLines = 2, overflow = TextOverflow.Ellipsis)
            Spacer(Modifier.height(4.dp))
            LvChipView(c)
        }
    }
}

/** Board 4c: nothing yet. One button: Choose a video (opens Create's attach flow). */
@Composable
private fun LvEmpty(maxLabel: String?, onChoose: () -> Unit) {
    Column(Modifier.fillMaxSize().padding(horizontal = Vmk.space.screen).padding(bottom = Vmk.space.l), horizontalAlignment = Alignment.CenterHorizontally) {
        Column(Modifier.weight(1f).fillMaxWidth(), horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(Vmk.space.l, Alignment.CenterVertically)) {
            Box(Modifier.size(140.dp).clip(RoundedCornerShape(Vmk.radii.making)).background(Vmk.makingGradient).clearAndSetSemantics { }, contentAlignment = Alignment.Center) { Icon(Sym.Movie, null, tint = Color.White, modifier = Modifier.size(48.dp)) }
            Text(stringResource(R.string.lv_empty_title), style = MaterialTheme.typography.titleLarge, color = Vmk.colors.text, textAlign = TextAlign.Center, modifier = Modifier.semantics { heading() })
            if (maxLabel != null) Text(stringResource(R.string.lv_empty_body, maxLabel), style = MaterialTheme.typography.bodyLarge, color = Vmk.colors.textSecondary, textAlign = TextAlign.Center)
        }
        PrimaryButton(stringResource(R.string.lv_empty_cta), onChoose, Modifier.testTag("lvChoose"))
    }
}

// ---- the size and time sheet (board 6a, the R216 advice) and the Stop dialogs (board 6c)

/** After the Create tap, when the file is big (from 1 GB): the size, the time on this connection, a mobile-data line; Wi-Fi hold on mobile data. Cancel stays in Create. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun LvOfferSheet(advice: RawAdvice, metered: Boolean, onGo: (wifiOnly: Boolean) -> Unit, onCancel: () -> Unit) {
    ModalBottomSheet(onDismissRequest = onCancel, containerColor = Vmk.colors.surface, shape = RoundedCornerShape(topStart = Vmk.radii.sheet, topEnd = Vmk.radii.sheet)) {
        Column(Modifier.padding(horizontal = Vmk.space.sheet).padding(bottom = Vmk.space.xxl).testTag("lvOffer"), verticalArrangement = Arrangement.spacedBy(Vmk.space.l)) {
            SheetHeader(stringResource(R.string.lv_offer_title), onCancel, closeTag = "lvOfferClose")
            Text(advice.summaryLine, style = MaterialTheme.typography.bodyLarge, color = Vmk.colors.text, modifier = Modifier.testTag("lvOfferSummary"))
            advice.mobileLine?.let { Text(it, style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary) }
            Text(stringResource(R.string.lv_nothing_charged_yet), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary)
            if (metered) {
                PrimaryButton(stringResource(R.string.lv_offer_wifi), { onGo(true) }, Modifier.testTag("lvOfferWifi"))
                TonalButton(stringResource(R.string.lv_offer_now), { onGo(false) }, Modifier.testTag("lvOfferNow"), fill = true)
            } else PrimaryButton(stringResource(R.string.lv_offer_go), { onGo(false) }, Modifier.testTag("lvOfferGo"))
            Box(Modifier.fillMaxWidth(), contentAlignment = Alignment.Center) { TextAction(stringResource(R.string.common_cancel), onCancel, Modifier.testTag("lvOfferCancel"), color = Vmk.colors.textSecondary) }
        }
    }
}

/** "Stop the upload?" before the job exists: nothing was charged. A Material dialog; never red (red is for delete). */
@Composable
fun LvStopUploadDialog(onKeep: () -> Unit, onStop: () -> Unit) {
    androidx.compose.material3.AlertDialog(
        onDismissRequest = onKeep, containerColor = Vmk.colors.surface,
        title = { Text(stringResource(R.string.lv_stop_up_title), style = MaterialTheme.typography.titleLarge, color = Vmk.colors.text) },
        text = { Text(stringResource(R.string.lv_stop_up_body), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary) },
        confirmButton = { androidx.compose.material3.TextButton(onClick = onStop, modifier = Modifier.heightIn(min = 48.dp).testTag("lvStopUploadConfirm")) { Text(stringResource(R.string.lv_stop_upload_confirm)) } },
        dismissButton = { androidx.compose.material3.TextButton(onClick = onKeep, modifier = Modifier.heightIn(min = 48.dp).testTag("lvKeepUploading")) { Text(stringResource(R.string.lv_keep_uploading)) } },
    )
}

/** "Stop this summary?" after Start: the consequence is in the dialog ("You get all 24 credits back"), and a switch (default on) to also delete the uploaded video. */
@Composable
fun LvStopJobDialog(credits: Int, onKeep: () -> Unit, onStop: (deleteOriginals: Boolean) -> Unit) {
    var delete by remember { mutableStateOf(true) }
    androidx.compose.material3.AlertDialog(
        onDismissRequest = onKeep, containerColor = Vmk.colors.surface,
        title = { Text(stringResource(R.string.lv_stop_title), style = MaterialTheme.typography.titleLarge, color = Vmk.colors.text) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(Vmk.space.m)) {
                Text(com.videomk.app.core.Txt.n(R.plurals.lv_stop_body, credits), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary, modifier = Modifier.testTag("lvStopBody"))
                VmkRow(stringResource(R.string.lv_stop_delete), checked = delete, onCheckedChange = { delete = it }, modifier = Modifier.testTag("lvStopDelete"))
            }
        },
        confirmButton = { androidx.compose.material3.TextButton(onClick = { onStop(delete) }, modifier = Modifier.heightIn(min = 48.dp).testTag("lvStopConfirm")) { Text(stringResource(R.string.lv_stop_confirm)) } },
        dismissButton = { androidx.compose.material3.TextButton(onClick = onKeep, modifier = Modifier.heightIn(min = 48.dp).testTag("lvKeepGoing")) { Text(stringResource(R.string.lv_keep_going)) } },
    )
}
