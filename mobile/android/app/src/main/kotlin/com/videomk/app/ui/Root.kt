package com.videomk.app.ui

import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.ui.res.stringResource
import com.videomk.app.R
import kotlinx.coroutines.launch
import android.app.Application
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.ui.semantics.isTraversalGroup
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.navigationBars
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.ui.Alignment
import androidx.compose.ui.draw.clip
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.unit.dp
import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Icon
import com.videomk.app.core.UpgradeNudge
import com.videomk.app.core.UpgradeNudges
import androidx.compose.runtime.remember
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.ui.platform.testTag
import androidx.navigation.compose.currentBackStackEntryAsState
import com.videomk.app.core.MediaCache
import com.videomk.app.data.FilePageDisk
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.compositionLocalOf
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.setValue
import androidx.compose.ui.ExperimentalComposeUiApi
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.testTagsAsResourceId
import androidx.lifecycle.SavedStateHandle
import androidx.lifecycle.createSavedStateHandle
import androidx.lifecycle.viewmodel.compose.viewModel
import androidx.lifecycle.viewmodel.initializer
import androidx.lifecycle.viewmodel.viewModelFactory
import androidx.navigation.NavType
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.rememberNavController
import androidx.navigation.navArgument
import com.videomk.app.AppContainer
import com.videomk.app.BuildConfig
import com.videomk.app.VideoMkApp
import com.videomk.app.core.DeletionState
import com.videomk.app.core.FeedbackContext
import com.videomk.app.core.SignInProvider
import com.videomk.app.core.SocialSwitches

val LocalContainer = compositionLocalOf<AppContainer> { error("no container") }
/** Same container, but null where a screen is shown without one (previews, tests). */
val LocalContainerOrNull = compositionLocalOf<AppContainer?> { null }

/** Everything below the activity: which screen is shown for which session phase. */
@OptIn(ExperimentalComposeUiApi::class)
@Composable
fun VideoMkRoot(app: AppViewModel, composer: ComposerViewModel, container: AppContainer, onSignIn: (SignInProvider) -> Unit, social: SocialSwitches = SocialSwitches()) {
    val state by app.state.collectAsState()
    // a presentation belongs to the account that uploaded it: signing out (or a revoked session) drops it and deletes its temporary copy
    androidx.compose.runtime.LaunchedEffect(state.phase is Phase.SignedOut) { if (state.phase is Phase.SignedOut) { composer.removeDeck(); container.consents.reset() } }   // R351: nothing about the account's consents stays in memory
    // R351: signed in: load the photo/marketing consents and record the sign-in line ("you confirm you are 18 or older and accept the Terms") for a person who just passed it. No gate, no popup.
    androidx.compose.runtime.LaunchedEffect(state.phase is Phase.SignedIn) { if (state.phase is Phase.SignedIn) { container.consents.refresh(); container.consents.flushTerms() } }
    Surface(Modifier.fillMaxSize().semantics { if (BuildConfig.DEBUG) testTagsAsResourceId = true }, color = Vmk.colors.background) {
        val deletionState = app.deletion?.state?.collectAsState()?.value
        if (deletionState is DeletionState.Accepted) {
            DeletionDoneScreen(deletionState.apple, onOpenApple = { app.deletion?.openApple() }, onDone = { app.deletion?.dismissDone() })
        } else when (val phase = state.phase) {
            Phase.Launching -> FullScreenSpinner()
            Phase.NotConfigured, Phase.SignedOut -> SignInScreen(state, social) { p -> container.consents.termsLineShown(); onSignIn(p) }
            is Phase.SignedIn -> androidx.compose.runtime.CompositionLocalProvider(LocalContainer provides container, LocalContainerOrNull provides container) { SignedInNav(app, composer, container, phase.email) }
        }
    }
}

@Composable
private fun SignedInNav(app: AppViewModel, composer: ComposerViewModel, container: AppContainer, email: String?) {
    val nav = rememberNavController()
    val application = LocalContext.current.applicationContext as Application
    val backStack by nav.currentBackStackEntryAsState()
    val route = backStack?.destination?.route
    // one success haptic when a video that was being made becomes ready while the app is open
    val completions = app.state.collectAsState().value.completions
    val haptics = rememberHaptics()
    var seenCompletions by androidx.compose.runtime.saveable.rememberSaveable { androidx.compose.runtime.mutableIntStateOf(completions) }
    androidx.compose.runtime.LaunchedEffect(completions) { if (completions > seenCompletions) haptics.play(com.videomk.app.core.DesignTokens.Haptic.VideoReady); seenCompletions = completions }
    var feedbackFrom by androidx.compose.runtime.saveable.rememberSaveable { androidx.compose.runtime.mutableStateOf<FeedbackContext?>(null) }
    var fixWordVideo by androidx.compose.runtime.saveable.rememberSaveable { androidx.compose.runtime.mutableStateOf<String?>(null) }      // R406: "A word or name is wrong": the video's id
    var reportVideo by androidx.compose.runtime.saveable.rememberSaveable { androidx.compose.runtime.mutableStateOf<String?>(null) }      // R269: "Report this video": the video's id
    var consentSettings by androidx.compose.runtime.saveable.rememberSaveable { androidx.compose.runtime.mutableStateOf(false) }          // R269: the AI data use sheet opened from Settings
    // photos picked in My media and sent to Create stay selected until the video is sent or the draft is discarded: back from Create returns to the same selection
    var pendingSelect by androidx.compose.runtime.remember { androidx.compose.runtime.mutableStateOf(false) }
    var creditsOpen by androidx.compose.runtime.saveable.rememberSaveable { androidx.compose.runtime.mutableStateOf(false) }
    var plansOpen by androidx.compose.runtime.saveable.rememberSaveable { androidx.compose.runtime.mutableStateOf(false) }
    val purchasesInfo = app.state.collectAsState().value.purchases
    // R545: a purchase that is paid but not confirmed by the server yet (persisted marker): the chip by the credits, the banner on the Credits sheet and the card on the plans sheet read it from here
    val plansCtl = if (purchasesInfo.googleOn) container.plansController(purchasesInfo.apiBase!!) { app.refreshWallet() } else null
    val plansState = androidx.compose.runtime.remember(plansCtl) { plansCtl?.state ?: kotlinx.coroutines.flow.MutableStateFlow(com.videomk.app.core.PlansUiState()) }.collectAsState().value
    val pendingPurchase = plansState.pending
    // R549: the plan is read from the server (wallet and capabilities) on app resume, whenever the Credits or Plans sheet opens, after a purchase result and after a refusal for plan reasons: never a name from an old copy
    val planScope = androidx.compose.runtime.rememberCoroutineScope()
    val refreshPlan: () -> Unit = { app.invalidateWallet(); planScope.launch { app.refreshWallet(); container.intake?.let { api -> runCatching { api.capabilities() }.getOrNull()?.let { composer.applyCapabilities(it); app.setPurchases(it.plans.purchases) } } } }
    androidx.compose.runtime.SideEffect { composer.onPlanRefused = { refreshPlan() } }
    androidx.lifecycle.compose.LifecycleEventEffect(androidx.lifecycle.Lifecycle.Event.ON_RESUME) { refreshPlan() }
    androidx.compose.runtime.LaunchedEffect(plansOpen) { if (plansOpen) refreshPlan() }
    androidx.compose.runtime.LaunchedEffect(plansState.flow) { if (plansState.flow is com.videomk.app.core.PurchaseFlow.Done || plansState.flow is com.videomk.app.core.PurchaseFlow.Failed || plansState.flow is com.videomk.app.core.PurchaseFlow.NothingFound) refreshPlan() }
    // the plan arrived while no plans sheet is open: say so on the one bar
    androidx.compose.runtime.LaunchedEffect(plansState.flow) { (plansState.flow as? com.videomk.app.core.PurchaseFlow.Done)?.let { d -> if (!plansOpen) container.undo.say(com.videomk.app.core.PayPlan.of(d.planId)?.let { com.videomk.app.core.Txt.s(R.string.pay_done, com.videomk.app.core.Txt.s(if (it == com.videomk.app.core.PayPlan.Pro) R.string.pay_plan_pro else R.string.pay_plan_max)) } ?: com.videomk.app.core.Txt.s(R.string.pay_done_plain)); plansCtl?.dismissMessage() } }
    var mediaSelecting by androidx.compose.runtime.saveable.rememberSaveable { androidx.compose.runtime.mutableStateOf(false) }
    var madeFromSelection by androidx.compose.runtime.saveable.rememberSaveable { androidx.compose.runtime.mutableStateOf(false) }
    val showTabs = (route == "library" || route == "media") && !(route == "media" && mediaSelecting)
    val mediaFactory = viewModelFactory { initializer { MediaViewModel(container.mediaApi, null, MediaCache(FilePageDisk(java.io.File(application.cacheDir, "media-pages"))), Int.MAX_VALUE, container.mediaUploads?.arrivals ?: com.videomk.app.core.ArrivalTracker()) } }
    // the tab bar and the New video button float over the content; the page fades out beneath them (docs/DESIGN_BAR_2026.md: glass only for what floats)
    val navBottom = with(androidx.compose.ui.platform.LocalDensity.current) { WindowInsets.navigationBars.getBottom(this).toDp() }
    val barSpace = if (showTabs) BAR_HEIGHT + navBottom else 0.dp
    Box(Modifier.fillMaxSize().background(Vmk.colors.background)) {
    androidx.compose.runtime.CompositionLocalProvider(LocalBarSpace provides barSpace) {
    NavHost(nav, startDestination = "library", modifier = Modifier.fillMaxSize()) {
        composable("library") {
            // "Continue from where it stopped" is offered only where the server says it has it (`capabilities.video_recovery`)
            androidx.compose.runtime.LaunchedEffect(Unit) { container.intake?.let { api -> runCatching { api.capabilities() }.getOrNull()?.let { app.setRecovery(it.videoRecovery); app.setPurchases(it.plans.purchases) } } }
            LibraryScreen(
                app, composer,
                onOpenVideo = { nav.navigate("video/$it") },
                onOpenWallet = { creditsOpen = true },
                onOpenSettings = { nav.navigate("settings") },
                onOpenMedia = { navigateTab(nav, "media") },
                purchasePending = pendingPurchase != null, onOpenPending = { plansOpen = true },
                onNewVideo = { nav.navigate("create") },   // R373: LibraryScreen opens the draft itself (openCreate or startFresh) before this
            )
        }
        composable("create") {
            CreateScreen(app, composer, onClose = { nav.popBackStack() }, onOpenWallet = { creditsOpen = true }, onSent = { nav.popBackStack("library", inclusive = false) }, purchasePending = pendingPurchase != null, onOpenPlans = { plansOpen = true })   // straight to Videos, where the Making card is (navigateTab would save Create and restore it at once)
        }
        composable("media") { entry ->
            val vm: MediaViewModel = viewModel(entry, key = "media-home", factory = mediaFactory)
            SelectionAfterCreate(vm, composer, madeFromSelection) { madeFromSelection = false }
            androidx.compose.runtime.LaunchedEffect(pendingSelect) { if (pendingSelect) { pendingSelect = false; vm.beginSelecting() } }
            MediaScreen(vm, container.mediaUploads, onOpenCollection = { nav.navigate("media/collection/$it") }, onMakeVideo = { madeFromSelection = vm.selecting; makeVideoFrom(nav, composer, container, email, it) }, organize = container.organize, onOpenCollections = { nav.navigate("media/collections") }, onSelectingChange = { mediaSelecting = it }, rawVideos = container.rawVideos, clipCaps = { composer.caps.videoUpload ?: container.intake?.let { api -> runCatching { api.capabilities() }.getOrNull()?.also { composer.applyCapabilities(it) }?.videoUpload } })
        }
        composable("media/collections") {
            val parent = remember(it) { nav.getBackStackEntry("media") }
            val vm: MediaViewModel = viewModel(parent, key = "media-home", factory = mediaFactory)
            val pref = container.organize?.pref?.collectAsState()?.value ?: com.videomk.app.core.OrganizePref.Ask
            CollectionsScreen(vm, pref, onBack = { nav.popBackStack() }, onOpen = { id -> nav.navigate("media/collection/$id") })
        }
        composable("media/collection/{id}", arguments = listOf(navArgument("id") { type = NavType.StringType })) { entry ->
            val id = entry.arguments?.getString("id").orEmpty()
            val vm: MediaViewModel = viewModel(entry, key = "media-collection-$id", factory = viewModelFactory { initializer { MediaViewModel(container.mediaApi, id, null) } })
            SelectionAfterCreate(vm, composer, madeFromSelection) { madeFromSelection = false }
            CollectionScreen(vm, id, onBack = { nav.popBackStack() }, onMakeVideo = { madeFromSelection = vm.selecting; makeVideoFrom(nav, composer, container, email, it) }, onAddPhotos = {
                // back to Media with selection already on: choose the photos, then the folder button adds them here
                nav.popBackStack("media", inclusive = false); pendingSelect = true
            })
        }
        composable("video/{id}", arguments = listOf(navArgument("id") { type = NavType.StringType })) { entry ->
            val id = entry.arguments?.getString("id").orEmpty()
            val detail: VideoDetailViewModel = viewModel(entry, key = "video-$id", factory = viewModelFactory { initializer { VideoDetailViewModel(application, container.backend, id) { container.ratingPrompt.recordCompletion(it) } } })
            // "Make another" needs to know what this server can make (a Short, the other language, a 30-second cut): the same capabilities Create uses
            androidx.compose.runtime.LaunchedEffect(Unit) { container.intake?.let { api -> runCatching { api.capabilities() }.getOrNull()?.let { composer.applyCapabilities(it); app.setRecovery(it.videoRecovery); app.setPurchases(it.plans.purchases) } } }
            VideoDetailScreen(app, detail, container.http, onFeedback = { feedbackFrom = FeedbackContext.AfterVideo }, onReport = { reportVideo = id }, onFixWord = { fixWordVideo = it }, shareApi = container.shareLinkApi, onBack = { nav.popBackStack() }, onEdit = { nav.navigate("editor/$id") }, onMakeAnother = {
                composer.startFresh(container.createPrefs?.load(email)); nav.navigate("create")
            }, caps = composer.caps, onRemix = { prompt, kind, aspect ->
                // W2.3: Create filled from the video's whole request (its draft), the chip's change on top; an older server: the idea and the one change, as before
                composer.startFresh(container.createPrefs?.load(email)); composer.makeAnother(id, prompt, kind, container.mediaApi, app::draftFor, { v -> container.features?.draftChoices(v) }, aspect); nav.navigate("create")
            }, onOpenVideo = { vid -> app.refreshSoon(); nav.navigate("video/$vid") }, onOpenVideos = { app.refreshSoon(); nav.popBackStack() }, onEditAndSend = { prompt, restore ->
                composer.startFresh(container.createPrefs?.load(email)); composer.text = prompt; composer.restoreAttachments(restore, container.mediaApi, app::draftFor); nav.navigate("create")
            })
        }
        composable("editor/{id}", arguments = listOf(navArgument("id") { type = NavType.StringType })) { entry ->
            val id = entry.arguments?.getString("id").orEmpty()
            val vm: EditorViewModel = viewModel(entry, key = "editor-$id", factory = viewModelFactory { initializer { EditorViewModel(id, container.backend, onChanged = { app.noteEdited() }) } })
            EditorScreen(vm, onClose = { if (vm.state.value.isLocked) app.watchEdit(id); nav.popBackStack() })   // leaving while it is being made is allowed: the app keeps watching
        }
        composable("settings") {
            val d = app.deletion
            val ds = d?.state?.collectAsState()?.value ?: DeletionState.Idle
            SettingsScreen(
                email, onBack = { nav.popBackStack() }, onSignOut = { app.signOut() },
                onFeedback = { feedbackFrom = FeedbackContext.Settings }, onAiConsent = { consentSettings = true },
                deletion = ds, onDeleteAccount = d?.let { f -> { typed: String -> f.start(typed) } }, onCancelDeletion = { d?.cancel() }, onDeletionClosed = { d?.reset() },
                onBrand = { nav.navigate("settings/brand") },
            )
        }
        composable("settings/brand") { BrandSettingsScreen(container.features, onBack = { nav.popBackStack() }) }   // R474
    }
    }
    // debug screenshots (DebugHooks.open): open a screen of the 4 Dec features once at start; never in a release build
    if (com.videomk.app.DebugHooks.enabled) androidx.compose.runtime.LaunchedEffect(Unit) {
        val o = composer.debugOpen ?: return@LaunchedEffect
        kotlinx.coroutines.delay(1200)
        when {
            o == "brand" -> nav.navigate("settings/brand")
            o == "settings" -> nav.navigate("settings")
            o == "create" || o.startsWith("sound") -> nav.navigate("create")
            o.startsWith("video:") -> nav.navigate("video/" + o.removePrefix("video:").substringBefore(":"))
        }
    }
    if (showTabs) FloatingBar(
        route, showMedia = container.mediaApi != null, onTab = { navigateTab(nav, it) },
        onNew = { composer.openCreate(container.createPrefs?.load(email)); nav.navigate("create") }, modifier = Modifier.align(Alignment.BottomCenter),
    )
    // the one bar for "Deleted · Undo" and short confirmations: above the tab bar (or the selection bar), below sheets
    val undoItem by container.undo.current.collectAsState()
    androidx.compose.animation.AnimatedVisibility(undoItem != null, Modifier.align(Alignment.BottomCenter).navigationBarsPadding().padding(bottom = (if (showTabs) BAR_HEIGHT else if (route == "media" || route?.startsWith("media/collection/") == true) SELECTION_BAR else 0.dp) + Vmk.space.m), enter = androidx.compose.animation.fadeIn() + androidx.compose.animation.slideInVertically { it / 2 }, exit = androidx.compose.animation.fadeOut()) {
        undoItem?.let { UndoBar(it, onUndo = { container.undo.undo() }) }
    }
    }
    // R280: only with Play purchases on (server switch, bundled default off): ask Play quietly what the account holds at start and on every resume, so a purchase made elsewhere or approved later appears
    // with no screen open. With the switch off nothing below runs: no billing object is built and no connection is made.
    val quietScope = androidx.compose.runtime.rememberCoroutineScope()
    val quietPlansCheck: () -> Unit = { if (purchasesInfo.googleOn) container.plansController(purchasesInfo.apiBase!!) { app.refreshWallet() }?.let { c -> quietScope.launch { c.syncQuiet() } } }
    androidx.compose.runtime.LaunchedEffect(purchasesInfo.googleOn, purchasesInfo.apiBase) { quietPlansCheck() }
    androidx.lifecycle.compose.LifecycleEventEffect(androidx.lifecycle.Lifecycle.Event.ON_RESUME) { quietPlansCheck() }
    if (creditsOpen) CreditsSheet(app, onDismiss = { creditsOpen = false }, onOpenPlans = { plansOpen = true }, pending = pendingPurchase, onOpenPending = { creditsOpen = false; plansOpen = true })
    // R280: Google Play plans, only reachable from the Credits row that the server's `purchases.google` switch shows
    // R543: the one upgrade nudge for every plan limit (core/UpgradeNudge.kt). Upgrade opens the Google Play plans where the server says they can be bought on this stage; otherwise "See plans" opens the
    // read-only view with "Subscriptions are not available yet." Never a buy button that cannot work.
    val nudgeReason by UpgradeNudges.current.collectAsState()
    androidx.compose.runtime.SideEffect { UpgradeNudges.mode = UpgradeNudge.mode(purchasesInfo) }
    val nudgePlan = (app.state.collectAsState().value.wallet?.plans?.plan ?: composer.caps.plans.plan)
    val planIdForSheet = if (app.state.collectAsState().value.walletFresh) nudgePlan?.id else ""   // R549: while the plan is being read again no "Your plan" mark is drawn
    nudgeReason?.let { r -> UpgradeNudgeDialog(r, nudgePlan?.id, UpgradeNudge.mode(purchasesInfo), onUpgrade = { UpgradeNudges.dismiss(); plansOpen = true }, onNotNow = { UpgradeNudges.dismiss() }) }
    // R280: Google Play plans (buy) when `purchases.google` is on; R543: the read-only plans otherwise
    if (plansOpen) {
        val buy = app.state.value.purchases.takeIf { it.googleOn }?.let { p -> container.plansController(p.apiBase!!) { app.refreshWallet() } }
        val catalog = (composer.caps.plans.plan?.catalog ?: emptyList()).ifEmpty { nudgePlan?.catalog ?: emptyList() }
        if (buy != null) PlansSheet(buy, planIdForSheet, onDismiss = { plansOpen = false }, catalog = catalog)
        else PlansInfoSheet(catalog, planIdForSheet, onDismiss = { plansOpen = false })
    }
    feedbackFrom?.let { FeedbackSheet(container.feedbackApi, container.feedbackDraft, it, onClose = { feedbackFrom = null }) }
    fixWordVideo?.let { FixWordSheet(container.fixWordApi, it, onClose = { fixWordVideo = null }, onStarted = { app.noteEdited() }) }   // R406: the video is re-made by the usual edit path: the list and the page follow
    reportVideo?.let { ReportSheet(container.reportApi, it, onClose = { reportVideo = null }) }
    if (consentSettings) AiConsentSheet(container.aiConsent, settings = true, onClose = { consentSettings = false })
    AiConsentHost(container.aiConsent)      // R269: the first-use sheet, over whatever screen asked (Create, the mic, adding media)
    PhotoMetaHost(container.consents)       // R351: the question about the time and place of photos and videos, before the first upload that has them (asked once)
    val appState = app.state.collectAsState().value
    RatingHost(container, onLibrary = route == "library", creating = route == "create" || appState.pending.any { it.state == com.videomk.app.core.PendingVideo.State.Sending })
    androidx.compose.runtime.LaunchedEffect(Unit) { container.mediaUploads?.resumeIfAny(); container.rawVideos?.resume(); container.wholeVideos?.resume(); container.organize?.resumeIfAny() }   // an interrupted upload queue continues on the next launch
}

/** How much of the bottom of a top-level screen the floating bar covers (0 where there is no bar): lists add it to their bottom padding so the last row can scroll clear. */
val LocalBarSpace = compositionLocalOf { 0.dp }
private val BAR_HEIGHT = 84.dp
/** The height of Media's selection bar: the undo bar sits above it. */
private val SELECTION_BAR = 88.dp

/**
 * The floating bar: a pill with the two places (Videos, Media) and, apart from it, the round New video button with the play-sparkle glyph (never a bare plus).
 * The page fades into the background beneath it, so content never ends in a hard line.
 */
@Composable
private fun FloatingBar(route: String?, showMedia: Boolean, onTab: (String) -> Unit, onNew: () -> Unit, modifier: Modifier = Modifier) {
    val bg = Vmk.colors.background
    Row(
        modifier.fillMaxWidth().background(androidx.compose.ui.graphics.Brush.verticalGradient(0f to bg.copy(alpha = 0f), 0.28f to bg.copy(alpha = 0.96f), 0.4f to bg, 1f to bg))
            .navigationBarsPadding().padding(horizontal = Vmk.space.screen).padding(top = Vmk.space.xl, bottom = Vmk.space.s),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Vmk.space.m),
    ) {
        if (showMedia) Row(
            Modifier.vmkShadow(2, CircleShape, Vmk.colors.dark).clip(CircleShape).background(Vmk.colors.surface).padding(4.dp).selectableGroup().semantics { isTraversalGroup = true },
            horizontalArrangement = Arrangement.spacedBy(2.dp),
        ) {
            BarTab(stringResource(R.string.nav_tab_videos), if (route == "library") Sym.VideosFilled else Sym.Videos, route == "library", "tabVideos") { onTab("library") }
            BarTab(stringResource(R.string.nav_tab_media), if (route == "media") Sym.MediaFilled else Sym.PhotoLibrary, route == "media", "tabMedia") { onTab("media") }
        }
        Spacer(Modifier.weight(1f))
        val newVideo = stringResource(R.string.lib_new_video)
        Box(
            Modifier.size(Vmk.primaryButton).vmkGlow(CircleShape).clip(CircleShape).background(Vmk.gradient)
                .clickable(role = Role.Button, onClickLabel = newVideo, onClick = onNew).semantics { contentDescription = newVideo }.testTag("newVideoFab"),
            contentAlignment = Alignment.Center,
        ) { Icon(Sym.PlaySparkle, null, tint = Vmk.colors.onPrimary, modifier = Modifier.size(28.dp)) }
    }
}

/** One place in the bar: icon over its name; the selected one sits on a tonal pill and says so to TalkBack (state is never colour alone: the icon fills too). */
@Composable
private fun BarTab(label: String, icon: androidx.compose.ui.graphics.vector.ImageVector, selected: Boolean, tag: String, onClick: () -> Unit) {
    val haptics = rememberHaptics()
    val c = if (selected) Vmk.colors.primary else Vmk.colors.textSecondary
    androidx.compose.foundation.layout.Column(
        Modifier.heightIn(min = Vmk.minTouch).widthIn(min = 88.dp).clip(CircleShape).background(if (selected) Vmk.colors.primaryContainer else androidx.compose.ui.graphics.Color.Transparent)
            .selectable(selected, role = Role.Tab) { haptics.play(com.videomk.app.core.DesignTokens.Haptic.Selection); onClick() }.padding(horizontal = Vmk.space.l, vertical = 6.dp).testTag(tag),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Icon(icon, null, tint = c, modifier = Modifier.size(22.dp))
        Text(label, style = androidx.compose.material3.MaterialTheme.typography.labelSmall, color = c, maxLines = 1)
    }
}

private fun navigateTab(nav: androidx.navigation.NavHostController, route: String) {
    nav.navigate(route) { popUpTo("library") { saveState = true }; launchSingleTop = true; restoreState = true }
}

/** "Make a video" from photos: they join the draft, Create opens with the prompt focused, and Media stays underneath (back returns to it). */
private fun makeVideoFrom(nav: androidx.navigation.NavHostController, composer: ComposerViewModel, container: AppContainer, email: String?, photos: List<com.videomk.app.core.MediaPhoto>) {
    composer.startFresh(container.createPrefs?.load(email))   // R373: a pick from My media starts from a clean draft, never merged with an older one
    composer.addLibrary(photos)
    composer.requestFocus()
    nav.navigate("create")
}

/**
 * Back on a Media screen after Create: if the video was sent or the draft discarded (no photos left in the draft) the selection ends; if the draft still holds photos
 * (the person pressed back and kept it) the selection becomes exactly those photos, so what Media shows matches what Create will use.
 */
@Composable
private fun SelectionAfterCreate(vm: MediaViewModel, composer: ComposerViewModel, made: Boolean, onDone: () -> Unit) {
    androidx.compose.runtime.LaunchedEffect(made, composer.library.size) {
        if (!made) return@LaunchedEffect
        if (composer.library.isEmpty()) { vm.clearSelection(); onDone() }
        else vm.startPicker(composer.library.toList())
    }
}
