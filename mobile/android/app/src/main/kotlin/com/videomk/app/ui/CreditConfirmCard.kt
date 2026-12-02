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
        Text(
            if (paused) stringResource(R.string.create_confirm_paused) else stringResource(R.string.create_confirm_starts_in, state.secondsLeft.coerceAtLeast(1)),
            style = MaterialTheme.typography.bodySmall.copy(fontFeatureSettings = "tnum"), color = Vmk.colors.textSecondary,
            modifier = Modifier.clearAndSetSemantics { }.testTag("confirmSub"),
        )
        if (ui.assistive) Text(stringResource(R.string.create_confirm_sr_hint, state.totalMs.toInt() / 1000), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary)
        if (!reduced) ConfirmBar(state.drained)   // no bar at all with reduced motion: the number is the information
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
