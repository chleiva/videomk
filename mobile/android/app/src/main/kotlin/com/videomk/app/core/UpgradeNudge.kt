package com.videomk.app.core

import com.videomk.app.R
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

/*
 * R543: ONE way to tell a person that a plan limit stopped them, and to give a way on (docs/UPGRADE_NUDGE_R543.md).
 *
 * Rule (owner, 4 Dec 2026): whenever an account hits ANY limit of a paid plan, the app says plainly "You're on the Free plan. To <do this> you need to upgrade", names the lowest plan that unlocks it
 * (the server's `requires_plan`, never hard-coded here) and offers one button: "Upgrade" (Google Play plans) or, where nothing can be bought on this stage yet, "See plans" (a read-only view with the
 * honest line "Subscriptions are not available yet"). Never a buy button that cannot work. Credits are never related to minutes of video in this copy.
 */

/** What stopped the person. The wording of the sentence follows the kind. */
enum class LimitKind {
    Photos, Length, Resolution, VideoClips, PremiumLooks, Watermark, PriorityQueue, Storage, LibraryVideos, Dictation, CreateMore, Other;

    companion object {
        /** From a server refusal or quote issue code (`plan_photos`, `plan_length`, `plan_resolution`, `plan_video_upload`, `library_videos_full`...) or a locked feature name. */
        fun of(code: String?): LimitKind = when {
            code == null -> Other
            code.startsWith("free_") || code.contains("first_video") -> CreateMore
            code.contains("library_videos") -> LibraryVideos
            code.contains("photo") || code.contains("media") || code == "items" -> Photos
            code.contains("length") -> Length
            code.contains("resolution") -> Resolution
            code.contains("video_upload") || code.contains("clip") -> VideoClips
            code.contains("premium_look") || code == "looks" -> PremiumLooks
            code.contains("watermark") -> Watermark
            code.contains("priority") -> PriorityQueue
            code.contains("storage") -> Storage
            code.contains("dictation") || code.contains("stt") -> Dictation
            else -> Other
        }
    }
}

/**
 * A limit the person hit. [requiresPlan] is the id the server named (`pro`, `max`) or null when it named none. [number] is the plan's own number for the kind (photos and videos in one video);
 * [text] a ready value (a resolution label such as 4K, or a length such as 1 min).
 */
data class UpgradeReason(val kind: LimitKind, val requiresPlan: String? = null, val number: Int? = null, val text: String? = null)

/** Whether the plans can really be bought on this stage. */
enum class PlansMode { Buy, ReadOnly }

object UpgradeNudge {
    /** Google Play purchases are on for this stage (the server's `purchases.google` AND the pay address): Upgrade opens the buyable sheet. Otherwise See plans and the read-only view. */
    fun mode(p: PurchasesInfo): PlansMode = if (PlansEntry.visible(p)) PlansMode.Buy else PlansMode.ReadOnly

    /** Plan id to a display name: Free, Pro, Max. Unknown ids are capitalised, never dropped. */
    fun planName(id: String?): String? = when (id?.lowercase()) {
        null, "" -> null
        "free" -> Txt.s(R.string.pay_plan_free)
        "pro" -> Txt.s(R.string.pay_plan_pro)
        "max" -> Txt.s(R.string.pay_plan_max)
        else -> id.replaceFirstChar { it.uppercase() }
    }

    /** The "<do this>" half: what the person was trying to do. */
    fun action(r: UpgradeReason): String = when (r.kind) {
        LimitKind.Photos -> r.number?.let { Txt.s(R.string.nudge_do_photos, it) } ?: Txt.s(R.string.nudge_do_photos_plain)
        LimitKind.Length -> r.text?.let { Txt.s(R.string.nudge_do_length, it) } ?: Txt.s(R.string.nudge_do_length_plain)
        LimitKind.Resolution -> r.text?.let { Txt.s(R.string.nudge_do_resolution, it) } ?: Txt.s(R.string.nudge_do_resolution_plain)
        LimitKind.VideoClips -> Txt.s(R.string.nudge_do_clips)
        LimitKind.PremiumLooks -> Txt.s(R.string.nudge_do_looks)
        LimitKind.Watermark -> Txt.s(R.string.nudge_do_watermark)
        LimitKind.PriorityQueue -> Txt.s(R.string.nudge_do_priority)
        LimitKind.Storage -> Txt.s(R.string.nudge_do_storage)
        LimitKind.LibraryVideos -> Txt.s(R.string.nudge_do_library_videos)
        LimitKind.Dictation -> Txt.s(R.string.nudge_do_dictation)
        LimitKind.CreateMore -> Txt.s(R.string.nudge_do_create)
        LimitKind.Other -> Txt.s(R.string.nudge_do_other)
    }

    /** "You're on the Free plan. To use more than 30 photos and videos in one video you need to upgrade." */
    fun message(r: UpgradeReason, currentPlanId: String?): String =
        Txt.s(R.string.nudge_body, planName(currentPlanId) ?: Txt.s(R.string.pay_plan_free), action(r))

    /** "The Pro plan is the lowest that includes this." or null when the server named none. */
    fun lowestLine(r: UpgradeReason): String? = planName(r.requiresPlan)?.let { Txt.s(R.string.nudge_lowest, it) }

    fun primaryLabel(mode: PlansMode): String = Txt.s(if (mode == PlansMode.Buy) R.string.nudge_upgrade else R.string.nudge_see_plans)

    /** A reason from a locked feature of the plan (`plan.locked`): the lowest plan comes from the server. */
    fun fromLocked(f: LockedFeature, current: PlanInfo?): UpgradeReason = when (val kind = LimitKind.of(f.feature)) {
        LimitKind.Resolution -> UpgradeReason(kind, f.requiresPlan, text = if (f.value == "2160p") "4K" else f.value)
        LimitKind.Photos -> UpgradeReason(kind, f.requiresPlan, number = current?.photosPerVideo)
        else -> UpgradeReason(kind, f.requiresPlan)
    }

    /** The lowest plan that lifts [kind] for this plan (its own `locked` list), or null. */
    fun lockedPlan(plan: PlanInfo?, kind: LimitKind): String? = plan?.locked?.firstOrNull { LimitKind.of(it.feature) == kind }?.requiresPlan

    /** A reason for [kind] with the lowest plan taken from the capabilities' own list. */
    fun reasonFor(kind: LimitKind, plan: PlanInfo?, number: Int? = null, text: String? = null, requiresPlan: String? = null): UpgradeReason =
        UpgradeReason(kind, requiresPlan ?: lockedPlan(plan, kind), number, text)
}

/**
 * The one place any screen asks for the nudge (the same pattern as the undo bar): [show] from a composable or a view model; the host in Root draws the dialog and, on "Upgrade" or "See plans", the
 * plans sheet. [dismiss] on "Not now". Nothing is stored; one nudge at a time.
 */
object UpgradeNudges {
    /** What the plans can do on this stage right now (set by the host from the server's `purchases`): the label of every entry point (Upgrade or See plans). */
    @Volatile var mode: PlansMode = PlansMode.ReadOnly
    private val _current = MutableStateFlow<UpgradeReason?>(null)
    val current: StateFlow<UpgradeReason?> = _current.asStateFlow()
    fun show(reason: UpgradeReason) { _current.value = reason }
    fun dismiss() { _current.value = null }
}
