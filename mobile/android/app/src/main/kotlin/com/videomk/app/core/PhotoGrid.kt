package com.videomk.app.core

/**
 * R228 (owner bug, 29 Nov: 84 photos attached, "I cannot reach all the photos"): the strip draws EVERY attachment (it is a lazy row) and the counter opens the grid sheet of all of them.
 * R245: the strip, the counter row and the grid sheet read one list ([CreateAttach], ui/AttachUi.kt); what is left here is the cap.
 */
object PhotoGrid {
    /** The cap to show next to the counter: what the server says (the plan's photo cap, else its general one), or null while it has not said. Never a number of the app's own. */
    fun cap(caps: Capabilities): Int? = if (caps.fromServer) caps.planMaxPhotos ?: caps.maxPhotos else null
}
