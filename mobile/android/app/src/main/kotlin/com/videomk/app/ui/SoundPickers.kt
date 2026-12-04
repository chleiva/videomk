package com.videomk.app.ui

import android.content.Context
import android.media.AudioAttributes
import android.media.MediaPlayer
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.expandVertically
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.shrinkVertically
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.SegmentedButton
import androidx.compose.material3.SegmentedButtonDefaults
import androidx.compose.material3.SingleChoiceSegmentedButtonRow
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalLifecycleOwner
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.role
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import com.videomk.app.R
import com.videomk.app.core.SoundCaps
import com.videomk.app.core.SoundChoice
import com.videomk.app.core.SoundRules
import com.videomk.app.core.Txt

/*
 * R476 / R477 / slice 8 (docs/VOICE_MUSIC_PICKER.md section 9, docs/NARRATION_PACE.md section 8): Voice (with No narration), Pace, Mood and Track in the Sound section of the Video settings sheet.
 * Rows open IN PLACE (no sheet on the sheet). Selection is a radio mark, never colour alone. Samples are bundled files (assets/previews/), played by ONE player for the sheet: a new sample stops the old
 * one, the same button stops it, closing a row or the sheet or leaving the app stops it; a file that is not in the app has no button. Nothing here exists without the server's lists.
 */

/** One player for the whole sheet (the bundled samples, media usage, a transient focus only while it plays). */
class SamplePlayer(private val context: Context) {
    var playing by mutableStateOf<String?>(null)
        private set
    var failed by mutableStateOf(false)
        private set
    private var player: MediaPlayer? = null

    fun has(path: String?): Boolean = path != null && runCatching { context.assets.openFd("previews/$path").use { true } }.getOrDefault(false)

    fun toggle(key: String, path: String) {
        if (playing == key) { stop(); return }
        stop(); failed = false
        runCatching {
            val fd = context.assets.openFd("previews/$path")
            val p = MediaPlayer()
            p.setAudioAttributes(AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA).setContentType(AudioAttributes.CONTENT_TYPE_MUSIC).build())
            fd.use { p.setDataSource(it.fileDescriptor, it.startOffset, it.length) }
            p.setOnCompletionListener { if (player === it) stop() }
            p.setOnErrorListener { mp, _, _ -> if (player === mp) { stop(); failed = true }; true }
            p.prepare(); p.start()
            player = p; playing = key
        }.onFailure { stop(); failed = true }
    }

    fun stop() { player?.let { runCatching { it.stop() }; it.release() }; player = null; playing = null }
}

@Composable
internal fun rememberSamplePlayer(): SamplePlayer {
    val context = LocalContext.current
    val p = remember { SamplePlayer(context.applicationContext) }
    val owner = LocalLifecycleOwner.current
    DisposableEffect(owner) {
        val obs = LifecycleEventObserver { _, e -> if (e == Lifecycle.Event.ON_STOP) p.stop() }   // leaving the app stops the sample
        owner.lifecycle.addObserver(obs)
        onDispose { owner.lifecycle.removeObserver(obs); p.stop() }   // closing the sheet stops it
    }
    return p
}

/** A row that opens in place: title, value at the trailing edge, a chevron (no turn animation with reduced motion). */
@Composable
private fun DisclosureRow(title: String, value: String, open: Boolean, tag: String, icon: androidx.compose.ui.graphics.vector.ImageVector, onToggle: () -> Unit) {
    val state = stringResource(if (open) R.string.common_expanded else R.string.common_collapsed)
    VmkRow(title, Modifier.testTag(tag).semantics { stateDescription = state }, icon = icon, value = value, trailing = if (open) Sym.ExpandLess else Sym.ExpandMore, onClick = onToggle)
}

/** One choice of a single-choice list: the radio mark, the name, a quiet second line, and an optional trailing sample button. */
@Composable
private fun ChoiceRow(name: String, line: String?, selected: Boolean, tag: String, onClick: () -> Unit, trailing: (@Composable () -> Unit)? = null) {
    val haptics = rememberHaptics()
    Row(
        Modifier.fillMaxWidth().heightIn(min = Vmk.minTouch).selectable(selected = selected, role = Role.RadioButton) { haptics.play(com.videomk.app.core.DesignTokens.Haptic.Selection); onClick() }
            .padding(start = Vmk.space.l, end = if (trailing != null) Vmk.space.xs else Vmk.space.l, top = Vmk.space.xs, bottom = Vmk.space.xs).testTag(tag),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(Vmk.space.m),
    ) {
        Icon(if (selected) Sym.CheckCircle else Sym.RadioButtonUnchecked, null, tint = if (selected) Vmk.colors.primary else Vmk.colors.textTertiary, modifier = Modifier.size(22.dp))
        Column(Modifier.weight(1f)) {
            Text(name, style = MaterialTheme.typography.bodyLarge, color = Vmk.colors.text)
            if (!line.isNullOrBlank()) Text(line, style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary)
        }
        trailing?.invoke()
    }
}

/** The round sample button: play / stop, 48 dp, labelled with the name, announces its state. */
@Composable
private fun SampleButton(player: SamplePlayer, key: String, path: String?, name: String, tag: String) {
    if (!player.has(path)) return
    val on = player.playing == key
    val label = stringResource(if (on) R.string.snd_sample_stop else R.string.snd_sample_play, name)
    GlassIconButton(if (on) Sym.Stop else Sym.PlayArrow, label, { player.toggle(key, path!!) }, Modifier.testTag(tag), filled = on, tint = if (on) null else Vmk.colors.primary)
}

/** Voice: "Chosen for you", the voices of the narration language with samples, then "No narration" with its note; and Pace (hidden with No narration). */
@Composable
internal fun VoiceAndPace(composer: ComposerViewModel, player: SamplePlayer) {
    val caps = composer.caps
    val s = caps.sound ?: return
    val o = composer.options
    val lang = SoundRules.voiceLanguage(o.language, Txt.localeTag.take(2))
    val voices = SoundRules.voices(s, lang)
    if (voices.isEmpty()) {   // a language with fewer than two voices keeps the old line (Finnish)
        caps.v2.voice?.let { v -> VmkGroup(onSheet = true) { VmkRow(v.title ?: stringResource(R.string.v2_voice_title), Modifier.testTag("v2Voice"), icon = Sym.GraphicEq, value = stringResource(R.string.v2_voice_chosen), subtitle = v.note) } }
        return
    }
    val live = SoundRules.live(o.sound, s, lang)
    var open by rememberSaveable { mutableStateOf(com.videomk.app.DebugHooks.enabled && composer.debugOpen?.contains("voice") == true) }
    val auto = s.voiceAuto ?: stringResource(R.string.snd_voice_auto)
    val value = when (live.voice) { SoundCaps.AUTO -> auto; SoundCaps.NONE -> s.noNarration?.label ?: stringResource(R.string.snd_none); else -> voices.firstOrNull { it.id == live.voice }?.name ?: auto }
    fun choose(v: String?) { composer.updateOptions(o.copy(sound = o.sound.copy(voice = v))) }
    VmkGroup(onSheet = true) {
        DisclosureRow(stringResource(R.string.snd_voice), value, open, "voiceRow", Sym.GraphicEq) { open = !open; if (!open) player.stop() }
        Reveal(open) {
            Column(Modifier.fillMaxWidth().selectableGroup()) {
                ChoiceRow(auto, null, live.voice == SoundCaps.AUTO, "voiceOption_auto", { choose(null) })
                for (v in voices) ChoiceRow(v.name, v.label, live.voice == v.id, "voiceOption_${v.id}", { choose(v.id) }) { SampleButton(player, "v:${v.id}", v.preview, v.name, "voicePlay_${v.id}") }
                s.noNarration?.let { nn -> ChoiceRow(nn.label, nn.note.ifBlank { stringResource(R.string.snd_none_hint) }, live.voice == SoundCaps.NONE, "voiceOption_none", { choose(SoundCaps.NONE) }) }
                val langLabel = caps.languages.firstOrNull { it.id == lang }?.label ?: java.util.Locale.forLanguageTag(lang).getDisplayLanguage(Txt.locale)
                Text(
                    stringResource(if (o.language == "auto") R.string.snd_voice_hint_auto else R.string.snd_voice_hint_exact, langLabel),
                    style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary, modifier = Modifier.padding(horizontal = Vmk.space.l, vertical = Vmk.space.s).testTag("voiceHint"),
                )
                if (player.failed) Text(stringResource(R.string.snd_sample_error), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.danger, modifier = Modifier.padding(horizontal = Vmk.space.l).semantics { liveRegion = LiveRegionMode.Polite })
            }
        }
    }
    // Pace: the segmented control, hidden with No narration
    val pace = s.pace
    if (pace != null && live.voice != SoundCaps.NONE) Column(verticalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
        Text(pace.title, style = MaterialTheme.typography.titleSmall, color = Vmk.colors.text, modifier = Modifier.semantics { heading() })
        SingleChoiceSegmentedButtonRow(Modifier.fillMaxWidth().testTag("paceRow")) {
            pace.options.forEachIndexed { i, opt ->
                SegmentedButton(
                    selected = live.pace == opt.id, onClick = { composer.updateOptions(o.copy(sound = o.sound.copy(pace = opt.id.takeIf { it != SoundCaps.NORMAL }))) },
                    shape = SegmentedButtonDefaults.itemShape(i, pace.options.size), modifier = Modifier.heightIn(min = Vmk.minTouch).testTag("pace_${opt.id}"),
                    colors = SegmentedButtonDefaults.colors(activeContainerColor = Vmk.colors.primaryContainer, activeContentColor = Vmk.colors.primary, inactiveContainerColor = Vmk.colors.surfaceRaised, inactiveContentColor = Vmk.colors.text, activeBorderColor = Vmk.colors.outline, inactiveBorderColor = Vmk.colors.outline),
                ) { Text(opt.label, maxLines = 2, overflow = TextOverflow.Ellipsis, style = MaterialTheme.typography.labelLarge) }
            }
        }
    }
}

/** Mood (only while Music is Auto): wrapping chips, then Track with "Chosen for you" and the tracks of the mood, each with a sample. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun MoodAndTrack(composer: ComposerViewModel, player: SamplePlayer) {
    val s = composer.caps.sound ?: return
    val o = composer.options
    if (s.moods.isEmpty() || o.v2.musicOff) return
    val live = SoundRules.live(o.sound, s, SoundRules.voiceLanguage(o.language, Txt.localeTag.take(2)))
    var open by rememberSaveable { mutableStateOf(com.videomk.app.DebugHooks.enabled && composer.debugOpen?.contains("mood") == true) }
    val any = s.moodAuto ?: stringResource(R.string.snd_mood_any)
    VmkGroup(onSheet = true) {
        DisclosureRow(s.moodTitle ?: stringResource(R.string.snd_mood), SoundRules.moodValue(live, s, any), open, "moodRow", Sym.MusicNote) { open = !open; if (!open) player.stop() }
        Reveal(open) {
            Column(Modifier.fillMaxWidth().padding(bottom = Vmk.space.s), verticalArrangement = Arrangement.spacedBy(Vmk.space.s)) {
                FlowRow(Modifier.fillMaxWidth().padding(horizontal = Vmk.space.l).selectableGroup(), horizontalArrangement = Arrangement.spacedBy(Vmk.space.s), verticalArrangement = Arrangement.spacedBy(Vmk.space.xs)) {
                    MoodChip(any, live.mood == SoundCaps.AUTO, "mood_auto") { composer.updateOptions(o.copy(sound = SoundRules.chooseMood(o.sound, SoundCaps.AUTO, s))) }
                    for (m in s.moods) MoodChip(m.label, live.mood == m.id, "mood_${m.id}") { composer.updateOptions(o.copy(sound = SoundRules.chooseMood(o.sound, m.id, s))) }
                }
                Text(stringResource(if (live.mood == SoundCaps.AUTO) R.string.snd_mood_hint_any else R.string.snd_mood_hint_mood), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.textSecondary,
                    modifier = Modifier.padding(horizontal = Vmk.space.l).semantics { liveRegion = LiveRegionMode.Polite })
                val tracks = SoundRules.tracks(s, live.mood)
                if (tracks.isNotEmpty()) Column(Modifier.fillMaxWidth().selectableGroup()) {
                    Text(s.trackTitle ?: stringResource(R.string.snd_track), style = MaterialTheme.typography.titleSmall, color = Vmk.colors.text, modifier = Modifier.padding(horizontal = Vmk.space.l, vertical = Vmk.space.xs).semantics { heading() })
                    ChoiceRow(s.trackAuto ?: stringResource(R.string.snd_track_auto), null, live.track == SoundCaps.AUTO, "trackOption_auto", { composer.updateOptions(o.copy(sound = o.sound.copy(track = null))) })
                    for (t in tracks) ChoiceRow(t.title, null, live.track == t.id, "trackOption_${t.id}", { composer.updateOptions(o.copy(sound = o.sound.copy(mood = live.mood, track = t.id))) }) {
                        SampleButton(player, "t:${t.id}", t.preview, t.title, "trackPlay_${t.id}")
                    }
                }
                if (player.failed) Text(stringResource(R.string.snd_sample_error), style = MaterialTheme.typography.bodySmall, color = Vmk.colors.danger, modifier = Modifier.padding(horizontal = Vmk.space.l).semantics { liveRegion = LiveRegionMode.Polite })
            }
        }
    }
}

@Composable
private fun MoodChip(label: String, selected: Boolean, tag: String, onClick: () -> Unit) {
    val haptics = rememberHaptics()
    val selectedWord = stringResource(R.string.v2_state_selected)
    Box(Modifier.heightIn(min = Vmk.minTouch).clip(CircleShape).selectable(selected, role = Role.RadioButton) { haptics.play(com.videomk.app.core.DesignTokens.Haptic.Selection); onClick() }
        .semantics { contentDescription = if (selected) "$label, $selectedWord" else label }.testTag(tag), contentAlignment = Alignment.Center) {
        Row(Modifier.clip(CircleShape).background(if (selected) Vmk.colors.primaryContainer else Vmk.colors.surface).padding(horizontal = Vmk.space.l, vertical = Vmk.space.s), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            if (selected) Icon(Sym.Check, null, tint = Vmk.colors.primary, modifier = Modifier.size(18.dp))
            Text(label, style = MaterialTheme.typography.labelLarge, color = if (selected) Vmk.colors.primary else Vmk.colors.text)
        }
    }
}

/** Opens in place; with reduced motion it simply appears (no expand animation). */
@Composable
private fun Reveal(open: Boolean, content: @Composable () -> Unit) {
    val still = reduceMotion(LocalContext.current)
    if (still) { if (open) content(); return }
    AnimatedVisibility(open, enter = expandVertically() + fadeIn(), exit = shrinkVertically() + fadeOut()) { content() }
}

/** For "N changed": the sound choices away from their defaults. */
internal fun soundChanged(composer: ComposerViewModel): Int {
    val o = composer.options
    return SoundRules.changed(o.sound, composer.caps.sound, SoundRules.voiceLanguage(o.language, Txt.localeTag.take(2)), o.v2.musicOff && composer.caps.v2.music != null)
}

