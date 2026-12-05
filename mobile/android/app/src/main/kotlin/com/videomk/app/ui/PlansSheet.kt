package com.videomk.app.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.testTagsAsResourceId
import androidx.compose.ui.semantics.role
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.unit.dp
import com.videomk.app.R
import com.videomk.app.core.PayInterval
import com.videomk.app.core.CHANGE_FAILED
import com.videomk.app.core.PayPlan
import com.videomk.app.core.PlansController
import com.videomk.app.core.PlansPhase
import com.videomk.app.core.PlansUiState
import com.videomk.app.core.PurchaseFlow
import com.videomk.app.core.StoreProduct
import com.videomk.app.core.Txt
import kotlinx.coroutines.launch

/**
 * The plans screen of Google Play billing (R280, design 4.1 and 4.2). A sheet from the Credits sheet, only when the server says Play billing is on. Free is shown as the current state, never as a
 * purchase; Monthly or Yearly; Pro and Max with Play's own price (the full price is the large one; a yearly plan's month is small and quiet); one primary button; the renewal sentence; Check my
 * purchases; Manage subscription (Play's own page); Terms and Privacy. No timers, no urgency, no pre-ticked upsell, a close button that is always there. Every state has words and a way on.
 */
@OptIn(ExperimentalMaterial3Api::class, androidx.compose.ui.ExperimentalComposeUiApi::class)
@Composable
fun PlansSheet(controller: PlansController, currentPlanId: String?, onDismiss: () -> Unit, catalog: List<com.videomk.app.core.PlanInfo> = emptyList()) {
    val s by controller.state.collectAsState()
    val scope = rememberCoroutineScope()
    val uri = LocalUriHandler.current
    LaunchedEffect(controller) { controller.load() }
    androidx.compose.material3.ModalBottomSheet(onDismissRequest = onDismiss, sheetState = androidx.compose.material3.rememberModalBottomSheetState(skipPartiallyExpanded = true), containerColor = Vmk.colors.surface, shape = androidx.compose.foundation.shape.RoundedCornerShape(topStart = Vmk.radii.sheet, topEnd = Vmk.radii.sheet)) {
        Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(horizontal = Vmk.space.sheet).navigationBarsPadding().padding(bottom = Vmk.space.xxl).semantics { if (com.videomk.app.BuildConfig.DEBUG) testTagsAsResourceId = true }.testTag("plansSheet"), verticalArrangement = Arrangement.spacedBy(Vmk.space.l)) {
            SheetHeader(stringResource(R.string.pay_title), onDismiss, closeTag = "plansClose")
            // R545: a purchase that is paid but not confirmed yet: only the waiting card, never a plan list or a buy button (nothing can be bought twice)
            val waiting = s.pending
            if (waiting != null) PendingCard(waiting, busy = s.busy, onCheck = { scope.launch { controller.checkNow(manual = true) } }, onClose = onDismiss, onManage = { uri.openUri(controller.manageUri()) })
            else FlowMessage(s.flow, onDismiss = { controller.dismissMessage() }, onRestore = { scope.launch { controller.restore() } })
            if (waiting == null) when (s.phase) {
                PlansPhase.Loading -> Box(Modifier.fillMaxWidth().heightIn(min = 120.dp).semantics { contentDescription = Txt.s(R.string.pay_loading) }, contentAlignment = Alignment.Center) { LiveRing(size = 28.dp) }
                // R543: when nothing can be bought here (no Play on this device, the server switched purchases off, or Play gave no price) the plans are still shown, read-only, with the honest line: never a buy button that cannot work
                PlansPhase.Unavailable -> { Note(stringResource(R.string.pay_unavailable), "plansUnavailable"); ReadOnlyPlans(catalog, currentPlanId) }
                PlansPhase.Off -> { Note(stringResource(R.string.nudge_not_yet), "plansUnavailable"); ReadOnlyPlans(catalog, currentPlanId) }
                PlansPhase.PricesFailed -> { Note(stringResource(R.string.pay_prices_failed), "plansPricesFailed"); TextAction(stringResource(R.string.pay_try_again), { scope.launch { controller.load() } }, Modifier.testTag("plansRetry")); ReadOnlyPlans(catalog, currentPlanId) }
                PlansPhase.Elsewhere -> Note(stringResource(R.string.pay_elsewhere), "plansElsewhere")
                PlansPhase.Ready -> Ready(s, currentPlanId, controller, scope, uri::openUri)
            }
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
                TextAction(stringResource(R.string.pay_terms), { uri.openUri(Txt.s(R.string.settings_terms_url)) }, Modifier.testTag("plansTerms"))
                TextAction(stringResource(R.string.pay_privacy), { uri.openUri(Txt.s(R.string.consent_privacy_url)) }, Modifier.testTag("plansPrivacy"))
            }
        }
    }
}

@Composable
private fun ReadOnlyPlans(catalog: List<com.videomk.app.core.PlanInfo>, currentPlanId: String?) {
    if (catalog.isEmpty()) return
    VmkGroup(onSheet = true) {
        for (p in catalog) VmkRow(com.videomk.app.core.UpgradeNudge.planName(p.id) ?: p.name, Modifier.testTag("infoPlan_" + p.id), subtitle = PlanSummary.of(p), value = if (p.id == (currentPlanId ?: "free")) stringResource(R.string.pay_your_plan) else null)
    }
}

@Composable
private fun Note(text: String, tag: String) = Text(text, style = MaterialTheme.typography.bodyLarge, color = Vmk.colors.text, modifier = Modifier.testTag(tag))

/** The one line about what is happening (a polite live region, so a screen reader hears it): never colour alone, never a dead end. */
@Composable
private fun FlowMessage(flow: PurchaseFlow, onDismiss: () -> Unit, onRestore: () -> Unit) {
    val text: String? = when (flow) {
        PurchaseFlow.Idle -> null
        PurchaseFlow.Verifying -> stringResource(R.string.pay_verifying)
        PurchaseFlow.Pending -> stringResource(R.string.pay_pending)
        PurchaseFlow.Finishing -> stringResource(R.string.pay_finishing)
        is PurchaseFlow.Done -> PayPlan.of(flow.planId)?.let { stringResource(R.string.pay_done, planName(it)) } ?: stringResource(R.string.pay_done_plain)
        is PurchaseFlow.Failed -> stringResource(when (flow.code) { "belongs_to_another_account" -> R.string.pay_other_account; CHANGE_FAILED -> R.string.pay_change_failed; else -> R.string.pay_failed })
        PurchaseFlow.NothingFound -> stringResource(R.string.pay_nothing_found)
    }
    if (text == null) return
    Column(Modifier.fillMaxWidth().semantics { liveRegion = LiveRegionMode.Polite }.testTag("plansMessage"), verticalArrangement = Arrangement.spacedBy(Vmk.space.xs)) {
        Text(text, style = MaterialTheme.typography.bodyLarge, color = Vmk.colors.text)
        if (flow is PurchaseFlow.Failed && flow.code != "belongs_to_another_account" && flow.code != CHANGE_FAILED) TextAction(stringResource(R.string.pay_try_again), onRestore, Modifier.testTag("plansMessageRetry"))
        if (flow is PurchaseFlow.Done || flow is PurchaseFlow.NothingFound || (flow is PurchaseFlow.Failed && (flow.code == "belongs_to_another_account" || flow.code == CHANGE_FAILED))) TextAction(stringResource(R.string.pay_dismiss), onDismiss, Modifier.testTag("plansMessageDismiss"))
    }
}

@Composable
private fun planName(p: PayPlan): String = stringResource(if (p == PayPlan.Pro) R.string.pay_plan_pro else R.string.pay_plan_max)

@Composable
private fun Ready(s: PlansUiState, currentPlanId: String?, c: PlansController, scope: kotlinx.coroutines.CoroutineScope, open: (String) -> Unit) {
    Column(verticalArrangement = Arrangement.spacedBy(Vmk.space.l)) {
        Row(Modifier.fillMaxWidth().selectableGroup().clip(androidx.compose.foundation.shape.RoundedCornerShape(Vmk.radii.card)).background(Vmk.colors.surfaceRaised).padding(Vmk.space.xs), horizontalArrangement = Arrangement.spacedBy(Vmk.space.xs)) {
            for (i in PayInterval.entries) {
                val on = s.interval == i
                Box(Modifier.weight(1f).heightIn(min = Vmk.minTouch).clip(androidx.compose.foundation.shape.RoundedCornerShape(Vmk.radii.card)).background(if (on) Vmk.colors.surface3 else Vmk.colors.surfaceRaised)
                    .selectable(selected = on, role = Role.RadioButton, onClick = { c.selectInterval(i) }).testTag(if (i == PayInterval.Monthly) "plansMonthly" else "plansYearly"), contentAlignment = Alignment.Center) {
                    Text(stringResource(if (i == PayInterval.Monthly) R.string.pay_interval_monthly else R.string.pay_interval_yearly), style = MaterialTheme.typography.titleSmall, color = if (on) Vmk.colors.text else Vmk.colors.textSecondary)
                }
            }
        }
        VmkGroup(onSheet = true) {
            // Free is the current state, never something to buy
            VmkRow(stringResource(R.string.pay_plan_free), Modifier.testTag("planFree"), subtitle = stringResource(R.string.pay_free_includes), value = if (s.current == null && (currentPlanId == null || currentPlanId == "free")) stringResource(R.string.pay_your_plan) else null)
            for (p in PayPlan.entries) PlanChoice(p, s, onSelect = { c.selectPlan(p) })
        }
        Text(stringResource(R.string.pay_includes), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary, modifier = Modifier.testTag("plansIncludes"))
        val name = planName(s.selected)
        val label = when { s.isCurrentSelection -> stringResource(R.string.pay_button_current); s.current != null -> stringResource(R.string.pay_button_change, name); else -> stringResource(R.string.pay_button_choose, name) }
        PrimaryButton(label, { scope.launch { c.buy() } }, Modifier.testTag("plansBuy"), enabled = s.canBuy)
        Text(stringResource(if (s.interval == PayInterval.Yearly) R.string.pay_renews_year else R.string.pay_renews_month), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, modifier = Modifier.testTag("plansRenewal"))
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
            TextAction(stringResource(R.string.pay_restore), { scope.launch { c.restore() } }, Modifier.testTag("plansRestore"), enabled = !s.busy)
            if (s.current != null) TextAction(stringResource(R.string.pay_manage), { open(c.manageUri()) }, Modifier.testTag("plansManage"))
        }
    }
}

/** One selectable plan row: the name, Play's full price (large), and for a yearly plan the month in small quiet text. A row without a price from Play is not offered at all. */
@Composable
private fun PlanChoice(p: PayPlan, s: PlansUiState, onSelect: () -> Unit) {
    val product: StoreProduct = s.product(p) ?: return
    val on = s.selected == p
    val name = planName(p)
    val full = stringResource(if (s.interval == PayInterval.Yearly) R.string.pay_price_year else R.string.pay_price_month, product.formattedPrice)
    val month = product.perMonth(Txt.locale)?.let { stringResource(R.string.pay_price_year_per_month, it) }
    val spoken = stringResource(R.string.pay_cd_row, name, listOfNotNull(full, month).joinToString(", ")) + if (on) ", " + stringResource(R.string.pay_cd_selected, "").trim(' ', ',') else ""
    Row(Modifier.fillMaxWidth().heightIn(min = 64.dp).selectable(selected = on, role = Role.RadioButton, onClick = onSelect).semantics(mergeDescendants = true) { contentDescription = spoken }.padding(horizontal = Vmk.space.l, vertical = Vmk.space.s).testTag("plan_" + p.id),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Vmk.space.m)) {
        RadioButton(selected = on, onClick = null)
        Column(Modifier.weight(1f)) {
            Text(name, style = MaterialTheme.typography.titleMedium, color = Vmk.colors.text)
            if (s.current?.first == p) Text(stringResource(R.string.pay_your_plan), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary)
        }
        Column(horizontalAlignment = Alignment.End) {
            Text(full, style = MaterialTheme.typography.titleMedium, color = Vmk.colors.text)
            if (month != null) Text(month, style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary)
        }
    }
}
