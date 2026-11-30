package com.videomk.app.ui

import androidx.compose.ui.res.stringResource
import androidx.compose.ui.res.pluralStringResource
import com.videomk.app.R
import com.videomk.app.core.Txt
import android.provider.MediaStore
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.itemsIndexed
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.semantics.testTagsAsResourceId
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.foundation.layout.widthIn
import androidx.lifecycle.viewmodel.compose.viewModel
import androidx.lifecycle.viewmodel.initializer
import androidx.lifecycle.viewmodel.viewModelFactory
import com.videomk.app.core.AddPhotosLogic
import com.videomk.app.core.AttachMenu
import com.videomk.app.core.ArrivalTracker
import com.videomk.app.core.MediaApi
import com.videomk.app.core.MediaKind
import com.videomk.app.core.PhotoIntake
import com.videomk.app.core.PhotoLimits
import com.videomk.app.core.PromptSearch

/**
 * "From your phone" (tracker R191): ONE system picker for photos and videos together, any number (no storage permission, no explainer in between). What comes back is split by type:
 * photos land in Create's strip as before; videos take the clip path (sound question, first seconds, resumable upload). Returns the function that opens it; when there is no room left it says so instead.
 * Where videos cannot be added (off, paused, full for today) the picker offers photos only and the menu row says why ([VideoMenuRow]).
 */
@Composable
fun rememberPhoneMediaPicker(composer: ComposerViewModel, caps: com.videomk.app.core.VideoUploadCaps?, capsKnown: Boolean = true, say: (String) -> Unit): () -> Unit {
    val context = LocalContext.current
    val platformMax = remember {
        if (ActivityResultContracts.PickVisualMedia.isPhotoPickerAvailable(context)) runCatching { pickImagesMaxLimit() }.getOrDefault(PhotoLimits.MAX_PHOTOS) else PhotoLimits.MAX_PHOTOS
    }
    val phoneCount = composer.photos.size + composer.loading
    val photoRoom = AddPhotosLogic.room(phoneCount + composer.clipCount + composer.lv.footage.size, composer.library.size)
    // the picker is sized by what a video can still hold, not by the plan: it always shows photos AND videos (R203); the plan only decides what is done with a video after the pick
    val lvOn = composer.lvOn
    val lvMax = composer.caps.longVideo?.maxVideos ?: 4
    // R228: where videos are summarized the room is the summary's own; R230: otherwise photos and videos draw on the same total
    val videoRoom = if (lvOn) com.videomk.app.core.LvComposerRules.room(composer.lv.footage.size, lvMax) else composer.remaining
    val kinds = AttachMenu.phoneKinds(photoRoom, videoRoom)
    val entry = com.videomk.app.core.VideoRules.entry(caps, composer.clipper.leftToday, composer.attachedTotal, known = capsKnown)   // R230: the video is full when photos and videos together reach the plan's total
    val videoRefused = if (composer.clipper.allowance <= 0 && entry !is com.videomk.app.core.VideoEntry.Enabled) com.videomk.app.core.VideoRules.refusal(entry, caps) else null
    val videoFull = pluralStringResource(R.plurals.vclip_reason_full, caps?.clipsPerVideo ?: 2, caps?.clipsPerVideo ?: 2)
    val picker = rememberLauncherForActivityResult(ActivityResultContracts.PickMultipleVisualMedia(PhotoIntake.pickerMax(platformMax, composer.remaining))) { uris ->
        if (uris.isEmpty()) return@rememberLauncherForActivityResult
        val (photos, videos) = AttachMenu.split(uris) { runCatching { context.contentResolver.getType(it) }.getOrNull() }
        if (photos.isNotEmpty()) composer.addPhotos(context.contentResolver, photos)
        if (videos.isNotEmpty() && lvOn) {
            // the whole video is the footage of a summary: no 5 seconds, no sound question; the chip, the brief and the live price are on Create
            val r = composer.addLongVideos(videos.map { com.videomk.app.data.LvPicker.pickOf(context.contentResolver, it) })
            if (r.leftOut > 0) say(context.getString(R.string.lv_max_videos, lvMax))
        }
        else if (videos.isNotEmpty() && videoRefused != null) say(videoRefused)
        else if (videos.isNotEmpty()) {
            val added = composer.addVideos(videos.map { com.videomk.app.data.VideoPicker.pickOf(context.contentResolver, it) })
            if (composer.remaining == 0 && added < videos.size) say(com.videomk.app.core.VideoCap.message())
            else if (added == 0) say(videoFull) else if (added < videos.size) say(context.getString(R.string.vclip_picked_some, added))
        }
    }
    // only when the system picker is missing: the same two kinds through the chooser
    val chooser = rememberPhotoChooser(onVideos = { videos -> if (lvOn) { val r = composer.addLongVideos(videos.map { com.videomk.app.data.LvPicker.pickOf(context.contentResolver, it) }); if (r.leftOut > 0) say(context.getString(R.string.lv_max_videos, lvMax)) } else if (videoRefused != null) say(videoRefused) else composer.addVideos(videos.map { com.videomk.app.data.VideoPicker.pickOf(context.contentResolver, it) }) }) { uris -> composer.addPhotos(context.contentResolver, uris) }
    return {
        val type = when (kinds) {
            AttachMenu.PhoneKinds.PhotosAndVideos -> ActivityResultContracts.PickVisualMedia.ImageAndVideo
            AttachMenu.PhoneKinds.VideosOnly -> ActivityResultContracts.PickVisualMedia.VideoOnly
            AttachMenu.PhoneKinds.PhotosOnly -> ActivityResultContracts.PickVisualMedia.ImageOnly
            AttachMenu.PhoneKinds.Nothing -> null
        }
        if (type == null) composer.flagLimit()
        else try { picker.launch(PickVisualMediaRequest(type)) } catch (e: Exception) { chooser() }
    }
}

/**
 * Photos from Media, picked for the video being written: the same grid as the Media tab under one header and one button, "Add · 3". The selection is written into
 * Create's strip live, so the strip behind the sheet is always the truth and the 100 total holds across the phone's photos and these. Closing with the X puts
 * back what was chosen before the sheet opened.
 */
@OptIn(ExperimentalMaterial3Api::class, androidx.compose.ui.ExperimentalComposeUiApi::class)
@Composable
fun AddPhotosSheet(composer: ComposerViewModel, api: MediaApi?, tracker: ArrivalTracker?, onDismiss: () -> Unit) {
    val context = LocalContext.current
    val vm: MediaViewModel = viewModel(key = "media-picker", factory = viewModelFactory { initializer { MediaViewModel(api, null, null, PhotoLimits.MAX_PHOTOS, tracker ?: ArrivalTracker(), pickerKind = MediaKind.All) } })
    val initialLibrary = remember { composer.libraryChosen() }   // R237: the photos of the strip and the My media videos kept as footage
    val phoneCount = composer.photos.size + composer.loading
    val prompt = composer.text
    val container = LocalContainerOrNull.current

    // the picker is "ready" once it has taken over what is already chosen; before that the selection is empty and writing it into the composer would wipe the
    // library behind the sheet for a frame (the strip then measured items that were gone)
    var ready by remember { mutableStateOf(false) }
    LaunchedEffect(Unit) { vm.start(); vm.reopenPicker(); vm.startPicker(initialLibrary); ready = true; vm.onVisible() }
    val phoneClips = composer.clipCount + composer.phoneFootageCount   // videos from the phone count here; My media videos are in the picker's own selection
    LaunchedEffect(phoneCount, phoneClips, PhotoLimits.MAX_PHOTOS) { vm.setLimit(PhotoLimits.MAX_PHOTOS - phoneCount - phoneClips) }   // R230: ONE total for photos and videos
    // R237: every My media video can be chosen, short or long: where the server reads library videos in place it becomes footage (a chip with its poster and length, no upload). Only the plan's
    // number of videos limits it, said with the real number. Where the server cannot (an older server), a video is kept for the phone's own picker with one neutral line, never silently ignored.
    val lvOnHere = composer.lvOn
    val lvLibrary = composer.lvLibraryOn
    val lvMaxVideos = composer.caps.longVideo?.maxVideos ?: 4
    val phoneVideos = composer.phoneFootageCount
    val maxVideosText = stringResource(R.string.lv_max_videos, lvMaxVideos)
    val phoneOnlyText = stringResource(R.string.lv_library_hint)
    LaunchedEffect(lvOnHere, lvLibrary, lvMaxVideos, phoneVideos) {
        when {
            lvLibrary -> { vm.videoBlockedText = maxVideosText; vm.setVideoLimit(maxOf(0, lvMaxVideos - phoneVideos)) }
            lvOnHere -> { vm.videoBlockedText = phoneOnlyText; vm.setVideoLimit(0) }
            else -> { vm.videoBlockedText = null; vm.setVideoLimit(Int.MAX_VALUE) }   // R230: no separate cap on videos
        }
    }
    // live: the strip behind the sheet is always what is chosen
    LaunchedEffect(vm.selection.toList(), ready) { if (ready) composer.setLibrary(vm.selectedPhotos()) }
    DisposableEffect(vm) { onDispose { vm.stopWaiting() } }
    val addToLibrary = rememberPhotoChooser(onVideos = { uris -> addPickedVideos(uris, vm.summary?.videos, composer.caps.videoUpload, container?.rawVideos) { vm.notice = it } }) { uris -> container?.mediaUploads?.add(context.contentResolver, uris) }

    ModalBottomSheet(
        onDismissRequest = onDismiss, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true), shape = RoundedCornerShape(topStart = Vmk.radii.sheet, topEnd = Vmk.radii.sheet), containerColor = Vmk.colors.surface,
    ) {
        Column(Modifier.fillMaxHeight(0.94f).fillMaxWidth().semantics { if (com.videomk.app.BuildConfig.DEBUG) testTagsAsResourceId = true }.testTag("addPhotosSheet")) {
            SheetHeader(stringResource(R.string.photo_picker_title), { composer.setLibrary(initialLibrary); onDismiss() }, Modifier.padding(start = Vmk.space.sheet, end = Vmk.space.m), closeTag = "addPhotosCancel", closeLabel = stringResource(R.string.common_cancel))
            Box(Modifier.weight(1f).fillMaxWidth()) {
                MyMediaTab(vm, composer, phoneCount, prompt, onAddToLibrary = if (container?.mediaUploads != null) addToLibrary else null)
                // a tap that cannot be honoured always says why
                val note = vm.notice ?: composer.notice
                if (note != null) Snack(note, Modifier.align(Alignment.BottomCenter).padding(16.dp))
            }
            SelectionBar(vm.selection.size, vm.selectedPhotos().count { it.isVideo }, onDone = onDismiss, selectAll = vm)
        }
    }
}

@Composable
private fun MyMediaTab(vm: MediaViewModel, composer: ComposerViewModel, phoneCount: Int, prompt: String, onAddToLibrary: (() -> Unit)?) {
    val order = remember(vm.selection.toList(), phoneCount) { vm.selection.withIndex().associate { it.value to phoneCount + it.index + 1 } }
    val atLimit = AddPhotosLogic.limitReached(phoneCount, vm.selection.size)
    Column(Modifier.fillMaxSize()) {
        Column(Modifier.padding(horizontal = 20.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            MediaSearchBar(vm, label = if (vm.fromPrompt) stringResource(R.string.photos_from_prompt) else null)
            KindSegments(vm.kind, vm.segmentCounts, { vm.chooseKind(it) })
            if (!vm.fromPrompt && PromptSearch.looksLikePhotoRequest(prompt)) {
                TextButton(onClick = { vm.promptSearch(prompt) }, modifier = Modifier.heightIn(min = 44.dp).testTag("photosFromPrompt")) { Text(stringResource(R.string.photos_from_prompt)) }
            }
            // album chips: All, then each collection
            LazyRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                item { AlbumChip(stringResource(R.string.photos_all), vm.activeCollection == null) { vm.setCollectionFilter(null) } }
                items(vm.collections, key = { it.id }) { c -> AlbumChip(c.name, vm.activeCollection == c.id) { vm.setCollectionFilter(c.id) } }
            }
        }
        MediaBody(vm, onAdd = onAddToLibrary, onOpenCollection = {}, onMakeVideo = {}, header = null, order = order, dimUnselected = atLimit)
    }
}

@Composable
private fun AlbumChip(label: String, selected: Boolean, onClick: () -> Unit) {
    val shape = CircleShape
    Box(
        Modifier.heightIn(min = 44.dp).clickable(role = Role.Button, onClick = onClick).semantics { this.selected = selected }, contentAlignment = Alignment.Center,
    ) {
        Text(
            label, style = MaterialTheme.typography.labelLarge, fontWeight = FontWeight.SemiBold, color = if (selected) Vmk.colors.primary else Vmk.colors.text,
            modifier = Modifier.heightIn(min = 34.dp).clip(shape).then(if (selected) Modifier.background(Vmk.colors.primaryContainer) else Modifier.border(1.dp, Vmk.colors.outline, shape))
                .padding(horizontal = 16.dp, vertical = 7.dp),
        )
    }
}

@Composable
private fun NumberBadge(n: Int, modifier: Modifier = Modifier) {
    Box(modifier.size(24.dp).clip(CircleShape).background(Vmk.gradientNow).border(2.dp, Color.White, CircleShape), contentAlignment = Alignment.Center) {
        Text("$n", style = MaterialTheme.typography.labelMedium, fontWeight = FontWeight.Bold, color = Color.White)
    }
}

@Composable
private fun Snack(text: String, modifier: Modifier = Modifier) {
    Surface(modifier, shape = RoundedCornerShape(16.dp), color = Vmk.colors.inverseSurface) {
        Text(text, style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.inverseOnSurface, modifier = Modifier.padding(horizontal = 16.dp, vertical = 14.dp).testTag("addPhotosNote"))
    }
}

/** The one bar under the grid: Select all on the left, and the ONE primary, "Add · 3" (opaque and quiet until something is chosen). */
@Composable
private fun SelectionBar(count: Int, videos: Int, onDone: () -> Unit, selectAll: MediaViewModel) {
    Row(
        Modifier.fillMaxWidth().background(Vmk.colors.surface).navigationBarsPadding().padding(horizontal = Vmk.space.sheet, vertical = Vmk.space.m),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Vmk.space.m),
    ) {
        SelectAllButton(selectAll)
        androidx.compose.foundation.layout.Spacer(Modifier.weight(1f))
        PrimaryButton(if (videos > 0) com.videomk.app.core.ByKind.attachLabel(count, videos) else AddPhotosLogic.addLabel(count), onDone, Modifier.widthIn(min = 132.dp).testTag("addPhotosDone").semantics { liveRegion = LiveRegionMode.Polite }, enabled = count > 0, fill = false)
    }
}
