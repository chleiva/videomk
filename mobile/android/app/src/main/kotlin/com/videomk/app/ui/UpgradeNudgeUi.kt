package com.videomk.app.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.testTagsAsResourceId
import com.videomk.app.R
import com.videomk.app.core.Lengths
import com.videomk.app.core.PlanInfo
import com.videomk.app.core.PlansMode
import com.videomk.app.core.Txt
import com.videomk.app.core.UpgradeNudge
import com.videomk.app.core.UpgradeReason

/**
 * R543: the one dialog for every plan limit. Plain words ("You're on the Free plan. To ... you need to upgrade."), the lowest plan that includes it (the server's word), and two buttons:
 * Upgrade (or See plans where nothing can be bought on this stage) and Not now. Never colour alone, never a dead end.
 */
@Composable
fun UpgradeNudgeDialog(reason: UpgradeReason, currentPlanId: String?, mode: PlansMode, onUpgrade: () -> Unit, onNotNow: () -> Unit) {
    AlertDialog(
        onDismissRequest = onNotNow,
        modifier = Modifier.testTag("upgradeNudge"),
        title = { Text(stringResource(R.string.nudge_title)) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
                Text(UpgradeNudge.message(reason, currentPlanId), style = MaterialTheme.typography.bodyLarge, modifier = Modifier.testTag("nudgeMessage"))
                UpgradeNudge.lowestLine(reason)?.let { Text(it, style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary, modifier = Modifier.testTag("nudgeLowest")) }
            }
        },
        confirmButton = { TextButton(onClick = onUpgrade, modifier = Modifier.testTag("nudgeUpgrade")) { Text(UpgradeNudge.primaryLabel(mode)) } },
        dismissButton = { TextButton(onClick = onNotNow, modifier = Modifier.testTag("nudgeNotNow")) { Text(stringResource(R.string.nudge_not_now)) } },
    )
}

/**
 * R543: the plans, read-only, for a stage or a device where nothing can be bought yet. Names and what each plan includes (the server's own numbers); no price, no buy or subscribe button, and the honest
 * line "Subscriptions are not available yet." Terms and Privacy as in the buy sheet. Never an external payment link.
 */
@OptIn(ExperimentalMaterial3Api::class, androidx.compose.ui.ExperimentalComposeUiApi::class)
@Composable
fun PlansInfoSheet(catalog: List<PlanInfo>, currentPlanId: String?, onDismiss: () -> Unit) {
    val uri = LocalUriHandler.current
    androidx.compose.material3.ModalBottomSheet(onDismissRequest = onDismiss, sheetState = androidx.compose.material3.rememberModalBottomSheetState(skipPartiallyExpanded = true), containerColor = Vmk.colors.surface, shape = androidx.compose.foundation.shape.RoundedCornerShape(topStart = Vmk.radii.sheet, topEnd = Vmk.radii.sheet)) {
        Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(horizontal = Vmk.space.sheet).navigationBarsPadding().padding(bottom = Vmk.space.xxl).semantics { if (com.videomk.app.BuildConfig.DEBUG) testTagsAsResourceId = true }.testTag("plansInfoSheet"), verticalArrangement = Arrangement.spacedBy(Vmk.space.l)) {
            SheetHeader(stringResource(R.string.pay_title), onDismiss, closeTag = "plansInfoClose")
            Text(stringResource(R.string.nudge_not_yet), style = MaterialTheme.typography.titleMedium, color = Vmk.colors.text, modifier = Modifier.testTag("plansNotYet"))
            Text(stringResource(R.string.nudge_ro_intro), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary)
            VmkGroup(onSheet = true) {
                for (p in catalog) VmkRow(UpgradeNudge.planName(p.id) ?: p.name, Modifier.testTag("infoPlan_" + p.id), subtitle = PlanSummary.of(p), value = if (p.id == (currentPlanId ?: "free")) stringResource(R.string.pay_your_plan) else null)
            }
            androidx.compose.foundation.layout.Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
                TextAction(stringResource(R.string.pay_terms), { uri.openUri(Txt.s(R.string.settings_terms_url)) }, Modifier.testTag("infoTerms"))
                TextAction(stringResource(R.string.pay_privacy), { uri.openUri(Txt.s(R.string.consent_privacy_url)) }, Modifier.testTag("infoPrivacy"))
            }
        }
    }
}

/** One plan in a line: its own numbers from the server. */
object PlanSummary {
    fun of(p: PlanInfo): String? {
        val secs = p.maxSeconds ?: return null
        val photos = p.photosPerVideo ?: return null
        val res = p.resolutions.joinToString(", ") { if (it == "2160p") "4K" else it }
        val base = Txt.s(R.string.nudge_ro_limits, Lengths.short(secs / 60.0), photos, res)
        val extras = listOfNotNull(
            if (p.priorityQueue) Txt.s(R.string.nudge_extra_priority) else null,
            if (p.premiumLooks) Txt.s(R.string.nudge_extra_looks) else null,
            if (!p.watermarkForced) Txt.s(R.string.nudge_extra_no_watermark) else null,
        )
        return if (extras.isEmpty()) base else base + ". " + Txt.s(R.string.nudge_ro_extras, extras.joinToString(", "))
    }
}

/** R543: the call sites' one-liners. Each builds the reason from the capabilities (the lowest plan is the server's own `requires_plan`) and asks for the nudge. */
object Nudge {
    /** A plan refusal at Create (`CreateStop.Plan`): the kind follows the server's code, the lowest plan is its `requires_plan`. */
    fun stop(caps: com.videomk.app.core.Capabilities, stop: com.videomk.app.core.CreateStop.Plan) {
        val kind = com.videomk.app.core.LimitKind.of(stop.code)
        val reason = when (kind) {
            com.videomk.app.core.LimitKind.Photos -> UpgradeNudge.reasonFor(kind, caps.plans.plan, number = com.videomk.app.core.PhotoLimits.MAX_PHOTOS, requiresPlan = stop.requiresPlan)
            com.videomk.app.core.LimitKind.Length -> UpgradeNudge.reasonFor(kind, caps.plans.plan, text = caps.planMaxSeconds?.let { Lengths.short(it / 60.0) }, requiresPlan = stop.requiresPlan)
            else -> UpgradeNudge.reasonFor(kind, caps.plans.plan, requiresPlan = stop.requiresPlan)
        }
        com.videomk.app.core.UpgradeNudges.show(reason)
    }
    fun clips(caps: com.videomk.app.core.Capabilities, requiresPlan: String?) =
        com.videomk.app.core.UpgradeNudges.show(UpgradeNudge.reasonFor(com.videomk.app.core.LimitKind.VideoClips, caps.plans.plan, requiresPlan = requiresPlan))

    fun resolution(caps: com.videomk.app.core.Capabilities, r: com.videomk.app.core.ResolutionInfo) =
        com.videomk.app.core.UpgradeNudges.show(UpgradeNudge.reasonFor(com.videomk.app.core.LimitKind.Resolution, caps.plans.plan, text = if (r.id.lowercase() == "2160p") "4K" else r.label.ifBlank { r.id }, requiresPlan = r.requiresPlan))
    fun length(caps: com.videomk.app.core.Capabilities) =
        com.videomk.app.core.UpgradeNudges.show(UpgradeNudge.reasonFor(com.videomk.app.core.LimitKind.Length, caps.plans.plan, text = caps.planMaxSeconds?.let { Lengths.short(it / 60.0) }, requiresPlan = caps.longerPlan))
    fun watermark(caps: com.videomk.app.core.Capabilities, m: com.videomk.app.core.WatermarkChoice) =
        com.videomk.app.core.UpgradeNudges.show(UpgradeNudge.reasonFor(com.videomk.app.core.LimitKind.Watermark, caps.plans.plan, requiresPlan = m.requiresPlan))
}
