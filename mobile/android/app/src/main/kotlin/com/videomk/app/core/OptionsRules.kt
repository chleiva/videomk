package com.videomk.app.core

/*
 * Look-aware Options (R197, docs/LOOK_AWARE_OPTIONS_DESIGN.md) and "Only use my media" (R194, docs/OWN_MEDIA_ONLY.md). Pure Kotlin, so every rule is unit-tested (LookAwareOptionsTest).
 *
 * The rule: a control that cannot change the video is not on the sheet (hidden, never greyed). What a look can show comes from the server (`looks.look.options[].honours`);
 * an older server that does not say shows both, as before. A choice that is hidden is kept (back on Real, Sunrise is still selected) but never sent: [forRequest] builds the
 * options of the request from what is visible. Terms: "Colors" is the colour theme (`theme`, Android's VideoLook), "Look" is Auto / Real / Whiteboard / Cartoon (LookChoice).
 */
object OptionsRules {
    const val COLORS = "colors"
    const val BACKGROUND = "background"

    /** The one quiet line that says why a control is missing, only where a person might look for it. */
    enum class Footnote { Whiteboard, Cartoon }

    /** Which sections the Options sheet has for the chosen look (the order of the sheet never changes). */
    data class Sections(val colors: Boolean, val background: Boolean, val footnote: Footnote? = null)

    /** What the chosen look can show. Without the picker (an older server) the sheet is what it always was: no Colors, and the Background as the server lists it. */
    fun honours(choice: LookChoice, caps: Capabilities): Set<String> = caps.lookPicker?.option(choice.look)?.honours ?: setOf(COLORS, BACKGROUND)

    /** [attached]: the person's own pictures or slides keep a still background, so the Background is never offered with them. */
    fun sections(choice: LookChoice, caps: Capabilities, attached: LookRules.Attached): Sections {
        val picker = caps.lookPicker != null
        val h = honours(choice, caps)
        val wishes = caps.looks?.wishes?.isNotEmpty() == true
        val colors = picker && COLORS in h
        val background = BACKGROUND in h && wishes && !attached.any
        val footnote = when {
            !picker -> null
            COLORS !in h && BACKGROUND !in h -> Footnote.Whiteboard
            COLORS in h && BACKGROUND !in h && wishes -> Footnote.Cartoon
            else -> null
        }
        return Sections(colors, background, footnote)
    }

    /** The Background chips for the chosen Colors: Auto shows every phrase; a colour shows the 3D looks that fit it and the ones that fit any (`theme` null). */
    fun fit(wishes: List<BackgroundWish>, colors: VideoLook?): List<BackgroundWish> = if (colors == null) wishes else wishes.filter { it.theme == null || it.theme == colors.wire }

    /** A tap on a Colors swatch. [reset] is true when the chosen Background does not fit the new Colors and went back to Auto (said aloud, shown on the chips). */
    data class Picked(val options: CreateOptions, val reset: Boolean)

    fun pickColors(o: CreateOptions, colors: VideoLook?, wishes: List<BackgroundWish>): Picked {
        val next = o.copy(look = colors)
        val chosen = o.backgroundWish?.let { say -> wishes.firstOrNull { it.say == say } } ?: return Picked(next, false)
        return if (chosen in fit(wishes, colors)) Picked(next, false) else Picked(next.copy(backgroundWish = null), true)
    }

    /** "Only use my media" has something to act on only when the person attached something of their own (photos, clips, library items); a presentation is not media. */
    fun ownMediaShown(attached: LookRules.Attached): Boolean = attached.photos

    /**
     * The options of the request: only what applies. `theme` goes only when Colors applies and is not Auto, the Background phrase only when Background applies, is not Auto and nothing of the
     * person's own is attached; `own_media_only` is sent explicitly (true or false) when the toggle was shown, and left out when nothing is attached. An older server without the picker is untouched.
     */
    fun forRequest(o0: CreateOptions, caps: Capabilities, attached: LookRules.Attached, ownMediaOnly: Boolean, video: Boolean = false, soundKept: Boolean = true, appLanguage: String = Txt.localeTag.take(2)): CreateOptions {
        val o = CreateExtras.sendReady(o0, caps, appLanguage)   // 4 Dec 2026: a voice of another language, a mood with music off, the brand switch without a brand: never sent
        val own = if (ownMediaShown(attached)) ownMediaOnly else null
        val v2 = V2Rules.sendReady(o.v2, o.lookChoice, caps.v2, attached.photos, video, soundKept)   // R363: a choice of the Video settings sheet that does not apply is never sent
        val backdrop = BackdropRules.normalized(o.backdrop, caps.backdrop)   // R485: a Background picture this server does not offer is never sent
        if (caps.lookPicker == null) return o.copy(ownMediaOnly = own, v2 = v2, backdrop = backdrop)
        val s = sections(o.lookChoice, caps, attached)
        return o.copy(look = o.look.takeIf { s.colors }, backgroundWish = o.backgroundWish.takeIf { s.background }, ownMediaOnly = own, v2 = v2, backdrop = backdrop)
    }
}
