package com.videomk.app.ui

import android.graphics.Bitmap
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.gestures.detectHorizontalDragGestures
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import coil3.compose.AsyncImage
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.ProgressBarRangeInfo
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.onClick
import androidx.compose.ui.semantics.progressBarRangeInfo
import androidx.compose.ui.semantics.role
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.setProgress
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import com.videomk.app.R
import com.videomk.app.core.LvFacts
import com.videomk.app.core.LvFootage
import com.videomk.app.core.LvQuote
import com.videomk.app.core.LvRules
import com.videomk.app.core.LvText
import com.videomk.app.core.LvTrim
import com.videomk.app.data.AndroidLvMediaReader
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlin.math.roundToInt

/**
 * The Trim screen (design 3.3, board 2a): a start frame, a strip of frames with two handles, two time fields with minus and plus (10 s; hold for 1 min: the accessible way), the length and
 * the price (which follows the trimmed length), Done and Reset. Any length; at least 5 s. Drawn only when `capabilities.long_video.trim` is true.
 */
@Composable
internal fun LvTrimScreen(
    footage: LvFootage, reader: AndroidLvMediaReader, quote: suspend (LvFacts) -> LvQuote?, onDone: (LvTrim?) -> Unit, onClose: () -> Unit,
) {
    val duration = footage.seconds ?: return
    val facts = footage.quoteFacts() ?: return
    var trim by remember { mutableStateOf(footage.trim ?: LvTrim(0.0, duration)) }
    var strip by remember { mutableStateOf<List<Bitmap?>>(emptyList()) }
    var frame by remember { mutableStateOf<Bitmap?>(null) }
    var whole by remember { mutableStateOf<LvQuote?>(null) }
    var priced by remember { mutableStateOf<LvQuote?>(null) }
    var tooShort by remember { mutableStateOf(false) }
    LaunchedEffect(Unit) { strip = reader.strip(footage.handle, duration) }
    LaunchedEffect(Unit) { whole = quote(facts.copy(trim = null)) }
    LaunchedEffect(trim.startS.roundToInt()) { delay(120); reader.frameAt(footage.handle, trim.startS)?.let { frame = it } }
    LaunchedEffect(trim) { priced = null; delay(LvRules.DEBOUNCE_MS); priced = quote(facts.copy(trim = LvRules.effectiveTrim(trim, duration))) }

    fun setStart(v: Double) { val t = LvRules.setStart(trim, duration, v); tooShort = v > trim.endS - LvRules.TRIM_MIN_SECONDS + 1e-6 && t.startS != v; trim = t }
    fun setEnd(v: Double) { val t = LvRules.setEnd(trim, duration, v); tooShort = v < trim.startS + LvRules.TRIM_MIN_SECONDS - 1e-6 && t.endS != v; trim = t }

    Dialog(onDismissRequest = onClose, properties = DialogProperties(usePlatformDefaultWidth = false, decorFitsSystemWindows = false)) {
        Column(Modifier.fillMaxSize().background(Vmk.colors.background).statusBarsPadding().navigationBarsPadding().testTag("lvTrim")) {
            Row(Modifier.fillMaxWidth().heightIn(min = 60.dp).padding(horizontal = Vmk.space.screen - 2.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
                GlassIconButton(Sym.Close, stringResource(R.string.common_close), onClose, Modifier.testTag("lvTrimClose"))
                Text(stringResource(R.string.lv_trim_title), style = MaterialTheme.typography.titleMedium, color = Vmk.colors.text, modifier = Modifier.weight(1f).semantics { heading() })
                TextAction(stringResource(R.string.lv_trim_reset), { trim = LvTrim(0.0, duration); tooShort = false }, Modifier.testTag("lvTrimReset"))
            }
            Column(Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(horizontal = Vmk.space.screen), verticalArrangement = Arrangement.spacedBy(Vmk.space.l)) {
                // the start frame
                Box(Modifier.fillMaxWidth().aspectRatio(16f / 9f).clip(RoundedCornerShape(Vmk.radii.videoCard)).background(Vmk.colors.surfaceRaised)) {
                    frame?.let { Image(it.asImageBitmap(), null, contentScale = ContentScale.Fit, modifier = Modifier.fillMaxSize().semantics { contentDescription = "" }) }
                    // R237: a My media video has no file on the phone to scrub: the trim is by the two time fields (length and price follow them), the library poster stands in for the frames
                    if (frame == null && footage.posterUrl != null) AsyncImage(footage.posterUrl, null, contentScale = ContentScale.Fit, modifier = Modifier.fillMaxSize().semantics { contentDescription = "" })
                    GlassChip(stringResource(R.string.lv_trim_frame, LvRules.clock(trim.startS)), Modifier.align(Alignment.BottomStart).padding(Vmk.space.s))
                }
                LvTrimStrip(strip, duration, trim, onStart = { setStart(it) }, onEnd = { setEnd(it) })
                Row(horizontalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
                    LvTimeCard(stringResource(R.string.lv_trim_start), trim.startS, Modifier.weight(1f), "lvTrimStart", onSet = { setStart(it) }, onStep = { setStart(trim.startS + it) })
                    LvTimeCard(stringResource(R.string.lv_trim_end), trim.endS, Modifier.weight(1f), "lvTrimEnd", onSet = { setEnd(it) }, onStep = { setEnd(trim.endS + it) })
                }
                Text(stringResource(R.string.lv_trim_help), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary)
                if (tooShort) Row(horizontalArrangement = Arrangement.spacedBy(Vmk.space.s), modifier = Modifier.testTag("lvTrimMin")) {
                    Icon(Sym.Warning, null, tint = Vmk.colors.warning, modifier = Modifier.size(16.dp))
                    Text(stringResource(R.string.lv_trim_min), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.text)
                }
                Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(Vmk.radii.card)).background(Vmk.colors.surface)) {
                    LvTrimRow(stringResource(R.string.lv_trim_len_label), stringResource(R.string.lv_trim_len, LvRules.length(trim.seconds), LvRules.length(duration)), Modifier.testTag("lvTrimLength"))
                    val q = priced
                    val w = whole
                    val full = LvRules.effectiveTrim(trim, duration) == null
                    val priceText = when {
                        q == null -> "…"
                        full || w == null -> LvText.credits(q.credits)
                        else -> stringResource(R.string.lv_trim_price, LvText.credits(q.credits), LvText.credits(w.credits))
                    }
                    LvTrimRow(stringResource(R.string.lv_trim_price_label), priceText, Modifier.testTag("lvTrimPrice"))
                }
            }
            Box(Modifier.fillMaxWidth().padding(horizontal = Vmk.space.screen, vertical = Vmk.space.m)) {
                PrimaryButton(stringResource(R.string.lv_trim_done), { onDone(LvRules.effectiveTrim(trim, duration)) }, Modifier.testTag("lvTrimDone"))
            }
        }
    }
}

@Composable
private fun LvTrimRow(label: String, value: String, modifier: Modifier = Modifier) {
    Row(modifier.fillMaxWidth().heightIn(min = 56.dp).padding(horizontal = Vmk.space.l, vertical = Vmk.space.s).semantics(mergeDescendants = true) { }, verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Vmk.space.l)) {
        Text(label, style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.textSecondary, modifier = Modifier.width(88.dp))
        Text(value, style = MaterialTheme.typography.bodyMedium, color = Vmk.colors.text, modifier = Modifier.weight(1f))
    }
}

/** The frames across the width, the part outside the selection dimmed, two handles (48 dp to hit, wider than drawn). The handles are adjustable for TalkBack; the buttons below are the other way. */
@Composable
private fun LvTrimStrip(frames: List<Bitmap?>, duration: Double, trim: LvTrim, onStart: (Double) -> Unit, onEnd: (Double) -> Unit) {
    val density = LocalDensity.current
    val startNow by rememberUpdatedState(trim.startS); val endNow by rememberUpdatedState(trim.endS)
    val hit = 48.dp; val barH = 76.dp
    BoxWithConstraints(Modifier.fillMaxWidth().height(barH).testTag("lvTrimStrip")) {
        val widthPx = with(density) { maxWidth.toPx() }
        val hitPx = with(density) { hit.toPx() }
        Row(Modifier.fillMaxSize().clip(RoundedCornerShape(10.dp)).background(Vmk.colors.surfaceRaised)) {
            for (i in 0 until 10) Box(Modifier.weight(1f).fillMaxHeight()) { frames.getOrNull(i)?.let { Image(it.asImageBitmap(), null, contentScale = ContentScale.Crop, modifier = Modifier.fillMaxSize()) } }
        }
        val a = (trim.startS / duration).toFloat().coerceIn(0f, 1f); val b = (trim.endS / duration).toFloat().coerceIn(0f, 1f)
        // dimmed outside the selection
        Box(Modifier.fillMaxHeight().width(maxWidth * a).background(Color.Black.copy(alpha = 0.6f)))
        Box(Modifier.fillMaxHeight().width(maxWidth * (1f - b)).align(Alignment.CenterEnd).background(Color.Black.copy(alpha = 0.6f)))
        LvHandle(a, widthPx, hitPx, stringResource(R.string.lv_trim_start_a11y, LvRules.clock(trim.startS)), duration, trim.startS, "lvHandleStart", { startNow }, { onStart(it) })
        LvHandle(b, widthPx, hitPx, stringResource(R.string.lv_trim_end_a11y, LvRules.clock(trim.endS)), duration, trim.endS, "lvHandleEnd", { endNow }, { onEnd(it) })
    }
}

@Composable
private fun LvHandle(frac: Float, widthPx: Float, hitPx: Float, label: String, duration: Double, value: Double, tag: String, current: () -> Double, onValue: (Double) -> Unit) {
    val x = (frac * widthPx - hitPx / 2f).roundToInt()
    Box(
        Modifier.offset { IntOffset(x, 0) }.width(48.dp).fillMaxHeight()
            .pointerInput(widthPx, duration) { detectHorizontalDragGestures { change, drag -> change.consume(); onValue(current() + drag / widthPx * duration) } }
            .semantics {
                contentDescription = label
                stateDescription = LvRules.clock(value)
                progressBarRangeInfo = ProgressBarRangeInfo(value.toFloat(), 0f..duration.toFloat())
                setProgress { v -> onValue(v.toDouble()); true }
            }.testTag(tag),
        contentAlignment = Alignment.Center,
    ) { Box(Modifier.width(14.dp).fillMaxHeight().clip(RoundedCornerShape(7.dp)).background(Vmk.colors.primary)) }
}

/** "Start 20:00" with minus and plus: tap moves 10 s, hold moves 1 min a step; the time itself is a field for an exact time. */
@Composable
private fun LvTimeCard(label: String, seconds: Double, modifier: Modifier, tag: String, onSet: (Double) -> Unit, onStep: (Double) -> Unit) {
    var text by remember(seconds) { mutableStateOf(LvRules.clock(seconds)) }
    fun commit() { LvRules.parseClock(text)?.let { onSet(it) } ?: run { text = LvRules.clock(seconds) } }
    Column(modifier.clip(RoundedCornerShape(Vmk.radii.card)).background(Vmk.colors.surface).padding(Vmk.space.m).testTag(tag), verticalArrangement = Arrangement.spacedBy(Vmk.space.xs)) {
        Text(label, style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary)
        val spoken = stringResource(R.string.lv_trim_field_a11y, label, LvRules.clock(seconds))
        BasicTextField(
            value = text, onValueChange = { text = it.take(8) }, singleLine = true,
            textStyle = MaterialTheme.typography.titleLarge.copy(color = Vmk.colors.text), cursorBrush = SolidColor(Vmk.colors.primary),
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Text, imeAction = ImeAction.Done), keyboardActions = KeyboardActions(onDone = { commit() }),
            modifier = Modifier.fillMaxWidth().heightIn(min = Vmk.minTouch).onFocusChanged { if (!it.isFocused) commit() }.semantics { contentDescription = spoken }.testTag("$tag-field"),
            decorationBox = { inner -> Box(Modifier.heightIn(min = Vmk.minTouch), contentAlignment = Alignment.CenterStart) { inner() } },
        )
        Row(horizontalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
            LvStepButton(Sym.Remove, stringResource(R.string.lv_trim_minus_a11y), -1, onStep, "$tag-minus")
            LvStepButton(Sym.Add, stringResource(R.string.lv_trim_plus_a11y), 1, onStep, "$tag-plus")
        }
    }
}

/** A 48 dp round button: a tap is 10 s; holding it moves 1 minute at a time until it is let go (first after a short pause). TalkBack gets the plain 10 s click. */
@Composable
private fun LvStepButton(icon: androidx.compose.ui.graphics.vector.ImageVector, label: String, sign: Int, onStep: (Double) -> Unit, tag: String) {
    val scope = rememberCoroutineScope()
    val step by rememberUpdatedState(onStep)
    Box(
        Modifier.size(Vmk.minTouch).clip(CircleShape).background(Vmk.colors.surfaceRaised)
            .pointerInput(sign) {
                detectTapGestures(onPress = {
                    var held = false
                    val job = scope.launch { delay(450); held = true; while (true) { step(sign * LvRules.TRIM_HOLD_STEP_SECONDS); delay(250) } }
                    val released = tryAwaitRelease()
                    job.cancel()
                    if (released && !held) step(sign * LvRules.TRIM_STEP_SECONDS)
                })
            }
            .semantics { contentDescription = label; role = Role.Button; onClick(label) { step(sign * LvRules.TRIM_STEP_SECONDS); true } }.testTag(tag),
        contentAlignment = Alignment.Center,
    ) { Icon(icon, null, tint = Vmk.colors.text, modifier = Modifier.size(22.dp)) }
}
