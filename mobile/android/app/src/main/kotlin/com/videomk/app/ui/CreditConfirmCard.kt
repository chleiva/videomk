package com.videomk.app.ui

import android.os.SystemClock
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.tween
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.scale
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.role
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.foundation.layout.size
import androidx.compose.ui.unit.dp
import com.videomk.app.R
import com.videomk.app.core.ConfirmPhase
import com.videomk.app.core.DesignTokens
import kotlinx.coroutines.delay

/**
 * R340 (docs/CREDIT_CONFIRM_R340.md 3.2): the credits confirmation, in the composer bar's slot (not a dialog). "This video will use N credits", an optional extra-scenes line, "Starts in N s",
 * a bar that drains, and Cancel / Pause / Start now. It starts by itself when the bar is empty. The state is [ComposerViewModel.confirm]; this only draws it and feeds it real time.
 */
@Composable
internal fun CreditConfirmCard(composer: ComposerViewModel, ui: ComposerViewModel.ConfirmUi, haptics: Haptics) {
    val reduced = reduceMotion(LocalContext.current)
    val state = ui.state
    val credits = ui.credits
    // the clock: real elapsed time (a delayed tick cannot make it late); reduced motion ticks once a second because only the number changes
    LaunchedEffect(credits, ui.brief) {
        var last = SystemClock.elapsedRealtime()
        while (composer.confirm != null) {
            delay(if (reduced) 1000L else 100L)
            val now = SystemClock.elapsedRealtime(); val dt = now - last; last = now
            if (composer.confirmTick(dt)) { haptics.play(DesignTokens.Haptic.Send); break }
        }
    }
    // the number settles in once: 280 ms fade + scale 0.94 to 1 (nothing at all with reduced motion)
    val settle = remember(credits) { Animatable(if (reduced) 1f else 0.94f) }
    LaunchedEffect(credits) { if (!reduced) settle.animateTo(1f, tween(DesignTokens.Motion.insert)) }
    // keyboard or Switch Access focus inside the card pauses the countdown (WCAG 2.2.1); leaving resumes it unless Pause was chosen
    var userPaused by remember(credits) { mutableStateOf(false) }
    var focusIn by remember(credits) { mutableStateOf(false) }
    val title = pluralStringResource(R.plurals.create_confirm_title, credits.credits, credits.credits)
    val announce = pluralStringResource(R.plurals.create_confirm_announce, credits.credits, credits.credits, state.totalMs.toInt() / 1000)
    val bigText = LocalDensity.current.fontScale >= 1.3f
    Column(
        Modifier.fillMaxWidth().clip(RoundedCornerShape(Vmk.radius)).background(Vmk.colors.surfaceRaised).border(1.dp, Vmk.colors.outline, RoundedCornerShape(Vmk.radius))
            .onFocusChanged { f ->
                if (f.hasFocus != focusIn) { focusIn = f.hasFocus; if (f.hasFocus) composer.confirmPause() else if (!userPaused) composer.confirmResume() }
            }
            .padding(Vmk.space.l).testTag("creditConfirm"),
        verticalArrangement = Arrangement.spacedBy(Vmk.space.s),
    ) {
        // the credits are announced ONCE (polite status on the title); the ticking line below is hidden from TalkBack (no chatter)
        Text(
            title, style = MaterialTheme.typography.titleMedium.copy(fontFeatureSettings = "tnum"), color = Vmk.colors.text,
            modifier = Modifier.scale(settle.value).semantics { liveRegion = LiveRegionMode.Polite; contentDescription = if (ui.assistive) announce else title }.testTag("confirmTitle"),
        )
        credits.extra?.let { x ->
            Text(
                stringResource(R.string.create_confirm_extra, x.baseCredits, x.credits) + if (x.refundIfNone) " " + stringResource(R.string.create_confirm_extra_refund) else "",
                style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, maxLines = 3, modifier = Modifier.testTag("confirmExtra"),
            )
        }
        val paused = state.phase == ConfirmPhase.Paused
        val waiting = ui.waiting
        // slice 7: a question makes the card wait: no countdown line, no bar, no Pause, no Start now
        if (!waiting) {
            Text(
                if (paused) stringResource(R.string.create_confirm_paused) else stringResource(R.string.create_confirm_starts_in, state.secondsLeft.coerceAtLeast(1)),
                style = MaterialTheme.typography.bodySmall.copy(fontFeatureSettings = "tnum"), color = Vmk.colors.textSecondary,
                modifier = Modifier.clearAndSetSemantics { }.testTag("confirmSub"),
            )
            if (ui.assistive) Text(stringResource(R.string.create_confirm_sr_hint, state.totalMs.toInt() / 1000), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary)
            if (!reduced) ConfirmBar(state.drained)   // no bar at all with reduced motion: the number is the information
        }
        // slice 5: "We understood": at most four quiet lines between the bar and the buttons (nothing at all without lines: the card is the card of before)
        if (ui.lines.isNotEmpty()) UnderstoodBlock(ui.lines, bigText, onUse = { haptics.play(DesignTokens.Haptic.Selection); composer.useOffer(it) })
        if (waiting) {
            Text(stringResource(R.string.nf_confirm_choose), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, modifier = Modifier.semantics { liveRegion = LiveRegionMode.Polite }.testTag("confirmChoose"))
            for (a in com.videomk.app.core.UnderstoodLines.cardAnswers(ui.lines)) {
                if (a.id == com.videomk.app.core.ScriptAnswer.AsWritten) PrimaryButton(a.label, { haptics.play(DesignTokens.Haptic.Selection); composer.answerScript(a.id) }, Modifier.fillMaxWidth().testTag("answer-${a.id.wire}"))
                else OutlinedButton(onClick = { haptics.play(DesignTokens.Haptic.Selection); composer.answerScript(a.id) }, modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp).testTag("answer-${a.id.wire}")) {
                    Text(a.label, color = Vmk.colors.text, style = MaterialTheme.typography.labelLarge, textAlign = androidx.compose.ui.text.style.TextAlign.Center)
                }
            }
            Box(Modifier.fillMaxWidth(), contentAlignment = Alignment.Center) {
                TextAction(stringResource(R.string.create_confirm_cancel), { haptics.play(DesignTokens.Haptic.Selection); composer.confirmCancel() }, Modifier.testTag("confirmCancel"), color = Vmk.colors.textSecondary)
            }
            return@Column
        }
        val cancel: @Composable () -> Unit = {
            OutlinedButton(onClick = { haptics.play(DesignTokens.Haptic.Selection); composer.confirmCancel() }, modifier = Modifier.heightIn(min = 48.dp).testTag("confirmCancel")) {
                Text(stringResource(R.string.create_confirm_cancel), color = Vmk.colors.text)
            }
        }
        val pause: @Composable () -> Unit = {
            val label = stringResource(if (paused) R.string.create_confirm_resume else R.string.create_confirm_pause)
            TextAction(
                label, { if (paused) { userPaused = false; composer.confirmResume() } else { userPaused = true; composer.confirmPause() } },
                Modifier.semantics { role = Role.Switch; stateDescription = if (paused) "On" else "Off" }.testTag("confirmPause"), color = Vmk.colors.textSecondary,
            )
        }
        val now: @Composable () -> Unit = {
            PrimaryButton(stringResource(R.string.create_confirm_start_now), { haptics.play(DesignTokens.Haptic.Send); composer.confirmStartNow() }, Modifier.testTag("confirmStartNow"), fill = false)
        }
        if (bigText) Column(verticalArrangement = Arrangement.spacedBy(Vmk.space.xs)) { now(); cancel(); pause() }
        else Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
            cancel(); pause(); Box(Modifier.weight(1f)); now()
        }
    }
}

/**
 * Slice 5 (docs/UNDERSTOOD_LINES.md section 8): the caption (not drawn when the question is the only line) and one row per line: a 16 dp symbol beside the first line of its text (check for applied
 * and noted in the success colour, tune for a setting, info for not available, a sparkle for the offer), the offer's "Use" as a 48 dp text button (under the line at large text).
 * One group for TalkBack, announced once (polite).
 */
@OptIn(androidx.compose.foundation.layout.ExperimentalLayoutApi::class)
@Composable
private fun UnderstoodBlock(lines: List<com.videomk.app.core.UnderstoodLine>, bigText: Boolean, onUse: (com.videomk.app.core.UnderstoodLine) -> Unit) {

    val spoken = stringResource(R.string.nf_understood_a11y, lines.joinToString(". ") { it.line })
    Column(
        Modifier.fillMaxWidth().padding(top = Vmk.space.xs).semantics(mergeDescendants = false) { liveRegion = LiveRegionMode.Polite; contentDescription = spoken }.testTag("understood"),
        verticalArrangement = Arrangement.spacedBy(Vmk.space.xs),
    ) {
        if (com.videomk.app.core.UnderstoodLines.showsCaption(lines)) Text(
            stringResource(R.string.nf_understood_title), style = MaterialTheme.typography.labelMedium.copy(fontWeight = androidx.compose.ui.text.font.FontWeight.SemiBold), color = Vmk.colors.textTertiary,
            modifier = Modifier.semantics { heading() }.testTag("understoodTitle"),
        )
        for (l in lines) {
            val (icon, tint) = when (l.kind) {
                com.videomk.app.core.UnderstoodLine.Kind.Applied, com.videomk.app.core.UnderstoodLine.Kind.Noted -> Sym.Check to Vmk.colors.success
                com.videomk.app.core.UnderstoodLine.Kind.Setting -> Sym.Tune to Vmk.colors.textSecondary
                com.videomk.app.core.UnderstoodLine.Kind.NotAvailable -> Sym.Info to Vmk.colors.textSecondary
                com.videomk.app.core.UnderstoodLine.Kind.Offer -> Sym.AutoAwesome to Vmk.colors.primary
                com.videomk.app.core.UnderstoodLine.Kind.Ask -> Sym.FormatQuote to Vmk.colors.primary
            }
            val textColor = if (l.kind == com.videomk.app.core.UnderstoodLine.Kind.Setting || l.kind == com.videomk.app.core.UnderstoodLine.Kind.NotAvailable) Vmk.colors.textSecondary else Vmk.colors.text
            val row: @Composable () -> Unit = {
                Row(verticalAlignment = Alignment.Top, horizontalArrangement = Arrangement.spacedBy(Vmk.space.s), modifier = Modifier.testTag("understood-${l.code}")) {
                    androidx.compose.material3.Icon(icon, null, tint = tint, modifier = Modifier.padding(top = 2.dp).size(16.dp))
                    Text(l.line, style = MaterialTheme.typography.bodyMedium, color = textColor, modifier = Modifier.weight(1f, fill = false))
                }
            }
            val action = l.action
            if (l.kind == com.videomk.app.core.UnderstoodLine.Kind.Offer && action != null) {
                if (bigText) Column { row(); Box(Modifier.padding(start = 24.dp)) { TextAction(action, { onUse(l) }, Modifier.testTag("understoodUse")) } }
                else Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) { Box(Modifier.weight(1f)) { row() }; TextAction(action, { onUse(l) }, Modifier.testTag("understoodUse")) }
            } else row()
        }
    }
}

/** 4 dp, full width, draining left to right, linear (a 100 ms linear transition bridges the ticks). */
@Composable
private fun ConfirmBar(drained: Float) {
    val w by animateFloatAsState(drained, tween(100, easing = LinearEasing), label = "confirmBar")
    // R372: a FIXED 4 dp track. `heightIn(min = 4.dp)` plus `fillMaxHeight()` on the fill let the bar grow to all the height the screen offered (a giant pill that pushed Cancel / Pause / Start now off the card, owner's screenshot 2 Dec 2026).
    Box(Modifier.fillMaxWidth().height(4.dp).clip(CircleShape).background(Vmk.colors.surface3).testTag("confirmBar")) {
        Box(Modifier.fillMaxWidth(w).fillMaxHeight().clip(CircleShape).background(Vmk.gradient))
    }
}

/** "You need N credits and have M": decided by the review, before any work. A warning tint (not red: it is not an error). No countdown. */
@Composable
internal fun CreditShortCard(composer: ComposerViewModel, ui: ComposerViewModel.ShortUi, haptics: Haptics, onGetCredits: () -> Unit) {
    LaunchedEffect(ui) { haptics.play(DesignTokens.Haptic.Warning) }
    val title = pluralStringResource(R.plurals.create_confirm_short_title, ui.needed, ui.needed, ui.balance)
    Column(
        Modifier.fillMaxWidth().clip(RoundedCornerShape(Vmk.radius)).background(Vmk.colors.warningContainer).padding(Vmk.space.l).testTag("creditShort"),
        verticalArrangement = Arrangement.spacedBy(Vmk.space.s),
    ) {
        Text(title, style = MaterialTheme.typography.titleMedium.copy(fontFeatureSettings = "tnum"), color = Vmk.colors.text, modifier = Modifier.semantics { liveRegion = LiveRegionMode.Polite })
        Text(stringResource(R.string.create_confirm_short_body), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.text)
        Row(Modifier.fillMaxWidth().padding(top = Vmk.space.xs), horizontalArrangement = Arrangement.spacedBy(Vmk.space.s), verticalAlignment = Alignment.CenterVertically) {
            OutlinedButton(onClick = { composer.editAfterShort() }, modifier = Modifier.heightIn(min = 48.dp).testTag("shortEdit")) { Text(stringResource(R.string.create_confirm_short_edit), color = Vmk.colors.text) }
            Box(Modifier.weight(1f))
            PrimaryButton(stringResource(R.string.create_confirm_short_get), onGetCredits, Modifier.testTag("shortGetCredits"), fill = false)
        }
    }
}
