package com.videomk.app.core

import com.videomk.app.R

/**
 * R263 (docs/USAGE_AND_CREDITS_SCREEN_DESIGN_2026-11-30.md section 6, Q0): what the Credits sheet says, as plain data so the rules are tested without a screen.
 * One rule for unlimited accounts (the wallet's own `unlimited` flag, in every build, the same fact the header chip shows): the word "Unlimited", never the 999 the server keeps for older apps.
 * A test account says "Account: Test", never a plan name nobody can buy; "coming soon" is only for the Free plan; the price sentence cannot go stale (it states no number).
 */
data class CreditsSheetModel(
    val unlimited: Boolean,
    /** The big line: "Unlimited" or the balance. */
    val heroValue: String,
    /** The word after the number ("credits"); null for unlimited (the hero is the word itself). */
    val heroWord: String?,
    /** What a screen reader says for the whole hero ("You have 12 credits" / "Unlimited credits"). */
    val heroSpoken: String,
    /** "Test account. Your videos don't use credits." for an unlimited account. */
    val unlimitedLine: String?,
    /** The row that names the plan, or "Account: Test"; null when the server sent no plan. */
    val planLabel: String?, val planValue: String?, val planLimits: String?,
    val showNextFree: Boolean, val showBuckets: Boolean,
    val explainer: String,
    /** "Pro and Max plans are coming soon." only on the Free plan while nothing can be bought. */
    val showComingSoon: Boolean,
) {
    companion object {
        fun of(w: WalletInfo): CreditsSheetModel {
            val unlimited = w.unlimited
            val plan = w.plans.plan
            val word = Txt.n(R.plurals.wallet_credit_word, w.balance)
            val value = if (unlimited) Txt.s(R.string.wallet_unlimited_word) else "${w.balance}"
            val limits = plan?.let { p ->
                listOfNotNull(
                    p.maxSeconds?.let { Txt.s(R.string.wallet_plan_longest, Lengths.short(it / 60.0)) },
                    p.resolutions.lastOrNull()?.let { if (it.lowercase() == "2160p") "4K" else it },
                    if (p.watermarkForced) Txt.s(R.string.wallet_plan_watermark) else null,
                ).joinToString(" · ").ifEmpty { null }
            }
            return CreditsSheetModel(
                unlimited = unlimited, heroValue = value, heroWord = if (unlimited) null else word,
                heroSpoken = if (unlimited) Txt.s(R.string.lib_unlimited_credits) else Txt.s(R.string.wallet_hero_desc, "$value $word"),
                unlimitedLine = if (unlimited) Txt.s(R.string.wallet_unlimited_line) else null,
                planLabel = plan?.let { Txt.s(if (it.testAccount || unlimited) R.string.wallet_account else R.string.wallet_plan) },
                planValue = plan?.let { if (it.testAccount || unlimited) Txt.s(R.string.wallet_account_test) else it.name },
                planLimits = limits,
                showNextFree = !unlimited, showBuckets = !unlimited,
                explainer = Txt.s(R.string.wallet_how_short),
                showComingSoon = !unlimited && plan != null && plan.isFree && !w.plans.canUpgrade,
            )
        }
    }
}
