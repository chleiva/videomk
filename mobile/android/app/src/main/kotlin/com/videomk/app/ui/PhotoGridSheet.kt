package com.videomk.app.ui

import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.semantics.testTagsAsResourceId
import androidx.compose.ui.unit.dp
import com.videomk.app.R
import com.videomk.app.core.MediaPhoto
import com.videomk.app.core.PhotoGrid
import com.videomk.app.core.PhotoGridSelection

/** One attached photo in the grid: a phone photo (a prepared thumbnail) or a My media item. */
private class GridTile(val id: String, val bitmap: android.graphics.Bitmap?, val media: MediaPhoto?)

/**
 * Every photo of this video in one grid (R228, owner bug: with 84 photos the strip could not reach them all). Three columns, a 48 dp remove target on each tile, a touch-and-hold to select
 * several ("Remove selected"), "Remove all" (asks once), and the counter "84 of 60" once the server's cap is known ([cap] is read from the capabilities, never a number of the app's own).
 * TalkBack names each remove button "Remove photo 12 of 84".
 */
@OptIn(ExperimentalMaterial3Api::class, ExperimentalFoundationApi::class, androidx.compose.ui.ExperimentalComposeUiApi::class)
@Composable
internal fun PhotoGridSheet(composer: ComposerViewModel, cap: Int?, onDismiss: () -> Unit) {
    val tiles = composer.photos.toList().map { GridTile(it.id, it.thumbnail, null) } + composer.library.toList().distinctBy { it.id }.map { GridTile(it.id, null, it) }
    val total = tiles.size
    val selection = remember { PhotoGridSelection() }
    var tick by remember { mutableIntStateOf(0) }
    var confirmAll by remember { mutableStateOf(false) }
    // everything was removed: nothing left to show
    LaunchedEffect(total) { if (total == 0) onDismiss() else { selection.prune(tiles.map { it.id }); tick++ } }
    val redraw = tick   // read, so the selection redraws
    fun remove(ids: Set<String>) { composer.removePhotoIds(ids); selection.prune(composer.photos.map { it.id } + composer.library.map { it.id }); tick++ }

    ModalBottomSheet(onDismissRequest = onDismiss, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true), shape = RoundedCornerShape(topStart = Vmk.radii.sheet, topEnd = Vmk.radii.sheet), containerColor = Vmk.colors.surface) {
        Column(Modifier.fillMaxHeight(0.94f).fillMaxWidth().navigationBarsPadding().semantics { if (com.videomk.app.BuildConfig.DEBUG) testTagsAsResourceId = true }.testTag("photoGridSheet")) {
            SheetHeader(stringResource(R.string.photos_grid_title), onDismiss, Modifier.padding(start = Vmk.space.sheet, end = Vmk.space.m), closeTag = "photoGridClose")
            Text(PhotoGrid.counter(total, cap), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary, modifier = Modifier.padding(horizontal = Vmk.space.sheet).testTag("photoGridCounter"))
            if (!selection.active) Text(stringResource(R.string.photos_grid_hint), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, modifier = Modifier.padding(horizontal = Vmk.space.sheet, vertical = Vmk.space.xs))
            LazyVerticalGrid(
                GridCells.Fixed(3), Modifier.weight(1f).fillMaxWidth().testTag("photoGrid"),
                contentPadding = androidx.compose.foundation.layout.PaddingValues(horizontal = Vmk.space.sheet, vertical = Vmk.space.s), horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                items(tiles.size, key = { tiles[it].id }) { i ->
                    val t = tiles[i]
                    val picked = redraw >= 0 && t.id in selection.selected
                    val removeLabel = PhotoGrid.removeLabel(i, total)
                    val rowDesc = stringResource(if (picked) R.string.photos_grid_selected_a11y else R.string.photos_grid_unselected_a11y, i + 1, total)
                    Box(Modifier.fillMaxWidth().aspectRatio(1f).testTag("gridTile")) {
                        Box(
                            Modifier.fillMaxSize().clip(RoundedCornerShape(12.dp)).background(Vmk.colors.surfaceRaised)
                                .combinedClickable(role = Role.Checkbox, onClick = { if (selection.active) { selection.toggle(t.id); tick++ } }, onLongClick = { selection.toggle(t.id); tick++ })
                                .semantics { contentDescription = rowDesc; stateDescription = rowDesc },
                        ) {
                            if (t.bitmap != null) Image(t.bitmap.asImageBitmap(), null, contentScale = ContentScale.Crop, modifier = Modifier.fillMaxSize())
                            else if (t.media != null) { PhotoThumb(t.media, Modifier.fillMaxSize()); if (t.media.isVideo) VideoTileBadges(t.media) }
                            if (picked) Box(Modifier.fillMaxSize().background(Vmk.colors.primary.copy(alpha = 0.35f)))
                            if (picked) Box(Modifier.align(Alignment.BottomStart).padding(6.dp).size(24.dp).clip(CircleShape).background(Vmk.colors.primary), contentAlignment = Alignment.Center) { Icon(Sym.Check, null, tint = Vmk.colors.onPrimary, modifier = Modifier.size(16.dp)) }
                        }
                        // the remove target: 48 dp to hit, a small dark circle to look at (the same one the strip draws)
                        Box(Modifier.align(Alignment.TopEnd).size(Vmk.minTouch).clickable(role = Role.Button, onClickLabel = removeLabel) { remove(setOf(t.id)) }.semantics { contentDescription = removeLabel }.testTag("gridRemove"), contentAlignment = Alignment.TopEnd) {
                            Box(Modifier.padding(8.dp).size(24.dp).clip(CircleShape).background(Color.Black.copy(alpha = 0.65f)), contentAlignment = Alignment.Center) { Icon(Sym.Close, null, tint = Color.White, modifier = Modifier.size(16.dp)) }
                        }
                    }
                }
            }
            Row(Modifier.fillMaxWidth().padding(horizontal = Vmk.space.sheet, vertical = Vmk.space.s), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
                if (selection.active) {
                    TonalButton(stringResource(R.string.photos_grid_remove_selected, selection.count), { remove(selection.selected.toSet()) }, Modifier.testTag("gridRemoveSelected"), icon = Sym.Delete)
                    TextAction(stringResource(R.string.photos_grid_clear_selection), { selection.clear(); tick++ }, Modifier.testTag("gridClearSelection"))
                }
                Box(Modifier.weight(1f)) {}
                TextAction(stringResource(R.string.photos_grid_remove_all), { confirmAll = true }, Modifier.testTag("gridRemoveAll"), color = Vmk.colors.textSecondary)
            }
        }
    }
    if (confirmAll) AlertDialog(
        onDismissRequest = { confirmAll = false },
        title = { Text(stringResource(R.string.photos_grid_remove_all_title, total)) },
        text = { Text(stringResource(R.string.photos_grid_remove_all_body)) },
        confirmButton = { TextButton(onClick = { confirmAll = false; composer.removeAllPhotos(); selection.clear() }, modifier = Modifier.testTag("gridRemoveAllConfirm")) { Text(stringResource(R.string.photos_grid_remove_all), color = Vmk.colors.primary) } },
        dismissButton = { TextButton(onClick = { confirmAll = false }) { Text(stringResource(R.string.common_cancel)) } },
    )
}
