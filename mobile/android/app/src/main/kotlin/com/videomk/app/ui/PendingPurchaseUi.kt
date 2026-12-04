package com.videomk.app.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import com.videomk.app.R
import com.videomk.app.core.PendingMarker
import com.videomk.app.core.PendingPurchase
import com.videomk.app.core.PendingStage
import kotlinx.coroutines.delay

/*
 * R545: what the person sees while a purchase is paid but not yet confirmed by our server. One card, calm words, a spinner, "Check now" and "Close". Never a buy button while it shows. Credits are
 * never related to minutes here, and no other way to pay is named. Play policy: the price and renewal sentence stay on the plans screen, and the Manage subscription link (Play's own page) is here too.
 */

@Composable
private fun planLabel(m: PendingMarker): String? = m.plan?.let { stringResource(if (it == com.videomk.app.core.PayPlan.Pro) R.string.pay_plan_pro else R.string.pay_plan_max) }

/** The text lines for each stage; also what the tests read. */
@Composable
fun PendingCard(m: PendingMarker, busy: Boolean, onCheck: () -> Unit, onClose: () -> Unit, onManage: () -> Unit, modifier: Modifier = Modifier) {
    var now by remember { mutableLongStateOf(System.currentTimeMillis()) }
    LaunchedEffect(m) { while (true) { now = System.currentTimeMillis(); delay(5_000) } }   // the wording moves on by itself after a minute and after an hour
    val stage = PendingPurchase.stage(m, now)
    val plan = planLabel(m)
    val working = stringResource(R.string.pend_cd_working)
    Column(modifier.fillMaxWidth().clip(androidx.compose.foundation.shape.RoundedCornerShape(Vmk.radii.card)).background(Vmk.colors.surfaceRaised).padding(Vmk.space.l).semantics { liveRegion = LiveRegionMode.Polite }.testTag("pendingCard"), verticalArrangement = Arrangement.spacedBy(Vmk.space.m)) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Vmk.space.m)) {
            LiveRing(size = 28.dp, modifier = Modifier.semantics { contentDescription = working }.testTag("pendingSpinner"))
            Text(if (plan != null) stringResource(R.string.pend_title, plan) else stringResource(R.string.pend_title_plain), style = MaterialTheme.typography.titleMedium, color = Vmk.colors.text, modifier = Modifier.weight(1f).testTag("pendingTitle"))
        }
        Text(stringResource(if (stage == PendingStage.StoreWaiting) R.string.pend_store else R.string.pend_body), style = MaterialTheme.typography.bodyLarge, color = Vmk.colors.text, modifier = Modifier.testTag("pendingBody"))
        if (stage == PendingStage.Delayed || stage == PendingStage.NeedsHelp) Text(stringResource(R.string.pend_delayed), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary, modifier = Modifier.testTag("pendingDelayed"))
        if (stage == PendingStage.NeedsHelp) Text(stringResource(R.string.pend_help), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.text, modifier = Modifier.testTag("pendingHelp"))
        PrimaryButton(stringResource(R.string.pend_check), onCheck, Modifier.testTag("pendingCheck"), enabled = !busy)
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
            TextAction(stringResource(R.string.pend_close), onClose, Modifier.testTag("pendingClose"))
            TextAction(stringResource(R.string.pay_manage), onManage, Modifier.testTag("pendingManage"))
        }
    }
}

/** The line on the Credits sheet: tap opens the card. */
@Composable
fun PendingBanner(m: PendingMarker, onClick: () -> Unit, modifier: Modifier = Modifier) {
    val plan = planLabel(m)
    val text = if (plan != null) stringResource(R.string.pend_banner, plan) else stringResource(R.string.pend_banner_plain)
    Row(modifier.fillMaxWidth().clip(androidx.compose.foundation.shape.RoundedCornerShape(Vmk.radii.card)).background(Vmk.colors.surfaceRaised).clickable(role = androidx.compose.ui.semantics.Role.Button, onClick = onClick)
        .heightIn(min = Vmk.minTouch).padding(horizontal = Vmk.space.l, vertical = Vmk.space.s).testTag("pendingBanner"), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Vmk.space.m)) {
        LiveRing(size = 20.dp)
        Text(text, style = MaterialTheme.typography.bodyLarge, color = Vmk.colors.text, modifier = Modifier.weight(1f))
    }
}

/** A small pill next to the credit balance on the Videos screen. */
@Composable
fun PendingChip(onClick: () -> Unit, modifier: Modifier = Modifier) {
    val text = stringResource(R.string.pend_chip)
    Row(modifier.heightIn(min = Vmk.minTouch).clip(androidx.compose.foundation.shape.CircleShape).clickable(role = androidx.compose.ui.semantics.Role.Button, onClick = onClick).semantics(mergeDescendants = true) { contentDescription = text }.testTag("pendingChip"), verticalAlignment = Alignment.CenterVertically) {
        Row(Modifier.heightIn(min = Vmk.iconButton).clip(androidx.compose.foundation.shape.CircleShape).background(Vmk.colors.surfaceRaised).padding(horizontal = Vmk.space.m), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            LiveRing(size = 14.dp, stroke = 2.dp)
            Text(text, style = MaterialTheme.typography.labelMedium, color = Vmk.colors.textSecondary)
        }
    }
}
