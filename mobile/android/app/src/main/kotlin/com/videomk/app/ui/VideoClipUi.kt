package com.videomk.app.ui

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.testTagsAsResourceId
import androidx.compose.ui.unit.DpOffset
import androidx.compose.ui.unit.dp
import com.videomk.app.R
import com.videomk.app.core.AttachMenu
import com.videomk.app.core.VideoEntry
import com.videomk.app.core.VideoUploadCaps

/** Why the phone row says something under its label: a rule of the account that still applies to videos (paused, today's count, plan), and nothing about how many seconds. Photos always work. */
@Composable
internal fun phoneReason(entry: VideoEntry, caps: VideoUploadCaps?): String? = when (entry) {
    is VideoEntry.Disabled -> when (entry.reason) {
        VideoEntry.Reason.Paused -> stringResource(R.string.vclip_reason_paused)
        VideoEntry.Reason.DailyLimit -> stringResource(R.string.vclip_reason_daily)
        VideoEntry.Reason.RequiresPlan -> stringResource(R.string.vclip_reason_plan, entry.plan?.replaceFirstChar { it.uppercase() } ?: "")
        VideoEntry.Reason.VideoFull -> (caps?.clipsPerVideo ?: 2).let { pluralStringResource(R.plurals.vclip_reason_full, it, it) }
    }
    VideoEntry.Unknown -> stringResource(R.string.caps_loading)   // R209: not loaded is not "off"
    else -> null
}

/**
 * The attach menu (spec 3.3, R511 names): "Photos and videos" (the photo picker, photos and videos together), "Documents" (the file picker, only where presentations or texts are offered, R371;
 * photos and videos picked there still go in) and "My VideoMK media" (photos and videos together). It is a popup in its own layer: its bottom edge is 8 dp above the attach button, it starts at the button's start edge and is at least 272 dp wide. Offline the library row is greyed with
 * "Needs a connection"; when the total is reached both rows are greyed with "Full: 500 of 500" (a row is never hidden). At large text (or where it would not fit) the same two rows are a bottom sheet.
 */
@OptIn(ExperimentalMaterial3Api::class, androidx.compose.ui.ExperimentalComposeUiApi::class)
@Composable
internal fun AttachMenuPopup(
    open: Boolean, onDismiss: () -> Unit, asSheet: Boolean, offline: Boolean, total: Int, cap: Int, phoneReason: String?, onPhone: () -> Unit, onLibrary: () -> Unit, filesOffered: Boolean = false, onFiles: () -> Unit = {},
    docsHint: Int? = null,
) {
    if (!open) return
    val full = total >= cap
    val fullText = stringResource(R.string.cx_menu_full, total, cap)
    val phoneLabel = stringResource(R.string.cx_menu_phone)
    val libraryLabel = stringResource(R.string.cx_menu_library)
    val libraryReason = if (full) fullText else if (offline) stringResource(R.string.cx_menu_offline) else null
    val phoneSub = if (full) fullText else phoneReason
    val rows: @Composable () -> Unit = {
        for (item in AttachMenu.items(filesOffered)) when (item) {
            AttachMenu.Item.FromPhone -> VmkMenuItem(
                phoneLabel, Sym.Image, Modifier.semantics { contentDescription = if (phoneSub != null) "$phoneLabel. $phoneSub" else phoneLabel }.testTag(item.tag),
                enabled = !full, subtitle = phoneSub, onClick = onPhone,
            )
            AttachMenu.Item.Files -> {
                val filesLabel = stringResource(R.string.cx_menu_files)
                val filesSub = if (full) fullText else docsHint?.let { stringResource(it) }
                VmkMenuItem(filesLabel, Sym.TextSnippet, Modifier.semantics { contentDescription = if (filesSub != null) "$filesLabel. $filesSub" else filesLabel }.testTag(item.tag), enabled = !full, subtitle = filesSub, onClick = onFiles)
            }
            AttachMenu.Item.FromVideoMK -> VmkMenuItem(
                libraryLabel, Sym.PhotoLibrary, Modifier.semantics { contentDescription = if (libraryReason != null) "$libraryLabel. $libraryReason" else libraryLabel }.testTag(item.tag),
                enabled = !full && !offline, subtitle = libraryReason, onClick = onLibrary,
            )
        }
    }
    if (asSheet) {
        ModalBottomSheet(onDismissRequest = onDismiss, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true), shape = RoundedCornerShape(topStart = Vmk.radii.sheet, topEnd = Vmk.radii.sheet), containerColor = Vmk.colors.surface) {
            Column(Modifier.navigationBarsPadding().padding(bottom = 16.dp).semantics { if (com.videomk.app.BuildConfig.DEBUG) testTagsAsResourceId = true }.testTag("attachSheet")) { rows() }
        }
    } else {
        AnchoredAbove(onDismiss) { Column(Modifier.widthIn(min = 272.dp).padding(vertical = 8.dp)) { rows() } }
    }
}


/**
 * A menu surface in its own popup layer, placed by our own rule so the geometry never depends on the platform's flip logic: its bottom edge is exactly 8 dp above the top of its anchor (the attach
 * button), its start edge is the anchor's start edge (the end edge in a right-to-left language), and it never leaves the window. Back and a tap outside dismiss it.
 */
@Composable
private fun AnchoredAbove(onDismiss: () -> Unit, content: @Composable () -> Unit) {
    val gap = with(androidx.compose.ui.platform.LocalDensity.current) { 8.dp.roundToPx() }
    val provider = remember(gap) {
        object : androidx.compose.ui.window.PopupPositionProvider {
            override fun calculatePosition(anchorBounds: androidx.compose.ui.unit.IntRect, windowSize: androidx.compose.ui.unit.IntSize, layoutDirection: androidx.compose.ui.unit.LayoutDirection, popupContentSize: androidx.compose.ui.unit.IntSize): androidx.compose.ui.unit.IntOffset {
                val x = if (layoutDirection == androidx.compose.ui.unit.LayoutDirection.Ltr) anchorBounds.left else anchorBounds.right - popupContentSize.width
                return androidx.compose.ui.unit.IntOffset(x.coerceIn(0, maxOf(0, windowSize.width - popupContentSize.width)), (anchorBounds.top - gap - popupContentSize.height).coerceAtLeast(0))
            }
        }
    }
    androidx.compose.ui.window.Popup(provider, onDismissRequest = onDismiss, properties = androidx.compose.ui.window.PopupProperties(focusable = true)) {
        androidx.compose.material3.Surface(
            shape = RoundedCornerShape(Vmk.radii.card), color = VmkMenuStyle.container(), shadowElevation = 8.dp, border = VmkMenuStyle.border(), modifier = Modifier.testTag("attachMenu"),
        ) { content() }
    }
}
