package com.videomk.app.ui

import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.runtime.setValue
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.videomk.app.core.WalletBucket
import java.text.DateFormat
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.testTagsAsResourceId
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.background
import androidx.compose.ui.draw.clip
import java.time.Duration
import java.time.Instant
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import com.videomk.app.R
import com.videomk.app.core.Txt
import java.util.Date

/**
 * Credits, as a sheet that answers the three questions a person has there: how many, when more arrive, and what the plan allows. The number, one line about the
 * next free credit (hidden when the server grants none), the plan with its limits, what is in the balance and when it ends, and the price rule in one line.
 * Nothing can be bought yet (`can_upgrade` is false): on the Free plan the plans are named as coming, and there is no button that leads nowhere. The rules are in [com.videomk.app.core.CreditsSheetModel] (R263).
 */
@OptIn(ExperimentalMaterial3Api::class, androidx.compose.ui.ExperimentalComposeUiApi::class)
@Composable
fun CreditsSheet(app: AppViewModel, onDismiss: () -> Unit, onOpenPlans: (() -> Unit)? = null, pending: com.videomk.app.core.PendingMarker? = null, onOpenPending: () -> Unit = {}) {
    val state by app.state.collectAsState()
    LaunchedEffect(Unit) { app.invalidateWallet(); app.refreshWallet() }   // R549: the plan is read from the server every time the sheet opens; the old one is never drawn meanwhile
    androidx.compose.material3.ModalBottomSheet(onDismissRequest = onDismiss, sheetState = androidx.compose.material3.rememberModalBottomSheetState(skipPartiallyExpanded = true), containerColor = Vmk.colors.surface, shape = androidx.compose.foundation.shape.RoundedCornerShape(topStart = Vmk.radii.sheet, topEnd = Vmk.radii.sheet)) {
        Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(horizontal = Vmk.space.sheet).navigationBarsPadding().padding(bottom = Vmk.space.xxl).semantics { if (com.videomk.app.BuildConfig.DEBUG) testTagsAsResourceId = true }.testTag("creditsSheet"), verticalArrangement = Arrangement.spacedBy(Vmk.space.l)) {
            SheetHeader(stringResource(R.string.wallet_title), onDismiss, closeTag = "creditsClose")
            val w = state.wallet
            if (w == null) { Box(Modifier.fillMaxWidth().heightIn(min = 120.dp), contentAlignment = Alignment.Center) { LiveRing(size = 28.dp) }; return@Column }
            // R263: one rule everywhere (the wallet's `unlimited`, in every build): the word, never the 999 the server keeps for older apps
            val m = com.videomk.app.core.CreditsSheetModel.of(w)
            // R545: a plan that is paid but not yet confirmed: say so right here (the plan row below still says the old plan until the server confirms)
            if (pending != null) PendingBanner(pending, onClick = onOpenPending)
            Row(Modifier.semantics(mergeDescendants = true) { contentDescription = m.heroSpoken }.testTag("balanceCard"), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
                Icon(Sym.Bolt, null, tint = Vmk.colors.primary, modifier = Modifier.size(32.dp))
                Text(m.heroValue, style = VmkType.hero, color = Vmk.colors.text, modifier = Modifier.testTag("balanceValue"))
                m.heroWord?.let { Text(it, style = MaterialTheme.typography.titleMedium, color = Vmk.colors.textSecondary, modifier = Modifier.padding(top = Vmk.space.l)) }
            }
            m.unlimitedLine?.let { Text(it, style = MaterialTheme.typography.bodyLarge, color = Vmk.colors.text, modifier = Modifier.testTag("unlimitedLine")) }
            // when more arrive: only when the server really grants a free credit
            w.nextFreeAt?.takeIf { m.showNextFree && w.nextFreeCredits > 0 }?.let { at ->
                Text(pluralStringResource(R.plurals.wallet_next_free_credit, w.nextFreeCredits, com.videomk.app.core.PlanText.freeCredit(at)), style = MaterialTheme.typography.bodyLarge, color = Vmk.colors.text, modifier = Modifier.testTag("nextFreeCredit"))
            }
            // free videos paused or not available: the server's own sentence
            w.plans.free?.takeIf { state.walletFresh && !m.unlimited && !it.available && it.message != null && w.balance == 0 }?.let { f ->
                Text(f.message!! + (f.resumesAt?.let { " " + stringResource(R.string.stop_resumes, com.videomk.app.core.PlanText.moment(it)) } ?: ""), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary, modifier = Modifier.testTag("freeMessage"))
            }
            VmkGroup(onSheet = true) {
                if (state.walletFresh && m.planLabel != null && m.planValue != null) VmkRow(m.planLabel, Modifier.testTag("planRow"), subtitle = m.planLimits, value = m.planValue)
                // what the balance is made of and when each part ends; never "no credits" above a balance (and none for an unlimited account)
                if (m.showBuckets) for (b in w.buckets.filter { it.remaining > 0 }) VmkRow(bucketTitle(b.kind), Modifier.testTag("bucketRow"), subtitle = expiry(b), value = "${b.remaining}")
            }
            // R280: the plans entry exists only when the server says Play billing is on (bundled default: off, the sheet is exactly as it was)
            // R549: never a dead end: where purchases are off the same row opens the read-only plans ("See plans")
            if (onOpenPlans != null && !m.unlimited) VmkGroup(onSheet = true) {
                if (com.videomk.app.core.PlansEntry.visible(state.purchases)) VmkRow(stringResource(R.string.pay_entry_title), Modifier.testTag("plansRow"), subtitle = stringResource(R.string.pay_entry_sub), trailing = Sym.ChevronRight, onClick = onOpenPlans)
                else VmkRow(stringResource(R.string.nudge_see_plans), Modifier.testTag("plansRow"), trailing = Sym.ChevronRight, onClick = onOpenPlans)
            }
            Text(m.explainer, style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary, modifier = Modifier.testTag("creditsExplainer"))
        }
    }
}

fun bucketTitle(k: WalletBucket.Kind): String = Txt.s(when (k) {
    WalletBucket.Kind.Daily -> R.string.wallet_bucket_daily
    WalletBucket.Kind.Signup -> R.string.wallet_bucket_signup
    WalletBucket.Kind.Paid -> R.string.wallet_bucket_paid
    WalletBucket.Kind.Refund -> R.string.wallet_bucket_refund
    WalletBucket.Kind.Plan -> R.string.wallet_bucket_plan
    WalletBucket.Kind.Other -> R.string.wallet_bucket_other
})

fun expiry(b: WalletBucket): String? {
    val d = b.expiresAt ?: return Txt.s(R.string.wallet_never_expire)
    if (b.kind == WalletBucket.Kind.Daily) return Txt.s(R.string.wallet_expire_tonight)
    return Txt.s(R.string.wallet_expire_on, DateFormat.getDateInstance(DateFormat.MEDIUM, Txt.locale).format(Date.from(d)))
}

