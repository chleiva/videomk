package com.videomk.app.ui

import android.graphics.BitmapFactory
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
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
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.testTagsAsResourceId
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.dp
import com.videomk.app.R
import com.videomk.app.core.CapsProblem
import com.videomk.app.core.Capabilities
import com.videomk.app.core.LvComposerRules
import com.videomk.app.core.LvCta
import com.videomk.app.core.LvDraftNotice
import com.videomk.app.core.LvDraftState
import com.videomk.app.core.LvFootage
import com.videomk.app.core.LvFootagePhase
import com.videomk.app.core.LvLive
import com.videomk.app.core.LvNote
import com.videomk.app.core.LvQuote
import com.videomk.app.core.LvRules
import com.videomk.app.core.LvText
import com.videomk.app.core.Lengths
import com.videomk.app.core.RawUploadAdvice
import com.videomk.app.core.Txt
import java.time.ZoneId

/**
 * R228 slice B: Create with a video attached (docs/LONG_VIDEO_APP_SCREENS_2026-11-29.md section 3.2 to 3.4; boards 1 to 2 and 8). Everything here reads an immutable [LvDraftState] and the
 * pure rules of core/LongVideoComposer.kt; nothing decides anything itself.
 */

/** Counter line under the brief: the help line (or, from 300 characters, the quiet line) on the left, "17 / 600" on the right. At 600 the counter turns to the warning colour WITH an icon. */
@Composable
internal fun LvBriefExtras(text: String, cut: Boolean = false, modifier: Modifier = Modifier) {
    val n = text.length
    val atLimit = LvRules.briefAtLimit(n)
    val over = cut || n > LvRules.BRIEF_MAX
    val left = when {
        over -> stringResource(R.string.lv_brief_cut)
        LvRules.briefQuietLine(n) -> stringResource(R.string.lv_brief_first300)
        n == 0 -> stringResource(R.string.lv_brief_help)
        else -> null
    }
    Row(modifier.fillMaxWidth().testTag("lvBriefExtras"), verticalAlignment = Alignment.Top, horizontalArrangement = Arrangement.spacedBy(Vmk.space.m)) {
        Text(left.orEmpty(), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, modifier = Modifier.weight(1f).testTag("lvBriefLine"))
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(4.dp)) {
            if (atLimit) Icon(Sym.Warning, null, tint = Vmk.colors.warning, modifier = Modifier.size(14.dp))
            Text(stringResource(R.string.lv_brief_counter, n), style = MaterialTheme.typography.bodySmall, color = if (atLimit) Vmk.colors.warning else Vmk.colors.textSecondary, maxLines = 1, softWrap = false, modifier = Modifier.testTag("lvBriefCounter"))
        }
    }
}

/** The three example chips of an empty brief: a tap puts the words in the field (never sends). */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun LvExamples(count: Int, onPick: (String) -> Unit, modifier: Modifier = Modifier) {
    if (count <= 0) return
    val use = stringResource(R.string.create_example_use)
    FlowRow(modifier.fillMaxWidth().testTag("lvExamples"), horizontalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
        for ((i, res) in listOf(R.string.lv_brief_ex1, R.string.lv_brief_ex2, R.string.lv_brief_ex3).take(count).withIndex()) {
            val t = stringResource(res)
            SparkleChip(t, { onPick(t) }, Modifier.testTag("lvExample-$i"), onClickLabel = use)
        }
    }
}

/** The one-time hint above the attach button (board 1a): shown once, only where summaries are available and nothing was attached yet. Dismissed by "Got it" or by attaching. */
@Composable
internal fun LvHint(onDismiss: () -> Unit, modifier: Modifier = Modifier) {
    val shape = RoundedCornerShape(Vmk.radii.card)
    Column(
        modifier.fillMaxWidth(0.82f).clip(shape).background(Vmk.colors.surface).border(1.dp, Vmk.colors.primary, shape).padding(Vmk.space.l).testTag("lvHint"),
        verticalArrangement = Arrangement.spacedBy(Vmk.space.xs),
    ) {
        Text(stringResource(R.string.lv_hint_title), style = MaterialTheme.typography.titleSmall, color = Vmk.colors.text, modifier = Modifier.semantics { heading() })
        Text(stringResource(R.string.lv_hint_body), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary)
        TextAction(stringResource(R.string.lv_hint_ok), onDismiss, Modifier.testTag("lvHintOk"))
    }
}

/** The footage: one chip per video (poster, name, "2 h 0 min · 695 MB", Trim, remove), checking and failed states included. */
@Composable
internal fun LvFootageCards(d: LvDraftState, trimOn: Boolean, locked: Boolean, onTrim: (LvFootage) -> Unit, onRemove: (LvFootage) -> Unit, modifier: Modifier = Modifier) {
    Column(modifier.fillMaxWidth().testTag("lvFootage"), verticalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
        for (f in d.footage) key(f.id) { LvFootageCard(f, trimOn, locked, { onTrim(f) }, { onRemove(f) }) }
    }
}

@Composable
private fun LvFootageCard(f: LvFootage, trimOn: Boolean, locked: Boolean, onTrim: () -> Unit, onRemove: () -> Unit) {
    val shape = RoundedCornerShape(Vmk.radii.card)
    val large = isLargeText()
    val poster = remember(f.poster) { f.poster?.let { b -> runCatching { BitmapFactory.decodeByteArray(b, 0, b.size) }.getOrNull() } }
    val seconds = f.seconds
    val sizeText = f.sizeBytes?.let { RawUploadAdvice.sizeText(it) }
    val whole = seconds?.let { LvRules.length(it) }
    val meta = when {
        whole != null && sizeText != null -> stringResource(R.string.lv_footage_meta, whole, sizeText)
        whole != null -> whole
        else -> sizeText.orEmpty()
    }
    val spoken = if (f.trim != null && seconds != null) stringResource(R.string.lv_footage_a11y_trimmed, f.name, LvRules.length(f.trim.startS), LvRules.length(f.trim.endS), LvRules.length(f.trim.seconds)) else stringResource(R.string.lv_footage_a11y, f.name, whole.orEmpty(), sizeText.orEmpty())
    Column(Modifier.fillMaxWidth().clip(shape).background(Vmk.colors.surface).padding(Vmk.space.m).alpha(if (locked) 0.5f else 1f).testTag("lvChip"), verticalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
        val posterBox: @Composable () -> Unit = {
            Box(Modifier.size(width = 96.dp, height = 54.dp).clip(RoundedCornerShape(Vmk.radii.thumb)).background(Vmk.colors.surfaceRaised).clearAndSetSemantics { }) {
                poster?.let { Image(it.asImageBitmap(), null, contentScale = ContentScale.Crop, modifier = Modifier.matchParentSize()) }
                if (seconds != null && f.ready) GlassChip(LvRules.clock(seconds), Modifier.align(Alignment.BottomCenter).padding(4.dp))
            }
        }
        val info: @Composable (Modifier) -> Unit = { mod ->
            Column(mod.semantics(mergeDescendants = true) { contentDescription = if (f.phase == LvFootagePhase.Checking) f.name else spoken }, verticalArrangement = Arrangement.spacedBy(2.dp)) {
                Text(f.name, style = MaterialTheme.typography.titleSmall, color = Vmk.colors.text, maxLines = 1, overflow = TextOverflow.Ellipsis)
                when (f.phase) {
                    LvFootagePhase.Checking -> Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        LiveRing(size = 16.dp, stroke = 2.dp)
                        Text(stringResource(R.string.lv_footage_checking), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary)
                    }
                    LvFootagePhase.Ready -> {
                        Text(meta, style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, maxLines = 1, softWrap = false, overflow = TextOverflow.Ellipsis)
                        if (f.trim != null && seconds != null) Text(stringResource(R.string.lv_trim_meta, LvRules.clock(f.trim.startS), LvRules.clock(f.trim.endS), LvRules.length(f.trim.seconds), LvRules.length(seconds)), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.primary, modifier = Modifier.testTag("lvTrimMeta"))
                    }
                    LvFootagePhase.Unreadable -> LvChipProblem(stringResource(R.string.lv_err_unreadable))
                    LvFootagePhase.TooBig -> LvChipProblem(stringResource(R.string.lv_err_too_big, sizeText.orEmpty()))
                    LvFootagePhase.TooShort -> LvChipProblem(stringResource(R.string.lv_err_too_short, LvRules.length(LvRules.MIN_SOURCE_SECONDS.toDouble())))
                }
            }
        }
        val remove: @Composable () -> Unit = { GlassIconButton(Sym.Close, stringResource(R.string.lv_footage_remove_a11y), onRemove, Modifier.testTag("lvRemove"), enabled = !locked) }
        if (large) {
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.Top) { posterBox(); Box(Modifier.weight(1f)) {}; remove() }
            info(Modifier.fillMaxWidth())
        } else {
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.Top, horizontalArrangement = Arrangement.spacedBy(Vmk.space.m)) {
                posterBox()
                info(Modifier.weight(1f))
                remove()
            }
        }
        // Trim: a 48 dp tonal button, drawn ONLY when the server can trim (capabilities.long_video.trim); a control the server ignores would be a lie
        if (trimOn && f.ready) TonalButton(stringResource(if (f.trim != null) R.string.lv_trimmed else R.string.lv_trim), onTrim, Modifier.padding(start = if (large) 0.dp else 96.dp + Vmk.space.m).testTag("lvTrimButton"), icon = Sym.ContentCut, onSurface = false, enabled = !locked)
    }
}

@Composable
private fun LvChipProblem(text: String) {
    Row(verticalAlignment = Alignment.Top, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        Icon(Sym.Warning, null, tint = Vmk.colors.warning, modifier = Modifier.size(16.dp).padding(top = 2.dp))
        Text(text, style = MaterialTheme.typography.bodySmall, color = Vmk.colors.text)
    }
}

/** Photos stay on the screen, dimmed, with one line saying they are not used, and a way to take them out. Removing the video brings them back at full strength. */
@Composable
internal fun LvPhotosAside(composer: ComposerViewModel, modifier: Modifier = Modifier) {
    val total = composer.totalPhotos
    if (total <= 0) return
    Column(modifier.fillMaxWidth().testTag("lvPhotosAside"), verticalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
        Row(Modifier.fillMaxWidth().alpha(0.45f), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
            for (p in composer.photos.toList().take(4)) p.thumbnail?.let { bmp -> Image(bmp.asImageBitmap(), null, contentScale = ContentScale.Crop, modifier = Modifier.size(40.dp).clip(RoundedCornerShape(8.dp))) }
            for (p in composer.library.toList().distinctBy { it.id }.take(4 - composer.photos.size.coerceAtMost(4))) PhotoThumb(p, Modifier.size(40.dp).clip(RoundedCornerShape(8.dp)))
            Text(pluralStringResource(R.plurals.lv_photos_count, total, total), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, modifier = Modifier.padding(start = Vmk.space.xs))
        }
        LvNoteBox(Vmk.colors.warningContainer, Sym.Info, Vmk.colors.warning) {
            Text(stringResource(R.string.lv_photos_aside), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.text, modifier = Modifier.testTag("lvPhotosNote"))
            TextAction(stringResource(R.string.lv_photos_remove), { composer.removeAllPhotos() }, Modifier.testTag("lvRemovePhotos"))
        }
    }
}

/** A tinted note: icon and words (never colour alone). */
@Composable
internal fun LvNoteBox(container: androidx.compose.ui.graphics.Color, icon: androidx.compose.ui.graphics.vector.ImageVector, tint: androidx.compose.ui.graphics.Color, modifier: Modifier = Modifier, content: @Composable () -> Unit) {
    Row(modifier.fillMaxWidth().clip(RoundedCornerShape(Vmk.radii.card)).background(container).padding(Vmk.space.l), verticalAlignment = Alignment.Top, horizontalArrangement = Arrangement.spacedBy(Vmk.space.m)) {
        Icon(icon, null, tint = tint, modifier = Modifier.size(20.dp).padding(top = 2.dp))
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(Vmk.space.xs)) { content() }
    }
}

/** The text of "{credits} · about {len} summary" with the credits in bold (board 1c). */
private fun liveMain(credits: String, template: String): AnnotatedString = buildAnnotatedString {
    val i = template.indexOf(credits)
    if (i < 0) { append(template); return@buildAnnotatedString }
    append(template.substring(0, i)); withStyle(SpanStyle(fontWeight = FontWeight.Bold)) { append(credits) }; append(template.substring(i + credits.length))
}

/**
 * The live line (price and time, from the free quote) and the notes under the chips: over the plan limit, the daily limit, the server's own sentences, offline. The line keeps the last price
 * (dimmed) while a trim or a new length is being asked about, and speaks once when the price settles.
 */
@Composable
internal fun LvLiveBlock(
    d: LvDraftState, caps: Capabilities, trimOn: Boolean, nowMs: Long, onSeePlans: () -> Unit, onGetCredits: () -> Unit, onTryAgain: () -> Unit, modifier: Modifier = Modifier,
) {
    val lvCaps = caps.longVideo
    val zone = remember { ZoneId.systemDefault() }
    val notes = LvComposerRules.notes(d, lvCaps, nowMs, zone, trimOn) { caps.planName(it) }
    var last by remember { mutableStateOf<LvQuote?>(null) }
    val live = d.live
    if (live is LvLive.Priced) last = live.quote
    if (d.footage.isEmpty()) last = null
    val shown = (live as? LvLive.Priced)?.quote ?: if (live == LvLive.Checking && !d.checking) last else null
    val dim = live !is LvLive.Priced
    Column(modifier.fillMaxWidth().testTag("lvLive"), verticalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
        if (shown != null && notes.none { it is LvNote.Over }) LvPriceLine(d, shown, dim)
        for (n in notes) LvNoteView(n, caps, onSeePlans, onGetCredits, onTryAgain)
        for (f in d.footage) for (n in LvComposerRules.chipNotes(f)) LvNoteView(n, caps, onSeePlans, onGetCredits, onTryAgain)
        if (d.notice == LvDraftNotice.MaxVideos) Text(stringResource(R.string.lv_max_videos, lvCaps?.maxVideos ?: 4), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.warning, modifier = Modifier.testTag("lvMaxVideos"))
    }
}

@Composable
private fun LvPriceLine(d: LvDraftState, q: LvQuote, dim: Boolean) {
    val n = d.readyFootage.size
    val credits = LvText.credits(q.credits)
    val len = LvRules.length(d.targetSeconds?.toDouble() ?: LvComposerRules.autoChipSeconds(d.footage) ?: 0.0)
    val eta = LvText.eta(q.etaP50, q.etaP90)
    val main = if (n > 1) stringResource(R.string.lv_live_multi_main, credits, len) else stringResource(R.string.lv_live_main, credits, len)
    val sub = eta?.let { if (n > 1) stringResource(R.string.lv_live_multi_sub, n, it) else stringResource(R.string.lv_live_sub, it) }
    val spoken = if (eta != null) stringResource(R.string.lv_live_a11y, credits, len, eta) else main
    Row(
        Modifier.fillMaxWidth().alpha(if (dim) 0.6f else 1f).semantics(mergeDescendants = true) { contentDescription = spoken; liveRegion = LiveRegionMode.Polite }.testTag("lvPrice"),
        verticalAlignment = Alignment.Top, horizontalArrangement = Arrangement.spacedBy(Vmk.space.m),
    ) {
        Icon(Sym.Bolt, null, tint = Vmk.colors.primary, modifier = Modifier.size(18.dp).padding(top = 3.dp))
        Column {
            Text(liveMain(credits, main), style = MaterialTheme.typography.bodyLarge, color = Vmk.colors.text)
            if (sub != null) Text(sub, style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary)
        }
    }
}

@Composable
private fun LvNoteView(n: LvNote, caps: Capabilities, onSeePlans: () -> Unit, onGetCredits: () -> Unit, onTryAgain: () -> Unit) {
    when (n) {
        is LvNote.Over -> LvNoteBox(Vmk.colors.warningContainer, Sym.Warning, Vmk.colors.warning, Modifier.testTag("lvOverNote")) {
            val body = when {
                n.top != null && n.canTrim -> stringResource(R.string.lv_over_pro, n.plan.orEmpty(), n.max, n.topPlan.orEmpty(), n.top)
                n.top != null -> stringResource(R.string.lv_over_pro_notrim, n.plan.orEmpty(), n.max, n.topPlan.orEmpty(), n.top)
                n.canTrim -> stringResource(R.string.lv_over_top, n.max)
                else -> stringResource(R.string.lv_over_top_notrim, n.max)
            }
            Text(buildAnnotatedString { withStyle(SpanStyle(fontWeight = FontWeight.Bold)) { append(stringResource(R.string.lv_over_lead, n.len)) }; append(" "); append(body) }, style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.text)
            if (n.top != null) TextAction(stringResource(R.string.lv_see_plans), onSeePlans, Modifier.testTag("lvSeePlans"))
        }
        is LvNote.Daily -> LvNoteBox(Vmk.colors.primaryContainer, Sym.Schedule, Vmk.colors.primary, Modifier.testTag("lvDailyNote")) {
            val tail = if (n.limit != null) stringResource(R.string.lv_daily_when, n.limit, n.time) else stringResource(R.string.lv_daily_when_nolimit, n.time)
            Text(buildAnnotatedString { withStyle(SpanStyle(fontWeight = FontWeight.Bold)) { append(stringResource(R.string.lv_daily_lead)) }; append(" "); append(tail) }, style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.text)
            Text(stringResource(R.string.lv_daily_foot, n.time), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary)
        }
        is LvNote.Server -> LvNoteBox(Vmk.colors.warningContainer, Sym.Info, Vmk.colors.warning, Modifier.testTag("lvServerNote")) { Text(n.text, style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.text) }
        LvNote.Offline -> Row(Modifier.fillMaxWidth().testTag("lvOffline"), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
            Icon(Sym.CloudOff, null, tint = Vmk.colors.textSecondary, modifier = Modifier.size(18.dp))
            Text(stringResource(R.string.lv_offline_price), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary)
        }
        is LvNote.ShortVideo -> Text(stringResource(R.string.lv_short_video, n.len), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, modifier = Modifier.testTag("lvShortNote"))
        LvNote.NoSound -> Text(stringResource(R.string.lv_no_sound), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, modifier = Modifier.testTag("lvNoSoundNote"))
        is LvNote.NeedCredits -> LvNoteBox(Vmk.colors.warningContainer, Sym.Info, Vmk.colors.warning, Modifier.testTag("lvCreditsNote")) {
            Text(stringResource(R.string.lv_need_credits, LvText.credits(n.needed ?: 0), n.balance ?: 0), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.text)
            TextAction(stringResource(R.string.lv_get_credits), onGetCredits, Modifier.testTag("lvGetCredits"))
        }
        is LvNote.Locked -> LvNoteBox(Vmk.colors.warningContainer, Sym.Lock, Vmk.colors.warning, Modifier.testTag("lvLockedNote")) {
            Text(if (n.plan != null) stringResource(R.string.lv_locked, n.plan) else n.serverText.orEmpty(), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.text)
            if (n.plan != null) TextAction(stringResource(R.string.lv_see_plans), onSeePlans, Modifier.testTag("lvSeePlans"))
        }
        is LvNote.Problem -> Row(Modifier.fillMaxWidth().testTag("lvProblem"), verticalAlignment = Alignment.CenterVertically) {
            Text(stringResource(when (n.problem) { CapsProblem.Connection -> R.string.lv_err_conn; CapsProblem.Server -> R.string.lv_err_server; CapsProblem.SignIn -> R.string.lv_err_signin }), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, modifier = Modifier.weight(1f, fill = false))
            if (n.problem != CapsProblem.SignIn) TextAction(stringResource(R.string.common_try_again), onTryAgain, Modifier.testTag("lvTryAgain"))
        }
    }
}

/** What the length pill says: "Auto · 5 min" (Auto, with what Auto makes) or the chosen length. */
@Composable
internal fun lvLengthLabel(d: LvDraftState): String {
    d.targetSeconds?.let { return Lengths.short(it / 60.0) }
    val auto = LvComposerRules.autoChipSeconds(d.footage) ?: return stringResource(R.string.lv_length_auto_short)
    return stringResource(R.string.lv_length_auto, LvRules.length(auto))
}

/** The Create button's words and state for a video request, from the pure [LvCta]. */
internal data class LvButton(val label: String, val spoken: String, val active: Boolean, val credits: Int?)

@Composable
internal fun lvButton(cta: LvCta): LvButton {
    val create = stringResource(R.string.create_create_video)
    return when (cta) {
        is LvCta.Create -> LvButton(create, if (cta.credits != null) stringResource(R.string.lv_create_a11y, LvText.credits(cta.credits)) else create, true, cta.credits)
        LvCta.TrimTheVideo -> stringResource(R.string.lv_cta_trim).let { LvButton(it, it, true, null) }
        is LvCta.Daily -> stringResource(R.string.lv_daily_cta, cta.time).let { LvButton(it, it, false, null) }
        is LvCta.NeedCredits -> stringResource(R.string.lv_get_credits).let { LvButton(it, it, true, null) }
        LvCta.Checking, LvCta.OverLimit, LvCta.Disabled, LvCta.NoFootage -> LvButton(create, create, false, null)
    }
}

/** Options while a video is attached: only the "Video" section (the language spoken in it, and whether it mixes languages). Voice, music, look and format do not apply to a summary. */
@OptIn(ExperimentalMaterial3Api::class, androidx.compose.ui.ExperimentalComposeUiApi::class)
@Composable
internal fun LvOptionsSheet(composer: ComposerViewModel, caps: Capabilities, onDismiss: () -> Unit) {
    val d = composer.lv
    var languageMenu by remember { mutableStateOf(false) }
    val appLang = Txt.localeTag
    val appName = caps.languages.firstOrNull { it.id.take(2).equals(appLang, true) }?.label ?: if (appLang == "es") "Español" else "English"
    val current = d.language?.let { id -> caps.languages.firstOrNull { it.id == id }?.label ?: id } ?: stringResource(R.string.lv_opt_lang_auto, appName)
    ModalBottomSheet(onDismissRequest = onDismiss, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = false), shape = RoundedCornerShape(topStart = Vmk.radii.sheet, topEnd = Vmk.radii.sheet), containerColor = Vmk.colors.surface) {
        Column(Modifier.padding(horizontal = Vmk.space.sheet).verticalScroll(rememberScrollState()).navigationBarsPadding().semantics { if (com.videomk.app.BuildConfig.DEBUG) testTagsAsResourceId = true }.testTag("lvOptionsSheet"), verticalArrangement = Arrangement.spacedBy(Vmk.space.xl)) {
            SheetHeader(stringResource(R.string.create_options), onDismiss, closeTag = "optionsDone", closeLabel = stringResource(R.string.common_done))
            Column(verticalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
                Overline(stringResource(R.string.lv_opt_video_title))
                VmkGroup(onSheet = true) {
                    Box {
                        VmkRow(stringResource(R.string.lv_opt_lang), Modifier.testTag("lvLanguageRow"), icon = Sym.Language, value = current, trailing = Sym.ExpandMore, onClick = { languageMenu = true }, onClickLabel = stringResource(R.string.lv_opt_lang))
                        VmkMenu(languageMenu, { languageMenu = false }) {
                            VmkMenuItem(stringResource(R.string.lv_opt_lang_auto, appName), null, Modifier.testTag("lvLanguage-auto"), selected = d.language == null) { languageMenu = false; composer.longVideo.setLanguage(null) }
                            for (l in caps.languages) VmkMenuItem(l.label, null, Modifier.testTag("lvLanguage-${l.id}"), selected = d.language == l.id) { languageMenu = false; composer.longVideo.setLanguage(l.id) }
                        }
                    }
                    VmkRow(stringResource(R.string.lv_opt_mixed), Modifier.testTag("lvMixedRow"), icon = Sym.Chat, subtitle = stringResource(R.string.lv_opt_mixed_help), checked = d.mixedLanguages, onCheckedChange = { composer.longVideo.setMixed(it) })
                }
            }
        }
    }
}
