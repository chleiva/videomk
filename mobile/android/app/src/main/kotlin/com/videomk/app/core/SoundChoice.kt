package com.videomk.app.core

import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonObjectBuilder
import kotlinx.serialization.json.put

/*
 * R476 / R477 (docs/VOICE_MUSIC_PICKER.md section 9) and AI flow slice 8 (docs/NARRATION_PACE.md section 8): the Voice picker, the Music mood/track picker, No narration and Pace of the
 * Video settings sheet. The Android twin of the web's `lib/soundPicker.ts` and the iPhone's `SoundChoice.swift`: pure rules (tested in `SoundChoiceTest`). Everything offered comes from
 * capabilities (`voice.by_language`, `voice.no_narration`, `voice.pace`, `music.moods`, `music.tracks`); an older server lists none of it and the Sound section stays exactly as it was.
 * A choice is sent only when it is not the default. Samples are files bundled with the app (`assets/previews/`, a copy of `frontend/public/previews/`): never fetched from the API.
 */

data class SoundCaps(
    /** narration language -> the two to four voices offered; a language with fewer than two is absent (its row stays "Chosen for you") */
    val voices: Map<String, List<Voice>> = emptyMap(),
    /** the moods WITHOUT the default; [moodAuto] is the default's label ("Any"). A mood with no track is not a choice. */
    val moods: List<Option> = emptyList(),
    val moodAuto: String? = null, val moodTitle: String? = null, val trackTitle: String? = null, val trackAuto: String? = null, val voiceAuto: String? = null,
    val tracks: List<Track> = emptyList(),
    val noNarration: NoNarration? = null,
    val pace: Pace? = null,
) {
    data class Voice(val id: String, val name: String, val label: String = "", val preview: String? = null)
    data class Option(val id: String, val label: String)
    data class Track(val id: String, val title: String, val mood: String, val preview: String? = null)
    data class NoNarration(val label: String, val note: String)
    data class Pace(val title: String, val options: List<Option>)

    companion object {
        const val AUTO = "auto"; const val NONE = "none"; const val NORMAL = "normal"; const val MIN_VOICES = 2
        private val PREVIEW_CHARS = Regex("^[A-Za-z0-9_\\-/.]+$")

        private fun str(o: JsonObject?, k: String): String? = o?.str(k)?.takeIf { it.isNotEmpty() && it.length <= 80 }

        /** `voice/en/Ruth.mp3` or `music/jazz-cafe.mp3`: a plain relative path inside the bundled folder, nothing else. */
        fun previewPath(v: String?): String? {
            val s = v ?: return null
            if (s.length > 90 || s.contains("..") || !s.endsWith(".mp3") || !(s.startsWith("voice/") || s.startsWith("music/"))) return null
            return s.takeIf { PREVIEW_CHARS.matches(it) }
        }

        /** `capabilities.voice` and `capabilities.music` as the pickers read them; null when the server offers neither picker. Anything malformed is dropped, never shown. */
        fun parse(voice: JsonObject?, music: JsonObject?): SoundCaps? {
            val voices = LinkedHashMap<String, List<Voice>>()
            if (voice != null && voice.str("param") == "voice") voice.obj("by_language")?.let { by ->
                for ((lang, raw) in by) {
                    if (lang.length != 2 || !lang.all { it in 'a'..'z' }) continue
                    val ok = raw.asArray().orEmpty().mapNotNull { e ->
                        val x = e as? JsonObject ?: return@mapNotNull null
                        val id = str(x, "id")?.takeIf { it != AUTO && it != NONE } ?: return@mapNotNull null
                        Voice(id, str(x, "name") ?: id, str(x, "label") ?: "", previewPath(x.str("preview")))
                    }
                    if (ok.size >= MIN_VOICES) voices[lang] = ok.take(4)
                }
            }
            val moodsObj = music?.obj("moods"); val tracksObj = music?.obj("tracks")
            val rawMoods = if (moodsObj?.str("param") == "music_mood") moodsObj.arr("options").orEmpty().mapNotNull { it as? JsonObject }.filter { str(it, "id") != null && str(it, "label") != null } else emptyList()
            val moods = rawMoods.filter { str(it, "id") != AUTO }.map { Option(str(it, "id")!!, str(it, "label")!!) }
            val known = moods.map { it.id }.toSet()
            val tracks = (if (tracksObj?.str("param") == "music_track") tracksObj.arr("options").orEmpty() else emptyList()).mapNotNull { e ->
                val x = e as? JsonObject ?: return@mapNotNull null
                val id = str(x, "id"); val title = str(x, "title"); val mood = str(x, "mood")
                if (id == null || title == null || mood == null || mood !in known) null else Track(id, title, mood, previewPath(x.str("preview")))
            }
            val liveMoods = moods.filter { m -> tracks.any { it.mood == m.id } }
            if (voices.isEmpty() && liveMoods.isEmpty()) return null
            val nn = voice?.obj("no_narration")?.takeIf { it.str("id") == NONE }?.let { n -> str(n, "label")?.let { NoNarration(it, (n.str("note") ?: "").take(120)) } }
            val pace = voice?.obj("pace")?.takeIf { it.str("param") == "pace" }?.let { p ->
                val title = str(p, "title") ?: return@let null
                val opts = p.arr("options").orEmpty().mapNotNull { e -> (e as? JsonObject)?.let { o -> val id = str(o, "id"); val l = str(o, "label"); if (id != null && id in listOf("slower", NORMAL, "faster") && l != null) Option(id, l) else null } }
                if (opts.size == 3) Pace(title, opts) else null
            }
            return SoundCaps(
                voices, liveMoods, rawMoods.firstOrNull { str(it, "id") == AUTO }?.let { str(it, "label") }, str(moodsObj, "title"), str(tracksObj, "title"), str(tracksObj, "auto_label"),
                if (voice?.str("param") == "voice") str(voice, "auto_label") else null, tracks, nn, pace,
            )
        }
    }
}

/** What the person chose in the pickers; null = the default (chosen for you / any / normal). Kept with the options; restored from a draft. */
data class SoundChoice(val voice: String? = null, val mood: String? = null, val track: String? = null, val pace: String? = null) {
    val isDefault: Boolean get() = this == SoundChoice()
}

object SoundRules {
    data class Live(val voice: String, val mood: String, val track: String, val pace: String)

    /** The language the voice list is for: the narration language chosen in the form, else (the form says "same as my description") the language the app is shown in. */
    fun voiceLanguage(formLanguage: String, appLanguage: String): String = (if (formLanguage != SoundCaps.AUTO && formLanguage.isNotEmpty()) formLanguage else appLanguage).take(2).lowercase()
    /** The voices offered for that language: empty hides the picker (fewer than two voices, or none listed). */
    fun voices(caps: SoundCaps?, language: String): List<SoundCaps.Voice> = caps?.voices?.get(language)?.takeIf { it.size >= SoundCaps.MIN_VOICES }.orEmpty()
    fun tracks(caps: SoundCaps?, mood: String?): List<SoundCaps.Track> = if (caps == null || mood == null || mood == SoundCaps.AUTO) emptyList() else caps.tracks.filter { it.mood == mood }

    /** The choice as it can be shown and sent NOW: a voice not offered for the current language, a mood not listed, a track of another mood go back to the default. No narration only with the capability and a voice list; no pace without narration. */
    fun live(x: SoundChoice, caps: SoundCaps?, language: String): Live {
        val list = voices(caps, language)
        val voice = x.voice?.takeIf { v -> list.any { it.id == v } || (v == SoundCaps.NONE && caps?.noNarration != null && list.isNotEmpty()) } ?: SoundCaps.AUTO
        val mood = x.mood?.takeIf { m -> caps?.moods?.any { it.id == m } == true } ?: SoundCaps.AUTO
        val track = x.track?.takeIf { t -> mood != SoundCaps.AUTO && tracks(caps, mood).any { it.id == t } } ?: SoundCaps.AUTO
        val pace = x.pace?.takeIf { p -> caps?.pace?.options?.any { it.id == p } == true && voice != SoundCaps.NONE } ?: SoundCaps.NORMAL
        return Live(voice, mood, track, pace)
    }

    /** Choosing a mood forgets a track of another mood; choosing Any forgets the track. */
    fun chooseMood(x: SoundChoice, mood: String, caps: SoundCaps?): SoundChoice {
        val keep = x.track?.let { t -> mood != SoundCaps.AUTO && caps?.tracks?.any { it.id == t && it.mood == mood } == true } ?: false
        return x.copy(mood = mood.takeIf { it != SoundCaps.AUTO }, track = if (keep) x.track else null)
    }

    /** The request keys: only a choice that is not the default; a track goes with its mood; no music key while Music is Off. */
    fun request(x: SoundChoice, caps: SoundCaps?, language: String, musicOff: Boolean): Map<String, String> {
        if (caps == null) return emptyMap()
        val l = live(x, caps, language)
        val out = LinkedHashMap<String, String>()
        if (l.voice != SoundCaps.AUTO) out["voice"] = l.voice
        if (l.pace != SoundCaps.NORMAL) out["pace"] = l.pace
        if (!musicOff && l.mood != SoundCaps.AUTO) { out["music_mood"] = l.mood; if (l.track != SoundCaps.AUTO) out["music_track"] = l.track }
        return out
    }

    /** The send-ready choice (what [request] says, as a [SoundChoice]); the default when nothing is sent. */
    fun sendReady(x: SoundChoice, caps: SoundCaps?, language: String, musicOff: Boolean): SoundChoice {
        val r = request(x, caps, language, musicOff)
        return SoundChoice(r["voice"], r["music_mood"], r["music_track"], r["pace"])
    }

    /** For "N changed": one for a voice, one for a mood, one for a pace. */
    fun changed(x: SoundChoice, caps: SoundCaps?, language: String, musicOff: Boolean): Int {
        val r = request(x, caps, language, musicOff)
        return listOfNotNull(r["voice"], r["music_mood"], r["pace"]).size
    }

    /** The closed Mood row's value: "Any", "Calm", or "Calm · Jazz cafe". */
    fun moodValue(l: Live, caps: SoundCaps, any: String): String {
        if (l.mood == SoundCaps.AUTO) return caps.moodAuto ?: any
        val mood = caps.moods.firstOrNull { it.id == l.mood }?.label ?: l.mood
        val t = if (l.track != SoundCaps.AUTO) caps.tracks.firstOrNull { it.id == l.track }?.title else null
        return if (t != null) "$mood · $t" else mood
    }
}

/** R474 `capabilities.brand` for Create: the switch is shown only for an account that saved a brand; it starts on. Null on an older server. */
data class BrandCaps(val exists: Boolean, val defaultOn: Boolean = true) {
    companion object {
        fun parse(o: JsonObject?): BrandCaps? = o?.let { BrandCaps(it.bool("exists") == true, it.bool("default_on") != false) }
    }
}

/**
 * The new request fields of Create for these features (brand, voice, music_mood, music_track, pace, script_mode, web_address). [CreateOptions] carries the person's choices; the copy that goes on the wire
 * is made send-ready first by [OptionsRules.forRequest] (a hidden or default choice is null), so this only writes what is there.
 */
object CreateExtras {
    /** The top-level fields of `generate` (and of the review's `options`). [includeBrand] false for the quote: the brand never changes a price. */
    fun putInto(b: JsonObjectBuilder, o: CreateOptions, includeBrand: Boolean = true, includeWeb: Boolean = true) {
        if (includeBrand && !o.brandOn) b.put("brand", false)   // never true, never a brand object
        o.sound.voice?.let { b.put("voice", it) }
        o.sound.pace?.let { b.put("pace", it) }
        o.sound.mood?.let { b.put("music_mood", it) }
        o.sound.track?.let { b.put("music_track", it) }
        o.scriptMode?.let { b.put("script_mode", it) }
        if (includeWeb) o.webAddress?.let { b.put("web_address", it) }
    }

    /** What [OptionsRules.forRequest] keeps: the sound choice for the narration language, music Off drops the mood, the brand switch only where a brand exists, a script answer that is not Auto. */
    fun sendReady(o: CreateOptions, caps: Capabilities, appLanguage: String): CreateOptions = o.copy(
        sound = SoundRules.sendReady(o.sound, caps.sound, SoundRules.voiceLanguage(o.language, appLanguage), o.v2.musicOff && caps.v2.music != null),
        brandOn = o.brandOn || caps.brand?.exists != true,
        scriptMode = o.scriptMode?.takeIf { it == ScriptAnswer.AsWritten.wire || it == ScriptAnswer.About.wire },
    )
}
