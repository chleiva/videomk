package com.videomk.app.ui

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.SegmentedButton
import androidx.compose.material3.SegmentedButtonDefaults
import androidx.compose.material3.SingleChoiceSegmentedButtonRow
import androidx.compose.material3.Text
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.collectionInfo
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.testTagsAsResourceId
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import com.videomk.app.R
import com.videomk.app.core.AttachedItem
import com.videomk.app.core.CreateAttach
import com.videomk.app.core.GridSelection
import com.videomk.app.core.ItemOrigin
import com.videomk.app.core.ItemState
import com.videomk.app.core.MediaPhoto
import com.videomk.app.core.VideoLabels

/** The pictures behind the tiles, looked up once per composition (up to 500 items: a lookup per tile would be a scan per tile). */
internal class ThumbSources(val phone: Map<String, Bitmap?>, val library: Map<String, MediaPhoto>, val clips: Map<String, ByteArray?>, val wholes: Map<String, String?> = emptyMap()) {
    companion object {
        fun of(c: ComposerViewModel) = ThumbSources(
            c.photos.toList().associate { it.id to it.thumbnail }, c.library.toList().associateBy { it.id }, c.clips.associate { it.id to it.thumb },
            c.wholeItems.associate { it.id to it.poster },   // R253: the phone's own poster frame of a video that goes up whole
        )
    }
}

/**
 * One attached photo or video, drawn the same in the strip (64 dp) and in the grid sheet: the picture, a play glyph and the length on a video, and the state of the item exactly as the spec says:
 * a 4 dp bar along the bottom while it is on its way, a dimmed tile while it waits, a red ring and "!" when it did not upload. [selected] null = not in selection mode (no circle drawn).
 */
@OptIn(ExperimentalFoundationApi::class)
@Composable
internal fun ItemTile(
    item: AttachedItem, src: ThumbSources, index: Int, total: Int, modifier: Modifier = Modifier, selected: Boolean? = null,
    onClick: () -> Unit = {}, onLongClick: (() -> Unit)? = null, radius: Dp = 12.dp, tag: String = "itemTile",
) {
    val shape = RoundedCornerShape(radius)
    val desc = CreateAttach.describe(item, index, total, selected)
    val failed = item.state is ItemState.Failed
    val dim = item.state is ItemState.Waiting || item.state is ItemState.Held || failed
    Box(
        modifier.clip(shape).background(Vmk.colors.surface3)
            .then(if (failed) Modifier.border(2.dp, Vmk.colors.danger, shape) else Modifier)
            .combinedClickable(role = Role.Button, onClick = onClick, onLongClick = onLongClick)
            .semantics { contentDescription = desc; if (selected != null) this.selected = selected }.testTag(tag),
    ) {
        when (item.origin) {
            ItemOrigin.PhonePhoto -> src.phone[item.id]?.let { Image(it.asImageBitmap(), null, contentScale = ContentScale.Crop, modifier = Modifier.fillMaxSize()) }
            ItemOrigin.LibraryPhoto, ItemOrigin.LibraryVideo -> src.library[item.id]?.let { PhotoThumb(it, Modifier.fillMaxSize()) }
            ItemOrigin.PhoneVideo -> {
                val bytes = src.clips[item.id]
                val posterPath = src.wholes[item.id]
                val bmp = remember(bytes, posterPath) { bytes?.let { runCatching { BitmapFactory.decodeByteArray(it, 0, it.size) }.getOrNull() } ?: posterPath?.let { runCatching { BitmapFactory.decodeFile(it) }.getOrNull() } }
                if (bmp != null) Image(bmp.asImageBitmap(), null, contentScale = ContentScale.Crop, modifier = Modifier.fillMaxSize())
            }
        }
        if (dim) Box(Modifier.fillMaxSize().background(Color.Black.copy(alpha = if (failed) 0.5f else 0.4f)))
        if (item.isVideo) {
            // play glyph and the length on a 62% black badge (white on it is above 4.5:1)
            Row(
                Modifier.align(Alignment.BottomStart).padding(4.dp).clip(RoundedCornerShape(50)).background(Color.Black.copy(alpha = 0.62f)).padding(horizontal = 6.dp, vertical = 2.dp).clearAndSetSemantics { },
                verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(3.dp),
            ) {
                Icon(Sym.PlayArrow, null, tint = Color.White, modifier = Modifier.size(11.dp))
                item.seconds?.let { Text(VideoLabels.duration(it), style = MaterialTheme.typography.labelSmall, color = Color.White, maxLines = 1, softWrap = false) }
            }
        }
        when (val st = item.state) {
            // a photo on its way has no honest percent (a small file): the bar is drawn full and still; a video shows its real share
            is ItemState.Sending -> Box(Modifier.align(Alignment.BottomStart).fillMaxWidth().size(width = Dp.Unspecified, height = 4.dp).background(Color.Black.copy(alpha = 0.35f)).clearAndSetSemantics { }) {
                Box(Modifier.fillMaxWidth(if (st.percent < 0) 1f else st.percent / 100f).fillMaxHeight().background(Vmk.colors.primary.copy(alpha = if (st.percent < 0) 0.7f else 1f)))
            }
            is ItemState.Held -> Icon(if (st.wifi) Sym.WifiOff else Sym.CloudOff, null, tint = Color.White.copy(alpha = 0.92f), modifier = Modifier.align(Alignment.Center).size(22.dp).clearAndSetSemantics { })
            // R435: a smaller copy is being made first: the same bar, the copy's share of the way
            is ItemState.Preparing -> Box(Modifier.align(Alignment.BottomStart).fillMaxWidth().size(width = Dp.Unspecified, height = 4.dp).background(Color.Black.copy(alpha = 0.35f)).clearAndSetSemantics { }) {
                Box(Modifier.fillMaxWidth(st.percent.coerceIn(0, 100) / 100f).fillMaxHeight().background(Vmk.colors.primary))
            }
            ItemState.Waiting -> Icon(Sym.HourglassTop, null, tint = Color.White.copy(alpha = 0.92f), modifier = Modifier.align(Alignment.Center).size(22.dp).clearAndSetSemantics { })
            is ItemState.Failed -> Box(Modifier.align(Alignment.Center).size(26.dp).clip(CircleShape).background(Vmk.colors.danger).clearAndSetSemantics { }, contentAlignment = Alignment.Center) {
                Text("!", style = MaterialTheme.typography.labelLarge.copy(fontWeight = FontWeight.Bold), color = Color.White)
            }
            ItemState.Ready -> Unit
        }
        if (selected != null) {
            val ring = if (selected) Vmk.colors.primary else Color.White
            Box(Modifier.align(Alignment.TopEnd).padding(6.dp).size(24.dp).clip(CircleShape).background(if (selected) Vmk.colors.primary else Color.Black.copy(alpha = 0.3f)).border(2.dp, ring, CircleShape).clearAndSetSemantics { }, contentAlignment = Alignment.Center) {
                if (selected) Icon(Sym.Check, null, tint = Vmk.colors.onPrimary, modifier = Modifier.size(15.dp))
            }
        }
    }
}

/** The strip of 64 dp tiles in the order added, with "+" at the end. A lazy row keyed by item id: 500 tiles cost no more than a screenful. A phone photo needs no tap; a video opens its sheet; a failed one tries again. */
@Composable
internal fun AttachedStrip(composer: ComposerViewModel, items: List<AttachedItem>, locked: Boolean, onTile: (AttachedItem) -> Unit, onAdd: () -> Unit, modifier: Modifier = Modifier, tile: androidx.compose.ui.unit.Dp = 64.dp) {
    val src = ThumbSources.of(composer)
    val counts = CreateAttach.counts(items)
    val strip = stringResource(R.string.cx_strip_a11y, CreateAttach.counterText(counts) ?: "")
    LazyRow(
        modifier.fillMaxWidth().semantics { contentDescription = strip; collectionInfo = androidx.compose.ui.semantics.CollectionInfo(1, items.size) }.testTag("photoStrip"),
        horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically,
    ) {
        items(items, key = { it.id }) { item ->
            val i = items.indexOf(item).coerceAtLeast(0)
            ItemTile(item, src, i, items.size, Modifier.size(tile), onClick = { onTile(item) }, tag = if (item.isVideo) "clipTile" else "attachedPhoto")
        }
        if (!locked) item(key = "add") {
            val add = stringResource(R.string.create_add_photos)
            Box(Modifier.size(maxOf(tile, 44.dp)).clip(RoundedCornerShape(12.dp)).background(Vmk.colors.surfaceRaised).clickable(role = Role.Button, onClickLabel = add, onClick = onAdd).semantics { contentDescription = add }.testTag("stripAdd"), contentAlignment = Alignment.Center) {
                Icon(Sym.AddPhotoAlternate, null, tint = Vmk.colors.primary)
            }
        }
    }
}

/** The status words of the counter row ("Uploading 61%", "Preparing 3 of 40", "2 didn't upload"). */
@Composable
internal fun statusText(s: CreateAttach.Status): String? = when (s) {
    CreateAttach.Status.None -> null
    is CreateAttach.Status.Uploading -> stringResource(R.string.cx_up_progress, s.percent)
    CreateAttach.Status.WaitingWifi -> stringResource(R.string.cx_up_wifi)
    CreateAttach.Status.WaitingConnection -> stringResource(R.string.cx_up_offline)
    is CreateAttach.Status.Preparing -> stringResource(R.string.cx_up_preparing, minOf(s.done + 1, s.total), s.total)
    is CreateAttach.Status.Failed -> pluralStringResource(R.plurals.cx_up_failed, s.count, s.count)
}

/**
 * The counter row (spec 3.5): ONE counter that opens the grid sheet ("75 photos · 22 videos ›", from 90% of the cap "460 of 500", at the cap "500 of 500 · Full"), at most ONE quiet status after it and
 * at most ONE trailing action. Nothing else is ever added to this row. The status is a polite live region, announced at 25, 50, 75 and 100% and when it changes, never at every percent.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun AttachCounterRow(
    counts: CreateAttach.Counts, cap: Int?, status: CreateAttach.Status, trailing: CreateAttach.Trailing, onOpenGrid: () -> Unit, onRetry: () -> Unit, onTrim: () -> Unit, modifier: Modifier = Modifier, onMobileData: () -> Unit = {},
) {
    val counter = CreateAttach.capText(counts.total, cap) ?: CreateAttach.counterText(counts)
    val spoken = stringResource(R.string.cx_count_a11y, CreateAttach.counterText(counts) ?: "")
    val st = statusText(status)
    val view = LocalView.current
    // announce on a state change or when the progress crosses 25, 50, 75, 100 (never at every percent)
    val bucket = when (status) { is CreateAttach.Status.Uploading -> status.percent / 25; else -> -1 }
    val kind = status::class
    LaunchedEffect(kind, bucket, (status as? CreateAttach.Status.Failed)?.count) { if (st != null) view.announceForAccessibility(st) }
    FlowRow(modifier.fillMaxWidth().testTag("attachCounterRow"), verticalArrangement = Arrangement.Center, itemVerticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(4.dp)) {
        if (counter != null) Row(
            Modifier.heightIn(min = Vmk.minTouch).clip(CircleShape).clickable(role = Role.Button, onClickLabel = spoken, onClick = onOpenGrid).semantics { contentDescription = spoken }.padding(horizontal = 2.dp).testTag("photosNote"),
            verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(2.dp),
        ) {
            Text(counter, style = MaterialTheme.typography.labelLarge, color = Vmk.colors.primary)
            // the chevron mirrors in a right-to-left language (spec section 4)
            val rtl = androidx.compose.ui.platform.LocalLayoutDirection.current == androidx.compose.ui.unit.LayoutDirection.Rtl
            Icon(Sym.ChevronRight, null, tint = Vmk.colors.primary, modifier = Modifier.size(18.dp).graphicsLayer { scaleX = if (rtl) -1f else 1f })
        }
        if (st != null) Text(
            if (counter != null) "· $st" else st, style = MaterialTheme.typography.bodyMedium, color = if (status is CreateAttach.Status.Failed) Vmk.colors.danger else Vmk.colors.textSecondary,
            modifier = Modifier.padding(start = 4.dp).semantics { liveRegion = LiveRegionMode.Polite; contentDescription = st }.testTag("attachStatus"),
        )
        when (trailing) {
            CreateAttach.Trailing.UseMobileData -> TextAction(stringResource(R.string.cx_up_mobile), onMobileData, Modifier.heightIn(min = Vmk.minTouch).testTag("attachMobileData"))
            CreateAttach.Trailing.TryAgain -> TextAction(stringResource(R.string.cx_up_retry), onRetry, Modifier.heightIn(min = Vmk.minTouch).testTag("attachRetry"))
            CreateAttach.Trailing.Trim -> TextAction(stringResource(R.string.cx_video_trim), onTrim, Modifier.heightIn(min = Vmk.minTouch).testTag("attachTrim"))
            CreateAttach.Trailing.None -> Unit
        }
    }
}

/**
 * The grid sheet for hundreds of items (spec 3.5): header "Photos and videos" with "97 of 500", All / Photos / Videos with counts, the line "2 didn't upload · Try again" when something failed, a grid of
 * every item with its own state, a select circle on every tile only in selection mode ("Select" or a touch-and-hold starts it), and a bottom bar in selection mode: "Select all N" and "Remove N".
 * Removing is at once with "Removed N · Undo" for six seconds (the same undo the rest of the app uses; drawn inside the sheet because the sheet is its own window); no confirmation, no "Remove all".
 */
@OptIn(ExperimentalMaterial3Api::class, androidx.compose.ui.ExperimentalComposeUiApi::class)
@Composable
internal fun AttachGridSheet(composer: ComposerViewModel, cap: Int?, onOpenVideo: (AttachedItem) -> Unit, onDismiss: () -> Unit, focusId: String? = null) {
    val container = LocalContainerOrNull.current
    val items = composer.items
    val src = ThumbSources.of(composer)
    var filter by remember { mutableStateOf(CreateAttach.GridFilter.All) }
    val selection = remember { GridSelection() }
    var tick by remember { mutableIntStateOf(0) }
    val view = LocalView.current
    val scope = rememberCoroutineScope()
    val removedText = { n: Int -> view.context.getString(R.string.cx_grid_removed, n) }
    val shown = CreateAttach.filter(items, filter)
    val total = items.size
    val failedCount = items.count { it.state is ItemState.Failed }
    val wifiHeld = items.any { (it.state as? ItemState.Held)?.wifi == true }
    val columns = CreateAttach.gridColumns(LocalDensity.current.fontScale)
    // R249: a photo tile in the strip opens the grid on that photo (its row is brought into view)
    val gridState = androidx.compose.foundation.lazy.grid.rememberLazyGridState()
    LaunchedEffect(focusId) { if (focusId != null) items.indexOfFirst { it.id == focusId }.takeIf { it >= 0 }?.let { gridState.scrollToItem(it) } }
    // nothing left: the sheet closes by itself (after an Undo window it can come back through the counter)
    LaunchedEffect(total) { selection.prune(items.map { it.id }); tick++; if (total == 0) onDismiss() }
    val redraw = tick
    val undoItem = container?.undo?.current?.collectAsState()?.value
    fun removeSelected() {
        val ids = selection.selected.toSet(); if (ids.isEmpty()) return
        composer.removeItemsWithUndo(container?.undo, ids, removedText)
        selection.done(); tick++
        view.announceForAccessibility(removedText(ids.size) + ". " + view.context.getString(R.string.common_undo))
    }
    ModalBottomSheet(onDismissRequest = onDismiss, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true), shape = RoundedCornerShape(topStart = Vmk.radii.sheet, topEnd = Vmk.radii.sheet), containerColor = Vmk.colors.surface) {
        Column(Modifier.fillMaxHeight(0.88f).fillMaxWidth().navigationBarsPadding().semantics { if (com.videomk.app.BuildConfig.DEBUG) testTagsAsResourceId = true }.testTag("photoGridSheet")) {
            Row(Modifier.fillMaxWidth().padding(horizontal = Vmk.space.sheet).heightIn(min = 64.dp), verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text(
                        if (redraw >= 0 && selection.active) stringResource(R.string.cx_grid_selected, selection.count) else stringResource(R.string.cx_grid_title),
                        style = MaterialTheme.typography.titleLarge, color = Vmk.colors.text, modifier = Modifier.semantics { heading() }.testTag("gridTitle"),
                    )
                    Text(if (cap != null) stringResource(R.string.cx_grid_sub, total, cap) else CreateAttach.counterText(CreateAttach.counts(items)).orEmpty(), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary, modifier = Modifier.testTag("photoGridCounter"))
                }
                if (redraw >= 0 && selection.active) TextAction(stringResource(R.string.cx_grid_done), { selection.done(); tick++ }, Modifier.heightIn(min = Vmk.minTouch).testTag("gridDone"))
                else TextAction(stringResource(R.string.cx_grid_select), { selection.begin(); tick++ }, Modifier.heightIn(min = Vmk.minTouch).testTag("gridSelect"))
            }
            Box(Modifier.padding(horizontal = Vmk.space.sheet)) { GridFilterSegments(items, filter) { filter = it; tick++ } }
            if (wifiHeld) Row(Modifier.fillMaxWidth().padding(horizontal = Vmk.space.sheet).heightIn(min = Vmk.minTouch), verticalAlignment = Alignment.CenterVertically) {
                Icon(Sym.WifiOff, null, tint = Vmk.colors.textSecondary, modifier = Modifier.size(18.dp))
                Text(stringResource(R.string.cx_up_wifi), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary, modifier = Modifier.padding(start = 8.dp).weight(1f).semantics { liveRegion = LiveRegionMode.Polite }.testTag("gridWifiLine"))
                TextAction(stringResource(R.string.cx_up_mobile), { container?.useMobileData() }, Modifier.heightIn(min = Vmk.minTouch).testTag("gridMobileData"))
            }
            else if (failedCount > 0) Row(Modifier.fillMaxWidth().padding(horizontal = Vmk.space.sheet).heightIn(min = Vmk.minTouch), verticalAlignment = Alignment.CenterVertically) {
                Icon(Sym.Warning, null, tint = Vmk.colors.danger, modifier = Modifier.size(18.dp))
                Text(pluralStringResource(R.plurals.cx_up_failed, failedCount, failedCount), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.danger, modifier = Modifier.padding(start = 8.dp).weight(1f).testTag("gridFailedLine"))
                TextAction(stringResource(R.string.cx_up_retry), { for (it in items) if ((it.state as? ItemState.Failed)?.canRetry == true) composer.retryItem(it) }, Modifier.heightIn(min = Vmk.minTouch).testTag("gridRetry"))
            }
            if (shown.isEmpty()) Box(Modifier.weight(1f).fillMaxWidth(), contentAlignment = Alignment.Center) { Text(stringResource(R.string.cx_grid_empty), style = MaterialTheme.typography.bodyLarge, color = Vmk.colors.textSecondary) }
            else LazyVerticalGrid(
                GridCells.Fixed(columns), Modifier.weight(1f).fillMaxWidth().testTag("photoGrid"), state = gridState,
                contentPadding = androidx.compose.foundation.layout.PaddingValues(horizontal = Vmk.space.sheet, vertical = Vmk.space.s), horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                items(shown, key = { it.id }) { item ->
                    val pos = items.indexOf(item).coerceAtLeast(0)
                    val picked = if (redraw >= 0 && selection.active) item.id in selection.selected else null
                    ItemTile(
                        item, src, pos, total, Modifier.fillMaxWidth().aspectRatio(1f), selected = picked, tag = "gridTile",
                        onClick = {
                            if (selection.active) { selection.toggle(item.id); tick++ }
                            else if ((item.state as? ItemState.Failed)?.canRetry == true) composer.retryItem(item)
                            else if (item.isVideo) onOpenVideo(item)
                        },
                        onLongClick = { selection.toggle(item.id); tick++ },
                    )
                }
            }
            Box(Modifier.fillMaxWidth()) {
                if (undoItem != null) UndoBar(undoItem, onUndo = { container?.undo?.undo() }, Modifier.align(Alignment.TopCenter).padding(bottom = Vmk.space.s))
                if (redraw >= 0 && selection.active) Row(Modifier.fillMaxWidth().padding(horizontal = Vmk.space.sheet, vertical = Vmk.space.s), verticalAlignment = Alignment.CenterVertically) {
                    TextAction(stringResource(R.string.cx_grid_select_all, shown.size), { selection.selectAll(shown.map { it.id }); tick++ }, Modifier.heightIn(min = Vmk.minTouch).testTag("gridSelectAll"))
                    Box(Modifier.weight(1f)) {}
                    TonalButton(stringResource(R.string.cx_grid_remove, selection.count), { removeSelected() }, Modifier.testTag("gridRemoveSelected"), icon = Sym.Delete, danger = true, enabled = selection.count > 0, onSurface = true)
                }
            }
        }
    }
}

/** All / Photos / Videos with their counts (the same three-way control as the library picker). */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun GridFilterSegments(items: List<AttachedItem>, filter: CreateAttach.GridFilter, onSelect: (CreateAttach.GridFilter) -> Unit) {
    val stacked = LocalDensity.current.fontScale >= 1.3f
    val all = CreateAttach.GridFilter.entries
    SingleChoiceSegmentedButtonRow(Modifier.fillMaxWidth().testTag("gridFilter")) {
        all.forEachIndexed { i, f ->
            val n = CreateAttach.filterCount(items, f)
            val fLabel = stringResource(when (f) { CreateAttach.GridFilter.All -> R.string.cx_grid_f_all; CreateAttach.GridFilter.Photos -> R.string.cx_grid_f_photos; CreateAttach.GridFilter.Videos -> R.string.cx_grid_f_videos }, n)
            SegmentedButton(
                selected = f == filter, onClick = { onSelect(f) }, shape = SegmentedButtonDefaults.itemShape(i, all.size),
                modifier = Modifier.heightIn(min = Vmk.minTouch).semantics { contentDescription = fLabel }.testTag("grid-${f.name.lowercase()}"),
                colors = SegmentedButtonDefaults.colors(
                    activeContainerColor = Vmk.colors.primaryContainer, activeContentColor = Vmk.colors.primary, activeBorderColor = Vmk.colors.primary.copy(alpha = 0.4f),
                    inactiveContainerColor = Vmk.colors.surface, inactiveContentColor = Vmk.colors.text, inactiveBorderColor = Vmk.colors.outline,
                ),
                icon = {},
                label = { Text(fLabel, style = MaterialTheme.typography.labelLarge, fontWeight = if (f == filter) FontWeight.SemiBold else FontWeight.Medium, maxLines = if (stacked) 2 else 1) },
            )
        }
    }
}

/** "Remove N" with Undo for six seconds: the items leave the draft at once; Undo (while the draft is the same) puts them back where they were; after the window the removal is final (uploads stop, copies go). */
internal fun ComposerViewModel.removeItemsWithUndo(undo: com.videomk.app.core.UndoCenter?, ids: Set<String>, text: (Int) -> String) {
    if (ids.isEmpty()) return
    val batch = removeItems(ids)
    if (undo == null) { commitRemoval(batch); return }
    undo.offer(text(batch.count), commit = { commitRemoval(batch) }, undo = { restoreRemoved(batch) })
}
