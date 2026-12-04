package com.videomk.app.ui

import androidx.compose.foundation.layout.FlowRow
import android.content.Context
import android.net.ConnectivityManager
import android.net.Network
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import com.videomk.app.R
import com.videomk.app.core.FailedCardPresentation
import com.videomk.app.core.RelativeTime
import com.videomk.app.core.VideoCardInfo
import com.videomk.app.core.Txt
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.background
import androidx.compose.animation.animateContentSize
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.ime
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.rotate
import androidx.compose.ui.graphics.ColorFilter
import androidx.compose.ui.graphics.ColorMatrix
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.unit.sp
import com.videomk.app.core.MakingSteps
import com.videomk.app.core.CreateOptions
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.ui.zIndex
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import coil3.compose.SubcomposeAsyncImage
import com.videomk.app.core.LibraryEntry
import com.videomk.app.core.LibraryRow
import com.videomk.app.core.DayGroups
import com.videomk.app.core.MakingSnapshot
import com.videomk.app.core.PendingVideo
import com.videomk.app.core.ServerPhase
import com.videomk.app.core.ProgressEstimator
import com.videomk.app.core.VideoItem
import com.videomk.app.core.VideoStatus
import kotlinx.coroutines.delay
import androidx.lifecycle.repeatOnLifecycle
import kotlinx.coroutines.launch

private class Example(@androidx.annotation.StringRes val text: Int, @androidx.annotation.StringRes val chip: Int, @androidx.annotation.StringRes val tag: Int, val minutes: Double?, val photos: Boolean)

private val Examples = listOf(
    Example(R.string.lib_example_lighthouse, R.string.lib_example_chip_lighthouse, R.string.lib_example_tag_1min, 1.0, false),
    Example(R.string.lib_example_bees, R.string.lib_example_chip_bees, R.string.lib_example_tag_3min, 3.0, false),
    Example(R.string.lib_example_holiday, R.string.lib_example_chip_holiday, R.string.lib_example_tag_photos, null, true),
)

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun LibraryScreen(
    app: AppViewModel, composer: ComposerViewModel, onOpenVideo: (String) -> Unit, onOpenWallet: () -> Unit, onOpenSettings: () -> Unit, onOpenMedia: () -> Unit = {}, onNewVideo: () -> Unit = {}, purchasePending: Boolean = false, onOpenPending: () -> Unit = {},
) {
    val state by app.state.collectAsState()
    val scope = rememberCoroutineScope()
    val context = LocalContext.current
    val container = LocalContainerOrNull.current
    val listState = androidx.compose.foundation.lazy.rememberLazyListState()
    val person = (state.phase as? Phase.SignedIn)?.email
    /** Opens Create with what this person used last time; an example prefills the text and length (never sends). */
    fun newVideo(e: Example?) {
        if (e != null) composer.startFresh(container?.createPrefs?.load(person)) else composer.openCreate(container?.createPrefs?.load(person))   // R373: an example starts from a clean draft; plain New video may offer the young one
        if (e != null) {
            composer.text = Txt.s(e.text)
            if (e.minutes != null) composer.updateOptions(composer.options.copy(minutes = e.minutes))
            if (e.photos && container?.mediaApi != null) composer.openAddPhotos(1)
        }
        onNewVideo()
    }

    /** R196: a starter idea of the first-run Videos screen opens Create with its words in the field; one more tap on Create makes the video. */
    fun newVideoFromStarter(st: com.videomk.app.core.FirstVideoStarter) {
        composer.startFresh(container?.createPrefs?.load(person))
        composer.text = st.prompt
        onNewVideo()
    }
    // R196: whether anything is making or finished (with the server's `first_video` it decides the first-run Create), and the capabilities while the screen is empty (the starters come from them)
    val anyVideo = state.pending.isNotEmpty() || state.videos.any { it.status.isRunning || it.status == com.videomk.app.core.VideoStatus.Complete }
    LaunchedEffect(anyVideo) { composer.noteVideos(anyVideo) }
    val emptyList = state.entries.isEmpty()
    val localeTag = Txt.localeTag
    LaunchedEffect(container, localeTag, emptyList) {
        val api = container?.intake ?: return@LaunchedEffect
        if (emptyList) runCatching { composer.applyCapabilities(api.capabilities()) }
    }

    PollWhileRunning(app)   // reads the list every time Videos becomes visible, then for as long as something is being made
    DisposableEffect(context) {
        // when the connection comes back, reload what could not be loaded
        val cm = context.getSystemService(Context.CONNECTIVITY_SERVICE) as? ConnectivityManager
        val cb = object : ConnectivityManager.NetworkCallback() {
            override fun onAvailable(network: Network) { if (app.state.value.offline || app.state.value.loadState is LoadState.Failed) scope.launch { app.refresh() } }
        }
        runCatching { cm?.registerDefaultNetworkCallback(cb) }
        onDispose { runCatching { cm?.unregisterNetworkCallback(cb) } }
    }

    // what the server says about a retry, a cancel or a removal goes to the one bar (no dialog to dismiss)
    LaunchedEffect(state.retryNotice) { state.retryNotice?.let { app.undo.say(com.videomk.app.core.RejectText.plain(it).text ?: it); app.dismissRetryNotice() } }
    Scaffold(
        containerColor = Vmk.colors.background,
        contentWindowInsets = WindowInsets(0),
        topBar = { MainTopBar(state.wallet, person, onOpenWallet, onOpenSettings, purchasePending, onOpenPending) },
    ) { padding ->
        Box(Modifier.fillMaxSize().padding(padding)) {
            // the slim pill while photos upload or are being organized floats above the tab bar (never two pills: uploads first)
            Column(Modifier.align(Alignment.BottomCenter).padding(bottom = LocalBarSpace.current).zIndex(1f)) {
                val progress = container?.mediaUploads?.queue?.progress?.collectAsState()?.value
                val imeVisible = WindowInsets.ime.getBottom(androidx.compose.ui.platform.LocalDensity.current) > 0
                val org = container?.organize?.bar?.collectAsState()?.value
                if (progress != null && progress.active && !imeVisible) UploadPill(progress, onOpenMedia)
                else if (org != null && !imeVisible) OrganizePill(org, onOpenMedia)
            }
            val many = com.videomk.app.DebugHooks.manyVideos(context)
            val entries = if (com.videomk.app.DebugHooks.emptyHome(context)) emptyList() else if (many > 1) state.entries.flatMap { e ->
                if (e is LibraryEntry.Video) (0 until many).map { i -> LibraryEntry.Video(e.video.copy(id = e.video.id + "#" + i)) } else listOf(e)
            } else state.entries
            if (many > 1) LaunchedEffect(listState) { androidx.compose.runtime.snapshotFlow { listState.firstVisibleItemIndex * 100000 + listState.firstVisibleItemScrollOffset }.collect { android.util.Log.d("VMKSCROLL", "$it fab=${!listState.canScrollBackward}") } }
            when {
                entries.isEmpty() && (state.loadState is LoadState.Loading || state.loadState is LoadState.Idle) -> SkeletonFeed()
                entries.isEmpty() && state.loadState is LoadState.Failed ->
                    MessageState(stringResource(R.string.lib_load_failed_title), (state.loadState as LoadState.Failed).message, stringResource(R.string.common_try_again), { scope.launch { app.refresh() } })
                entries.isEmpty() -> EmptyState(
                    onExample = { e -> newVideo(e) },
                    onFirst = { app.submit(Txt.s(R.string.lib_first_prompt), CreateOptions(minutes = com.videomk.app.core.CreateDefaults.FIRST_TIME_MINUTES)) },
                    // a first video: Create opens empty (the person types or speaks their own idea) and the starters stand where the three examples were
                    onChange = { if (composer.firstRun) newVideo(null) else newVideo(Example(R.string.lib_first_prompt, R.string.lib_example_chip_bees, R.string.lib_example_tag_1min, com.videomk.app.core.CreateDefaults.FIRST_TIME_MINUTES, false)) },
                    starters = if (composer.firstRun) composer.caps.firstVideo?.starters.orEmpty() else emptyList(),
                    onStarter = ::newVideoFromStarter,
                )
                else -> {
                    var refreshing by remember { mutableStateOf(false) }
                    PullToRefreshBox(isRefreshing = refreshing, onRefresh = { scope.launch { refreshing = true; app.refresh(); refreshing = false } }) {
                        val nowInstant = remember(entries) { java.time.Instant.now() }
                        val rows = remember(entries) { com.videomk.app.core.FeedLayout.rows(entries, nowInstant) }
                        val zone = remember { java.time.ZoneId.systemDefault() }
                        val barSpace = LocalBarSpace.current
                        @Composable fun day(v: VideoItem): String = dayLabel(DayGroups.bucket(v.createdAt, nowInstant, zone))
                        LazyColumn(
                            Modifier.fillMaxSize().testTag("videoList"), state = listState,
                            contentPadding = PaddingValues(start = Vmk.space.screen, end = Vmk.space.screen, top = Vmk.space.s, bottom = Vmk.space.xxl + barSpace),
                            verticalArrangement = Arrangement.spacedBy(Vmk.space.xl),
                        ) {
                            if (state.offline) item(key = "offline") { OfflineBanner(onRetry = { scope.launch { app.refresh() } }) }
                            items(rows, key = { it.key }, contentType = { it::class }) { row ->
                                when (row) {
                                    is com.videomk.app.core.FeedRow.Live -> when (val entry = row.entry) {
                                        is LibraryEntry.Pending -> PendingCard(entry.pending, onMobileData = { app.useMobileData() }, onSkip = { app.skipFailedVideos(entry.pending.id) }, onRetry = { app.retry(entry.pending.id) }, onTryNow = { app.tryNow(entry.pending.id) }, onDismiss = { app.removePending(entry.pending.id) }, onEdit = { app.editPending(entry.pending.id)?.let { e -> newVideo(null); composer.text = e.prompt; composer.restoreAttachments(e.restore, container?.mediaApi) } })
                                        is LibraryEntry.Video -> MakingCard(rememberMakingSnapshot(entry.video, state), Modifier.animateItem().testTag("runningRow"), onClick = { onOpenVideo(entry.video.id) }, videoId = entry.video.id)
                                    }
                                    // the Making card settles into the poster: the same list item, cross-faded by the list's own item animation
                                    is com.videomk.app.core.FeedRow.Hero -> PosterCard(row.video, day(row.video), large = true, onClick = { onOpenVideo(row.video.id) }, modifier = Modifier.animateItem())
                                    is com.videomk.app.core.FeedRow.Pair -> {
                                        if (isLargeText()) Column(Modifier.animateItem(), verticalArrangement = Arrangement.spacedBy(Vmk.space.xl)) {
                                            PosterCard(row.left, day(row.left), large = false, onClick = { onOpenVideo(row.left.id) })
                                            row.right?.let { r -> PosterCard(r, day(r), large = false, onClick = { onOpenVideo(r.id) }) }
                                        } else Row(Modifier.animateItem(), horizontalArrangement = Arrangement.spacedBy(Vmk.space.l)) {
                                            PosterCard(row.left, day(row.left), large = false, onClick = { onOpenVideo(row.left.id) }, modifier = Modifier.weight(1f))
                                            row.right?.let { r -> PosterCard(r, day(r), large = false, onClick = { onOpenVideo(r.id) }, modifier = Modifier.weight(1f)) } ?: Spacer(Modifier.weight(1f))
                                        }
                                    }
                                    is com.videomk.app.core.FeedRow.Problem -> {
                                        val v = row.video
                                        ProblemCard(app, v, state, Modifier.animateItem(), "problemRow", onOpen = { onOpenVideo(v.id) }, onEditAndSend = { p, r -> newVideo(null); composer.text = p; composer.restoreAttachments(r, container?.mediaApi, app::draftFor) })
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}

/** A finished video on Videos: the poster (the newest one large, the others half width), its length on the picture, then the title and the day. One tap plays it. */
@Composable
private fun PosterCard(video: VideoItem, day: String, large: Boolean, onClick: () -> Unit, modifier: Modifier = Modifier) {
    val shape = RoundedCornerShape(Vmk.radii.videoCard)
    val desc = stringResource(R.string.lib_ready_desc, video.displayTitle) + " " + day + "."
    Column(
        // only the picture is clipped to the card shape: clipping the whole column cut the corner of the day under it ("Today" lost part of its T)
        modifier.fillMaxWidth().clip(RoundedCornerShape(Vmk.radii.tile)).clickable(role = Role.Button, onClickLabel = stringResource(R.string.lib_play), onClick = onClick)
            .semantics(mergeDescendants = true) { contentDescription = desc }.testTag("videoRow"),
        verticalArrangement = Arrangement.spacedBy(Vmk.space.s),
    ) {
        Box(Modifier.fillMaxWidth().aspectRatio(if (large) 16f / 9f else 4f / 3f).clip(shape).background(Vmk.makingGradient).clearAndSetSemantics { }) {
            if (video.previewGifUrl != null) StableImage(video.previewGifUrl!!, ContentScale.Crop, Modifier.fillMaxSize())
            else Icon(Sym.PlayArrow, null, tint = Color.White.copy(alpha = 0.9f), modifier = Modifier.align(Alignment.Center).size(if (large) 44.dp else 32.dp))
            if (video.aspect != null && video.aspect != "16:9") GlassChip(video.aspect!!, Modifier.align(Alignment.TopStart).padding(Vmk.space.s))
            video.durationSeconds?.let { GlassChip(duration(it), Modifier.align(Alignment.BottomEnd).padding(Vmk.space.s)) }
        }
        Column(Modifier.padding(horizontal = Vmk.space.xs).padding(bottom = Vmk.space.xs)) {
            Text(video.displayTitle, style = if (large) VmkType.makingTitle else MaterialTheme.typography.titleSmall, color = Vmk.colors.text, maxLines = if (isLargeText()) 3 else 2, overflow = TextOverflow.Ellipsis)
            Text(day, style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary)
            if (video.skippedMedia > 0) Text(pluralStringResource(R.plurals.lib_made_without, video.skippedMedia, video.skippedMedia), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, modifier = Modifier.testTag("madeWithout"))
        }
    }
}

/** Videos: the name of the place at the large-title size, the credits and the account on the right. Nothing else. */
@Composable
private fun MainTopBar(wallet: com.videomk.app.core.WalletInfo?, email: String?, onOpenWallet: () -> Unit, onOpenSettings: () -> Unit, purchasePending: Boolean = false, onOpenPending: () -> Unit = {}) {
    VmkTopBar(title = stringResource(R.string.lib_title), large = true) {
        if (purchasePending) PendingChip(onOpenPending)   // R545: a paid plan the server has not confirmed yet
        wallet?.let { w ->
            val unlimitedDesc = stringResource(R.string.lib_unlimited_credits)
            val creditsDesc = pluralStringResource(R.plurals.lib_credits_desc, w.balance, w.balance)
            Box(Modifier.heightIn(min = Vmk.minTouch).clip(CircleShape).clickable(role = Role.Button, onClickLabel = stringResource(R.string.lib_show_credits), onClick = onOpenWallet)
                .semantics(mergeDescendants = true) { contentDescription = if (w.unlimited) unlimitedDesc else creditsDesc }.testTag("balanceChip"), contentAlignment = Alignment.Center) {
                Row(Modifier.heightIn(min = Vmk.iconButton).clip(CircleShape).background(Vmk.colors.surfaceRaised).padding(horizontal = Vmk.space.l), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    Icon(Sym.Bolt, null, tint = Vmk.colors.primary, modifier = Modifier.size(18.dp))
                    Text(if (w.unlimited) "∞" else "${w.balance}", style = MaterialTheme.typography.titleSmall, color = Vmk.colors.text)
                }
            }
        }
        val settings = stringResource(R.string.lib_settings)
        val initial = email?.trim()?.firstOrNull { it.isLetterOrDigit() }?.uppercase()
        Box(Modifier.size(Vmk.minTouch).clip(CircleShape).clickable(role = Role.Button, onClickLabel = settings, onClick = onOpenSettings).semantics { contentDescription = settings }.testTag("settingsButton"), contentAlignment = Alignment.Center) {
            Box(Modifier.size(Vmk.iconButton).clip(CircleShape).background(Vmk.colors.surfaceRaised), contentAlignment = Alignment.Center) {
                if (initial != null) Text(initial, style = MaterialTheme.typography.titleSmall, color = Vmk.colors.textSecondary, modifier = Modifier.clearAndSetSemantics { })
                else Icon(Sym.Person, null, tint = Vmk.colors.textSecondary, modifier = Modifier.size(22.dp))
            }
        }
    }
}

@Composable
private fun OfflineBanner(onRetry: () -> Unit) {
    Surface(shape = RoundedCornerShape(16.dp), color = Vmk.colors.warningContainer, modifier = Modifier.fillMaxWidth().testTag("offlineBanner")) {
        Row(Modifier.padding(start = 14.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Icon(Sym.CloudOff, null, tint = Vmk.colors.warning)
            Text(stringResource(R.string.lib_offline_banner), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.text, modifier = Modifier.weight(1f))
            TextButton(onClick = onRetry, modifier = Modifier.heightIn(min = 48.dp)) { Text(stringResource(R.string.lib_retry)) }
        }
    }
}

/** Skeletons in the final shapes (a large poster, its two lines, two half posters) while the list loads: nothing jumps when the videos arrive. */
@Composable
private fun SkeletonFeed() {
    val still = reduceMotion(LocalContext.current)
    val loadingDesc = stringResource(R.string.lib_loading_desc)
    val a = if (still) 0.7f else rememberInfiniteTransition(label = "sk").animateFloat(0.45f, 0.9f, infiniteRepeatable(tween(1000), RepeatMode.Reverse), label = "a").value
    val block = Vmk.colors.surfaceRaised
    val shape = RoundedCornerShape(Vmk.radii.videoCard)
    Column(Modifier.fillMaxSize().padding(horizontal = Vmk.space.screen).padding(top = Vmk.space.s).alpha(a).semantics { contentDescription = loadingDesc }.testTag("skeleton"), verticalArrangement = Arrangement.spacedBy(Vmk.space.m)) {
        Box(Modifier.fillMaxWidth().aspectRatio(16f / 9f).clip(shape).background(block))
        Box(Modifier.fillMaxWidth(0.6f).height(18.dp).clip(CircleShape).background(block))
        Box(Modifier.fillMaxWidth(0.25f).height(12.dp).clip(CircleShape).background(block))
        Row(Modifier.padding(top = Vmk.space.s), horizontalArrangement = Arrangement.spacedBy(Vmk.space.l)) {
            repeat(2) { Box(Modifier.weight(1f).aspectRatio(4f / 3f).clip(shape).background(block)) }
        }
    }
}

/** First launch (docs/UX_2026_REDESIGN.md 4.3): the headline, a prompt field that opens Create with the keyboard up, and three example chips (they fill Create, none sends). */
@OptIn(androidx.compose.foundation.layout.ExperimentalLayoutApi::class)
@Composable
private fun EmptyState(onExample: (Example) -> Unit, onFirst: () -> Unit, onChange: () -> Unit, starters: List<com.videomk.app.core.FirstVideoStarter> = emptyList(), onStarter: (com.videomk.app.core.FirstVideoStarter) -> Unit = {}) {
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 16.dp).padding(top = 24.dp, bottom = 16.dp).testTag("emptyState"), verticalArrangement = Arrangement.spacedBy(20.dp)) {
        Text(stringResource(R.string.lib_empty_title), style = MaterialTheme.typography.headlineLarge, color = Vmk.colors.text, modifier = Modifier.semantics { heading() })
        val shape = RoundedCornerShape(Vmk.radii.composer)
        val hint = stringResource(R.string.create_prompt_hint)
        Row(
            Modifier.fillMaxWidth().heightIn(min = 64.dp).clip(shape).background(Vmk.colors.surface).border(1.dp, Vmk.colors.outline, shape)
                .clickable(role = Role.Button, onClickLabel = stringResource(R.string.lib_new_video), onClick = onChange).padding(horizontal = 20.dp, vertical = 12.dp).semantics(mergeDescendants = true) { contentDescription = hint }.testTag("newVideoButton"),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(hint, style = VmkType.prompt, color = Vmk.colors.textTertiary, modifier = Modifier.weight(1f))
            Icon(Sym.Add, null, tint = Vmk.colors.primary)
        }
        if (starters.isNotEmpty()) FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.testTag("emptyStarters")) {
            for (st in starters) {
                val desc = st.tag?.let { stringResource(R.string.first_starter_desc, st.title, it) } ?: st.title
                Row(
                    Modifier.heightIn(min = 48.dp).clip(CircleShape).background(Vmk.colors.primaryContainer).clickable(role = Role.Button, onClickLabel = stringResource(R.string.lib_use_idea)) { onStarter(st) }.padding(horizontal = 14.dp, vertical = 8.dp)
                        .semantics(mergeDescendants = true) { contentDescription = desc }.testTag("starterCard-${st.id}"),
                    verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    Sparkle(size = 14.dp)
                    Text(st.title, style = MaterialTheme.typography.labelLarge, color = Vmk.colors.text)
                }
            }
        } else FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            for (e in Examples) {
                Row(
                    Modifier.heightIn(min = 48.dp).clip(CircleShape).background(Vmk.colors.primaryContainer).clickable(role = Role.Button, onClickLabel = stringResource(R.string.lib_use_idea)) { onExample(e) }.padding(horizontal = 14.dp, vertical = 8.dp).testTag("exampleCard"),
                    verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    Sparkle(size = 14.dp)
                    Text(stringResource(e.chip), style = MaterialTheme.typography.labelLarge, color = Vmk.colors.text)
                }
            }
        }
    }
}

// rows and cards: the shared components live in Components.kt

fun duration(s: Double): String = "%d:%02d".format(s.toInt() / 60, s.toInt() % 60)
fun elapsed(s: Long): String { val t = maxOf(0L, s); return "%d:%02d".format(t / 60, t % 60) }

/** What the one waiting component shows for a running video: the same value is used by the home card and the detail screen. */
@Composable
fun rememberMakingSnapshot(video: VideoItem, state: AppState): MakingSnapshot {
    val stage = (video.status as? VideoStatus.Running)?.stage ?: VideoStatus.Stage.Starting
    var now by remember { mutableLongStateOf(System.currentTimeMillis()) }
    LaunchedEffect(Unit) { while (true) { delay(1000); now = System.currentTimeMillis() } }
    val since = state.stageSince[video.id]?.sinceMillis
    val inStage = since?.let { (now - it) / 1000.0 } ?: 0.0
    val minutes = state.minutes[video.id] ?: CreateOptions.DEFAULT_MINUTES
    // what the video is: the server's title or the first words of the request; "Making your video" only when nothing at all is known
    val card = VideoCardInfo.make(video, state.briefs[video.id], state.minutes[video.id], now)
    val title = if (card.title == stringResource(R.string.video_card_fallback_title)) stringResource(R.string.lib_making_title) else card.title
    val deck = (video.status as? VideoStatus.Running)?.deck
    val snapshot = (if (deck != null) MakingSnapshot.ofDeck(title, deck, inStage, minutes) else MakingSnapshot.of(title, stage, inStage, minutes)).with(video.making).copy(note = state.lookNotes[video.id], chips = card.chips)
    // R192: the server is making the request's My media videos ready; no plan exists yet, so this is the only thing to say (the person does nothing and may leave)
    // R196: the first video's own two phrases for the long middle and the end ("Sketching your video", "Almost there"); a line the server wrote itself (`live_line`) always wins
    val first = deck == null && !snapshot.live && com.videomk.app.core.FirstRun.isFirst(video, state.firstVideoIds)
    val firstLine = if (first) com.videomk.app.core.FirstRun.sentenceRes(stage)?.let { stringResource(it) } else null
    val base = when {
        firstLine != null -> snapshot.copy(stageLine = firstLine)
        video.preparing && video.making == null && deck == null -> snapshot.copy(stageLine = stringResource(R.string.lib_making_preparing))
        else -> snapshot
    }
    // R253 (C4): the server's own words for the phase, as they are ("Watching your videos (1 of 3)", localized by the server), with their real share; the time left from the server's estimate at Create, never invented
    val phase = video.serverPhase
    val withPhase = com.videomk.app.core.ProgressPhases.overlay(base, phase)
    // R263: the server's own line while it is being made (shown as it is, no local countdown); the phone's estimate from Create only when the server sends none
    val left = com.videomk.app.core.EtaLine.timeLeft(video.eta, state.etas[video.id], now)
    return if (left != null) withPhase.copy(eta = left) else withPhase
}

/** The request is on its way (or failed before the server answered): the same card as a running one, so the list never jumps. */
@Composable
internal fun PendingCard(pending: PendingVideo, onRetry: () -> Unit, onDismiss: () -> Unit, onEdit: (() -> Unit)? = null, onMobileData: () -> Unit = {}, onSkip: () -> Unit = {}, onTryNow: () -> Unit = {}) {
    val failure = pending.state as? PendingVideo.State.Failed
    if (failure != null) {
        // the server refused the request itself: a plain sentence and "Edit and send again" (the same request would be refused the same way); a lost connection or a hiccup offers Try again
        if (failure.editable && onEdit != null) FailedRow(pending.shownTitle, false, failure.message, null, "failedRow", onEdit, onDismiss, retryLabel = stringResource(R.string.reject_edit_send), retrySub = stringResource(R.string.reject_edit_send_sub), retryIcon = Sym.Edit, retryTag = "editSendButton")
        else FailedRow(pending.shownTitle, false, failure.message, null, "failedRow", onRetry, onDismiss)
        return
    }
    val st = pending.state
    val pct = pending.uploadPercent
    // R293: the countdown of a planned retry ticks once a second, only while this card is on screen and the app is in front (it stops with the card, the screen or the app); no other state needs a clock
    var now by remember { mutableLongStateOf(System.currentTimeMillis()) }
    val retryAt = (st as? PendingVideo.State.Retrying)?.atMillis ?: 0L
    val lifecycle = androidx.lifecycle.compose.LocalLifecycleOwner.current.lifecycle
    if (retryAt > 0) LaunchedEffect(retryAt) {
        lifecycle.repeatOnLifecycle(androidx.lifecycle.Lifecycle.State.STARTED) {
            while (true) { now = System.currentTimeMillis(); if (now >= retryAt) break; delay(1000) }
        }
    }
    val counting = com.videomk.app.core.QueueWords.counting(st, now)
    val line = com.videomk.app.core.QueueWords.line(st, now) ?: when (st) {
        is PendingVideo.State.Uploading -> if (pct != null) stringResource(R.string.cx_phase_upload_row, pct) else stringResource(R.string.lib_pending_uploading, minOf(st.done + 1, st.total), st.total)
        is PendingVideo.State.VideosFailed -> com.videomk.app.core.QueueWords.failedHeadline(st.count)   // R293: "1 video didn't upload"
        PendingVideo.State.Paused -> stringResource(R.string.queue_paused)
        PendingVideo.State.WaitingWifi -> stringResource(R.string.cx_up_wifi)   // R249 (spec 3.6)
        else -> stringResource(R.string.lib_pending_sending)
    }
    // R205: waiting or paused (no connection): a calm card that says so, with Remove (nothing is lost until the person says so); it goes on by itself
    val calm = st == PendingVideo.State.Waiting || st is PendingVideo.State.Retrying || st == PendingVideo.State.SignIn || st == PendingVideo.State.Paused || st == PendingVideo.State.WaitingWifi || st is PendingVideo.State.VideosFailed
    // R253 (C4, mockup 08): the real share of the upload as one thin bar, and "3.4 GB · about 6 min left": the time only from a speed this phone measured (never invented)
    val container = LocalContainerOrNull.current
    val subLine = if (st is PendingVideo.State.VideosFailed) com.videomk.app.core.QueueWords.whyLine(st.why, st.count, st.detail) else if (pending.bytesLeft > 0) {
        val size = com.videomk.app.core.RawUploadAdvice.sizeText(pending.bytesLeft)
        val speed = container?.uploadSpeed()?.takeIf { it > 0 }
        if (st == PendingVideo.State.WaitingWifi || speed == null) stringResource(R.string.cx_progress_size_only, size)
        else stringResource(R.string.cx_progress_size, size, com.videomk.app.core.WholeRules.lengthText((pending.bytesLeft / speed).toLong().coerceAtLeast(1)))
    } else null
    val snapshot = MakingSnapshot.pending(pending.shownTitle, line, if (st is PendingVideo.State.Uploading) 0.2 * st.done / maxOf(st.total, 1) else 0.0, waiting = calm)
        .copy(progress = pct?.takeIf { st is PendingVideo.State.Uploading || st == PendingVideo.State.WaitingWifi || st == PendingVideo.State.Paused }?.let { it / 100f }, subLine = subLine, percentLine = (st is PendingVideo.State.Uploading && pct != null) || counting)
    if (snapshot.percentLine && !counting) QuarterAnnouncer(pct ?: 0, line)
    RetryAnnouncer(if (st !is PendingVideo.State.Retrying) 0 else if (counting) 1 else 2, line)
    Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
        MakingCard(snapshot, Modifier.testTag("pendingRow"))
        if (st is PendingVideo.State.VideosFailed) {
            // R293: what each action does, in one small line with the real count of what stays in the video; with nothing else in it, skipping is not offered
            val skipLine = com.videomk.app.core.QueueWords.skipLine(st.count, st.staying)
            if (skipLine != null) Text(skipLine, style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, modifier = Modifier.padding(horizontal = 4.dp).testTag("pendingSkipLine"))
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End) {
                if (st.canRetry) TextAction(stringResource(R.string.cx_up_retry), onRetry, Modifier.testTag("pendingRetryVideos"))
                if (skipLine != null) TextAction(com.videomk.app.core.QueueWords.skipLabel(st.count), onSkip, Modifier.testTag("pendingSkipVideos"))
                TextAction(stringResource(R.string.common_remove), onDismiss, Modifier.testTag("removeQueuedButton"), color = Vmk.colors.textSecondary)
            }
        } else if (calm) Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End) {
            // one tap lifts the Wi-Fi hold for what is queued (no dialog); Remove stays
            if (st == PendingVideo.State.WaitingWifi) TextAction(stringResource(R.string.cx_up_mobile), onMobileData, Modifier.testTag("pendingMobileData"))
            // R293: a planned retry can be sent at once; while the try runs there is nothing to tap
            if (counting) TextAction(stringResource(R.string.queue_try_now), onTryNow, Modifier.testTag("pendingTryNow"))
            TextAction(stringResource(R.string.common_remove), onDismiss, Modifier.testTag("removeQueuedButton"), color = Vmk.colors.textSecondary)
        }
    }
}

/** The slim pill on the Videos tab while photos upload: opens Media. */
@Composable
private fun UploadPill(progress: com.videomk.app.core.QueueProgress, onClick: () -> Unit) {
    val text = stringResource(R.string.lib_upload_pill, minOf(progress.finished + 1, progress.total), progress.total)
    Row(
        Modifier.fillMaxWidth().padding(horizontal = 12.dp).heightIn(min = 44.dp).clickable(role = Role.Button, onClickLabel = stringResource(R.string.lib_open_media), onClick = onClick),
        horizontalArrangement = Arrangement.Center, verticalAlignment = Alignment.CenterVertically,
    ) {
        Row(Modifier.heightIn(min = 36.dp).clip(CircleShape).background(Vmk.colors.surface).border(1.dp, Vmk.colors.outline, CircleShape).padding(horizontal = 16.dp).semantics(mergeDescendants = true) { contentDescription = text }.testTag("uploadPill"),
            verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Icon(Sym.CloudUpload, null, tint = Vmk.colors.primary, modifier = Modifier.size(18.dp))
            Text(text, style = MaterialTheme.typography.labelLarge, fontWeight = FontWeight.SemiBold, color = Vmk.colors.text)
        }
    }
}

/** A calm moving highlight on a placeholder thumbnail. Static when animations are off. */
@Composable
fun ShimmerThumb(icon: ImageVector, animate: Boolean, modifier: Modifier = Modifier) {
    val still = reduceMotion(LocalContext.current)
    Box(modifier.background(Vmk.colors.surfaceRaised).clearAndSetSemantics { }, contentAlignment = Alignment.Center) {
        if (animate && !still) {
            val t by rememberInfiniteTransition(label = "shimmer").animateFloat(0f, 1f, infiniteRepeatable(tween(1800, easing = LinearEasing), RepeatMode.Restart), label = "x")
            val glow = MaterialTheme.colorScheme.primary.copy(alpha = 0.22f)
            Box(
                Modifier.fillMaxSize().drawBehind {
                    val w = size.width * 0.6f
                    val x = -w + (size.width + w) * t
                    drawRect(Brush.horizontalGradient(listOf(Color.Transparent, glow, Color.Transparent), startX = x, endX = x + w), topLeft = Offset(x, 0f), size = Size(w, size.height))
                },
            )
        }
        Icon(icon, null, tint = MaterialTheme.colorScheme.primary)
    }
}

@Composable
fun Thumbnail(url: String?, status: VideoStatus, modifier: Modifier = Modifier) {
    Box(modifier.background(Vmk.colors.surfaceRaised), contentAlignment = Alignment.Center) {
        val placeholder: @Composable () -> Unit = {
            Icon(
                when { status.isRunning -> Sym.HourglassTop; status == VideoStatus.Complete -> Sym.PlayArrow; else -> Sym.ErrorOutline },
                null, tint = Vmk.colors.textSecondary,
            )
        }
        // the placeholder sits behind the picture: it shows on the first load only, never again when the signed link is renewed
        placeholder()
        if (url != null) StableImage(url, ContentScale.Crop, Modifier.fillMaxSize())
    }
}

@Composable
fun StatusChip(status: VideoStatus) {
    val (label, color) = when (status) {
        is VideoStatus.Running -> stringResource(R.string.lib_status_making) to MaterialTheme.colorScheme.primary
        VideoStatus.Complete -> stringResource(R.string.lib_status_ready) to Vmk.colors.success
        VideoStatus.Failed -> stringResource(R.string.lib_status_failed) to Vmk.colors.danger
        VideoStatus.Cancelled -> stringResource(R.string.lib_status_cancelled) to Vmk.colors.textSecondary
        VideoStatus.Rejected -> stringResource(R.string.lib_status_not_allowed) to Vmk.colors.warning
    }
    Text(label, style = MaterialTheme.typography.labelMedium, fontWeight = FontWeight.SemiBold, color = color,
        modifier = Modifier.clip(CircleShape).background(color.copy(alpha = 0.15f)).padding(horizontal = 8.dp, vertical = 3.dp))
}

/**
 * A picture cached by its link without the query string (memory and disk): the server signs the link again on every list call, and a new link
 * must not look like a new picture. The request is built once per picture; a failed load retries once with the newest link.
 */
@Composable
internal fun StableImage(url: String, scale: ContentScale, modifier: Modifier = Modifier, colorFilter: ColorFilter? = null, key: String = com.videomk.app.core.ImageKeys.stable(url)) {
    val context = LocalContext.current
    val latest by androidx.compose.runtime.rememberUpdatedState(url)
    var retried by remember(key) { mutableStateOf(false) }
    val request = remember(key, retried) {
        coil3.request.ImageRequest.Builder(context).data(latest).memoryCacheKey(key).diskCacheKey(key).build()
    }
    coil3.compose.AsyncImage(request, null, contentScale = scale, colorFilter = colorFilter, modifier = modifier, onError = { if (!retried) retried = true })
}

/**
 * A video that did not finish, was cancelled or was refused: what it is (its name, length, shape, when), what stopped, the charge, and the main button in words that say what it
 * does. "Try again" starts THIS video again on the server (all its photos and options): no new row. Not offered for a refused video, a used-up presentation or one out of retries.
 * A failed video on a server with video recovery offers "Continue from where it stopped" (free) first, and "Start again" (charged like a new video) when it cannot continue.
 */
@Composable
fun ProblemCard(app: AppViewModel, v: VideoItem, state: AppState, modifier: Modifier, tag: String, onOpen: (() -> Unit)? = null, onEditAndSend: ((String, com.videomk.app.core.RestoreSnapshot) -> Unit)? = null) {
    val failed = v.status == VideoStatus.Failed
    val cancelled = v.status == VideoStatus.Cancelled
    val canAct = v.id !in state.deckVideos && v.id !in state.retrying
    if (failed) {
        val card = app.failedCard(v, state)
        val resume = card.primary == FailedCardPresentation.Primary.Resume
        // R199: a server that sends `user_message` or `retry_kind` is believed: its friendly sentence stands in for the generic lines, and the card offers exactly the one action it names
        val contract = v.retryKind != null || v.userMessage != null
        // a failure the server reports as a validation error (RejectText) is deterministic: its sentence is plain, and the action edits the request instead of resending it
        val plain = if (contract) null else com.videomk.app.core.RejectText.plain(v.rejectReason).takeIf { it.editable }
        val editPrompt = if (plain != null || card.primary == FailedCardPresentation.Primary.Edit) com.videomk.app.core.Remix.prompt(state.briefs[v.id], v.titleOrPreview ?: v.title).orEmpty() else null   // R228: the edit is offered even when no words are known
        val edit = editPrompt != null && onEditAndSend != null && canAct
        val offered = card.primary != FailedCardPresentation.Primary.None && card.primary != FailedCardPresentation.Primary.Edit
        FailedRow(
            title = card.title, rejected = false, detail = null, thumb = v.previewGifUrl, tag = tag, modifier = modifier,
            onRetry = if (edit) { { onEditAndSend!!(editPrompt!!, app.restoreFor(v.id)) } } else if (offered && canAct && plain == null) { { app.primaryAction(v) } } else null,
            onDismiss = { app.delete(v) }, onOpen = onOpen,
            chips = card.chips, lines = card.lines + listOfNotNull(plain?.text),
            retryLabel = if (edit) stringResource(R.string.reject_edit_send) else card.primaryLabel?.let { stringResource(it) }, retrySub = if (edit) stringResource(R.string.reject_edit_send_sub) else card.primarySub?.let { stringResource(it) },
            retryIcon = if (edit) Sym.Edit else if (resume) Sym.PlayArrow else Sym.Refresh, retryTag = if (edit) "editSendButton" else if (resume) "resumeButton" else "retryButton",
            retryHint = if (resume && !edit) stringResource(R.string.failed_a11y_continue_hint) else null,
        )
    } else {
        // a refused request never shows the server's own text for a validation error (RejectText), and a resend of the same request would be refused the same way:
        // the action is "Edit and send again" (Create opens with the person's words), never an identical Try again
        val refused = v.status == VideoStatus.Rejected
        val plain = if (refused) com.videomk.app.core.RejectText.plain(v.rejectReason) else null
        // R228 (owner): a refused card ALWAYS offers "Edit and send again", whatever the reason reads like (a human sentence, a machine-shaped one, none at all): Create opens with the person's words
        // (an empty field when none are known) and the attachments of the request. A resend of the same request is never offered for a refusal.
        val prompt = if (refused || plain?.editable == true) com.videomk.app.core.Remix.prompt(state.briefs[v.id], v.titleOrPreview ?: v.title).orEmpty() else null
        val edit = prompt != null && onEditAndSend != null && canAct
        FailedRow(
            title = VideoCardInfo.title(v, state.briefs[v.id]), rejected = v.status == VideoStatus.Rejected, detail = if (v.status == VideoStatus.Rejected) plain?.text else v.rejectReason, cancelled = cancelled,
            thumb = v.previewGifUrl, tag = tag, modifier = modifier,
            onRetry = if (edit) { { onEditAndSend!!(prompt!!, app.restoreFor(v.id)) } } else if (cancelled && v.canRetry != false && canAct) { { app.tryAgain(v) } } else null,
            onDismiss = { app.delete(v) }, onOpen = onOpen,
            retryLabel = if (edit) stringResource(R.string.reject_edit_send) else null, retrySub = if (edit) stringResource(R.string.reject_edit_send_sub) else null,
            retryIcon = if (edit) Sym.Edit else Sym.Refresh, retryTag = if (edit) "editSendButton" else "retryButton",
        )
    }
}


/** R293: a card that turns into "a problem, trying again in..." is said once at the change ("Trying again…" is a live line and says itself), never at each second of the countdown and not when the card merely scrolls into view. [phase]: 0 not a retry, 1 counting, 2 trying now. */
@Composable
internal fun RetryAnnouncer(phase: Int, line: String) {
    val view = androidx.compose.ui.platform.LocalView.current
    var last by remember { mutableStateOf<Int?>(null) }
    LaunchedEffect(phase) { if (last != null && last != phase && phase == 1) view.announceForAccessibility(line); last = phase }
}

/** R253 (spec 4): a moving percent is NOT read at every step: TalkBack hears it at 25, 50, 75 and 100 percent only (and a change of state is the live line's own business). */
@Composable
internal fun QuarterAnnouncer(percent: Int, line: String) {
    val view = androidx.compose.ui.platform.LocalView.current
    val quarter = (percent / 25).coerceIn(0, 4)
    var last by remember { mutableStateOf(quarter) }
    LaunchedEffect(quarter) { if (quarter != last && quarter > 0) view.announceForAccessibility(line); last = quarter }
}
