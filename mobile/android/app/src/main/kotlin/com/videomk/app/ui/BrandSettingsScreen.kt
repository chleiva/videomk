package com.videomk.app.ui

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.unit.dp
import com.videomk.app.R
import com.videomk.app.core.BrandFont
import com.videomk.app.core.BrandResult
import com.videomk.app.core.BrandRules
import com.videomk.app.core.BrandSettings
import com.videomk.app.core.BrandView
import com.videomk.app.core.FeatureApi
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/*
 * R474 brand kit (docs/BRAND_KIT.md section 11): Settings > Brand, a pushed page with the app's back bar. Colour (a hex field with its own error line, a swatch and a small palette: Android has no
 * system colour picker), font (five single-choice rows, each drawn in a stand-in of the face), logo (the photo picker or Files: PNG/JPEG/SVG, checked by content, 2 MB; a photo is sent as PNG at most
 * 1024 px), the closing card switch and line with a characters-left counter, the corner logo only where the plan has it (disabled without a logo), the preview on three backgrounds after saving with the
 * "adjusted" sentence, Save in a bottom bar (disabled until something changed), Remove brand with the platform's confirmation dialog.
 */

/** The Settings row: shown only where the server has the brand kit; it loads the brand itself, so its value is right whenever Settings opens. */
@Composable
internal fun BrandRow(api: FeatureApi?, onOpen: () -> Unit) {
    var view by remember { mutableStateOf<BrandView?>(null) }
    var known by remember { mutableStateOf(false) }
    LaunchedEffect(api) { view = runCatching { api?.loadBrand() }.getOrNull(); known = true }
    val v = view ?: return
    if (!known) return
    val font = v.fonts.firstOrNull { it.id == v.settings.font }?.label
    VmkGroup {
        Box {
            VmkRow(stringResource(R.string.brandkit_title), Modifier.testTag("brandSettingsRow"), icon = Sym.Palette, value = if (v.exists) font else stringResource(R.string.brandkit_set_up), trailing = Sym.ChevronRight, onClick = onOpen)
            if (v.exists) BrandRules.argb(v.settings.colour)?.let { c -> Box(Modifier.align(Alignment.CenterStart).padding(start = 30.dp, top = 26.dp).size(12.dp).clip(CircleShape).background(Color(c)).border(1.dp, Vmk.colors.surface, CircleShape)) }
        }
    }
}

private fun fontFamily(f: BrandFont): FontFamily = when (f.kind) { "serif" -> FontFamily.Serif; "mono" -> FontFamily.Monospace; "hand" -> FontFamily.Cursive; else -> FontFamily.SansSerif }

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun BrandSettingsScreen(api: FeatureApi?, onBack: () -> Unit) {
    val scope = rememberCoroutineScope()
    val context = LocalContext.current
    var loading by remember { mutableStateOf(true) }
    var view by remember { mutableStateOf<BrandView?>(null) }
    var form by remember { mutableStateOf(BrandSettings()) }
    var hex by remember { mutableStateOf(BrandSettings().colour) }
    var busy by remember { mutableStateOf(false) }
    var status by remember { mutableStateOf<String?>(null) }
    var logoProblem by remember { mutableStateOf<String?>(null) }
    var confirmRemove by remember { mutableStateOf(false) }
    fun adopt(v: BrandView?) { view = v; v?.let { form = it.settings; hex = it.settings.colour } }
    LaunchedEffect(api) { adopt(runCatching { api?.loadBrand() }.getOrNull()); loading = false }
    val savedText = stringResource(R.string.brandkit_saved); val removedText = stringResource(R.string.brandkit_removed); val unavailable = stringResource(R.string.brandkit_unavailable)
    val typeText = stringResource(R.string.brandkit_logo_type); val bigText = stringResource(R.string.brandkit_logo_big)
    fun handle(r: BrandResult, ok: String?) { when (r) { is BrandResult.Ok -> { if (r.view != null) adopt(r.view); status = ok }; is BrandResult.Failed -> status = r.message ?: unavailable } }

    // a logo: checked by content and size on the phone (the server checks again); a photo is sent as PNG at most 1024 px
    fun upload(bytes: ByteArray?, photo: Boolean) {
        val a = api ?: return
        val v = view ?: return
        logoProblem = null
        scope.launch {
            val data = withContext(Dispatchers.IO) {
                if (bytes == null) null
                else if (photo) runCatching {
                    val b = BitmapFactory.decodeByteArray(bytes, 0, bytes.size) ?: return@runCatching null
                    val scale = minOf(1f, 1024f / maxOf(b.width, b.height))
                    val s = if (scale < 1f) Bitmap.createScaledBitmap(b, (b.width * scale).toInt(), (b.height * scale).toInt(), true) else b
                    java.io.ByteArrayOutputStream().also { s.compress(Bitmap.CompressFormat.PNG, 100, it) }.toByteArray()
                }.getOrNull() else bytes
            }
            when {
                data == null || !BrandRules.logoAllowed(data) -> logoProblem = typeText
                data.size > v.logoMaxBytes -> logoProblem = bigText
                else -> { busy = true; handle(a.uploadBrandLogo(data), null); busy = false }
            }
        }
    }
    val photoPicker = rememberLauncherForActivityResult(ActivityResultContracts.PickVisualMedia()) { uri -> uri?.let { u -> upload(runCatching { context.contentResolver.openInputStream(u)?.use { it.readBytes() } }.getOrNull(), photo = true) } }
    val filePicker = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        uri?.let { u ->
            val size = runCatching { context.contentResolver.openAssetFileDescriptor(u, "r")?.use { it.length } }.getOrNull() ?: -1L
            if (size > (view?.logoMaxBytes ?: Int.MAX_VALUE)) logoProblem = bigText
            else upload(runCatching { context.contentResolver.openInputStream(u)?.use { it.readBytes() } }.getOrNull(), photo = false)
        }
    }

    if (confirmRemove) AlertDialog(
        onDismissRequest = { confirmRemove = false }, title = { Text(stringResource(R.string.brandkit_remove_confirm)) },
        confirmButton = { TextAction(stringResource(R.string.brandkit_remove_yes), { confirmRemove = false; api?.let { a -> scope.launch { busy = true; handle(a.removeBrand(), removedText); busy = false } } }, Modifier.testTag("brandRemoveYes"), color = Vmk.colors.danger) },
        dismissButton = { TextAction(stringResource(R.string.brandkit_remove_no), { confirmRemove = false }, Modifier.testTag("brandRemoveNo")) },
    )

    val v = view
    val problem = v?.let { BrandRules.problem(form, it.fonts, it.lineMax) }
    val changed = v != null && (form != v.settings || !v.exists)
    Scaffold(
        containerColor = Vmk.colors.background,
        topBar = { VmkTopBar(title = stringResource(R.string.brandkit_title), onBack = onBack) },
        bottomBar = {
            if (v != null) Column(Modifier.fillMaxWidth().background(Vmk.colors.background).navigationBarsPadding().padding(horizontal = Vmk.space.screen, vertical = Vmk.space.m)) {
                PrimaryButton(stringResource(if (v.exists) R.string.brandkit_save else R.string.brandkit_create), {
                    val a = api ?: return@PrimaryButton
                    scope.launch { busy = true; handle(a.saveBrand(form.copy(colour = BrandRules.normaliseColour(hex) ?: form.colour)), savedText); busy = false }
                }, Modifier.fillMaxWidth().testTag("brandSave"), enabled = changed && problem == null && !busy)
            }
        },
    ) { padding ->
        Column(Modifier.fillMaxSize().padding(padding).verticalScroll(rememberScrollState()).padding(horizontal = Vmk.space.screen).padding(bottom = Vmk.space.xxl).testTag("brandScreen"), verticalArrangement = Arrangement.spacedBy(Vmk.space.l)) {
            if (loading) { Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Vmk.space.s)) { LiveRing(size = 20.dp); Text(stringResource(R.string.common_loading), color = Vmk.colors.textSecondary) }; return@Column }
            if (v == null) { Text(unavailable, style = MaterialTheme.typography.bodyLarge, color = Vmk.colors.text, modifier = Modifier.testTag("brandUnavailable")); return@Column }
            Text(stringResource(if (v.exists) R.string.brandkit_note_on else R.string.brandkit_note_empty), style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary)
            status?.let { Text(it, style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.text, modifier = Modifier.semantics { liveRegion = LiveRegionMode.Polite }.testTag("brandStatus")) }

            // ---- colour
            Column(verticalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
                Overline(stringResource(R.string.brandkit_colour))
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Vmk.space.m)) {
                    val c = BrandRules.argb(hex)
                    Box(Modifier.size(Vmk.minTouch).clip(CircleShape).background(c?.let { Color(it) } ?: Vmk.colors.surface3).border(1.dp, Vmk.colors.outline, CircleShape))
                    Box(Modifier.weight(1f)) {
                        VmkField(hex, { t -> hex = t.take(9); BrandRules.normaliseColour(t)?.let { form = form.copy(colour = it) } }, Modifier.fillMaxWidth().testTag("brandHex"), placeholder = stringResource(R.string.brandkit_colour_placeholder),
                            keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.None, autoCorrectEnabled = false))
                    }
                }
                if (BrandRules.normaliseColour(hex) == null) Text(stringResource(R.string.brandkit_err_colour), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.danger, modifier = Modifier.semantics { liveRegion = LiveRegionMode.Polite }.testTag("brandHexError"))
                Text(stringResource(R.string.brandkit_colour_pick), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary)
                FlowRow(Modifier.fillMaxWidth().selectableGroup(), horizontalArrangement = Arrangement.spacedBy(Vmk.space.xs)) {
                    for (p in BrandRules.PALETTE) {
                        val on = BrandRules.normaliseColour(hex) == p
                        val desc = stringResource(R.string.brandkit_swatch_desc, p.uppercase())
                        Box(Modifier.size(Vmk.minTouch).clip(CircleShape).selectable(on, role = Role.RadioButton) { hex = p; form = form.copy(colour = p) }.semantics { contentDescription = desc }.testTag("swatch_$p"), contentAlignment = Alignment.Center) {
                            Box(Modifier.size(34.dp).clip(CircleShape).background(Color(BrandRules.argb(p)!!)).border(if (on) 3.dp else 0.dp, Vmk.colors.text, CircleShape))
                            if (on) Icon(Sym.Check, null, tint = Color.White, modifier = Modifier.size(18.dp))
                        }
                    }
                }
            }

            // ---- font
            Column(verticalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
                Overline(stringResource(R.string.brandkit_font))
                VmkGroup(Modifier.selectableGroup()) {
                    for (f in v.fonts) {
                        val on = form.font == f.id
                        Row(Modifier.fillMaxWidth().heightIn(min = Vmk.minTouch).selectable(on, role = Role.RadioButton) { form = form.copy(font = f.id) }.padding(horizontal = Vmk.space.l, vertical = Vmk.space.s).testTag("font_${f.id}"),
                            verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Vmk.space.m)) {
                            Icon(if (on) Sym.CheckCircle else Sym.RadioButtonUnchecked, null, tint = if (on) Vmk.colors.primary else Vmk.colors.textTertiary, modifier = Modifier.size(22.dp))
                            Text(f.label, style = MaterialTheme.typography.bodyLarge.copy(fontFamily = fontFamily(f)), color = Vmk.colors.text)
                        }
                    }
                }
                Text(stringResource(R.string.brandkit_font_hint), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary)
            }

            // ---- logo
            Column(verticalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
                Overline(stringResource(R.string.brandkit_logo))
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Vmk.space.m)) {
                    Box(Modifier.size(64.dp).clip(RoundedCornerShape(12.dp)).background(Vmk.colors.surfaceRaised).border(1.dp, Vmk.colors.outline, RoundedCornerShape(12.dp)), contentAlignment = Alignment.Center) {
                        if (v.hasLogo && v.logoUrl != null) coil3.compose.AsyncImage(v.logoUrl, stringResource(R.string.brandkit_logo_alt), contentScale = ContentScale.Fit, modifier = Modifier.fillMaxSize().padding(6.dp))
                        else Icon(Sym.Image, null, tint = Vmk.colors.textTertiary)
                    }
                    if (busy) LiveRing(size = 20.dp)
                }
                FlowRow(horizontalArrangement = Arrangement.spacedBy(Vmk.space.s), verticalArrangement = Arrangement.spacedBy(Vmk.space.xs)) {
                    TonalButton(stringResource(R.string.brandkit_logo_photos), { photoPicker.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly)) }, Modifier.testTag("logoPhotos"), icon = Sym.PhotoLibrary, enabled = !busy)
                    TonalButton(stringResource(R.string.brandkit_logo_files), { filePicker.launch(arrayOf("image/png", "image/jpeg", "image/svg+xml")) }, Modifier.testTag("logoFiles"), icon = Sym.TextSnippet, enabled = !busy)
                    if (v.hasLogo) TextAction(stringResource(R.string.brandkit_logo_remove), { api?.let { a -> scope.launch { busy = true; handle(a.removeBrandLogo(), null); busy = false } } }, Modifier.testTag("logoRemove"), color = Vmk.colors.danger)
                }
                logoProblem?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = Vmk.colors.danger, modifier = Modifier.semantics { liveRegion = LiveRegionMode.Polite }.testTag("logoProblem")) }
                Text(stringResource(R.string.brandkit_logo_hint), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary)
            }

            // ---- closing card with its line, then the corner logo
            VmkGroup {
                VmkRow(stringResource(R.string.brandkit_card), Modifier.testTag("brandCard"), icon = Sym.Movie, subtitle = stringResource(R.string.brandkit_card_hint), checked = form.closingCard, onCheckedChange = { form = form.copy(closingCard = it) })
            }
            if (form.closingCard) Column(verticalArrangement = Arrangement.spacedBy(Vmk.space.xs)) {
                Overline(stringResource(R.string.brandkit_line))
                VmkField(form.line, { t -> form = form.copy(line = BrandRules.cleanLine(t, v.lineMax)) }, Modifier.fillMaxWidth().testTag("brandLine"), placeholder = stringResource(R.string.brandkit_line_placeholder))
                val left = (v.lineMax - form.line.length).coerceAtLeast(0)
                Text(pluralStringResource(R.plurals.brandkit_line_left, left, left), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, modifier = Modifier.testTag("brandLineLeft"))
            }
            if (v.cornerAvailable) VmkGroup {
                VmkRow(stringResource(R.string.brandkit_corner), Modifier.testTag("brandCorner"), icon = Sym.CropSquare,
                    subtitle = if (v.hasLogo) stringResource(R.string.brandkit_corner_hint) else stringResource(R.string.brandkit_corner_needs_logo),
                    checked = form.cornerLogo && v.hasLogo, onCheckedChange = if (v.hasLogo) { on: Boolean -> form = form.copy(cornerLogo = on) } else null)
            }

            // ---- preview (from the server's answer, after saving)
            if (v.exists && v.preview.isNotEmpty()) Column(verticalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
                Overline(stringResource(R.string.brandkit_preview))
                val alt = stringResource(R.string.brandkit_preview_alt)
                val font = v.fonts.firstOrNull { it.id == v.settings.font }
                Row(Modifier.fillMaxWidth().semantics(mergeDescendants = true) { contentDescription = alt }.testTag("brandPreview"), horizontalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
                    for ((_, p) in v.preview) Column(Modifier.weight(1f).clip(RoundedCornerShape(12.dp)).background(Color(BrandRules.argb(p.background)!!)).padding(Vmk.space.m), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        Text(stringResource(R.string.brandkit_preview_sample), style = MaterialTheme.typography.titleLarge.copy(fontFamily = font?.let { fontFamily(it) } ?: FontFamily.SansSerif, fontWeight = FontWeight.Bold), color = Color(BrandRules.argb(p.title)!!))
                        Box(Modifier.fillMaxWidth(0.6f).heightIn(min = 6.dp).clip(CircleShape).background(Color(BrandRules.argb(p.accent)!!)))
                    }
                }
                if (v.adjusted) Text(stringResource(R.string.brandkit_adjusted), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, modifier = Modifier.testTag("brandAdjusted"))
            }
            if (v.exists) Box(Modifier.fillMaxWidth(), contentAlignment = Alignment.Center) { TextAction(stringResource(R.string.brandkit_remove), { confirmRemove = true }, Modifier.testTag("brandRemove"), color = Vmk.colors.danger) }
        }
    }
}
