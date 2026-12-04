package com.videomk.app.ui

import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import com.videomk.app.R
import com.videomk.app.core.BackdropChoice
import com.videomk.app.core.BackdropRules
import com.videomk.app.core.DesignTokens

/*
 * R485 (docs/BACKGROUND_PICKER_R485.md): the Background picture beside the characters: Automatic and the server's backdrops as small pictures in the video's frame
 * shape. Drawn only when `capabilities.looks.backdrop` lists it. "My own picture" is in the core model (core/Backdrop.kt) and is not offered in this view yet.
 */

/** The backdrops as a row of small pictures with their names. Chosen: a ring on the picture (selection is shown one way). */
@Composable
fun BackdropTiles(composer: ComposerViewModel, modifier: Modifier = Modifier) {
    val caps = composer.caps.backdrop?.takeIf { it.options.isNotEmpty() } ?: return
    val o = composer.options
    val choice = BackdropRules.normalized(o.backdrop, caps)
    val haptics = rememberHaptics()
    val line = when (BackdropRules.shown(o.lookChoice.look)) {
        BackdropRules.Shown.Stage -> stringResource(R.string.backdrop_shown_stage)
        BackdropRules.Shown.Text -> stringResource(R.string.backdrop_shown_text)
        BackdropRules.Shown.None -> stringResource(R.string.backdrop_shown_none)
        BackdropRules.Shown.Either -> stringResource(R.string.backdrop_shown_either)
    }
    Column(modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
        Overline(stringResource(R.string.backdrop_title))
        Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()).selectableGroup().testTag("backdropTiles").padding(vertical = 4.dp), horizontalArrangement = Arrangement.spacedBy(Vmk.space.m), verticalAlignment = Alignment.Top) {
            BackdropTile(BackdropChoice.AUTO, caps.autoLabel ?: stringResource(R.string.create_look_auto), null, o.aspect, choice.isAuto) {
                haptics.play(DesignTokens.Haptic.Selection); composer.updateOptions(o.copy(backdrop = BackdropChoice()))
            }
            for (b in caps.options) BackdropTile(b.id, b.label, BackdropRules.thumbnail(b, o.aspect), o.aspect, choice.id == b.id) {
                haptics.play(DesignTokens.Haptic.Selection); composer.updateOptions(o.copy(backdrop = BackdropChoice(b.id)))
            }
        }
        Text(line, style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, modifier = Modifier.fillMaxWidth().testTag("backdropLine"))
    }
}

@Composable
private fun BackdropTile(id: String, name: String, picture: String?, aspect: String, selected: Boolean, onPick: () -> Unit) {
    val image = remember(picture) { InlineImage.image(picture) }
    val shape = RoundedCornerShape(Vmk.radii.field)
    Column(
        Modifier.widthIn(min = 72.dp).selectable(selected = selected, role = Role.RadioButton, onClick = onPick).semantics(mergeDescendants = true) { contentDescription = name }.testTag("backdrop-$id"),
        horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        Box(
            Modifier.height(72.dp).aspectRatio(BackdropRules.ratio(aspect)).clip(shape).background(Vmk.colors.surfaceRaised)
                .then(if (selected) Modifier.border(2.5.dp, Vmk.colors.primary, shape) else Modifier),
            contentAlignment = Alignment.Center,
        ) {
            if (image != null) Image(image, null, contentScale = ContentScale.Crop, modifier = Modifier.fillMaxSize())
            else Icon(Sym.AutoAwesome, null, tint = Vmk.colors.primary, modifier = Modifier.fillMaxSize(0.4f))
        }
        Text(name, style = MaterialTheme.typography.bodySmall, color = Vmk.colors.text, textAlign = TextAlign.Center)
    }
}
