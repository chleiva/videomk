package com.videomk.app.ui

import com.videomk.app.core.AttachMenu
import com.videomk.app.core.AddPhotosLogic
import android.Manifest
import android.content.pm.PackageManager
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.view.HapticFeedbackConstants
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.tween
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.ime
import androidx.compose.foundation.layout.isImeVisible
import androidx.compose.foundation.layout.navigationBars
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.union
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import com.videomk.app.core.CreateSubmit
import com.videomk.app.core.CreateCapsule
import com.videomk.app.core.DesignTokens
import androidx.compose.animation.togetherWith
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.input.pointer.PointerEventPass
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.scale
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.foundation.relocation.bringIntoViewRequester
import androidx.compose.ui.layout.positionInRoot
import androidx.compose.ui.layout.boundsInRoot
import androidx.compose.ui.layout.onGloballyPositioned
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalSoftwareKeyboardController
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.ContextCompat
import com.videomk.app.R
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import com.videomk.app.core.displayName
import com.videomk.app.core.Brief
import com.videomk.app.core.ComposerLogic
import com.videomk.app.core.CreateDock
import com.videomk.app.core.CreateOptions
import com.videomk.app.core.CreatePlatforms
import com.videomk.app.core.CreatePrefs
import com.videomk.app.core.DeckState
import com.videomk.app.core.ClipPhase
import com.videomk.app.core.DictationPlan
import com.videomk.app.core.PhotoCapacity
import com.videomk.app.core.Lengths
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.layout.wrapContentHeight
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.Spacer
import com.videomk.app.core.PhotoLimits
import com.videomk.app.core.PlatformChip
import com.videomk.app.core.StatusKind
import com.videomk.app.core.VideoLook
import com.videomk.app.core.OptionsRules
import com.videomk.app.core.DictationEngine
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

@Composable private fun statusAnnouncement(status: com.videomk.app.core.ComposerStatus): String = status.text + (status.fix?.let { ". " + it.description() } ?: "")

/**
 * The Create screen (docs/UI_DESIGN.md section o): a deterministic form with a Create button that is always visible. Prompt with dictation, Add photos (the unified
 * sheet), "What is it for?", length with prices, collapsed More options, and a bottom bar with the status line and "Create video · ⚡N".
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun CreateScreen(app: AppViewModel, composer: ComposerViewModel, onClose: () -> Unit, onOpenWallet: () -> Unit, onSent: () -> Unit = onClose, purchasePending: Boolean = false, onOpenPlans: () -> Unit = onOpenWallet) {
    val context = LocalContext.current
    val view = LocalView.current
    val scope = rememberCoroutineScope()
    val container = LocalContainerOrNull.current
    val state by app.state.collectAsState()
    val person = (state.phase as? Phase.SignedIn)?.email
    val balance = com.videomk.app.DebugHooks.balanceOverride(context) ?: state.wallet?.let { if (it.unlimited) null else it.balance }
    val dictationState by composer.dictation.state.collectAsState()
    val listening = dictationState is DictationEngine.State.Listening || dictationState is DictationEngine.State.Starting
    val options = composer.options
    val caps = composer.caps
    val autoOn = composer.autoOn   // R283: the length is Auto (the server's number, from the quote)
    val effective = composer.effectiveOptions   // the options with Auto's minutes: the status, the price and the hints read these
    val autoResult = composer.quoteView.result
    val scroll = rememberScrollState()
    var viewportBottom by remember { androidx.compose.runtime.mutableFloatStateOf(0f) }   // R291: the bottom of the scrolling form on screen: the end of the dictated text is kept above it
    val focus = remember { FocusRequester() }
    val keyboard = LocalSoftwareKeyboardController.current
    var photoMenu by remember { mutableStateOf(false) }
    var moreOpen by rememberSaveable { mutableStateOf(false) }
    var costInfo by remember { mutableStateOf(false) }
    var tip by remember { mutableStateOf<String?>(null) }
    var pulse by remember { mutableIntStateOf(0) }
    val deckState = composer.deckState
    val shake = remember { Animatable(0f) }
    val flash = remember { Animatable(0f) }
    val still = reduceMotion(context)
    val haptics = rememberHaptics()
    // R362 / R363: the one-chip, one-sheet Create (flag: release OFF, debug ON, hidden switch in Settings). Read once per visit.
    val v2On = remember { CreateV2Flag.enabled(context) }
    val imeOpen = WindowInsets.isImeVisible
    var v2Sheet by rememberSaveable { mutableStateOf(com.videomk.app.DebugHooks.enabled && composer.debugOpen?.startsWith("sound") == true) }   // debug screenshots: open on the Video settings sheet
    var templateSheet by rememberSaveable { mutableStateOf(false) }
    var coachSeen by remember { mutableStateOf(CreateV2Flag.coachSeen(context)) }
    LaunchedEffect(Unit) { composer.refreshBetterDictation() }   // Better dictation moved to Settings: pick up a change made there

    // capabilities: the real ones when the server has the endpoint, else landscape 16:9 at 1080p only
    val localeTag = com.videomk.app.core.Txt.localeTag   // a language change refetches: the server's labels and notes come back in the new language
    // R209: the copy of the last good answer shows at once; a failure is tried again after 2, 5 and 12 s, said in one line with Try again, and NEVER replaces a good answer with the plain fallback
    LaunchedEffect(container, localeTag, composer.capsRetry) {
        val api = container?.intake ?: return@LaunchedEffect
        composer.loadCapabilities(api)
    }
    composer.attachDeckApi(container?.deckApi, container?.deckUploader)
    val clipUrl = caps.videoUpload?.apiUrl
    composer.attachClipApi(remember(clipUrl, container) { container?.clipApi(clipUrl) }, container?.clipUploader)
    composer.attachDictationService(container?.dictationApi)
    composer.attachQuoteApi(container?.intake)   // R249: the price, the time and the fit come from the server's quote
    val improving by composer.better.working.collectAsState()
    // dictation feedback (docs/DICTATION_FEEDBACK_2026-11-28.md): the panel replaces the dock while the mic works; TalkBack hears thresholds only; haptics at the moments that matter
    val voice by composer.better.voice.collectAsState()
    val barsState = composer.better.bars.collectAsState()
    val voiceVisible = voice.phase == com.videomk.app.core.VoicePhase.Recording || voice.phase == com.videomk.app.core.VoicePhase.Transcribing || voice.phase == com.videomk.app.core.VoicePhase.Failed
    val voiceHaptics = rememberHaptics()
    LaunchedEffect(voice.phase) {
        when (voice.phase) {
            com.videomk.app.core.VoicePhase.Recording -> voiceHaptics.play(DesignTokens.Haptic.Selection)
            com.videomk.app.core.VoicePhase.Failed -> voiceHaptics.play(DesignTokens.Haptic.Warning)
            com.videomk.app.core.VoicePhase.Inserted -> voiceHaptics.play(DesignTokens.Haptic.UploadDone)
            else -> Unit
        }
    }
    androidx.compose.runtime.DisposableEffect(composer) {
        composer.better.announce = { key, v ->
            val text = when (key) {
                "listening" -> context.getString(R.string.voice_listening)
                "warn_soon" -> context.getString(R.string.voice_soon_a11y, v.warning.second)
                "warn_final" -> context.getString(R.string.voice_final_a11y)
                "transcribing" -> context.getString(R.string.voice_wait_a11y)
                "slow" -> context.getString(R.string.voice_slow_a11y)
                "failed" -> context.getString(R.string.voice_failed_a11y)
                "inserted" -> context.getString(R.string.voice_inserted_a11y)
                else -> null
            }
            if (text != null) view.announceForAccessibility(text)
        }
        onDispose { composer.better.announce = null }
    }
    val betterNote by composer.better.note.collectAsState()
    // one line after a fallback or the 6 minute stop, for a few seconds
    LaunchedEffect(betterNote) { if (betterNote != null) { delay(6000); composer.better.clearNote() } }
    // the system document picker: its one-time read grant is used at once and never kept (no persistable permission)
    val docPicker = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri != null) composer.addDeck(com.videomk.app.data.DeckPicker.pickOf(context.contentResolver, uri), replacePhotos = true)
    }
    val docsOffered = composer.docCaps != null
    // R341: the phone's "reduce motion" setting keeps Motion on Calm (read when the screen opens and on every return to it)
    LaunchedEffect(Unit) { composer.syncReducedMotion(reduceMotion(context)) }
    androidx.lifecycle.compose.LifecycleEventEffect(androidx.lifecycle.Lifecycle.Event.ON_RESUME) { composer.syncReducedMotion(reduceMotion(context)) }
    fun launchDeckPicker() { val types = caps.deck?.mimeTypes ?: return; if (types.isNotEmpty()) docPicker.launch(types) }
    // "From your phone": ONE system picker for photos and videos (videos go the clip way: sound question, first seconds, resumable upload)
    val pickFromPhone = rememberPhoneMediaPicker(composer, caps.videoUpload, capsKnown = caps.fromServer) { container?.undo?.say(it) }
    // R371: ONE attach control. "Files" is the document picker for photos, videos AND presentations; every file is routed by TYPE (core/AttachRoute, same rules as the web).
    val rootView = androidx.compose.ui.platform.LocalView.current
    var askMixed by remember { mutableStateOf<Pair<com.videomk.app.core.DeckPick, List<android.net.Uri>>?>(null) }
    fun sayLine(text: String) { container?.undo?.say(text); rootView.announceForAccessibility(text) }
    fun useDeck(pick: com.videomk.app.core.DeckPick, replaced: Boolean) {
        if (composer.addDeck(pick, replacePhotos = true)) {
            val name = pick.name ?: ""
            if (replaced) container?.undo?.say(context.getString(R.string.deck_one_replaced, name))
            rootView.announceForAccessibility(context.getString(R.string.deck_one_recognised_a11y, name))
        }
    }
    fun routeFiles(uris: List<android.net.Uri>) {
        if (uris.isEmpty()) return
        val picks = uris.associateWith { com.videomk.app.data.DeckPicker.pickOf(context.contentResolver, it) }
        val mimeOf = { u: android.net.Uri -> picks.getValue(u).mime ?: runCatching { context.contentResolver.getType(u) }.getOrNull() }
        when (val plan = com.videomk.app.core.AttachRoute.plan(uris, caps.deck, composer.attachedTotal, deckState.attached, { picks.getValue(it).name }, mimeOf, composer.docCaps, composer.docState.attached)) {
            is com.videomk.app.core.AttachRoute.Plan.Doc -> {   // R408: a text: never a question; the photos of the same selection go in as usual
                val pick = picks.getValue(plan.file)
                composer.docHint = if (plan.replaced) context.getString(R.string.deck_doc_replaced, pick.name ?: "") else null
                composer.addDoc(pick)
                rootView.announceForAccessibility(context.getString(R.string.deck_doc_a11y_attached, pick.name ?: ""))
                if (plan.media.isNotEmpty()) pickFromPhone.add(plan.media)
            }
            is com.videomk.app.core.AttachRoute.Plan.DocBlockedByDeck -> { sayLine(context.getString(R.string.deck_doc_with_deck)); if (plan.media.isNotEmpty()) pickFromPhone.add(plan.media) }
            is com.videomk.app.core.AttachRoute.Plan.Media -> pickFromPhone.add(plan.files)
            is com.videomk.app.core.AttachRoute.Plan.Deck -> useDeck(picks.getValue(plan.file), plan.replaced)
            is com.videomk.app.core.AttachRoute.Plan.Ask -> askMixed = picks.getValue(plan.file) to plan.media
            is com.videomk.app.core.AttachRoute.Plan.BlockedByMedia -> sayLine(context.getString(R.string.deck_one_needs_empty))
            is com.videomk.app.core.AttachRoute.Plan.DeckBlocksMedia -> sayLine(context.getString(R.string.deck_one_media_with_deck))
        }
    }
    val filesPicker = rememberLauncherForActivityResult(ActivityResultContracts.OpenMultipleDocuments()) { uris -> routeFiles(uris) }
    fun launchFilesPicker() { runCatching { filesPicker.launch(com.videomk.app.core.AttachRoute.pickerTypes(caps.deck, composer.docCaps)) } }
    askMixed?.let { (deckPick, media) ->
        androidx.compose.material3.AlertDialog(
            onDismissRequest = { askMixed = null },
            text = { Text(stringResource(R.string.deck_one_mixed), modifier = Modifier.testTag("attachMixedAsk")) },
            confirmButton = { androidx.compose.material3.TextButton(onClick = { askMixed = null; useDeck(deckPick, false) }, modifier = Modifier.testTag("attachUseDeck")) { Text(stringResource(R.string.deck_one_use_deck)) } },
            dismissButton = { androidx.compose.material3.TextButton(onClick = { askMixed = null; pickFromPhone.add(media) }, modifier = Modifier.testTag("attachUseMedia")) { Text(stringResource(R.string.deck_one_use_media)) } },
        )
    }
    if (composer.mixedDoc && composer.docReady != null) {   // R408: a PDF that reads as slides while photos are attached: the presentation, the photos, or the text as the script with the photos as pictures
        androidx.compose.material3.AlertDialog(
            onDismissRequest = { composer.resolveMixedDoc(ComposerViewModel.MixedDoc.Media) },
            text = { Text(stringResource(R.string.deck_one_mixed), modifier = Modifier.testTag("attachMixedDocAsk")) },
            confirmButton = {
                Column(horizontalAlignment = Alignment.End) {
                    if (composer.docReady?.info?.doc?.hasText == true) androidx.compose.material3.TextButton(onClick = { composer.resolveMixedDoc(ComposerViewModel.MixedDoc.Script) }, modifier = Modifier.heightIn(min = Vmk.minTouch).testTag("attachDocScript")) { Text(stringResource(R.string.deck_doc_one_script)) }
                    androidx.compose.material3.TextButton(onClick = { composer.resolveMixedDoc(ComposerViewModel.MixedDoc.Deck) }, modifier = Modifier.heightIn(min = Vmk.minTouch).testTag("attachDocDeck")) { Text(stringResource(R.string.deck_one_use_deck)) }
                    androidx.compose.material3.TextButton(onClick = { composer.resolveMixedDoc(ComposerViewModel.MixedDoc.Media) }, modifier = Modifier.heightIn(min = Vmk.minTouch).testTag("attachDocMedia")) { Text(stringResource(R.string.deck_one_use_media)) }
                }
            },
        )
    }
    LaunchedEffect(composer.focusRequests) { if (composer.focusRequests > 0) { runCatching { focus.requestFocus() }; keyboard?.show() } }
    LaunchedEffect(tip) { if (tip != null) { delay(2500); tip = null } }
    LaunchedEffect(pulse) {
        if (pulse > 0 && !still) {
            flash.snapTo(1f)
            launch { flash.animateTo(0f, tween(450)) }
            for (x in listOf(4f, -4f, 3f, -3f, 0f)) shake.animateTo(x, tween(55))
        }
    }

    val lengths = caps.presets
    // the lengths this plan makes: a fix is never a length the server would refuse
    // R249: ONE price: the server's quote when the server has one (the plan's balance as the server sees it), else the phone's own number
    val price = composer.price
    val serverPrice = price.fromServer && price.result != null && !deckState.attached
    val statusBalance = if (serverPrice) (if (price.result!!.unlimited) null else price.result.balance ?: balance) else balance
    val status = ComposerLogic.status(composer.text, effective, statusBalance, 0, listening, sending = false, lengths = lengths.filter { caps.lengthAllowed(it) }, createScreen = true, checking = composer.checking, restoring = composer.restoring, deck = deckState.takeIf { it.attached }, media = composer.attachedTotal > 0 || composer.activeDoc != null || composer.link is com.videomk.app.core.LinkState.Ready, price = price.credits?.takeIf { !deckState.attached }, serverPrice = serverPrice)
    // "not enough credits" comes with its fix ON the button: one tap makes the longest video the balance pays for
    val offer = status.fix?.minutes?.takeIf { status.kind == StatusKind.NotAffordable }
    // a Free account with nothing to spend and no free video available: the plans and the showcase instead of a form that cannot work
    val gate = if (com.videomk.app.DebugHooks.balanceOverride(context) != null) null else com.videomk.app.core.CreateGate.locked(state.wallet, caps.plans)
    val announcement = statusAnnouncement(status)
    // the keyboard is open on arrival: the prompt is the first thing, on every platform
    LaunchedEffect(gate == null) { if (gate == null) { runCatching { focus.requestFocus() }; keyboard?.show() } }
    val photoTotal = composer.totalPhotos
    // R245: every attached photo and video as ONE list; the strip, the counter row and the grid sheet read it
    val items = composer.items
    val mediaAttached = (items.isNotEmpty() || composer.loading > 0) && !deckState.attached
    var gridOpen by remember { mutableStateOf(false) }
    var gridFocus by remember { mutableStateOf<String?>(null) }
    var itemSheet by remember { mutableStateOf<String?>(null) }
    val removedText = { n: Int -> context.getString(R.string.cx_grid_removed, n) }
    // TalkBack: what was added is said once it has settled ("Added 12 photos and 3 videos"), not for every photo that gets prepared
    var announcedCounts by remember { mutableStateOf(com.videomk.app.core.CreateAttach.counts(items)) }
    val nowCounts = com.videomk.app.core.CreateAttach.counts(items)
    LaunchedEffect(nowCounts) {
        delay(900)
        val dp = nowCounts.photos - announcedCounts.photos; val dv = nowCounts.videos - announcedCounts.videos
        if (dp >= 0 && dv >= 0 && dp + dv > 0) com.videomk.app.core.CreateAttach.counterText(com.videomk.app.core.CreateAttach.Counts(dp, dv))?.let { view.announceForAccessibility(context.getString(R.string.cx_attached_a11y, it)) }
        announcedCounts = nowCounts
    }
    // R257: "Edit and send again" is bringing the request back: TalkBack hears the wait (the status line) and, once, that everything is back
    var wasRestoring by remember { mutableStateOf(false) }
    LaunchedEffect(composer.restoring) { if (wasRestoring && !composer.restoring) view.announceForAccessibility(context.getString(R.string.restore_a11y_done)); wasRestoring = composer.restoring }
    // the quiet line about the last pick ("Added 120. 500 is the most in one video.") stays six seconds
    LaunchedEffect(composer.notice) { if (composer.notice != null) { delay(6000); composer.clearNotice() } }
    val serverFit = caps.quote && price.fromServer && !deckState.attached   // R249: with the server's `capacity` the one calm fit line replaces the phone's own hint
    val photoHint = PhotoCapacity.hint(photoTotal, composer.effectiveMinutes, lengths).takeIf { status.sendReady && !serverFit }
    val hintFix = PhotoCapacity.suggestion(photoTotal, composer.effectiveMinutes, lengths)

    // between the tap and the answer the form is locked (CreateSubmit): the close icon cancels the request check; during the send itself it waits for the answer
    val phase = CreateSubmit.phase(composer.checking, composer.submitting)
    val locked = CreateSubmit.locked(phase) || composer.draftOffer   // R373: while the banner waits for an answer nothing can be typed or attached (never mixed with a draft)
    val phaseText = when (phase) { CreateSubmit.Phase.Checking -> stringResource(R.string.create_phase_checking); CreateSubmit.Phase.Starting -> stringResource(R.string.create_phase_starting); else -> null }
    val focusManager = androidx.compose.ui.platform.LocalFocusManager.current
    LaunchedEffect(phase) {
        if (phaseText != null) { focusManager.clearFocus(); keyboard?.hide(); view.announceForAccessibility(phaseText) }
    }
    // a refusal or a failure: the warning haptic, once
    LaunchedEffect(composer.stop != null, composer.inlineError != null) { if (composer.stop != null || composer.inlineError != null) haptics.play(DesignTokens.Haptic.Warning) }
    fun haptic(ok: Boolean) {
        if (Build.VERSION.SDK_INT >= 30) view.performHapticFeedback(if (ok) HapticFeedbackConstants.CONFIRM else HapticFeedbackConstants.REJECT) else view.performHapticFeedback(HapticFeedbackConstants.LONG_PRESS)
    }

    val micPermission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        composer.dictation.start(composer.text, if (granted) DictationPlan.Permission.Granted else DictationPlan.Permission.Denied)
    }
    fun startMic() {
        try {
            if (ContextCompat.checkSelfPermission(context, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) composer.dictation.start(composer.text, DictationPlan.Permission.Granted)
            else micPermission.launch(Manifest.permission.RECORD_AUDIO)
        } catch (e: Exception) { composer.dictation.start(composer.text, DictationPlan.Permission.Denied) }
    }
    fun onMic() {
        try {
            if (composer.dictation.isListening) { composer.dictation.stop(); return }
            // R269: Better dictation sends the recording to a speech provider: ask first (once). Not now: the phone's own dictation is used (the engine checks the consent itself).
            val consent = container?.aiConsent
            if (consent != null && !consent.isGranted && composer.better.wouldUseBetter()) { scope.launch { consent.request(); startMic() }; return }
            startMic()
        } catch (e: Exception) { composer.dictation.start(composer.text, DictationPlan.Permission.Denied) }
    }

    /** Hands the request to the app (R192, fire and forget): the card is on Videos at once and the send goes on there, whatever happens to this screen. */
    suspend fun send(brief: kotlinx.serialization.json.JsonObject?): com.videomk.app.core.SubmitOutcome {
        // R197 / R194: the request carries only what applies to the chosen look and what is attached (a hidden choice is kept on the screen, never sent)
        val o = OptionsRules.forRequest(composer.effectiveOptions, composer.caps, composer.attached, composer.ownMediaOnly, composer.videoCount > 0, composer.soundOfVideos)
        val out = composer.peekForSend()
        return app.submitStart(out.brief, o, emptyList(), emptyList(), out.libraryIds, brief, out.deckId, out.deckTitle, out.dictationIds, out.clipIds, out.libraryChoices, out.restore, inputs = out.photos, priceToken = out.priceToken, waits = out.waits, phoneVideos = out.phoneVideos, etaSeconds = out.etaSeconds, replaces = out.replaces)   // R192: the app sends it from here on; Create closes on accept (or when the photos are still going up)
    }
    /** Accepted: the library shows the Making card, Create closes. */
    fun accepted() {
        container?.createPrefs?.save(person, CreatePrefs.of(options))
        haptic(true)
        composer.dismissSheet()
        onSent()   // the new video is on the Videos tab as a Making card
    }

    // R249 (spec 3.11): not enough credits: Create becomes "Get credits" and opens the wallet
    val getCredits = (status.kind == StatusKind.NotAffordable || status.kind == StatusKind.NoCredits) && status.fix?.addCredits == true && offer == null
    val quoteFailedText = stringResource(R.string.cx_quote_failed)
    val templateBlockText = composer.templateBlock?.let { templateBlockLine(it) }
    fun tapCreate() {
        if (!CreateSubmit.tapAllowed(phase)) return
        if (getCredits) { haptics.play(DesignTokens.Haptic.Selection); onOpenWallet(); return }
        if (price.blocksCreate) { haptic(false); pulse++; view.announceForAccessibility(quoteFailedText); return }   // only where the server needs its quote to price a video: the honest retry line is on screen
        // R269: the first Create asks permission to send the request to AI services (once; docs/AI_CONSENT_AND_REPORT_2026-11-30.md). Not now: nothing is sent and Create stays as it is; it asks again next time.
        val consent = container?.aiConsent
        if ((status.sendReady || offer != null) && consent != null && !consent.isGranted) { scope.launch { if (consent.request()) tapCreate() }; return }
        // templates: a required recording, photos, deck or text that is not there yet, or an unreplaced [placeholder], stops Create with one inline line (never a modal, nothing is charged)
        if (composer.templateBlock != null) { haptic(false); pulse++; view.announceForAccessibility(templateBlockText ?: ""); return }
        if (status.sendReady) { haptics.play(DesignTokens.Haptic.Send); composer.create(container?.intake, ::send, ::accepted) }
        else if (offer != null) { haptics.play(DesignTokens.Haptic.Send); composer.setLength(offer); composer.create(container?.intake, ::send, ::accepted) }
        else {
            haptic(false); pulse++
            view.announceForAccessibility(announcement)
            if (status.kind == StatusKind.TooShort) scope.launch { scroll.animateScrollTo(0); runCatching { focus.requestFocus() }; keyboard?.show() }
        }
    }

    fun applyFix() {
        val fix = status.fix ?: return
        if (fix.addCredits) onOpenWallet() else composer.setLength(fix.minutes!!)
    }

    // back is never destructive and never asks: the draft (words, photos, a presentation) stays for the next visit; the person empties it by deleting the words
    fun close() {
        if (CreateSubmit.closeIsBlocked(phase)) { view.announceForAccessibility(phaseText.orEmpty()); return }
        if (CreateSubmit.closeCancelsCheck(phase)) { composer.dismissSheet(); return }
        composer.dictation.stop(); composer.dismissSheet()
        composer.markLeft()   // R373: the X and back keep what is there as a draft that stays good for 30 minutes (no question; simplest)
        onClose()
    }
    BackHandler { close() }   // R340: back while the confirmation counts = Cancel, while the short card shows = Edit request (both are the check's cancel)
    // R340: the app left while the confirmation counts: the video starts right away (never lost, nothing waits for a screen nobody sees); TalkBack or Switch Access make the countdown 10 s
    run {
        val owner = androidx.lifecycle.compose.LocalLifecycleOwner.current
        androidx.compose.runtime.DisposableEffect(owner) {
            val obs = androidx.lifecycle.LifecycleEventObserver { _, e -> if (e == androidx.lifecycle.Lifecycle.Event.ON_STOP) { composer.confirmLeftApp(); composer.markLeft() } else if (e == androidx.lifecycle.Lifecycle.Event.ON_START) composer.markReturned() }
            owner.lifecycle.addObserver(obs); onDispose { owner.lifecycle.removeObserver(obs) }
        }
        val am = androidx.compose.ui.platform.LocalContext.current.getSystemService(android.content.Context.ACCESSIBILITY_SERVICE) as? android.view.accessibility.AccessibilityManager
        composer.assistive = am?.isTouchExplorationEnabled == true
    }

    var forOpen by remember { mutableStateOf(false) }
    var lengthOpen by remember { mutableStateOf(false) }
    var lookOpen by remember { mutableStateOf(false) }
    var optionsOpen by rememberSaveable { mutableStateOf(false) }
    var lookSheet by rememberSaveable { mutableStateOf(false) }
    var castSheet by rememberSaveable { mutableStateOf(false) }
    // a presentation was attached, or photos while the server still makes a video of them in the real look only: a look that cannot be made goes back to Auto, and one line says so (never once the server says `looks_with_media`)
    val attached = composer.attached
    LaunchedEffect(attached, caps.lookPicker, caps.looksWithMedia) { composer.syncLook()?.let { view.announceForAccessibility(it) } }

    // example chips type themselves into the prompt (reduced motion: the text simply appears)
    var typing by remember { mutableStateOf<String?>(null) }
    LaunchedEffect(typing) {
        val t = typing ?: return@LaunchedEffect
        if (still) composer.text = t else for (i in 1..t.length) { composer.text = t.take(i); delay(DesignTokens.Motion.typeChar.toLong()) }
        typing = null
    }
    val uploading = state.pending.firstNotNullOfOrNull { (it.state as? com.videomk.app.core.PendingVideo.State.Uploading)?.let { u -> u.done to u.total } }
    val capsule = CreateCapsule.view(phase, uploading)
    val aura by androidx.compose.animation.core.animateFloatAsState(if (locked) 1f else 0f, tween(if (still) DesignTokens.Motion.reducedFade else 320), label = "aura")
    val dim by androidx.compose.animation.core.animateFloatAsState(if (locked) 0.5f else 1f, tween(DesignTokens.Motion.select), label = "dim")
    // R196: a first video (the server says so and nothing is making or finished): the starter ideas and the 30 s, vertical, sketch defaults
    val anyVideo = state.pending.isNotEmpty() || state.videos.any { it.status.isRunning || it.status == com.videomk.app.core.VideoStatus.Complete }
    LaunchedEffect(anyVideo) { composer.noteVideos(anyVideo) }
    val hasFinished = CreateDock.hasFinishedVideo(state.loadState is LoadState.Loaded, state.videos.any { it.status is com.videomk.app.core.VideoStatus.Complete })
    val showExamples = CreateDock.showExamples(composer.text.isEmpty(), typing != null, deckState.attached || photoTotal > 0, listening, locked, hasFinished)
    val showStarters = com.videomk.app.core.FirstRun.showStarters(composer.firstRun, composer.text.isEmpty(), typing != null, deckState.attached || photoTotal > 0, listening, locked)
    val creating = capsule is CreateCapsule.View.Live

    androidx.compose.foundation.layout.BoxWithConstraints(Modifier.fillMaxSize().background(Vmk.colors.background).vmkAura(aura).statusBarsPadding().windowInsetsPadding(WindowInsets.ime.union(WindowInsets.navigationBars)).testTag("createScreen")) {
        // on a short window (keyboard up at a large text size) the pills scroll with the prompt; the tool row and Create stay put, so Create and the caret always fit
        val compact = maxHeight < 270.dp || (isLargeText() && maxHeight < 620.dp)
        val chipCount = CreateDock.chipCount(maxHeight.value)
        val mediaChipCount = CreateDock.mediaChipCount(maxHeight.value)      // R357: counted on the window minus the thumbnails row
        val starterCap = com.videomk.app.core.FirstRun.starterCount(maxHeight.value, caps.firstVideo?.starters?.size ?: 0)
        // ONE dock. Row 1: the pills (what it is for, how long, which look; Characters only for a look with a cast), each with a leading glyph.
        val pills: @Composable () -> Unit = {
            Column(Modifier.fillMaxWidth().then(if (locked) Modifier.alpha(dim).lockTouches() else Modifier)) {
                val chips = remember(caps) { CreatePlatforms.chips(caps).filter { it.enabled } }
                val forDesc = stringResource(R.string.create_what_for)
                val lengthDesc = stringResource(R.string.create_length)
                val lookDesc = stringResource(R.string.create_look)
                // R209: options not loaded (yet) or not refreshed: one plain line, "Loading options…" or what went wrong with Try again; while nothing is known no pill is drawn (an unknown is never "coming soon")
                composer.capsNotice?.let { n -> CapsLine(n, onTryAgain = composer::retryCapabilities) }
                // the look was changed for the person (photos sent it back to Auto, a look moved the length): said right above the pill it is about
                composer.lookNotice?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, modifier = Modifier.fillMaxWidth().padding(bottom = Vmk.space.xs).semantics { liveRegion = androidx.compose.ui.semantics.LiveRegionMode.Polite }.testTag("lookNotice")) }
                val picker = caps.lookPicker
                if (caps.fromServer) PillRows(Modifier.fillMaxWidth().testTag("pills"), gap = 6.dp) {
                    Pill(platformPillValue(options, caps), forDesc, Modifier.testTag("pillFor"), leading = { FormatGlyph(options.aspect) }, expanded = forOpen, onExpandedChange = { haptics.play(DesignTokens.Haptic.Selection); forOpen = it }, locked = locked) {
                        for (c in chips) androidx.compose.material3.DropdownMenuItem(
                            text = { Text(c.label, fontWeight = if (c.id == options.platform && !CreatePlatforms.isCustom(options, caps)) FontWeight.Bold else FontWeight.Normal) },
                            trailingIcon = { if (c.id == options.platform && !CreatePlatforms.isCustom(options, caps)) Icon(Sym.Check, null, tint = Vmk.colors.primary) },
                            onClick = { forOpen = false; haptics.play(DesignTokens.Haptic.Selection); composer.selectPlatform(c) }, modifier = Modifier.testTag("platform-${c.id}"),
                        )
                    }
                    val maxMinutes = CreatePlatforms.chip(caps, options.platform)?.takeIf { it.enabled }?.maxMinutes
                    Pill(if (options.useSuggestedLength && deckState is DeckState.Ready) stringResource(R.string.deck_suggested) else if (autoOn) com.videomk.app.core.AutoLength.pill(autoResult) else Lengths.short(options.minutes), if (autoOn) com.videomk.app.core.AutoLength.description(autoResult) else lengthDesc, Modifier.testTag("pillLength"), leading = { PillGlyph(Sym.Schedule) }, expanded = lengthOpen, onExpandedChange = { haptics.play(DesignTokens.Haptic.Selection); lengthOpen = it }, locked = locked) {
                        (deckState as? DeckState.Ready)?.let { ready ->
                            LengthMenuRow(stringResource(R.string.deck_suggested) + " · " + Lengths.short(ready.info.suggestedMinutes), ready.info.suggestedCredits, options.useSuggestedLength, balance != null && ready.info.suggestedCredits > balance, true, "length-suggested") { lengthOpen = false; composer.useSuggestedLength() }
                        }
                        if (com.videomk.app.core.AutoLength.offered(caps) && deckState !is DeckState.Ready) {
                            val detail = com.videomk.app.core.AutoLength.menuDetail(autoResult).takeIf { autoOn }
                            LengthMenuRow(stringResource(R.string.len_auto) + (detail?.let { " · $it" } ?: ""), null, autoOn, false, true, "length-auto") { lengthOpen = false; haptics.play(DesignTokens.Haptic.Selection); composer.setAutoLength() }
                        }
                        var anyOver = false
                        val longerPlan = caps.planName(caps.longerPlan)
                        for (mi in caps.presets) {
                            val over = maxMinutes != null && mi > maxMinutes + 1e-9
                            if (over) anyOver = true
                            // a length the plan does not make is shown with the plan that does and cannot be picked (the server refuses it, it does not shorten it)
                            val onPlan = caps.lengthAllowed(mi)
                            LengthMenuRow(Lengths.short(mi), null, !options.useSuggestedLength && !autoOn && Math.abs(options.minutes - mi) < 1e-9, false,   // R340: no credits on the length rows; the number comes from the review
                                 !over, "length-${if (mi == Math.floor(mi)) mi.toInt().toString() else mi.toString()}", plan = longerPlan.takeIf { !onPlan }) { lengthOpen = false; haptics.play(DesignTokens.Haptic.Selection); if (!onPlan) Nudge.length(caps) else composer.setLength(mi) }
                        }
                        if (anyOver && maxMinutes != null) Text(stringResource(R.string.create_over_max, CreatePlatforms.chip(caps, options.platform)!!.label, Lengths.clock(maxMinutes)), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, modifier = Modifier.padding(horizontal = Vmk.space.l, vertical = Vmk.space.s).widthIn(max = 240.dp))
                    }
                    // with the server's look picker the pill says the look only and opens the sheet of four tiles (the characters have their own pill); without it (an older server): the menu it always was
                    if (picker != null) PillButton(com.videomk.app.core.LookRules.pillLabel(options.lookChoice, picker), lookDesc, Modifier.testTag("pillLook"), locked = locked, onClick = { haptics.play(DesignTokens.Haptic.Selection); focusManager.clearFocus(); composer.dismissLookNotice(); lookSheet = true }, leading = { PillGlyph(Sym.Sparkle) })
                    else Pill(options.look?.let { stringResource(R.string.create_summary_look, it.displayName()) } ?: stringResource(R.string.create_summary_look_auto), lookDesc, Modifier.testTag("pillLook"), leading = { PillGlyph(Sym.Sparkle) }, expanded = lookOpen, onExpandedChange = { haptics.play(DesignTokens.Haptic.Selection); lookOpen = it }, locked = locked) {
                        for (l in listOf<VideoLook?>(null) + VideoLook.entries) androidx.compose.material3.DropdownMenuItem(
                            text = { Text(l?.displayName() ?: stringResource(R.string.create_look_auto), fontWeight = if (options.look == l) FontWeight.Bold else FontWeight.Normal) },
                            trailingIcon = { if (options.look == l) Icon(Sym.Check, null, tint = Vmk.colors.primary) },
                            onClick = { lookOpen = false; haptics.play(DesignTokens.Haptic.Selection); composer.updateOptions(options.copy(look = l)) }, modifier = Modifier.testTag("look-${l?.wire ?: "auto"}"),
                        )
                    }
                    // only for a look with characters: who explains it. The chosen faces (or the people glyph of "we choose") lead the word; it opens the Characters sheet.
                    // The second form is the glyph or faces alone, for where the word does not fit in two rows of pills (large text, small phones); TalkBack hears "Characters" either way.
                    if (picker != null && composer.lookHasCast) {
                        val castDesc = stringResource(R.string.looks_cast)
                        val faces = options.lookChoice.cast.mapNotNull { picker.cast?.member(it) }
                        val spoken = com.videomk.app.core.LookRules.castSpoken(options.lookChoice, picker)
                        val open = { haptics.play(DesignTokens.Haptic.Selection); focusManager.clearFocus(); composer.dismissLookNotice(); castSheet = true }
                        for (compactForm in listOf(false, true)) PillButton(if (compactForm) "" else castDesc, castDesc, Modifier.testTag("pillCast"), spoken = spoken, locked = locked, onClick = open, leading = { if (faces.isEmpty()) PillGlyph(Sym.Person) else PillFaces(faces) })
                    }
                }
                // R275: one calm line while an experimental look (cartoon today; the server's list) is chosen. No dialog, no question: it is only said.
                if (caps.fromServer && picker != null) ExperimentalLine(options.lookChoice.look, picker, caps.experimentalLooks, Modifier.padding(top = Vmk.space.s, bottom = Vmk.space.s).testTag("experimentalLine"))
                // R277: once the one-time refund is used, the first few times an experimental look is chosen: what happens from here (said, never asked; counted on this phone)
                if (caps.fromServer) {
                    val xrefPrefs = remember { context.getSharedPreferences("videomk_create", android.content.Context.MODE_PRIVATE) }
                    val xrefSeen = remember { xrefPrefs.getInt("xref_line_seen", 0) }
                    RefundUsedLine(options.lookChoice.look, caps.experimentalLooks, state.refundUsed, xrefSeen, onShown = { xrefPrefs.edit().putInt("xref_line_seen", xrefPrefs.getInt("xref_line_seen", 0) + 1).apply() }, modifier = Modifier.padding(top = Vmk.space.xs).testTag("refundUsedLine"))
                }
            }
        }
        // The attached area (spec 3.1, 3.5): the strip of every attached item, then ONE counter row (counter, one quiet status, one trailing action), then the estimate line when the server gave one.
        // It docks above the controls, so it keeps its place when the prompt grows or the text is large.
        val attachedArea: @Composable () -> Unit = {
            // R249: from the server's quote: the time line (from 3 minutes, `eta.high`), and ONE calm line at most: the price that changed, a price that cannot be had where the server needs it, a plan limit, or what does not fit
            val etaLine = if (deckState.attached || (v2On && imeOpen)) null else com.videomk.app.core.CreateAttach.estimateLine(com.videomk.app.core.QuoteRules.etaSeconds(price))
            val limit = composer.limit
            val fit = composer.fit
            val limitText = com.videomk.app.core.QuoteRules.limitText(limit).takeIf { limit is com.videomk.app.core.QuoteRules.Limit.PlanItems || limit is com.videomk.app.core.QuoteRules.Limit.Message }
            val extra = when {
                price.needsRetry -> 2
                limitText != null -> 3
                fit is com.videomk.app.core.QuoteRules.Fit.TooMuch -> 4
                else -> 0
            }
            if (mediaAttached || composer.notice != null || etaLine != null || extra != 0) {
                val capNow = com.videomk.app.core.PhotoGrid.cap(caps)
                val used = caps.videoUpload?.usedSeconds ?: com.videomk.app.core.VideoRules.USED_SECONDS
                val status = com.videomk.app.core.CreateAttach.status(items, (composer.copied + composer.prepared) / 2, if (composer.loading > 0) composer.preparing else 0)
                val trailing = com.videomk.app.core.CreateAttach.trailing(items) { it.origin == com.videomk.app.core.ItemOrigin.LibraryVideo && com.videomk.app.core.LibraryCut.canChoose(it.seconds, used) }
                Column(Modifier.fillMaxWidth().then(if (locked) Modifier.alpha(dim).lockTouches() else Modifier).testTag("attachedArea"), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                    if (mediaAttached && items.isNotEmpty()) AttachedStrip(
                        composer, items, locked, tile = if (v2On) com.videomk.app.core.V2Layout.tray(imeOpen).thumbDp.dp else 64.dp, onAdd = { photoMenu = true },
                        onTile = { it -> if ((it.state as? com.videomk.app.core.ItemState.Failed)?.canRetry == true) composer.retryItem(it) else if (it.isVideo) itemSheet = it.id else { gridFocus = it.id; gridOpen = true } },
                    )
                    if (mediaAttached) AttachCounterRow(
                        com.videomk.app.core.CreateAttach.counts(items), capNow, status, trailing, onOpenGrid = { gridFocus = null; gridOpen = true },
                        onRetry = { for (it in items) if ((it.state as? com.videomk.app.core.ItemState.Failed)?.canRetry == true) composer.retryItem(it) },
                        onTrim = { items.firstOrNull { it.isVideo }?.let { itemSheet = it.id } },
                        onMobileData = { app.useMobileData() },
                    )
                    // the quiet line about the last pick (six seconds) comes first; otherwise the one calm line
                    val polite = Modifier.semantics { liveRegion = androidx.compose.ui.semantics.LiveRegionMode.Polite }
                    if (composer.notice != null) Text(composer.notice!!, style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, modifier = polite.testTag("photosNotice"))
                    else when (extra) {
                        2 -> CalmLine(Modifier.testTag("quoteFailedLine"), action = { TextAction(stringResource(R.string.cx_up_retry), { composer.retryQuote() }, Modifier.heightIn(min = Vmk.minTouch).testTag("quoteRetry")) }) {
                            Text(stringResource(R.string.cx_quote_failed), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.text, modifier = polite)
                        }
                        3 -> CalmLine(Modifier.testTag("limitLine"), action = com.videomk.app.core.QuoteRules.upgradeReason(limit, caps.plans.plan)?.let { reason -> { TextAction(com.videomk.app.core.UpgradeNudge.primaryLabel(com.videomk.app.core.UpgradeNudge.mode(state.purchases)), { com.videomk.app.core.UpgradeNudges.show(reason) }, Modifier.heightIn(min = Vmk.minTouch).testTag("limitSeePlans")) } }) {
                            Text(limitText!!, style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.text, modifier = polite)
                        }
                        4 -> (fit as com.videomk.app.core.QuoteRules.Fit.TooMuch).let { f ->
                            // the one calm line of spec 3.10 [mockup 10]: a surface card in the text colour (never red or yellow), the one tap on its end
                            CalmLine(Modifier.testTag("fitLine"), action = f.useMinutes?.let { u -> { TonalButton(com.videomk.app.core.QuoteRules.fitUseLabel(u), { composer.setLength(u) }, Modifier.testTag("fitUse")) } }) {
                                Text(com.videomk.app.core.QuoteRules.fitText(f), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.text, modifier = polite)
                            }
                        }
                    }
                    etaLine?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, modifier = Modifier.padding(top = 2.dp).semantics { liveRegion = androidx.compose.ui.semantics.LiveRegionMode.Polite }.testTag("estimateLine")) }
                }
            }
        }
        // Row 2: photos, mic and Options on the left, Create at the trailing end (it drops to its own row at large text or where it does not fit)
        val toolRow: @Composable () -> Unit = {
            val createCredits = if (offer != null) Lengths.credits(offer) * maxOf(1, options.creditsMultiplier) else (if (deckState.attached) options.credits else price.credits ?: effective.credits)
            val priceKnown = (!deckState.attached || deckState is DeckState.Ready) && !getCredits && !(price.credits == null && !deckState.attached)     // not while a presentation is still being read, and not while a required price has not arrived
            val pricePending = false   // R340: the button never shows a number, so there is nothing to wait for
            val createState = if (getCredits) CreateDock.CreateState.Active else CreateDock.createState(status.sendReady, offer != null, creating = false)
            // "Create" alone, or with the length the balance pays for: "Create · 1 min" (one tap makes that video); "Get credits" when the balance cannot pay
            val createLabel = if (getCredits) stringResource(R.string.cx_create_get_credits) else if (offer != null) stringResource(R.string.create_with_length, Lengths.short(offer)) else stringResource(R.string.create_create_video)
            val spokenLabel = if (offer != null || getCredits) createLabel else stringResource(R.string.create_video_desc)
            val stateText = if (getCredits) status.text else if (createState == CreateDock.CreateState.Active) stringResource(R.string.create_confirm_ready)
                else stringResource(if (status.fix != null) R.string.create_state_not_ready_fix else R.string.create_state_not_ready, status.text)
            DockToolRow(
                Modifier.fillMaxWidth(),
                tools = {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        // the attach icon opens a menu (spec 3.3, R511 names): Photos and videos, Documents (where offered), My VideoMK media. It is a popup in its own layer, 8 dp above the button (a bottom sheet at large text)
                        if (!deckState.attached) Box {
                            GlassIconButton(Sym.AddPhotoAlternate, stringResource(if (caps.deck != null || docsOffered) R.string.create_add_any else R.string.create_add_photos), { haptics.play(DesignTokens.Haptic.Selection); photoMenu = true }, Modifier.testTag("photoButton"), enabled = !listening)
                            AttachMenuPopup(
                                photoMenu, { photoMenu = false }, asSheet = isLargeText(), offline = !(container?.isOnline() ?: true), total = composer.attachedTotal, cap = com.videomk.app.core.VideoCap.MAX,
                                phoneReason = phoneReason(com.videomk.app.core.VideoRules.entry(caps.videoUpload, composer.clipper.leftToday, composer.attachedTotal, known = caps.fromServer), caps.videoUpload),
                                onPhone = { photoMenu = false; pickFromPhone() }, onLibrary = { photoMenu = false; composer.openAddPhotos(1) },
                                filesOffered = caps.deck != null || docsOffered, onFiles = { photoMenu = false; launchFilesPicker() }, docsHint = AttachMenu.docsHint(caps.deck != null, docsOffered),
                            )
                        }
                        GlassIconButton(if (listening) Sym.Stop else Sym.Mic, stringResource(if (listening) R.string.create_stop_dictation else R.string.create_dictate_desc), ::onMic, Modifier.testTag("micButton"), danger = listening)
                        if (!v2On) OptionsButton(labelled = !listening, enabled = !listening, onClick = { focusManager.clearFocus(); optionsOpen = true }, modifier = Modifier.testTag("optionsMenu"))
                    }
                },
                middle = { if (improving) Text(stringResource(R.string.better_working), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, maxLines = 1, softWrap = false, modifier = Modifier.testTag("improvingHint")) else if (listening) Text(stringResource(R.string.composer_listening), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.danger, maxLines = 1, softWrap = false, modifier = Modifier.testTag("listeningHint")) },
                create = { CreatePill(createState, createLabel, spokenLabel, null, stateText, if (createState == CreateDock.CreateState.Active) createLabel else stringResource(R.string.create_explain_not_ready), pending = pricePending, onClick = ::tapCreate) },
            )
        }
        Column(Modifier.fillMaxSize()) {
            // the screen is the title: only the way out
            Row(Modifier.fillMaxWidth().heightIn(min = 60.dp).padding(horizontal = Vmk.space.screen - 2.dp), verticalAlignment = Alignment.CenterVertically) {
                GlassIconButton(Sym.Close, stringResource(if (CreateSubmit.closeCancelsCheck(phase)) R.string.common_cancel else R.string.common_close), ::close, Modifier.testTag("createCancel"), enabled = !CreateSubmit.closeIsBlocked(phase))
            }
            if (composer.draftOffer) DraftBanner(onContinue = composer::continueDraft, onStartNew = composer::startNewDraft)
            if (gate != null) { LockedCreate(gate, caps, container, com.videomk.app.core.OutOfCredits.action(purchasePending, com.videomk.app.core.UpgradeNudge.mode(state.purchases)), onOpenPlans, Modifier.weight(1f)); return@Column }

            Column(Modifier.weight(1f).onGloballyPositioned { viewportBottom = it.boundsInRoot().bottom }.verticalScroll(scroll).padding(horizontal = Vmk.space.screen), verticalArrangement = Arrangement.spacedBy(Vmk.space.l)) {
                Column(Modifier.fillMaxWidth().then(if (locked) Modifier.alpha(dim).lockTouches() else Modifier), verticalArrangement = Arrangement.spacedBy(Vmk.space.l)) {
                    PromptField(composer, listening || typing != null, focus, deck = deckState.attached, scroll = scroll, viewportBottom = { viewportBottom })
                    // R196: a person's first video: five starter ideas (a tap fills the field, one more tap creates) in place of the example chips
                    val starterShown = if (showStarters) starterCap else 0
                    if (starterShown > 0) Column(Modifier.fillMaxWidth().testTag("firstRun"), verticalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
                        Text(stringResource(R.string.first_welcome), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary, modifier = Modifier.testTag("firstWelcome"))
                        if (!v2On) FlowRow(Modifier.fillMaxWidth().testTag("starters"), horizontalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
                            val use = stringResource(R.string.create_example_use)
                            for (st in (caps.firstVideo?.starters.orEmpty()).take(starterShown)) {
                                val desc = st.tag?.let { stringResource(R.string.first_starter_desc, st.title, it) } ?: st.title
                                SparkleChip(st.title, { haptics.play(DesignTokens.Haptic.Selection); focusManager.clearFocus(); typing = st.prompt }, Modifier.semantics(mergeDescendants = true) { contentDescription = desc }.testTag("starter-${st.id}"), onClickLabel = use)
                            }
                        }
                    }
                    if (!v2On && showExamples && !composer.firstRun && chipCount > 0) FlowRow(Modifier.fillMaxWidth().testTag("createExamples"), horizontalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
                        val use = stringResource(R.string.create_example_use)
                        for ((i, res) in listOf(R.string.create_example_bees, R.string.create_example_focus, R.string.create_example_forests).take(chipCount).withIndex()) {
                            val t = stringResource(res)
                            SparkleChip(t, { haptics.play(DesignTokens.Haptic.Selection); focusManager.clearFocus(); typing = t }, Modifier.testTag("example-$i"), onClickLabel = use)
                        }
                    }
                    // media attached and the field empty: up to three example prompts that type themselves into the field (never send); every style is still selectable
                    if (!v2On && mediaAttached && com.videomk.app.core.CreateAttach.showMediaExamples(true, composer.text.isEmpty(), typing != null, listening, locked) && !composer.firstRun && mediaChipCount > 0) FlowRow(Modifier.fillMaxWidth().testTag("mediaExamples"), horizontalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
                        val use = stringResource(R.string.create_example_use)
                        for ((i, res) in com.videomk.app.core.CreateAttach.EXAMPLES.take(mediaChipCount).withIndex()) {
                            val t = stringResource(res)
                            SparkleChip(t, { haptics.play(DesignTokens.Haptic.Selection); focusManager.clearFocus(); typing = t }, Modifier.testTag("mediaExample-$i"), onClickLabel = use)
                        }
                    }
                    dictationHint(dictationState)
                    betterNote?.let { n -> betterNoteHint(n) }
                    if (deckState.attached) DeckCard(
                        deckState, caps.deck, onRemove = { composer.removeDeck() }, onPickAgain = { composer.removeDeck(); launchDeckPicker() }, onRetry = { composer.deck.retry() }, onKeepWaiting = { composer.deck.keepWaiting() },
                    )
                    // R408: the attached text: ONE quiet chip (what it is, Script / Notes, preview, edit, remove); a PDF that reads as slides while photos are attached asks its one question below
                    composer.docHint?.takeIf { composer.docState.attached }?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, modifier = Modifier.fillMaxWidth().testTag("docHintLine")) }
                    if (docsOffered && composer.docState.attached && !(composer.mixedDoc && composer.docReady != null) && !(composer.docReady?.info?.kind == "deck" && !composer.docScript)) DocChip(
                        composer.docState, composer.pastedText, composer.docPreview, composer.docMode, price.result?.documents?.firstOrNull()?.mode, onMode = { composer.docMode = it },
                        canSlides = (composer.docReady?.info?.slides ?: 0) > 0 && composer.docReady?.info?.doc?.canDeck == true && composer.attachedTotal == 0 && !deckState.attached,
                        onSlides = { composer.docToSlides() }, onRemove = { composer.removeDoc() }, onRetry = { composer.docs.retry() }, onChooseOther = { launchFilesPicker() }, onKeepWaiting = { composer.docs.keepWaiting() },
                        onSaveText = { composer.attachPasted(it) },
                    )
                    // R475: the read web page ("Use this page"), the one reference document of the video
                    if (composer.link.active) LinkCard(composer.link, composer.linkReplaced, onRemove = { composer.removeLink() }, onRetry = { composer.retryLink() })
                    composer.fromVideoNote?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, modifier = Modifier.fillMaxWidth().semantics { liveRegion = androidx.compose.ui.semantics.LiveRegionMode.Polite }.testTag("fromVideoNote")) }   // W2.3
                    tip?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, modifier = Modifier.semantics { contentDescription = it }) }
                    // only when there is something to say: slides are wide, a platform's limit, what the photos can fill
                    if (composer.deckVerticalWarning) Column(Modifier.fillMaxWidth().testTag("deckVerticalWarning")) {
                        Row(verticalAlignment = Alignment.Top, horizontalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
                            Icon(Sym.Warning, null, tint = Vmk.colors.warning, modifier = Modifier.size(18.dp).padding(top = 2.dp))
                            Text(stringResource(R.string.deck_vertical_warning), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.text)
                        }
                        FixChip(stringResource(R.string.deck_use_landscape), stringResource(R.string.deck_use_landscape_desc), Modifier.testTag("deckUseLandscape")) { composer.useLandscape() }
                    }
                    if (autoOn && !deckState.attached) Text(com.videomk.app.core.AutoLength.note(autoResult, caps.planMaxSeconds?.let { it / 60.0 }), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, modifier = Modifier.fillMaxWidth().testTag("autoNote"))   // R283
                    CreatePlatforms.overMax(options, caps)?.let { om ->
                        FlowRow(Modifier.fillMaxWidth().testTag("overMaxHint"), itemVerticalAlignment = Alignment.CenterVertically) {
                            Text(om.text + (om.useMinutes?.let { " · " } ?: ""), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary)
                            om.useMinutes?.let { u -> FixChip(stringResource(R.string.create_over_max_use, Lengths.short(u)), stringResource(R.string.create_over_max_use_desc, Lengths.long(u)), Modifier.testTag("overMaxChip")) { composer.setLength(u) } }
                        }
                    }
                    // the length was shortened after the look was chosen: the video would still be made (one character presents), so this only offers the way back
                    composer.lookLengthNudge()?.takeIf { composer.lookNotice == null }?.let { nudge ->
                        FlowRow(Modifier.fillMaxWidth().testTag("lookLengthHint"), itemVerticalAlignment = Alignment.CenterVertically) {
                            Text(com.videomk.app.core.LookRules.needsLine(nudge, options.lookChoice, caps.lookPicker) + " ", style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary)
                            FixChip(stringResource(R.string.create_over_max_use, Lengths.short(nudge.minutes)), stringResource(R.string.create_over_max_use_desc, Lengths.long(nudge.minutes)), Modifier.testTag("lookLengthFix")) { composer.setLength(nudge.minutes) }
                        }
                    }
                    if (photoHint != null) PhotoHintBlock(photoHint, hintFix, composer, options)
                }
                if (compact && !creating && !v2On) { attachedArea(); pills() }
                Spacer(Modifier.size(Vmk.space.s))
            }

            // what never goes away: the dock (pills, then photos / mic / Options with Create), one sentence above it when something needs saying, one caption under it
            Column(Modifier.fillMaxWidth().padding(horizontal = Vmk.space.l).padding(top = Vmk.space.s, bottom = Vmk.space.m).testTag("createDock"), verticalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
                composer.inlineError?.let { m ->
                    Row(Modifier.fillMaxWidth().testTag("createError").semantics { liveRegion = androidx.compose.ui.semantics.LiveRegionMode.Assertive }, verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
                        Icon(Sym.Warning, null, tint = Vmk.colors.danger, modifier = Modifier.size(18.dp))
                        Text(stringResource(R.string.create_error_retry, com.videomk.app.core.RejectText.plain(m).text ?: m), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.text)
                    }
                }
                androidx.compose.animation.AnimatedContent(if (composer.confirm != null || composer.short != null) 3 else if (creating) 2 else if (voiceVisible) 1 else 0, transitionSpec = { androidx.compose.animation.fadeIn(tween(if (still) DesignTokens.Motion.reducedFade else 220)) togetherWith androidx.compose.animation.fadeOut(tween(DesignTokens.Motion.reducedFade)) }, label = "capsule") { mode ->
                    val live = mode == 2
                    if (mode == 3) {   // R340: the credits confirmation (or the short card) in the capsule's slot
                        val c = composer.confirm; val sh = composer.short
                        if (c != null) CreditConfirmCard(composer, c, haptics) else if (sh != null) CreditShortCard(composer, sh, haptics, onGetCredits = { composer.editAfterShort(); onOpenWallet() })
                    } else if (live) (capsule as? CreateCapsule.View.Live ?: CreateCapsule.View.Live(CreateCapsule.Step.Starting, false)).let { LiveCapsule(it, onCancel = { haptics.play(DesignTokens.Haptic.Selection); composer.dismissSheet() }) }
                    else if (mode == 1) DictationPanel(voice, barsState, composer.better.usesClip, onStop = { composer.dictation.stop() }, onCancel = { composer.better.discard() }, onRetry = { composer.better.retry() }, onDevice = { composer.better.useDeviceDictation() })
                    else Column(verticalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
                        // calm: nothing is wrong, so the sentence stays away and (maybe) the caption speaks
                        val calm = status.kind == StatusKind.Ready || status.kind == StatusKind.PhotoHint || status.kind == StatusKind.Listening || status.kind == StatusKind.Idle ||
                            (status.kind == StatusKind.TooShort && composer.text.isEmpty() && pulse == 0 && !deckState.attached)
                        if (!calm) StatusLine(if (offer != null) status.copy(fix = null) else status, flash.value, shake.value, ::applyFix)
                        if (v2On) {
                            // R362 layout rule: tray, then suggestions, then the chip, then the tools, all in one column above the keyboard (nothing overlays anything; the prompt shrinks first)
                            attachedArea()
                            // templates: only where the server lists them (then this is empty and nothing is drawn): the strip, the dashed slot tiles, what is missing, the one suggestion, the quiet link
                            if (composer.templatesCaps != null) TemplateDock(
                                composer, offeredLink = !deckState.attached, onOpenGallery = { haptics.play(DesignTokens.Haptic.Selection); focusManager.clearFocus(); templateSheet = true },
                                onAddMedia = { photoMenu = true }, onChange = { f -> composer.templateJump = com.videomk.app.core.TemplateRules.sectionOf(f); focusManager.clearFocus(); v2Sheet = true },
                                modifier = Modifier.then(if (locked) Modifier.alpha(dim).lockTouches() else Modifier),
                            )
                            val suggestions: List<Triple<String, String, () -> Unit>> = when {
                                !com.videomk.app.core.V2Layout.showSuggestions(composer.text.isEmpty(), typing != null, listening, locked) -> emptyList()
                                showStarters -> (caps.firstVideo?.starters.orEmpty()).take(5).map { st -> Triple("starter-${st.id}", st.title, { typing = st.prompt }) }
                                mediaAttached && com.videomk.app.core.CreateAttach.showMediaExamples(true, composer.text.isEmpty(), typing != null, listening, locked) && !composer.firstRun ->
                                    com.videomk.app.core.CreateAttach.EXAMPLES.mapIndexed { i, res -> Triple("mediaExample-$i", context.getString(res), { typing = context.getString(res) }) }
                                showExamples && !composer.firstRun -> listOf(R.string.create_example_bees, R.string.create_example_focus, R.string.create_example_forests).mapIndexed { i, res -> Triple("example-$i", context.getString(res), { typing = context.getString(res) }) }
                                else -> emptyList()
                            }
                            if (suggestions.isNotEmpty()) {
                                val use = stringResource(R.string.create_example_use)
                                LazyRow(Modifier.fillMaxWidth().testTag("createSuggestions"), horizontalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
                                    items(suggestions, key = { it.first }) { (tag, text, go) -> SparkleChip(text, { haptics.play(DesignTokens.Haptic.Selection); focusManager.clearFocus(); go() }, Modifier.testTag(tag), onClickLabel = use) }
                                }
                            }
                            composer.capsNotice?.let { n -> CapsLine(n, onTryAgain = composer::retryCapabilities) }
                            composer.lookNotice?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, modifier = Modifier.fillMaxWidth().semantics { liveRegion = androidx.compose.ui.semantics.LiveRegionMode.Polite }.testTag("lookNotice")) }
                            if (caps.fromServer) {
                                val xrefPrefs = remember { context.getSharedPreferences("videomk_create", android.content.Context.MODE_PRIVATE) }
                                val xrefSeen = remember { xrefPrefs.getInt("xref_line_seen", 0) }
                                RefundUsedLine(options.lookChoice.look, caps.experimentalLooks, state.refundUsed, xrefSeen, onShown = { xrefPrefs.edit().putInt("xref_line_seen", xrefPrefs.getInt("xref_line_seen", 0) + 1).apply() }, modifier = Modifier.testTag("refundUsedLine"))
                            }
                            // the one-time coach line (dismissible; nothing moves)
                            if (!coachSeen && caps.fromServer && !imeOpen) Row(Modifier.fillMaxWidth().testTag("v2Coach"), verticalAlignment = Alignment.CenterVertically) {
                                Text(stringResource(R.string.v2_coach), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, modifier = Modifier.weight(1f))
                                TextAction(stringResource(R.string.v2_coach_dismiss), { CreateV2Flag.markCoachSeen(context); coachSeen = true }, Modifier.testTag("v2CoachDismiss"))
                            }
                            Column(Modifier.then(if (locked) Modifier.alpha(dim).lockTouches() else Modifier)) {
                                SummaryChip(v2SummaryText(composer), enabled = !listening && caps.fromServer, onClick = { haptics.play(DesignTokens.Haptic.Selection); focusManager.clearFocus(); CreateV2Flag.markCoachSeen(context); coachSeen = true; v2Sheet = true })
                            }
                        } else if (!compact) { attachedArea(); pills() }
                        toolRow()
                        val cost = if (offer != null) Lengths.credits(offer) * maxOf(1, options.creditsMultiplier) else (if (deckState.attached) options.credits else price.credits ?: effective.credits)
                        when (val cap = CreateDock.caption(calm, statusBalance, cost, hasFinished, priceKnown = (!deckState.attached || deckState is DeckState.Ready) && !(price.credits == null && !deckState.attached))) {
                            is CreateDock.Caption.FirstVideo -> if (cap.balance <= 2) DockCaption(pluralStringResource(R.plurals.create_credits_left, cap.balance, cap.balance))   // R340: no price of THIS video before the review; the wallet fact only when it is low
                            is CreateDock.Caption.Low -> DockCaption(pluralStringResource(R.plurals.create_credits_left, cap.balance, cap.balance))
                            CreateDock.Caption.None -> Unit
                        }
                    }
                }
            }
        }
    }

    if (gridOpen) AttachGridSheet(composer, com.videomk.app.core.PhotoGrid.cap(caps), onOpenVideo = { itemSheet = it.id }, onDismiss = { gridOpen = false }, focusId = gridFocus)
    itemSheet?.let { id ->
        val item = items.firstOrNull { it.id == id }
        if (item == null) itemSheet = null
        else VideoItemSheet(composer, item, onRemove = { it2 -> itemSheet = null; composer.removeItemsWithUndo(container?.undo, setOf(it2.id), removedText) }, onDismiss = { itemSheet = null })
    }
    if (lookSheet) LookSheet(composer) { lookSheet = false }
    if (castSheet) CharactersSheet(composer) { castSheet = false }
    if (templateSheet && v2On) composer.templatesCaps?.let { tcaps ->
        val chosenText = stringResource(R.string.tpl_chosen_a11y, "%s")
        TemplateGallerySheet(
            tcaps.items, com.videomk.app.core.ExperimentalRules.label(caps.experimentalLooks), aspectName = { id -> caps.aspect(id)?.label?.takeIf { it.isNotBlank() } ?: id },
            onUse = { item -> haptics.play(DesignTokens.Haptic.Selection); composer.chooseTemplate(item); view.announceForAccessibility(chosenText.format(item.name)) }, onDismiss = { templateSheet = false },
        )
    }
    if (v2Sheet) VideoSettingsSheet(composer, onOpenCast = { castSheet = true }, onDismiss = { v2Sheet = false; composer.dismissLookNotice() })
    if (optionsOpen) CreateOptionsSheet(composer, caps, options, photoTotal > 0 || deckState.attached, onCostInfo = { costInfo = true }, onDismiss = { optionsOpen = false })

    if (composer.addPhotosRequest != null && container?.mediaApi != null) AddPhotosSheet(composer, container.mediaApi, container.mediaUploads?.arrivals, onDismiss = { composer.closeAddPhotos() })
    CreateSheetsHost(composer, balance, options, onSubmitEdit = {}, onWallet = onOpenWallet)
    if (costInfo) CostSheet(fourKMultiplier = caps.fourKMultiplier, pricing = caps.pricing) { costInfo = false }
}

/**
 * Create for an account that cannot make a video right now (a Free account with no credit to spend while free videos are off, used up or paused for today):
 * the server's own sentence, when it comes back, the plans by name (nothing can be bought yet, so no button), and the showcase of videos made with the product.
 */
@Composable
private fun LockedCreate(gate: com.videomk.app.core.CreateGate.Locked, caps: com.videomk.app.core.Capabilities, container: com.videomk.app.AppContainer?, action: com.videomk.app.core.OutOfCredits.Action, onOpenPlans: () -> Unit, modifier: Modifier = Modifier) {
    var videos by remember { mutableStateOf<List<com.videomk.app.core.GalleryVideo>?>(null) }
    LaunchedEffect(Unit) { videos = runCatching { container?.backend?.gallery() }.getOrNull().orEmpty() }
    val play = rememberLauncherForActivityResult(FullScreenContract()) { }
    Column(modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(horizontal = Vmk.space.screen).padding(bottom = Vmk.space.xxl).testTag("createLocked"), verticalArrangement = Arrangement.spacedBy(Vmk.space.l)) {
        Column(verticalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
            Text(gate.message ?: stringResource(R.string.create_locked_default), style = VmkType.prompt, color = Vmk.colors.text, modifier = Modifier.semantics { heading() }.testTag("lockedMessage"))
            gate.resumesAt?.let { Text(stringResource(R.string.stop_resumes, com.videomk.app.core.PlanText.moment(it)), style = MaterialTheme.typography.bodyLarge, color = Vmk.colors.textSecondary, modifier = Modifier.testTag("lockedResumes")) }
            // R549: never text alone. A purchase that waits for confirmation says so; otherwise Upgrade (Google Play plans on) or See plans (read-only view).
            if (action == com.videomk.app.core.OutOfCredits.Action.Pending) Text(stringResource(R.string.pend_title_plain), style = MaterialTheme.typography.bodyLarge, color = Vmk.colors.textSecondary, modifier = Modifier.testTag("lockedPending"))
        }
        PrimaryButton(
            stringResource(when (action) { com.videomk.app.core.OutOfCredits.Action.Pending -> R.string.oc_see_purchase; com.videomk.app.core.OutOfCredits.Action.Upgrade -> R.string.nudge_upgrade; com.videomk.app.core.OutOfCredits.Action.SeePlans -> R.string.nudge_see_plans }),
            onOpenPlans, Modifier.testTag("lockedUpgrade"),
        )
        val list = videos
        if (list == null) Box(Modifier.fillMaxWidth().aspectRatio(16f / 9f).clip(RoundedCornerShape(Vmk.radii.videoCard)).background(Vmk.colors.surfaceRaised))
        else for (v in list) {
            val shape = RoundedCornerShape(Vmk.radii.videoCard)
            Column(
                Modifier.fillMaxWidth().clip(RoundedCornerShape(Vmk.radii.tile)).clickable(role = Role.Button, onClickLabel = stringResource(R.string.lib_play)) { play.launch(FullScreenArgs(v.videoUrl, 0, true, com.videomk.app.core.VideoItem.ratioOf(v.aspect) < 0.99f)) }
                    .semantics(mergeDescendants = true) { }.testTag("showcaseVideo"),
                verticalArrangement = Arrangement.spacedBy(Vmk.space.s),
            ) {
                Box(Modifier.fillMaxWidth().aspectRatio(16f / 9f).clip(shape).background(Vmk.makingGradient)) {
                    if (v.posterUrl != null) StableImage(v.posterUrl, ContentScale.Crop, Modifier.fillMaxSize())
                    else Icon(Sym.PlayArrow, null, tint = Color.White.copy(alpha = 0.9f), modifier = Modifier.align(Alignment.Center).size(44.dp))
                    v.seconds?.let { GlassChip(duration(it), Modifier.align(Alignment.BottomEnd).padding(Vmk.space.s)) }
                }
                if (v.title.isNotBlank()) Text(v.title, style = VmkType.makingTitle, color = Vmk.colors.text, maxLines = 2, overflow = androidx.compose.ui.text.style.TextOverflow.Ellipsis, modifier = Modifier.padding(horizontal = Vmk.space.xs).padding(bottom = Vmk.space.xs))
            }
        }
    }
}

/** R217: which sentence says it. A server problem or a sign-in problem is never put down to the person's connection. */
internal object CapsLines {
    fun text(n: com.videomk.app.core.CapsNotice): Int = when {
        n.phase == com.videomk.app.core.CapsPhase.Loading -> R.string.caps_loading
        n.problem == com.videomk.app.core.CapsProblem.SignIn -> R.string.caps_failed_signin
        n.problem == com.videomk.app.core.CapsProblem.Server -> if (n.kept) R.string.caps_failed_server_kept else R.string.caps_failed_server
        n.kept -> R.string.caps_failed_kept
        else -> R.string.caps_failed
    }
}

/** R209: the one line about Create's options when they are loading or could not be loaded (plain words, en + es), with Try again when something failed. */
@Composable
internal fun CapsLine(n: com.videomk.app.core.CapsNotice, onTryAgain: () -> Unit) {
    val text = stringResource(CapsLines.text(n))
    Row(Modifier.fillMaxWidth().padding(bottom = Vmk.space.xs).semantics { liveRegion = androidx.compose.ui.semantics.LiveRegionMode.Polite }.testTag("capsNotice"), verticalAlignment = Alignment.CenterVertically) {
        Text(text, style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, modifier = Modifier.weight(1f, fill = false))
        if (n.phase == com.videomk.app.core.CapsPhase.Failed) androidx.compose.material3.TextButton(onClick = onTryAgain, modifier = Modifier.testTag("capsTryAgain")) { Text(stringResource(R.string.caps_try_again)) }
    }
}

@Composable
internal fun PlatformChipView(c: PlatformChip, selected: Boolean, onClick: () -> Unit) {
    val shape = CircleShape
    Row(
        Modifier.heightIn(min = Vmk.minTouch).clip(shape)
            .background(if (selected) Vmk.colors.primaryContainer else Vmk.colors.surface)
            .border(if (selected) 1.5.dp else 1.dp, if (selected) Vmk.colors.primary else Vmk.colors.outline, shape)
            .clickable(role = Role.RadioButton, onClick = onClick)
            .padding(horizontal = 14.dp, vertical = 6.dp)
            .semantics { this.selected = selected; contentDescription = c.label }.testTag("platform-${c.id}"),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Icon(if (selected) Sym.Check else if (c.id == "other") Sym.AutoAwesome else if (c.aspect == "16:9") Sym.CropLandscape else if (c.aspect == "1:1") Sym.CropSquare else Sym.CropPortrait, null, tint = if (selected) Vmk.colors.primary else Vmk.colors.text, modifier = Modifier.size(18.dp))
        Text(c.label, style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold, color = if (selected) Vmk.colors.primary else Vmk.colors.text, maxLines = 2, overflow = androidx.compose.ui.text.style.TextOverflow.Ellipsis, modifier = Modifier.weight(1f, fill = false))
    }
}

@Composable
private fun PhotoHintBlock(hint: String, fix: Double?, composer: ComposerViewModel, options: CreateOptions) {
    Column(Modifier.fillMaxWidth().padding(top = 2.dp)) {
        Text(hint, style = MaterialTheme.typography.bodySmall, fontWeight = FontWeight.Medium, color = Vmk.colors.text, modifier = Modifier.testTag("photoCapacityHint"))
        if (fix != null) {
            val f = com.videomk.app.core.StatusFix(fix)
            FixChip(f.label(), f.description(), Modifier.testTag("photoFixChip")) { composer.setLength(fix) }
        }
    }
}

/**
 * The live capsule the Create button turns into (signature 2): the sparkle, three words that say what is happening, one quiet line beneath, the moving ring,
 * and Cancel as the only control (while cancelling is clean). The words are announced once per step, never on every tick.
 */
@Composable
private fun LiveCapsule(v: CreateCapsule.View.Live, onCancel: () -> Unit) {
    val shape = CircleShape
    val title = stringResource(if (v.step == CreateCapsule.Step.Checking) R.string.create_capsule_checking else R.string.create_capsule_starting)
    val sub = if (v.photo != null && v.photos != null) stringResource(R.string.create_capsule_photo, v.photo, v.photos) else stringResource(R.string.create_capsule_sub)
    Column(Modifier.fillMaxWidth(), horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(Vmk.space.xs)) {
        Row(
            Modifier.fillMaxWidth().heightIn(min = Vmk.primaryButton + 8.dp).clip(shape).background(Vmk.colors.surface).border(2.dp, Vmk.liveRing, shape)
                .padding(horizontal = Vmk.space.xxl, vertical = Vmk.space.m)
                .semantics(mergeDescendants = true) { }.testTag("createCapsule"),
            verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Vmk.space.m),
        ) {
            Sparkle(size = 18.dp)
            Column(Modifier.weight(1f)) {
                Text(title, style = VmkType.cta, color = Vmk.colors.text, modifier = Modifier.testTag("sendBusyText"))
                Text(sub, style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary)
            }
            LiveRing()
        }
        // Cancel keeps its place while the send is in flight (it cannot be taken back then), so nothing jumps
        TextButton(onClick = onCancel, enabled = v.canCancel, modifier = Modifier.heightIn(min = Vmk.minTouch).alpha(if (v.canCancel) 1f else 0f).testTag("capsuleCancel")) {
            Text(stringResource(R.string.common_cancel), style = MaterialTheme.typography.titleMedium, color = Vmk.colors.text)
        }
    }
}

/** Swallows every touch on this part of the screen (the form while a request is running). */
private fun Modifier.lockTouches(): Modifier = this.pointerInput(Unit) {
    awaitPointerEventScope { while (true) { awaitPointerEvent(PointerEventPass.Initial).changes.forEach { it.consume() } } }
}

/** The prompt: large borderless text on the page (no card, no outline); the short hint is the only words around it. */
@OptIn(androidx.compose.foundation.ExperimentalFoundationApi::class)
@Composable
private fun PromptField(composer: ComposerViewModel, listening: Boolean, focus: FocusRequester, deck: Boolean = false, scroll: androidx.compose.foundation.ScrollState? = null, viewportBottom: () -> Float = { Float.MAX_VALUE }) {
    // the text that just arrived from Better dictation is tinted for a moment (a plain fade with reduced motion)
    val inserted by composer.better.inserted.collectAsState()
    val tint by androidx.compose.animation.animateColorAsState(if (inserted) Vmk.colors.primaryContainer else Color.Transparent, tween(if (reduceMotion(LocalContext.current)) DesignTokens.Motion.reducedFade else 600), label = "inserted")
    // R291: while dictating, the end of the live text stays in view (above the keyboard and the dictation panel). A hand scroll up stops it; coming back to the end starts it again (core/LiveText.kt DictationFollow).
    val follow = remember { com.videomk.app.core.DictationFollow() }
    val requester = remember { androidx.compose.foundation.relocation.BringIntoViewRequester() }
    val scope = androidx.compose.runtime.rememberCoroutineScope()
    var coords by remember { mutableStateOf<androidx.compose.ui.layout.LayoutCoordinates?>(null) }
    var lastLayout by remember { mutableStateOf<androidx.compose.ui.text.TextLayoutResult?>(null) }
    val dictating by androidx.compose.runtime.rememberUpdatedState(listening)
    fun endBottom(): Float? { val c = coords ?: return null; val l = lastLayout ?: return null; return c.positionInRoot().y + l.getLineBottom((l.lineCount - 1).coerceAtLeast(0)) }
    LaunchedEffect(listening) { if (listening) follow.startDictation() }
    if (scroll != null) LaunchedEffect(scroll) {
        scroll.interactionSource.interactions.collect { i ->
            if (i is androidx.compose.foundation.interaction.DragInteraction.Stop || i is androidx.compose.foundation.interaction.DragInteraction.Cancel) {
                endBottom()?.let { b -> follow.onUserScrolled(com.videomk.app.core.DictationFollow.endVisible(b, viewportBottom())) }
            }
        }
    }
    var lastLength by remember { mutableStateOf(composer.text.length) }
    BasicTextField(
        value = composer.text,
        onValueChange = { v -> if (!composer.onLinkPaste(composer.text, v)) composer.onTextEdited(v) },   // R475: a paste of exactly one web address becomes the "Use this page" card   // R407: a paste longer than the server's threshold becomes an attached text; the box keeps the person's own words
        readOnly = listening,
        onTextLayout = { l ->
            lastLayout = l
            val changed = l.layoutInput.text.length != lastLength
            lastLength = l.layoutInput.text.length
            if (dictating && follow.shouldScroll(changed)) {
                val line = (l.lineCount - 1).coerceAtLeast(0)
                scope.launch { requester.bringIntoView(androidx.compose.ui.geometry.Rect(0f, l.getLineTop(line), l.size.width.toFloat(), l.getLineBottom(line))) }
            }
        },
        textStyle = VmkType.prompt.copy(color = if (listening) Vmk.colors.textSecondary else Vmk.colors.text),
        cursorBrush = SolidColor(Vmk.colors.primary), keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.Sentences),
        modifier = Modifier.fillMaxWidth().heightIn(min = 52.dp).focusRequester(focus).bringIntoViewRequester(requester).onGloballyPositioned { coords = it }.background(tint, RoundedCornerShape(8.dp)).padding(top = Vmk.space.s).testTag("composerField"),
        decorationBox = { inner ->
            Box { if (composer.text.isEmpty()) Text(composer.templateItem?.scaffold?.takeIf { it.isNotBlank() && !deck } ?: stringResource(if (deck) R.string.deck_prompt_hint else R.string.create_prompt_hint), style = VmkType.prompt, color = Vmk.colors.textTertiary); inner() }
        },
    )
}

/** One row of the Length menu: "2 min" and its price; greyed when over the platform's limit; the warning tint when the balance is short. */
@Composable
private fun LengthMenuRow(label: String, credits: Int?, selected: Boolean, overBalance: Boolean, enabled: Boolean, tag: String, plan: String? = null, onClick: () -> Unit) {
    val tint = if (overBalance) Vmk.colors.warning else Vmk.colors.textSecondary
    // R249: a server where the price depends on what is attached shows no number per length (the one price is on Create); the others show the phone's number times the credit scale
    val desc = if (credits == null) label else pluralStringResource(if (selected) R.plurals.create_length_desc_selected else R.plurals.create_length_desc, credits, credits, label)
    androidx.compose.material3.DropdownMenuItem(
        text = {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                Text(label, fontWeight = if (selected) FontWeight.Bold else FontWeight.Normal, modifier = Modifier.widthIn(min = 72.dp))
                if (credits != null) Row(verticalAlignment = Alignment.CenterVertically) {
                    Icon(Sym.Bolt, null, tint = tint, modifier = Modifier.size(14.dp))
                    Text("$credits", style = MaterialTheme.typography.labelMedium, color = tint)
                }
            }
        },
        trailingIcon = { if (selected) Icon(Sym.Check, null, tint = Vmk.colors.primary) else if (plan != null) PlanTag(plan) },
        enabled = enabled, onClick = onClick, modifier = Modifier.semantics { this.selected = selected; contentDescription = if (plan != null) "$desc. $plan" else desc }.testTag(tag),
    )
}

/** The pill shows the same word as its menu row (rule 13); only the long vertical-video group is shortened to "Shorts". */
@Composable
internal fun platformPillValue(o: CreateOptions, caps: com.videomk.app.core.Capabilities): String {
    if (CreatePlatforms.isCustom(o, caps)) return stringResource(R.string.create_custom)
    val c = CreatePlatforms.chip(caps, o.platform) ?: return stringResource(R.string.create_platform_other)
    return when (c.id) { "shorts" -> "Shorts"; else -> c.label }
}

/** The plan that unlocks a choice ("Pro", "Max"): a small tonal tag on the locked row or tile. */
@Composable
internal fun PlanTag(plan: String, modifier: Modifier = Modifier) {
    Text(plan, style = MaterialTheme.typography.labelSmall, fontWeight = FontWeight.SemiBold, color = Vmk.colors.primary, maxLines = 1, modifier = modifier.clip(CircleShape).background(Vmk.colors.primaryContainer).padding(horizontal = Vmk.space.s, vertical = 2.dp))
}

/**
 * The ONE calm line of the attached area (spec 3.1, 3.10, 3.11) [mockup 10]: a quiet surface card, text in the normal text colour (never red or yellow), at most one action on its end. At large text the
 * action moves under the words instead of squeezing them.
 */
@Composable
private fun CalmLine(modifier: Modifier = Modifier, action: (@Composable () -> Unit)? = null, text: @Composable () -> Unit) {
    val shape = RoundedCornerShape(Vmk.radii.card)
    val large = androidx.compose.ui.platform.LocalDensity.current.fontScale >= 1.5f
    val body = modifier.fillMaxWidth().clip(shape).background(Vmk.colors.surface).padding(horizontal = 14.dp, vertical = 6.dp)
    if (action == null || large) Column(body, verticalArrangement = Arrangement.spacedBy(2.dp)) { Box(Modifier.padding(vertical = 6.dp)) { text() }; if (action != null) action() }
    else Row(body, verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) { Box(Modifier.weight(1f).padding(vertical = 6.dp)) { text() }; action() }
}


/** R373: ONE calm banner at the top of Create when a draft the person left less than 30 minutes ago is still there. Neither button is automatic and neither has focus first. */
@Composable
private fun DraftBanner(onContinue: () -> Unit, onStartNew: () -> Unit) {
    Column(Modifier.fillMaxWidth().padding(horizontal = Vmk.space.screen).testTag("draftBanner").semantics { liveRegion = androidx.compose.ui.semantics.LiveRegionMode.Polite }, verticalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
        Text(stringResource(R.string.draft_continue_title), style = MaterialTheme.typography.titleSmall, color = Vmk.colors.text)
        Row(horizontalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
            androidx.compose.material3.OutlinedButton(onClick = onContinue, modifier = Modifier.heightIn(min = Vmk.minTouch).testTag("draftContinue")) { Text(stringResource(R.string.draft_continue)) }
            androidx.compose.material3.OutlinedButton(onClick = onStartNew, modifier = Modifier.heightIn(min = Vmk.minTouch).testTag("draftStartNew")) { Text(stringResource(R.string.draft_start_new)) }
        }
    }
}
