package com.videomk.app.ui

import android.Manifest
import android.content.pm.PackageManager
import android.os.Build
import android.view.HapticFeedbackConstants
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.ime
import androidx.compose.foundation.layout.navigationBars
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.union
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TextField
import androidx.compose.material3.TextFieldDefaults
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
import androidx.compose.ui.draw.scale
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ColorFilter
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalSoftwareKeyboardController
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.unit.dp
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import com.videomk.app.R
import androidx.core.content.ContextCompat
import com.videomk.app.core.AddPhotosLogic
import com.videomk.app.core.ComposerLogic
import com.videomk.app.core.ComposerStatus
import com.videomk.app.core.CreateOptions
import com.videomk.app.core.DictationPlan
import com.videomk.app.core.MediaLabels
import com.videomk.app.core.PhotoLimits
import com.videomk.app.core.StatusKind
import com.videomk.app.core.DictationEngine
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

@Composable
internal fun dictationHint(state: DictationEngine.State) {
    when (state) {
        is DictationEngine.State.Unavailable -> HintRow(state.message, Vmk.colors.warning, "dictationUnavailable")
        is DictationEngine.State.KeyboardHint -> HintRow(state.message, Vmk.colors.textSecondary, "dictationKeyboardHint")
        else -> Unit
    }
}

/** The one line after Better dictation fell back to the phone's text, or stopped at 6 minutes. */
@Composable
internal fun betterNoteHint(note: com.videomk.app.core.BetterNote) {
    val text = stringResource(when (note) { com.videomk.app.core.BetterNote.Quota -> R.string.better_quota; com.videomk.app.core.BetterNote.Limit -> R.string.better_limit; com.videomk.app.core.BetterNote.Failed -> R.string.better_failed })
    HintRow(text, Vmk.colors.textSecondary, "betterNote")
}

@Composable
private fun HintRow(message: String, color: Color, tag: String) {
    Row(Modifier.padding(top = 4.dp).testTag(tag), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        Icon(Sym.Warning, null, tint = color, modifier = Modifier.size(16.dp))
        Text(message, style = MaterialTheme.typography.bodySmall, color = color)
    }
}

/** The single place for price, reason and fix: exactly one message at a time. */
@Composable
internal fun StatusLine(status: ComposerStatus, flash: Float, shake: Float, onFix: () -> Unit) {
    val color = when (status.kind) {
        StatusKind.TooLong -> Vmk.colors.danger
        StatusKind.NotAffordable, StatusKind.NoCredits -> Vmk.colors.warning
        StatusKind.Listening -> Vmk.colors.danger
        StatusKind.PhotoHint -> Vmk.colors.text
        else -> Vmk.colors.textSecondary
    }
    val icon = when (status.kind) {
        StatusKind.NotAffordable, StatusKind.NoCredits, StatusKind.TooLong -> Sym.Warning
        StatusKind.Listening -> Sym.GraphicEq
        else -> Sym.Bolt
    }
    val iconTint = when (status.kind) { StatusKind.Ready, StatusKind.Idle, StatusKind.PhotoHint, StatusKind.TooShort -> Vmk.colors.primary; else -> color }
    val tag = when (status.kind) {
        StatusKind.NotAffordable, StatusKind.NoCredits -> "notEnoughCredits"
        StatusKind.PhotoHint -> "photoCapacityHint"
        StatusKind.Ready, StatusKind.Idle -> "costLine"
        else -> "hintLine"
    }
    val bg = Vmk.colors.warningContainer.copy(alpha = flash)
    Column(
        Modifier.fillMaxWidth().offset(x = shake.dp).clip(RoundedCornerShape(10.dp)).background(bg).testTag("statusLine")
            .semantics { liveRegion = LiveRegionMode.Polite },
    ) {
        Row(Modifier.heightIn(min = 28.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Icon(icon, null, tint = iconTint, modifier = Modifier.size(15.dp))
            Text(status.text, style = MaterialTheme.typography.bodySmall, fontWeight = FontWeight.Medium, color = color, modifier = Modifier.weight(1f).testTag(tag))
            if (status.fix != null && status.kind != StatusKind.PhotoHint) FixChip(status.fix.label(), status.fix.description(), Modifier.testTag("fixChip"), onFix)
        }
        if (status.fix != null && status.kind == StatusKind.PhotoHint) FixChip(status.fix.label(), status.fix.description(), Modifier.padding(start = 23.dp).testTag("fixChip"), onFix)
    }
}
