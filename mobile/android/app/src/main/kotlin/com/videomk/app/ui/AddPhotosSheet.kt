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
import kotlinx.coroutines.launch

/**
 * "From your phone" (tracker R191, R245): ONE system picker for photos and videos together. What comes back is split by type: photos land in Create's strip; videos go the clip way (the first seconds are cut on the
 * phone, the sound follows the switch in Options, resumable upload; nothing is asked). The system picker returns at most [MediaStore.getPickImagesMaxLimit] (100) per pick: the person simply opens it
 * again and what they pick is added; the counter shows the running total and "100" is never shown as a cap. What does not fit the real cap (the server's number) is said once, in the status slot.
 */
@Composable
fun rememberPhoneMediaPicker(composer: ComposerViewModel, caps: com.videomk.app.core.VideoUploadCaps?, capsKnown: Boolean = true, say: (String) -> Unit): PhonePicker {
    val context = LocalContext.current
    val platformMax = remember {
        if (ActivityResultContracts.PickVisualMedia.isPhotoPickerAvailable(context)) runCatching { pickImagesMaxLimit() }.getOrDefault(PhotoLimits.MAX_PHOTOS) else PhotoLimits.MAX_PHOTOS
    }
    val phoneCount = composer.photos.size + composer.loading
    val photoRoom = AddPhotosLogic.room(phoneCount + composer.clipCount, composer.library.size)
    val kinds = AttachMenu.phoneKinds(photoRoom, composer.remaining)
    val entry = com.videomk.app.core.VideoRules.entry(caps, composer.clipper.leftToday, composer.attachedTotal, known = capsKnown)   // photos and videos together reach the plan's total
    val videoRefused = if (composer.clipper.allowance <= 0 && entry !is com.videomk.app.core.VideoEntry.Enabled) com.videomk.app.core.VideoRules.refusal(entry, caps) else null
    val videoFull = pluralStringResource(R.plurals.vclip_reason_full, caps?.clipsPerVideo ?: 2, caps?.clipsPerVideo ?: 2)
    val planName = composer.caps.takeIf { c -> c.planMaxPhotos != null && c.planMaxPhotos < c.maxPhotos }?.plans?.plan?.name
    // R543: on a plan whose number is below what a higher plan allows, the system picker is NOT narrowed to the room left: its own wall ("You can only select 30") has no way on. The person picks freely, and what does not fit gets the upgrade nudge.
    val pickMax = PhotoIntake.pickerMax(platformMax, if (composer.planCapped()) Int.MAX_VALUE else composer.remaining)
    fun note(picked: Int, room: Int) { if (picked > room && composer.planCapped()) { composer.nudgePhotoCap(); return }; com.videomk.app.core.CreateAttach.pickNote(picked, room, pickMax, PhotoLimits.MAX_PHOTOS, planName)?.let { composer.showNotice(it) } }
    /** Photos and videos that came back from ANY picker (the phone's photo picker or the Files picker, R371): the same intake, in the order picked. */
    fun addUris(uris: List<android.net.Uri>) {
        if (uris.isEmpty()) return
        val room = composer.remaining
        val (photos, videos) = AttachMenu.split(uris) { runCatching { context.contentResolver.getType(it) }.getOrNull() }
        // R249: every item of the pick takes its place in the order picked BEFORE the two paths split them (a pick of photo, video, photo reads in that order in the strip)
        val place = uris.zip(composer.reserveSeqs(uris.size)).toMap()
        if (photos.isNotEmpty()) composer.addPhotos(context.contentResolver, photos, photos.map { place.getValue(it) })
        if (videos.isNotEmpty() && videoRefused != null) { say(videoRefused); if ((entry as? com.videomk.app.core.VideoEntry.Disabled)?.reason == com.videomk.app.core.VideoEntry.Reason.RequiresPlan) Nudge.clips(composer.caps, entry.plan) }   // R543
        else if (videos.isNotEmpty()) {
            val added = composer.addVideos(videos.map { com.videomk.app.data.VideoPicker.pickOf(context.contentResolver, it) }, videos.map { place.getValue(it) })
            if (added == 0 && composer.remaining > 0) say(videoFull) else if (added < videos.size && composer.remaining > 0) say(context.getString(R.string.vclip_picked_some, added))
        }
        note(uris.size, room)
    }
    val picker = rememberLauncherForActivityResult(ActivityResultContracts.PickMultipleVisualMedia(pickMax)) { uris -> addUris(uris) }
    // only when the system picker is missing: the same two kinds through the chooser
    val chooser = rememberPhotoChooser(onVideos = { videos -> if (videoRefused != null) say(videoRefused) else composer.addVideos(videos.map { com.videomk.app.data.VideoPicker.pickOf(context.contentResolver, it) }) }) { uris -> composer.addPhotos(context.contentResolver, uris) }
    fun launchNow() {
        val type = when (kinds) {
            AttachMenu.PhoneKinds.PhotosAndVideos -> ActivityResultContracts.PickVisualMedia.ImageAndVideo
            AttachMenu.PhoneKinds.VideosOnly -> ActivityResultContracts.PickVisualMedia.VideoOnly
            AttachMenu.PhoneKinds.PhotosOnly -> ActivityResultContracts.PickVisualMedia.ImageOnly
            AttachMenu.PhoneKinds.Nothing -> null
        }
        if (type == null) composer.flagLimit()
        else try { picker.launch(PickVisualMediaRequest(type)) } catch (e: Exception) { chooser() }
    }
    // R352: Android hides the place of picked photos and videos unless the person allows ACCESS_MEDIA_LOCATION. Asked ONCE, only while the photo time-and-place CONSENT (R351, one switch) is granted, with our own plain words first;
    // R351: before that, the first pick asks the consent itself (PhotoMetaSheet, once). "Not now" there means no permission dialog at all.
    // whatever the answer, the picker then opens (a "no" only means no place, never a failure).
    val settings = remember { com.videomk.app.data.PhotoSettings(context) }
    var whyLocation by remember { mutableStateOf(false) }
    val locationPermission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { _ -> settings.locationAsked = true; launchNow() }
    if (whyLocation) androidx.compose.material3.AlertDialog(
        onDismissRequest = { whyLocation = false; settings.locationAsked = true; launchNow() },
        title = { androidx.compose.material3.Text(stringResource(R.string.media_location_title)) },
        text = { androidx.compose.material3.Text(stringResource(R.string.media_location_body)) },
        confirmButton = { androidx.compose.material3.TextButton(onClick = { whyLocation = false; locationPermission.launch(android.Manifest.permission.ACCESS_MEDIA_LOCATION) }) { androidx.compose.material3.Text(stringResource(R.string.media_location_allow)) } },
        dismissButton = { androidx.compose.material3.TextButton(onClick = { whyLocation = false; settings.locationAsked = true; launchNow() }) { androidx.compose.material3.Text(stringResource(R.string.media_location_not_now)) } },
    )
    val consents = com.videomk.app.ui.LocalContainerOrNull.current?.consents
    val askScope = androidx.compose.runtime.rememberCoroutineScope()
    fun proceed() { if (com.videomk.app.data.MediaOriginal.shouldAsk(context, settings.useLocations) && !settings.locationAsked) whyLocation = true else launchNow() }   // useLocations is the consent mirror: false without consent, so the system dialog never follows a "Not now"
    return PhonePicker({ if (consents == null) proceed() else askScope.launch { consents.askFirstTime(); proceed() } }, ::addUris)
}

/** The quick photo and video picker: invoke it to open; [add] takes photos and videos that came from another picker (Files, R371). */
class PhonePicker(val open: () -> Unit, val add: (List<android.net.Uri>) -> Unit) : () -> Unit { override fun invoke() = open() }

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
    val phoneClips = composer.clipCount   // videos from the phone count here; My media videos are in the picker's own selection
    vm.onPlanLimit = if (composer.planCapped()) ({ composer.nudgePhotoCap() }) else null   // R543
    LaunchedEffect(phoneCount, phoneClips, PhotoLimits.MAX_PHOTOS) { vm.setLimit(PhotoLimits.MAX_PHOTOS - phoneCount - phoneClips) }   // R230: ONE total for photos and videos
    // videos are selectable exactly like photos in All, Photos and Videos: no blocked state, no message (R245)
    LaunchedEffect(Unit) { vm.videoBlockedText = null; vm.setVideoLimit(Int.MAX_VALUE) }
    // live: the strip behind the sheet is always what is chosen
    LaunchedEffect(vm.selection.toList(), ready) { if (ready) composer.setLibrary(vm.selectedPhotos()) }
    DisposableEffect(vm) { onDispose { vm.stopWaiting() } }
    val adder = rememberAddChooser(onVideos = { uris -> addPickedVideos(uris, vm.summary?.videos, composer.caps.videoUpload, container?.rawVideos) { vm.notice = it } }) { uris -> container?.mediaUploads?.add(context.contentResolver, uris) }
    val addToLibrary = adder.open
    adder.sheet()   // R272: "Photos and videos" or "Choose many at once" (the phone's picker stops at 100)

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
            SelectionBar(vm.selection.size, PhotoLimits.MAX_PHOTOS - phoneCount - phoneClips, onDone = onDismiss, selectAll = vm)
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
                item { AlbumChip(stringResource(R.string.cx_lib_all), vm.activeCollection == null) { vm.setCollectionFilter(null) } }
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

/**
 * The one bar under the grid (spec 3.4): "Select all N" on the left (the current filter, up to the room left), the ONE primary "Add 5" on the right, and, when the selection has used all the room,
 * "Room for 0 more" between them (no toast). Videos and photos are added together.
 */
@Composable
private fun SelectionBar(count: Int, room: Int, onDone: () -> Unit, selectAll: MediaViewModel) {
    Row(
        Modifier.fillMaxWidth().background(Vmk.colors.surface).navigationBarsPadding().padding(horizontal = Vmk.space.sheet, vertical = Vmk.space.m),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Vmk.space.s),
    ) {
        SelectAllButton(selectAll)
        androidx.compose.foundation.layout.Spacer(Modifier.weight(1f))
        if (count > 0 && room - count <= 0) Text(stringResource(R.string.cx_lib_room, 0), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary, modifier = Modifier.semantics { liveRegion = LiveRegionMode.Polite }.testTag("libraryRoom"))
        PrimaryButton(if (count == 0) stringResource(R.string.composer_add) else stringResource(R.string.cx_lib_add, count), onDone, Modifier.widthIn(min = 132.dp).testTag("addPhotosDone").semantics { liveRegion = LiveRegionMode.Polite }, enabled = count > 0, fill = false)
    }
}
